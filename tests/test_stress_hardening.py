from __future__ import annotations

import asyncio
import io
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional
from unittest import mock

import httpx
from fastapi.testclient import TestClient

from backend import bot_client, config, db, server
from tests.test_chaos_e2e import ChaosE2ETestBase, _make_jpeg_bytes


class TestStressHardening(ChaosE2ETestBase):
    """Regression suite verifying all 9 stress-test hardening fixes in public_release/."""

    def _reset_http_client(self) -> None:
        self.bm._client = httpx.AsyncClient(transport=self.fake_tg.build_transport())

    def test_1_dns_rebinding_host_whitelist_and_local_admin_guard(self) -> None:
        self._connect_default_bot()
        local_client = TestClient(server.app, client=("127.0.0.1", 50000))

        # Untrusted public/rebinding Host headers MUST be rejected on BOTH GET and POST
        for bad_host in ("evil.attacker.com:8765", "127.0.0.1.nip.io:8765", "rbndr.us:8765"):
            r_get = local_client.get("/api/status", headers={"Host": bad_host})
            self.assertEqual(r_get.status_code, 403, f"GET with Host={bad_host} must be blocked")
            r_post = local_client.post(
                "/api/folder/upload",
                json={"folder_path": str(self.root)},
                headers={
                    "Host": bad_host,
                    "Origin": f"http://{bad_host}",
                    "Sec-Fetch-Site": "same-origin",
                },
            )
            self.assertEqual(r_post.status_code, 403, f"POST with rebinding Host={bad_host} must be blocked")

        # Strict loopback-only policy: LAN / mDNS / Tailscale hosts are rejected with 403
        for blocked_host in ("192.168.1.10:8765", "MacBook-Pro.local:8765", "my-pc.tail1234.ts.net:8765", "100.88.1.2:8765"):
            r_blk = local_client.get("/api/status", headers={"Host": blocked_host})
            self.assertEqual(r_blk.status_code, 403, f"GET with non-loopback Host={blocked_host} must be blocked")

        # Loopback hosts work cleanly
        for ok_host in ("127.0.0.1:8765", "localhost:8765"):
            r_ok = local_client.get("/api/status", headers={"Host": ok_host})
            self.assertEqual(r_ok.status_code, 200, f"GET with loopback Host={ok_host} failed: {r_ok.text}")

        # Localhost-only admin endpoint MUST reject non-loopback Host even when client.host is 127.0.0.1
        r_admin_lan_host = local_client.post(
            "/api/pick-folder",
            headers={"Host": "192.168.1.10:8765", "Origin": "http://192.168.1.10:8765"},
        )
        self.assertEqual(r_admin_lan_host.status_code, 403)

    def test_2_config_amnesia_guard_on_malformed_json(self) -> None:
        # Case A: trailing comma after manual port edit -> backs up corrupt file AND salvages token + port!
        corrupt_trailing_comma = (
            '{\n'
            f'  "bot_token": "{self.token1}",\n'
            f'  "bot_chat_id": {self.chat1},\n'
            '  "port": 8766,\n'
            '}\n'
        )
        config.CONFIG_PATH.write_text(corrupt_trailing_comma, encoding="utf-8")
        config._LAST_GOOD_CONFIG = None
        config._CONFIG_CORRUPT_LOCKED = False

        loaded = config.load_config()
        self.assertEqual(loaded["bot_token"], self.token1)
        self.assertEqual(loaded["bot_chat_id"], self.chat1)
        self.assertEqual(loaded["port"], 8766)
        backups = list(config.CONFIG_PATH.parent.glob("config.corrupt.*.json"))
        self.assertEqual(len(backups), 1)

        # Case B: mangled token line -> auto POST /api/language MUST NOT overwrite corrupt config.json on disk!
        mangled = '{"bot_token": "broken_truncated_without_quote, "port": 8765}'
        config.CONFIG_PATH.write_text(mangled, encoding="utf-8")
        config._LAST_GOOD_CONFIG = None
        config._CONFIG_CORRUPT_LOCKED = False

        client = TestClient(server.app)
        r_lang = client.post("/api/language", json={"language": "en"})
        self.assertEqual(r_lang.status_code, 200)
        self.assertEqual(
            config.CONFIG_PATH.read_text(encoding="utf-8"),
            mangled,
            "Automatic /api/language update must NEVER overwrite a malformed config.json on disk!",
        )

    def test_3_restore_wipes_heavy_pending_and_fail_closed_browser_csrf_and_stream_disk_guard(self) -> None:
        self._connect_default_bot()
        client = TestClient(server.app)

        # 3a) Backup containing crafted heavy_pending.local_path pointing to config.json -> cleared on restore!
        db.upsert_topic(10, "2026 — Январь", kind="month", year=2026, month=1)
        db.upsert_item(
            {
                "msg_id": 1001,
                "topic_id": 10,
                "filename": "ok.jpg",
                "media_type": "photo",
                "file_size": 1000,
                "taken_at": "2026-01-01T12:00:00",
            }
        )
        snap = self.root / "crafted_heavy_backup.db"
        db.backup_sqlite_to_file(snap)
        conn = sqlite3.connect(str(snap))
        conn.execute(
            """
            INSERT INTO heavy_pending (local_path, filename, norm_name, file_size, media_type, taken_at, source_mode, prepared)
            VALUES (?, 'config.json', 'config.json', 100, 'photo', '2026-01-01T12:00:00', 'external', 1)
            """,
            (str(config.CONFIG_PATH),),
        )
        conn.commit()
        conn.close()

        r_rest = client.post(
            "/api/backup/restore",
            files={"file": ("backup.db", snap.read_bytes(), "application/octet-stream")},
        )
        self.assertEqual(r_rest.status_code, 200, r_rest.text)
        self.assertEqual(db.list_heavy_pending(), [], "Restored DB must never retain foreign heavy_pending local paths")

        # 3b) Fail-closed browser CSRF (Mozilla UA without Origin/Referer/Sec-Fetch-Site/X-Requested-With -> 403)
        browser_ua = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Safari/537.36"
        r_csrf_bare = client.post("/api/sync", headers={"User-Agent": browser_ua})
        self.assertEqual(r_csrf_bare.status_code, 403)

        r_csrf_ref = client.post(
            "/api/sync",
            headers={"User-Agent": browser_ua, "Referer": "https://evil.example/form.html"},
        )
        self.assertEqual(r_csrf_ref.status_code, 403)

        r_csrf_ok = client.post(
            "/api/sync",
            headers={"User-Agent": browser_ua, "X-Requested-With": "TGSmartCloud"},
        )
        self.assertEqual(r_csrf_ok.status_code, 200)

        # 3c) Streaming upload aborts immediately when disk is full (leaving .tmp_uploads clean)
        jpg = _make_jpeg_bytes((10, 20, 30))
        with mock.patch.object(server, "has_enough_disk_space", return_value=False):
            r_up = client.post("/api/upload/files", files=[("files", ("big.jpg", jpg, "image/jpeg"))])
        self.assertEqual(r_up.status_code, 200)
        self.assertEqual(r_up.json()["results"][0]["status"], "error")
        self.assertEqual(list(config.TMP_UPLOADS_DIR.glob("*")), [])

    def test_4_sqlite_batch_operations_over_1200_ids_no_variable_limit_crash(self) -> None:
        db.upsert_topic(20, "2025 — Май", kind="month", year=2025, month=5)
        ids = []
        with db.get_conn() as conn:
            for i in range(1, 1251):
                cur = conn.execute(
                    """
                    INSERT INTO items (msg_id, topic_id, filename, media_type, file_size, taken_at)
                    VALUES (?, 20, ?, 'photo', 1000, '2025-05-01T12:00:00')
                    """,
                    (50000 + i, f"P_{i:04d}.jpg"),
                )
                ids.append(int(cur.lastrowid))

        fetched = db.get_items_by_ids(ids)
        self.assertEqual(len(fetched), 1250)

        trashed = db.soft_delete_items(ids)
        self.assertEqual(len(trashed), 1250)

        restored = db.restore_trash_items(ids)
        self.assertEqual(restored, 1250)

        db.soft_delete_items(ids)
        to_purge = db.get_trash_items_for_purge(item_ids=ids)
        self.assertEqual(len(to_purge), 1250)

        db.delete_items_by_ids(ids)
        self.assertEqual(db.get_total_items_including_trash(), 0)

    def test_5_fail_fast_batch_zip_and_shutdown_flush_during_upload(self) -> None:
        self._connect_default_bot()
        self._reset_http_client()
        client = TestClient(server.app)

        ids = []
        for idx in range(3):
            p = self._write_aged_file(config.INBOX_DIR / f"z_{idx}.jpg", _make_jpeg_bytes((10 + idx * 50, 40, 80)))
            up = asyncio.run(self.bm.upload_single_file(p, move_after=True))
            ids.append(up["item_id"])

        # Make 2nd file download fail -> batch-zip MUST fail with HTTP 502 (NEVER silently return partial 1-file ZIP!)
        dl_calls = {"n": 0}

        def _fail_second_download(token: str, params: Dict[str, Any], req: httpx.Request) -> Optional[httpx.Response]:
            dl_calls["n"] += 1
            if dl_calls["n"] == 2:
                return httpx.Response(503, text="CDN dropped")
            return None

        self.fake_tg.hooks["file_download"] = _fail_second_download
        try:
            self._reset_http_client()
            r_zip = client.post("/api/items/batch-zip", json={"ids": ids})
            self.assertEqual(r_zip.status_code, 502, r_zip.text)
            self.assertEqual(list(config.TMP_UPLOADS_DIR.glob("telegram_gallery_*.zip")), [])
        finally:
            self.fake_tg.hooks.pop("file_download", None)

        # Shutdown flush with force_even_if_running=True still flushes DB snapshot to Telegram
        self._reset_http_client()
        self.bm.upload_state["running"] = True
        try:
            flushed = asyncio.run(self.bm.flush_pending_auto_backup(timeout_sec=10.0, force_even_if_running=True))
            self.assertTrue(flushed)
        finally:
            self.bm.upload_state["running"] = False

    def test_6_double_start_race_and_weak_thumb_locks_no_404_leak(self) -> None:
        self._connect_default_bot()
        ext_dir = self.root / "race_folder"
        ext_dir.mkdir(parents=True, exist_ok=True)
        for i in range(4):
            (ext_dir / f"r_{i}.jpg").write_bytes(_make_jpeg_bytes((20 + i * 40, 100, 150)))

        async def _fire_concurrent_starts() -> None:
            await asyncio.gather(
                self.bm.process_folder_background(ext_dir),
                self.bm.process_folder_background(ext_dir),
            )

        self._reset_http_client()
        asyncio.run(_fire_concurrent_starts())
        self.assertEqual(db.get_stats()["total_items"], 4)
        send_calls = [c for c in self.fake_tg.calls if c[1] == "sendDocument"]
        self.assertEqual(len(send_calls), 4)

        # 200 random 404 thumbnail requests must NOT leak entries into _thumb_locks
        client = TestClient(server.app)
        for i in range(50):
            resp = client.get(f"/api/thumbs/nonexistent_probe_{i}.jpg")
            self.assertEqual(resp.status_code, 404)
        self.assertEqual(len(self.bm._thumb_locks), 0)

    def test_7_utf16_emoji_caption_malformed_api_result_http500_retry_and_truncated_video(self) -> None:
        self._connect_default_bot()
        self._reset_http_client()

        # 7a) 300 emojis in tags: caption MUST be <= 1024 UTF-16 units AND preserve valid trailing [tgcloud:{...}] JSON!
        emoji_tags = " ".join(f"#🔥🎉{i}" for i in range(180))
        p1 = self._write_aged_file(config.INBOX_DIR / "emoji_test.jpg", _make_jpeg_bytes((90, 10, 200)))
        captured_captions = []

        def _capture_caption(token: str, params: Dict[str, Any], req: httpx.Request) -> Optional[httpx.Response]:
            raw_text = (req.content or b"").decode("utf-8", errors="ignore")
            m_cap = re.search(r'name="caption"\r\n\r\n(.*?)\r\n--', raw_text, re.DOTALL)
            if m_cap:
                captured_captions.append(m_cap.group(1))
            return None

        self.fake_tg.hooks["sendDocument"] = _capture_caption
        try:
            res = asyncio.run(self.bm.upload_single_file(p1, custom_tags=emoji_tags, move_after=True))
            self.assertEqual(res["status"], "uploaded")
        finally:
            self.fake_tg.hooks.pop("sendDocument", None)

        self.assertEqual(len(captured_captions), 1)
        cap = captured_captions[0]
        self.assertLessEqual(bot_client._utf16_units(cap), 1024)
        m_json = re.search(r"\[tgcloud:(\{.*\})\]$", cap)
        self.assertIsNotNone(m_json, f"[tgcloud:...] metadata was truncated: {cap[-120:]!r}")
        parsed = json.loads(m_json.group(1))
        self.assertEqual(parsed["type"], "photo")

        # 7b) Malformed {"ok": true} without "result" + HTTP 500 on sendDocument -> retried & succeeds, never quarantined!
        attempts = {"n": 0}

        def _flaky_tg(token: str, params: Dict[str, Any], req: httpx.Request) -> Optional[httpx.Response]:
            attempts["n"] += 1
            if attempts["n"] == 1:
                return httpx.Response(200, json={"ok": True})  # Missing "result"
            if attempts["n"] == 2:
                return httpx.Response(500, text="Internal Server Error")
            return None

        self.fake_tg.hooks["sendDocument"] = _flaky_tg
        p2 = self._write_aged_file(config.INBOX_DIR / "flaky_500.jpg", _make_jpeg_bytes((15, 220, 45)))
        with mock.patch.object(self.bm, "_sleep_interruptible", new=mock.AsyncMock(return_value=None)):
            res2 = asyncio.run(self.bm.upload_single_file(p2, move_after=True))
        self.fake_tg.hooks.pop("sendDocument", None)
        self.assertEqual(res2["status"], "uploaded")
        self.assertEqual(attempts["n"], 3)
        self.assertFalse((config.HEAVY_DIR / "errors" / "flaky_500.jpg").exists())

        # 7c) Truncated video stream (Content-Length > actual bytes) MUST NOT poison VIDEO_CACHE_DIR!
        db.upsert_topic(61, "2026 — Июнь", kind="month", year=2026, month=6)
        vid_id = db.upsert_item(
            {
                "msg_id": 7711,
                "topic_id": 61,
                "filename": "trunc.mp4",
                "media_type": "video",
                "mime_type": "video/mp4",
                "file_size": 5000,
                "taken_at": "2026-06-01T10:00:00",
                "bot_file_id": "trunc_vid_fid",
            }
        )
        self.fake_tg.files_by_id["trunc_vid_fid"] = {"bot_id": 111111, "file_path": "videos/trunc.mp4", "file_size": 5000}
        self.fake_tg.hooks["file_download"] = lambda t, p, r: httpx.Response(
            200,
            headers={"Content-Length": "5000"},
            content=b"X" * 1000,
        )
        try:
            self._reset_http_client()
            client = TestClient(server.app)
            r_vid = client.get(f"/api/items/{vid_id}/stream")
            self.assertEqual(r_vid.status_code, 500)
            self.assertFalse((config.VIDEO_CACHE_DIR / "7711.mp4").exists(), "Truncated video must not be cached!")
        finally:
            self.fake_tg.hooks.pop("file_download", None)

    def test_8_utc_trash_feb29_memories_and_upsert_untrash(self) -> None:
        db.upsert_topic(30, "2024 — Февраль", kind="month", year=2024, month=2)
        feb29_id = db.upsert_item(
            {
                "msg_id": 6001,
                "topic_id": 30,
                "filename": "LEAP_DAY.JPG",
                "media_type": "photo",
                "file_size": 2048,
                "taken_at": "2024-02-29T15:30:00",
            }
        )
        # Videos must be excluded from "On This Day" memories
        db.upsert_item(
            {
                "msg_id": 6002,
                "topic_id": 30,
                "filename": "LEAP_DAY_BIG.MOV",
                "media_type": "video",
                "file_size": 30 * 1024 * 1024,
                "taken_at": "2024-02-29T16:00:00",
            }
        )

        # Feb 29 photo shows on Feb 28 in non-leap year 2025, NOT on Feb 28 in leap year 2028, and YES on Feb 29 2028
        mem_2025_feb28 = db.get_memories(datetime(2025, 2, 28, 12, 0, 0))
        self.assertEqual([m["id"] for m in mem_2025_feb28], [feb29_id])
        mem_2028_feb28 = db.get_memories(datetime(2028, 2, 28, 12, 0, 0))
        self.assertEqual(mem_2028_feb28, [])
        mem_2028_feb29 = db.get_memories(datetime(2028, 2, 29, 12, 0, 0))
        self.assertEqual([m["id"] for m in mem_2028_feb29], [feb29_id])

        # Soft-delete stores UTC offset (+00:00)
        db.soft_delete_items([feb29_id])
        row = db.get_item_by_id(feb29_id)
        self.assertIsNotNone(row["deleted_at"])
        self.assertTrue(str(row["deleted_at"]).endswith("+00:00"), f"Expected UTC offset in deleted_at: {row['deleted_at']}")

        # Re-upserting same msg_id clears deleted_at back to NULL
        db.upsert_item(
            {
                "msg_id": 6001,
                "topic_id": 30,
                "filename": "LEAP_DAY.JPG",
                "media_type": "photo",
                "file_size": 2048,
                "taken_at": "2024-02-29T15:30:00",
            }
        )
        self.assertIsNone(db.get_item_by_id(feb29_id)["deleted_at"])

        # Legacy naive deleted_at (>25h ago) is still properly expired in get_trash_items_for_purge
        db.soft_delete_items([feb29_id])
        legacy_naive = (datetime.now() - timedelta(hours=25)).isoformat(timespec="seconds")
        with db.get_conn() as conn:
            conn.execute("UPDATE items SET deleted_at = ? WHERE id = ?", (legacy_naive, feb29_id))
        expired = db.get_trash_items_for_purge(older_than_hours=24.0)
        self.assertEqual([it["id"] for it in expired], [feb29_id])

    def test_9_old_databases_pruning_remote_path_privacy_and_marquee_scroll_ux(self) -> None:
        # 9a) old_databases/ keeps at most 5 newest .db archives across repeated resets
        for idx in range(8):
            db.upsert_topic(40, "2025 — Август", kind="month", year=2025, month=8)
            db.upsert_item(
                {
                    "msg_id": 8000 + idx,
                    "topic_id": 40,
                    "filename": f"ROT_{idx}.JPG",
                    "media_type": "photo",
                    "file_size": 1000,
                    "taken_at": "2025-08-01T12:00:00",
                }
            )
            db.reset_database_safely(config.OLD_DB_DIR)
        archived_dbs = list(config.OLD_DB_DIR.glob("*.db"))
        self.assertEqual(len(archived_dbs), db.MAX_ARCHIVED_DBS)

        # 9b) Non-loopback clients are strictly blocked with 403, and /api/status no longer exposes inbox/uploaded/heavy paths
        local_client = TestClient(server.app, client=("127.0.0.1", 50000))
        remote_client = TestClient(server.app, client=("192.168.1.55", 50000))

        st_local = local_client.get("/api/status").json()
        self.assertTrue(st_local["is_local_client"])
        self.assertNotIn("inbox_path", st_local)
        self.assertNotIn("uploaded_path", st_local)
        self.assertNotIn("heavy_files_path", st_local)

        st_remote_resp = remote_client.get("/api/status", headers={"Host": "192.168.1.10:8765"})
        self.assertEqual(st_remote_resp.status_code, 403, st_remote_resp.text)

        # 9c) Frontend marquee auto-scroll, document-coordinate anchoring, anti-ghost-drag, and Cmd/Ctrl+A audit
        repo_root = Path(__file__).resolve().parent.parent
        app_js = (repo_root / "web" / "app.js").read_text(encoding="utf-8")
        styles_css = (repo_root / "web" / "styles.css").read_text(encoding="utf-8")
        self.assertIn("startPageY = e.clientY + window.scrollY", app_js)
        self.assertIn("window.scrollBy(0, speed)", app_js)
        self.assertIn('e.code === "KeyA"', app_js)
        self.assertIn("img.draggable = false;", app_js)
        self.assertIn("-webkit-user-drag: none;", styles_css)

    def test_10_batch_zip_and_download_preserve_original_taken_at_timestamps(self) -> None:
        self._connect_default_bot()
        self._reset_http_client()
        db.upsert_topic(71, "2021 — Август", kind="month", year=2021, month=8)

        jpg_a = _make_jpeg_bytes((10, 90, 210))
        jpg_b = _make_jpeg_bytes((200, 120, 40))
        id_a = db.upsert_item(
            {
                "msg_id": 9101,
                "topic_id": 71,
                "filename": "IMG_7282.JPG",
                "media_type": "photo",
                "mime_type": "image/jpeg",
                "file_size": len(jpg_a),
                "taken_at": "2021-08-15T19:34:12",
                "bot_file_id": "fid_zip_a",
            }
        )
        id_b = db.upsert_item(
            {
                "msg_id": 9102,
                "topic_id": 71,
                "filename": "OLD_1975.JPG",
                "media_type": "photo",
                "mime_type": "image/jpeg",
                "file_size": len(jpg_b),
                "taken_at": "1975-05-09T10:20:00",
                "bot_file_id": "fid_zip_b",
            }
        )
        self.fake_tg.files_by_id["fid_zip_a"] = {"bot_id": 111111, "file_path": "docs/zip_a.jpg", "file_size": len(jpg_a)}
        self.fake_tg.files_by_id["fid_zip_b"] = {"bot_id": 111111, "file_path": "docs/zip_b.jpg", "file_size": len(jpg_b)}
        self.fake_tg.files_by_path["docs/zip_a.jpg"] = jpg_a
        self.fake_tg.files_by_path["docs/zip_b.jpg"] = jpg_b

        client = TestClient(server.app)
        r_zip = client.post("/api/items/batch-zip", json={"ids": [id_a, id_b]})
        self.assertEqual(r_zip.status_code, 200, r_zip.text)

        with zipfile.ZipFile(io.BytesIO(r_zip.content), "r") as zf:
            info_a = zf.getinfo("IMG_7282.JPG")
            info_b = zf.getinfo("OLD_1975.JPG")
            self.assertEqual(info_a.date_time, (2021, 8, 15, 19, 34, 12))
            self.assertIn(b"UT", info_a.extra)
            self.assertEqual((info_a.external_attr >> 16) & 0o777, 0o644)
            self.assertEqual(zf.read("IMG_7282.JPG"), jpg_a)
            self.assertEqual(zf.read("OLD_1975.JPG"), jpg_b)
            self.assertEqual((info_b.external_attr >> 16) & 0o777, 0o644)

        if sys.platform == "darwin" and shutil.which("ditto"):
            zp_file = self.root / "downloaded.zip"
            zp_file.write_bytes(r_zip.content)
            out_dir = self.root / "ditto_extract"
            subprocess.run(["ditto", "-x", "-k", str(zp_file), str(out_dir)], check=True)
            st_a = (out_dir / "IMG_7282.JPG").stat()
            expected_ts = int(datetime(2021, 8, 15, 19, 34, 12).timestamp())
            self.assertEqual(int(st_a.st_mtime), expected_ts)
            self.assertEqual(int(st_a.st_birthtime), expected_ts)

        self._reset_http_client()
        r_dl = client.get(f"/api/items/{id_a}/download")
        self.assertEqual(r_dl.status_code, 200)
        self.assertIn("15 Aug 2021", r_dl.headers.get("last-modified", ""))

    def test_11_async_parallel_zip_job_live_progress_cancel_and_native_download(self) -> None:
        import time

        self._connect_default_bot()
        self._reset_http_client()
        db.upsert_topic(72, "2022 — Июнь", kind="month", year=2022, month=6)

        jpg_1 = _make_jpeg_bytes((30, 140, 220))
        jpg_2 = _make_jpeg_bytes((220, 80, 90))
        id_1 = db.upsert_item(
            {
                "msg_id": 9201,
                "topic_id": 72,
                "filename": "TRIP_01.JPG",
                "media_type": "photo",
                "mime_type": "image/jpeg",
                "file_size": len(jpg_1),
                "taken_at": "2022-06-10T14:22:30",
                "bot_file_id": "fid_job_1",
            }
        )
        id_2 = db.upsert_item(
            {
                "msg_id": 9202,
                "topic_id": 72,
                "filename": "TRIP_02.JPG",
                "media_type": "photo",
                "mime_type": "image/jpeg",
                "file_size": len(jpg_2),
                "taken_at": "2022-06-11T09:05:10",
                "bot_file_id": "fid_job_2",
            }
        )
        self.fake_tg.files_by_id["fid_job_1"] = {"bot_id": 111111, "file_path": "docs/job_1.jpg", "file_size": len(jpg_1)}
        self.fake_tg.files_by_id["fid_job_2"] = {"bot_id": 111111, "file_path": "docs/job_2.jpg", "file_size": len(jpg_2)}
        self.fake_tg.files_by_path["docs/job_1.jpg"] = jpg_1
        self.fake_tg.files_by_path["docs/job_2.jpg"] = jpg_2

        with TestClient(server.app) as client:
            r_start = client.post("/api/items/batch-zip/start", json={"ids": [id_1, id_2]})
            self.assertEqual(r_start.status_code, 200, r_start.text)
            job_data = r_start.json()
            job_id = job_data["job_id"]
            self.assertEqual(job_data["total"], 2)

            status_data = {}
            deadline = time.monotonic() + 10.0
            while time.monotonic() < deadline:
                r_st = client.get(f"/api/items/batch-zip/jobs/{job_id}")
                self.assertEqual(r_st.status_code, 200, r_st.text)
                status_data = r_st.json()
                if status_data.get("status") in ("ready", "error", "cancelled"):
                    break
                time.sleep(0.05)

            self.assertEqual(status_data.get("status"), "ready", status_data)
            self.assertEqual(status_data.get("done"), 2)
            self.assertEqual(status_data.get("added_count"), 2)
            self.assertGreater(status_data.get("bytes_done", 0), 0)

            r_dl = client.get(f"/api/items/batch-zip/jobs/{job_id}/download")
            self.assertEqual(r_dl.status_code, 200, r_dl.text)
            self.assertIn("attachment", r_dl.headers.get("content-disposition", ""))
            with zipfile.ZipFile(io.BytesIO(r_dl.content), "r") as zf:
                info_1 = zf.getinfo("TRIP_01.JPG")
                info_2 = zf.getinfo("TRIP_02.JPG")
                self.assertEqual(info_1.date_time, (2022, 6, 10, 14, 22, 30))
                self.assertEqual(info_2.date_time, (2022, 6, 11, 9, 5, 10))
                self.assertEqual(zf.read("TRIP_01.JPG"), jpg_1)
                self.assertEqual(zf.read("TRIP_02.JPG"), jpg_2)

            # Part B: Cancel an in-flight ZIP job and ensure temp files are cleaned up
            cancel_ids = []
            for idx in range(6):
                raw = _make_jpeg_bytes((10 + idx * 30, 100, 180))
                fid = f"fid_cancel_{idx}"
                fpath = f"docs/cancel_{idx}.jpg"
                self.fake_tg.files_by_id[fid] = {"bot_id": 111111, "file_path": fpath, "file_size": len(raw)}
                self.fake_tg.files_by_path[fpath] = raw
                cancel_ids.append(
                    db.upsert_item(
                        {
                            "msg_id": 9210 + idx,
                            "topic_id": 72,
                            "filename": f"CANCEL_{idx}.JPG",
                            "media_type": "photo",
                            "mime_type": "image/jpeg",
                            "file_size": len(raw),
                            "taken_at": "2022-06-12T12:00:00",
                            "bot_file_id": fid,
                        }
                    )
                )

            self.fake_tg.download_delay_sec = 0.15
            try:
                r_start2 = client.post("/api/items/batch-zip/start", json={"ids": cancel_ids})
                self.assertEqual(r_start2.status_code, 200, r_start2.text)
                job_id_2 = r_start2.json()["job_id"]

                r_cancel = client.post(f"/api/items/batch-zip/jobs/{job_id_2}/cancel")
                self.assertEqual(r_cancel.status_code, 200, r_cancel.text)
                self.assertTrue(r_cancel.json().get("cancelled"))

                r_after = client.get(f"/api/items/batch-zip/jobs/{job_id_2}")
                self.assertEqual(r_after.status_code, 404)
            finally:
                self.fake_tg.download_delay_sec = 0.0

        leftover_zips = list(config.TMP_UPLOADS_DIR.glob("telegram_gallery_*.zip"))
        self.assertEqual(leftover_zips, [], f"Leftover ZIP temp files: {leftover_zips}")


if __name__ == "__main__":
    unittest.main()
