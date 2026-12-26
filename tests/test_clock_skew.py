from __future__ import annotations

import asyncio
import os
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import httpx
from fastapi.testclient import TestClient
from PIL import Image

from backend import bot_client, config, db, server
from tests.test_chaos_e2e import ChaosE2ETestBase


def _write_jpeg(path: Path, color: tuple[int, int, int], exif_dt: str | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", (64, 48), color)
    if exif_dt:
        exif = Image.Exif()
        exif[306] = exif_dt
        exif[36867] = exif_dt
        im.save(path, format="JPEG", quality=85, exif=exif.tobytes())
    else:
        im.save(path, format="JPEG", quality=85)


class TestClockSkewResilience(ChaosE2ETestBase):
    """Tests ±5 min and ±1 hour PC clock skew, backward clock jumps, and phone-vs-PC time drift."""

    def _reset_http_client(self) -> None:
        self.bm._client = httpx.AsyncClient(transport=self.fake_tg.build_transport())

    def test_skew_plus_minus_5m_and_1h_full_upload_album_backup_flow(self) -> None:
        """Bot API uploads, folder-albums, and DB backups keep working under -1h, -5m, +5m, +1h skew."""
        self._connect_default_bot()
        self._reset_http_client()
        client = TestClient(server.app)

        for idx, offset_sec in enumerate((-3600, -300, 300, 3600)):
            real_time = time.time
            shifted_now = datetime.now() + timedelta(seconds=offset_sec)
            folder = self.root / f"SkewArchive_{idx}" / f"Trip_{idx}"
            fp = folder / f"photo_{idx}.jpg"
            _write_jpeg(fp, ((idx * 55 + 20) % 255, 90, 180), exif_dt=f"2023:05:1{idx + 1} 12:00:00")

            class _ShiftedDatetime(datetime):
                @classmethod
                def now(cls, tz=None):
                    base = datetime.now(tz) if tz else datetime.now()
                    return base + timedelta(seconds=offset_sec)

            with (
                mock.patch("backend.bot_client.time.time", side_effect=lambda: real_time() + offset_sec),
                mock.patch("backend.bot_client.datetime", _ShiftedDatetime),
                mock.patch("backend.db.datetime", _ShiftedDatetime),
            ):
                self._reset_http_client()
                r_up = client.post(
                    "/api/folder/upload",
                    json={"folder_path": str(self.root / f"SkewArchive_{idx}"), "preserve_folders": True},
                )
                self.assertEqual(r_up.status_code, 200)
                self.assertEqual(self.bm.upload_state["done"], 1)
                self.assertEqual(self.bm.upload_state["failed"], 0)

                self._reset_http_client()
                bkp = asyncio.run(self.bm.backup_db_to_telegram(force=False))
                self.assertTrue(bkp["ok"])
                self.assertFalse(bkp.get("skipped"))

                # Sanity: shifted_now actually differed from real clock
                self.assertNotEqual(int(shifted_now.timestamp()), int(real_time()))

        self.assertEqual(db.get_stats()["total_items"], 4)
        albums = {a["name"] for a in client.get("/api/albums").json()}
        self.assertEqual(albums, {"Trip_0", "Trip_1", "Trip_2", "Trip_3"})

    def test_inbox_accepts_files_from_phone_with_faster_clock_5m_and_1h_ahead(self) -> None:
        """
        If PC clock is 5 min or 1 hour BEHIND the phone/camera, newly copied files in inbox/
        have future mtime relative to PC clock — scan_inbox_files MUST pick them up immediately,
        while still skipping a file currently being written (0.5s old).
        """
        now = time.time()
        f_plus_5m = config.INBOX_DIR / "from_phone_plus5m.jpg"
        f_plus_1h = config.INBOX_DIR / "from_phone_plus1h.jpg"
        f_writing = config.INBOX_DIR / "actively_copying.jpg"
        f_aae_1h = config.INBOX_DIR / "IMG_100.AAE"

        _write_jpeg(f_plus_5m, (10, 20, 30))
        _write_jpeg(f_plus_1h, (40, 50, 60))
        _write_jpeg(f_writing, (70, 80, 90))
        f_aae_1h.write_text("<plist/>", encoding="utf-8")

        os.utime(f_plus_5m, (now + 300, now + 300))
        os.utime(f_plus_1h, (now + 3600, now + 3600))
        os.utime(f_writing, (now - 0.5, now - 0.5))
        os.utime(f_aae_1h, (now + 3600, now + 3600))

        found = [p.name for p in self.bm.scan_inbox_files(tidy_aae=True)]
        self.assertIn("from_phone_plus5m.jpg", found)
        self.assertIn("from_phone_plus1h.jpg", found)
        self.assertNotIn("actively_copying.jpg", found)
        # Future-timestamped .AAE should also be tidied cleanly (not stuck for 1h)
        self.assertFalse(f_aae_1h.exists())
        self.assertTrue((config.UPLOADED_DIR / "_aae" / "IMG_100.AAE").exists())

    def test_backward_clock_jump_safe_trash_and_47h_guard_and_monotonic_floodwait(self) -> None:
        """
        If PC clock jumps backward 1 hour after upload/delete:
        1) Trash hours_left stays cleanly clamped to [0, 24.0] (never '25.0h left')
        2) _is_older_than_47h treats negative age (<-60s) conservatively as old (per-message safe delete)
        3) FloodWait uses time.monotonic(), completely unaffected by wall-clock shifts
        """
        self._connect_default_bot()
        self._reset_http_client()
        client = TestClient(server.app)

        p = self.root / "clock_jump.jpg"
        _write_jpeg(p, (120, 80, 40), exif_dt="2024:04:01 10:00:00")
        r = client.post("/api/upload/files", files=[("files", ("clock_jump.jpg", p.read_bytes(), "image/jpeg"))])
        item_id = r.json()["results"][0]["item_id"]

        # Move to trash at "normal" time
        client.delete(f"/api/items/{item_id}")

        # Simulate PC clock jumping BACKWARD by 2 hours
        class _BackwardDatetime(datetime):
            @classmethod
            def now(cls, tz=None):
                base = datetime.now(tz) if tz else datetime.now()
                return base - timedelta(hours=2)

        with mock.patch("backend.db.datetime", _BackwardDatetime):
            trash_items = db.list_trash_items()
            self.assertEqual(len(trash_items), 1)
            self.assertLessEqual(trash_items[0]["hours_left"], db.TRASH_RETENTION_HOURS)
            self.assertGreaterEqual(trash_items[0]["hours_left"], 0.0)

        # Simulate uploaded_at being 1 hour ahead of PC UTC clock (clock jumped backward)
        future_utc = (datetime.now(timezone.utc) + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")
        self.assertTrue(self.bm._is_older_than_47h({"uploaded_at": future_utc}))

        # Normal fresh upload (5 minutes ago) is NOT older than 47h
        fresh_utc = (datetime.now(timezone.utc) - timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M:%S")
        self.assertFalse(self.bm._is_older_than_47h({"uploaded_at": fresh_utc}))

        # FloodWait relies on time.monotonic(), so shifting time.time() by -3600s has zero effect
        with mock.patch("backend.bot_client.time.time", side_effect=lambda: time.time() - 3600):
            t0 = time.monotonic()
            self.bm._record_flood(1)
            self.assertGreaterEqual(self.bm.flood_until, t0 + 2.5)
            self.assertLess(self.bm.flood_until, t0 + 5.0)


if __name__ == "__main__":
    unittest.main()
