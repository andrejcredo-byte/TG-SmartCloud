from __future__ import annotations

import asyncio
import time
import unittest
from pathlib import Path
from unittest import mock

import httpx
from fastapi.testclient import TestClient
from PIL import Image

from backend import bot_client, config, db, media, server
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


def _write_png(path: Path, color: tuple[int, int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 48), color).save(path, format="PNG")


def _write_sparse_file(path: Path, size_bytes: int, header: bytes = b"\x00\x00\x00\x18ftypmp42") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as f:
        f.write(header)
        if size_bytes > len(header):
            f.seek(size_bytes - 1)
            f.write(b"\x00")


class TestArchiveFormatsDatesFoldersStopAndBackupE2E(ChaosE2ETestBase):
    def _reset_http_client(self) -> None:
        self.bm._client = httpx.AsyncClient(transport=self.fake_tg.build_transport())

    def test_expanded_legacy_formats_and_unsupported_report(self) -> None:
        root = self.root / "OldDrive_2010"
        root.mkdir()
        _write_jpeg(root / "photo.jpg", (20, 40, 60))
        (root / "clip1.wmv").write_bytes(b"fake-wmv-data")
        (root / "clip2.mpg").write_bytes(b"fake-mpg-data")
        (root / "camcorder.mts").write_bytes(b"fake-mts-data")
        (root / "canon_raw.cr3").write_bytes(b"fake-cr3-data")
        # Ignored system / Apple sidecar files (must NOT inflate unsupported_count)
        (root / "IMG_0001.AAE").write_text("<plist/>", encoding="utf-8")
        (root / ".DS_Store").write_bytes(b"junk")
        (root / ".hidden_dir").mkdir()
        (root / ".hidden_dir" / "secret.pdf").write_bytes(b"%PDF")
        # Real unsupported user files (MUST be counted & reported)
        (root / "passport.pdf").write_bytes(b"%PDF-1.4")
        (root / "readme.pdf").write_bytes(b"%PDF-1.4")
        (root / "notes.docx").write_bytes(b"PK\x03\x04")

        report = self.bm.scan_folder_report(root)
        names = sorted(p.name for p in report["files"])
        self.assertEqual(names, ["camcorder.mts", "canon_raw.cr3", "clip1.wmv", "clip2.mpg", "photo.jpg"])
        self.assertEqual(report["unsupported_count"], 3)
        self.assertEqual(report["unsupported_exts"][0], ".pdf")
        self.assertIn(".docx", report["unsupported_exts"])
        self.assertFalse(report["has_subfolders"])
        self.assertEqual(report["album_names"], ["OldDrive_2010"])

        summary = server._scan_picked_folder_summary(root)
        self.assertEqual(summary["count"], 5)
        self.assertEqual(summary["unsupported_count"], 3)
        self.assertEqual(summary["album_names"], ["OldDrive_2010"])
        self.assertTrue((root / "IMG_0001.AAE").exists())
        self.assertTrue((root / "passport.pdf").exists())

    def test_broken_dates_recovery_filename_unix_and_folder_year(self) -> None:
        base = self.root / "BrokenDatesArchive"

        # 1. Russian DD.MM.YYYY filename (no EXIF, recent mtime)
        p_ru = base / "15.07.2012.jpg"
        _write_jpeg(p_ru, (10, 20, 30))
        meta_ru = media.inspect_media_file(p_ru, auto_detect_screenshots=True)
        self.assertEqual((meta_ru["taken_at"].year, meta_ru["taken_at"].month, meta_ru["taken_at"].day), (2012, 7, 15))

        # 2. Unix ms timestamp in filename (Android/VK/WhatsApp)
        p_unix = base / "photo_1593512345678.jpg"
        _write_jpeg(p_unix, (40, 50, 60))
        meta_unix = media.inspect_media_file(p_unix, auto_detect_screenshots=True)
        self.assertEqual(meta_unix["taken_at"].year, 2020)
        self.assertEqual(meta_unix["taken_at"].month, 6)

        # 3. No EXIF, no filename date, copied today -> rescued by folder year '2011 Египет'
        p_folder_y = base / "2011 Египет" / "scan01.jpg"
        _write_jpeg(p_folder_y, (70, 80, 90))
        meta_fy = media.inspect_media_file(p_folder_y, auto_detect_screenshots=True)
        self.assertEqual(meta_fy["taken_at"].year, 2011)

        # 4. Rescued by folder year + month '2014-08 Алтай'
        p_folder_ym = base / "2014-08 Алтай" / "scan02.jpg"
        _write_jpeg(p_folder_ym, (100, 110, 120))
        meta_fym = media.inspect_media_file(p_folder_ym, auto_detect_screenshots=True)
        self.assertEqual((meta_fym["taken_at"].year, meta_fym["taken_at"].month), (2014, 8))

        # 5. Real EXIF MUST NEVER be overridden by folder name
        p_exif = base / "2011 Египет" / "real_camera.jpg"
        _write_jpeg(p_exif, (130, 140, 150), exif_dt="2019:05:10 14:20:00")
        meta_exif = media.inspect_media_file(p_exif, auto_detect_screenshots=True)
        self.assertEqual((meta_exif["taken_at"].year, meta_exif["taken_at"].month, meta_exif["taken_at"].day), (2019, 5, 10))

    def test_preserve_folders_nested_albums_topics_collisions_duplicates_and_heavy(self) -> None:
        self._connect_default_bot()
        self._reset_http_client()

        # Pre-upload one photo via normal monthly flow to verify duplicate re-link into folder album
        pre_photo = self.root / "pre_existing.jpg"
        _write_jpeg(pre_photo, (250, 10, 10), exif_dt="2023:03:05 10:00:00")
        client = TestClient(server.app)
        r_pre = client.post(
            "/api/upload/files",
            files=[("files", ("pre_existing.jpg", pre_photo.read_bytes(), "image/jpeg"))],
        )
        self.assertEqual(r_pre.status_code, 200)
        pre_item_id = r_pre.json()["results"][0]["item_id"]

        # Build realistic nested archive folder
        archive = self.root / "Старые фото"
        _write_jpeg(archive / "2014 Турция" / "sea.jpg", (10, 100, 200))
        _write_png(archive / "2014 Турция" / "scan.png", (30, 130, 230))  # PNG without camera -> stays in folder album!
        (archive / "2014 Турция" / "pre_dup.jpg").write_bytes(pre_photo.read_bytes())  # Same content as pre_existing!
        heavy_fp = archive / "2014 Турция" / "big_trip.mp4"
        heavy_size = bot_client.MAX_BOT_UPLOAD_BYTES + 2 * 1024 * 1024
        _write_sparse_file(heavy_fp, heavy_size)
        _write_jpeg(archive / "2016 Свадьба" / "День 2" / "ceremony.jpg", (200, 180, 150))
        _write_jpeg(archive / "Backup" / "old_pic.jpg", (90, 90, 90))  # Collides with reserved 'Backup' name!
        _write_jpeg(archive / "root_photo.jpg", (50, 200, 50))

        # Pick-folder summary detects subfolders and all 4 album names
        summary = server._scan_picked_folder_summary(archive)
        self.assertTrue(summary["has_subfolders"])
        self.assertEqual(summary["count"], 7)
        self.assertEqual(summary["heavy_count"], 1)
        self.assertEqual(
            set(summary["album_names"]),
            {"2014 Турция", "2016 Свадьба / День 2", "Backup", "Старые фото"},
        )

        # Upload with preserve_folders=True (runs background task synchronously inside TestClient)
        r_up = client.post(
            "/api/folder/upload",
            json={"folder_path": str(archive), "preserve_folders": True},
        )
        self.assertEqual(r_up.status_code, 200)
        self.assertTrue(r_up.json()["preserve_folders"])
        st = self.bm.upload_state

        # Heavy video MUST NOT be counted in failed!
        self.assertFalse(st["running"])
        self.assertEqual(st["failed"], 0, st)
        self.assertEqual(st["heavy"], 1, st)
        self.assertEqual(st["skipped"], 1, st)  # pre_dup.jpg
        self.assertEqual(st["done"], 5, st)

        # Verify Telegram topics: folder topics created, NO 'Скриншоты' topic, 'Backup' prefixed to '📁 Backup'
        topics = client.get("/api/topics").json()
        folder_topics = {tp["title"]: tp for tp in topics if tp["kind"] == "folder"}
        self.assertIn("2014 Турция", folder_topics)
        self.assertIn("2016 Свадьба / День 2", folder_topics)
        self.assertIn("📁 Backup", folder_topics)
        self.assertIn("Старые фото", folder_topics)
        self.assertEqual(folder_topics["2014 Турция"]["item_count"], 2)  # sea.jpg + scan.png
        self.assertFalse(any(tp["kind"] == "screenshots" for tp in topics))

        # Verify UI Albums created & populated (including pre-existing duplicate linked into '2014 Турция'!)
        albums = {a["name"]: a for a in client.get("/api/albums").json()}
        self.assertEqual(albums["2014 Турция"]["item_count"], 3)  # sea.jpg + scan.png + pre_existing duplicate!
        self.assertEqual(albums["2016 Свадьба / День 2"]["item_count"], 1)
        self.assertEqual(albums["Backup"]["item_count"], 1)
        self.assertEqual(albums["Старые фото"]["item_count"], 1)
        turkey_items = client.get(f"/api/items?album_id={albums['2014 Турция']['id']}").json()["items"]
        self.assertIn(pre_item_id, [it["id"] for it in turkey_items])

        # Originals untouched on disk (strictly read-only, 0 bytes in heavy_files/)
        self.assertTrue(heavy_fp.exists())
        self.assertEqual(list(config.HEAVY_DIR.glob("*")), [])

        # Now process the heavy video through heavy_poller -> MUST land in '2014 Турция' topic AND '2014 Турция' album!
        async def _run_heavy_flow() -> None:
            self._reset_http_client()
            prep = await self.bm.prepare_heavy_inbox()
            self.assertEqual(prep["count"], 1)
            heavy_topic_id = prep["topic_id"]
            self.fake_tg.updates_by_bot[111111].append(
                {
                    "update_id": 5001,
                    "message": {
                        "message_id": 9101,
                        "chat": {"id": self.chat1, "type": "supergroup"},
                        "message_thread_id": heavy_topic_id,
                        "from": {"id": 999999, "is_bot": False},
                        "document": {
                            "file_id": "heavy_turkey_fid_1",
                            "file_name": "big_trip.mp4",
                            "file_size": heavy_size,
                            "mime_type": "video/mp4",
                        },
                    },
                }
            )
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline and db.list_heavy_pending():
                await asyncio.sleep(0.03)
            await self.bm.stop_heavy_poller()

        asyncio.run(_run_heavy_flow())
        self.assertEqual(db.list_heavy_pending(), [])

        # Verify heavy video is inside '2014 Турция' Telegram topic AND UI album, and original untouched
        topics_after = {tp["title"]: tp for tp in client.get("/api/topics").json() if tp["kind"] == "folder"}
        self.assertEqual(topics_after["2014 Турция"]["item_count"], 3)  # sea + scan + big_trip
        albums_after = {a["name"]: a for a in client.get("/api/albums").json()}
        self.assertEqual(albums_after["2014 Турция"]["item_count"], 4)  # sea + scan + pre_existing + big_trip
        self.assertTrue(heavy_fp.exists())

    def test_stop_button_mid_upload_paused_and_floodwait_clean_resume(self) -> None:
        self._connect_default_bot()
        config.update_config({"upload_concurrency": 1})

        folder = self.root / "StopTestFolder"
        for i in range(6):
            _write_jpeg(folder / f"img_{i:02d}.jpg", ((i * 35) % 255, 60, 140), exif_dt=f"2022:06:{10 + i:02d} 12:00:00")

        # 1. Stop during a 30s FloodWait -> must return almost immediately (NOT hang 30s!)
        send_count = {"n": 0}

        def _hook_send(method: str, params: dict, req: httpx.Request):
            send_count["n"] += 1
            if send_count["n"] == 2:
                return httpx.Response(
                    status_code=429,
                    json={"ok": False, "error_code": 429, "description": "Too Many Requests", "parameters": {"retry_after": 30}},
                )
            return None

        self.fake_tg.hooks["sendDocument"] = _hook_send

        async def _run_stop_during_flood() -> float:
            self._reset_http_client()
            task = asyncio.create_task(self.bm.process_folder_background(folder))
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline and self.bm.flood_until <= time.monotonic() + 5.0:
                await asyncio.sleep(0.02)
            self.assertGreater(self.bm.flood_until, time.monotonic() + 5.0)
            t0 = time.monotonic()
            stop_res = self.bm.request_stop_upload()
            self.assertTrue(stop_res["was_running"])
            await asyncio.wait_for(task, timeout=3.0)
            return time.monotonic() - t0

        elapsed = asyncio.run(_run_stop_during_flood())
        self.assertLess(elapsed, 2.0, f"Stop took too long ({elapsed:.2f}s) during FloodWait")
        self.assertFalse(self.bm.upload_state["running"])
        self.assertTrue(self.bm.upload_state["stopped"])
        self.assertEqual(self.bm.upload_state["failed"], 0)
        self.assertEqual(self.bm.upload_state["done"], 1)

        # 2. Stop while PAUSED -> wakes paused workers cleanly!
        self.fake_tg.hooks.pop("sendDocument", None)
        self.bm.flood_until = 0.0

        async def _run_stop_while_paused() -> float:
            self._reset_http_client()
            orig_upload = self.bm.upload_single_file
            call_n = {"n": 0}

            async def _pause_after_second(*args, **kwargs):
                res = await orig_upload(*args, **kwargs)
                call_n["n"] += 1
                if call_n["n"] == 2:
                    self.bm.paused = True
                return res

            with mock.patch.object(self.bm, "upload_single_file", side_effect=_pause_after_second):
                task = asyncio.create_task(self.bm.process_folder_background(folder))
                deadline = time.monotonic() + 5.0
                while time.monotonic() < deadline and not self.bm.upload_state.get("paused"):
                    await asyncio.sleep(0.02)
                self.assertTrue(self.bm.upload_state["paused"])
                t0 = time.monotonic()
                self.bm.request_stop_upload()
                await asyncio.wait_for(task, timeout=3.0)
                return time.monotonic() - t0

        elapsed_paused = asyncio.run(_run_stop_while_paused())
        self.assertLess(elapsed_paused, 2.0)
        self.assertFalse(self.bm.upload_state["running"])
        self.assertFalse(self.bm.upload_state["paused"])
        self.assertTrue(self.bm.upload_state["stopped"])
        self.assertEqual(self.bm.upload_state["failed"], 0)
        already_uploaded = db.get_stats()["total_items"]
        self.assertGreaterEqual(already_uploaded, 2)
        self.assertLess(already_uploaded, 6)

        # 3. Resume same folder cleanly -> skips already-uploaded items and finishes the rest!
        async def _run_resume() -> None:
            self._reset_http_client()
            await self.bm.process_folder_background(folder)

        asyncio.run(_run_resume())
        self.assertFalse(self.bm.upload_state["stopped"])
        self.assertEqual(self.bm.upload_state["failed"], 0)
        self.assertEqual(self.bm.upload_state["skipped"], already_uploaded)
        self.assertEqual(self.bm.upload_state["done"], 6 - already_uploaded)
        self.assertEqual(db.get_stats()["total_items"], 6)

    def test_continuous_auto_backup_on_albums_favs_tags_and_trash(self) -> None:
        self._connect_default_bot()
        self._reset_http_client()
        client = TestClient(server.app)

        # Upload 1 photo first
        p = self.root / "bkp_test.jpg"
        _write_jpeg(p, (80, 120, 160), exif_dt="2024:09:01 10:00:00")
        r_up = client.post("/api/upload/files", files=[("files", ("bkp_test.jpg", p.read_bytes(), "image/jpeg"))])
        self.assertEqual(r_up.status_code, 200)
        item_id = r_up.json()["results"][0]["item_id"]

        scheduled_calls: list[float] = []

        def _spy_schedule(delay_sec: float = 10.0) -> None:
            scheduled_calls.append(delay_sec)

        with mock.patch.object(self.bm, "schedule_auto_backup", side_effect=_spy_schedule):
            # 1. Create album
            alb = client.post("/api/albums", json={"name": "Family"}).json()
            self.assertEqual(len(scheduled_calls), 1)
            # 2. Add item to album
            client.post(f"/api/albums/{alb['id']}/items", json={"ids": [item_id]})
            self.assertEqual(len(scheduled_calls), 2)
            # 3. Toggle favorite
            client.post(f"/api/items/{item_id}/favorite")
            self.assertEqual(len(scheduled_calls), 3)
            # 4. Update tags
            client.patch(f"/api/items/{item_id}/tags", json={"tags": "#archive"})
            self.assertEqual(len(scheduled_calls), 4)
            # 5. Soft delete to trash
            client.delete(f"/api/items/{item_id}")
            self.assertEqual(len(scheduled_calls), 5)
            # 6. Restore from trash
            client.post("/api/trash/restore", json={"ids": [item_id]})
            self.assertEqual(len(scheduled_calls), 6)
            # 7. Delete album
            client.delete(f"/api/albums/{alb['id']}")
            self.assertEqual(len(scheduled_calls), 7)

        # Before first backup, backup_telegram_url is None
        self.assertIsNone(client.get("/api/status").json()["backup_telegram_url"])

        # Actually run backup_db_to_telegram(force=False) and verify signature tracking + dynamic Backup topic link
        self._reset_http_client()
        bkp1 = asyncio.run(self.bm.backup_db_to_telegram(force=False))
        self.assertTrue(bkp1["ok"])
        self.assertFalse(bkp1.get("skipped"))
        expected_bkp_url = f"https://t.me/c/1001001001/{bkp1['topic_id']}"
        self.assertEqual(bkp1["backup_telegram_url"], expected_bkp_url)
        self.assertEqual(config.load_config()["backup_topic_id"], bkp1["topic_id"])
        self.assertEqual(config.load_config()["backup_telegram_url"], expected_bkp_url)
        self.assertEqual(client.get("/api/status").json()["backup_telegram_url"], expected_bkp_url)

        self._reset_http_client()
        bkp2 = asyncio.run(self.bm.backup_db_to_telegram(force=False))
        self.assertTrue(bkp2["ok"])
        self.assertTrue(bkp2.get("skipped"))

        # After creating a new album, backup detects signature change and uploads a fresh copy!
        client.post("/api/albums", json={"name": "2010 Archive"})
        self._reset_http_client()
        bkp3 = asyncio.run(self.bm.backup_db_to_telegram(force=False))
        self.assertTrue(bkp3["ok"])
        self.assertFalse(bkp3.get("skipped"))

        # Cross-state safety:
        # 1) Restoring a backup from a DIFFERENT group MUST clear backup_telegram_url (never mash Group A + Group B!)
        foreign_db = self.root / "foreign_group.db"
        db.backup_sqlite_to_file(foreign_db)
        import sqlite3
        fconn = sqlite3.connect(str(foreign_db))
        try:
            fconn.execute("PRAGMA journal_mode=DELETE;")
            fconn.execute("INSERT OR REPLACE INTO db_meta (key, value) VALUES ('bot_chat_id', ?)", (str(self.chat2),))
            fconn.commit()
        finally:
            fconn.close()
        r_rest = client.post(
            "/api/backup/restore",
            files={"file": ("tg_cloud_backup_2025-01-01_12-00.db", foreign_db.read_bytes(), "application/octet-stream")},
        )
        self.assertEqual(r_rest.status_code, 200)
        self.assertTrue(r_rest.json()["chat_mismatch"])
        self.assertIsNone(r_rest.json()["backup_telegram_url"])
        self.assertIsNone(client.get("/api/status").json()["backup_telegram_url"])

        # 2) Restoring a valid backup from the SAME group immediately restores the exact Backup topic URL!
        same_db = self.root / "same_group.db"
        sconn = sqlite3.connect(str(foreign_db))
        try:
            sconn.execute("PRAGMA journal_mode=DELETE;")
            sconn.execute("INSERT OR REPLACE INTO db_meta (key, value) VALUES ('bot_chat_id', ?)", (str(self.chat1),))
            sconn.commit()
        finally:
            sconn.close()
        same_db.write_bytes(foreign_db.read_bytes())
        r_rest2 = client.post(
            "/api/backup/restore",
            files={"file": ("tg_cloud_backup_2025-01-02_12-00.db", same_db.read_bytes(), "application/octet-stream")},
        )
        self.assertEqual(r_rest2.status_code, 200)
        self.assertFalse(r_rest2.json()["chat_mismatch"])
        self.assertEqual(r_rest2.json()["backup_telegram_url"], expected_bkp_url)
        self.assertEqual(client.get("/api/status").json()["backup_telegram_url"], expected_bkp_url)

    def test_delete_purge_and_immediate_shutdown_flush_no_zombie_photos_on_restore(self) -> None:
        """
        Regression test for the 'zombie deleted photos' scenario:
        Upload 3 photos -> backup #1 -> delete 2 & purge Trash -> immediately shut down (flush pending backup) ->
        restore the latest .db.gz from Telegram Backup topic on a fresh DB -> ONLY the 1 remaining photo exists!
        """
        self._connect_default_bot()
        self._reset_http_client()
        client = TestClient(server.app)

        ids = []
        for i in range(3):
            p = self.root / f"z_{i}.jpg"
            _write_jpeg(p, (20 + i * 70, 50, 120), exif_dt=f"2024:05:1{i + 1} 12:00:00")
            r = client.post("/api/upload/files", files=[("files", (p.name, p.read_bytes(), "image/jpeg"))])
            self.assertEqual(r.status_code, 200)
            ids.append(r.json()["results"][0]["item_id"])

        # Backup #1 (contains all 3 photos)
        self._reset_http_client()
        bkp1 = asyncio.run(self.bm.backup_db_to_telegram(force=False))
        self.assertTrue(bkp1["ok"])
        self.assertFalse(bkp1.get("skipped"))

        # Delete 2 photos and permanently purge them from Trash
        client.post("/api/items/batch-delete", json={"ids": ids[:2]})
        self._reset_http_client()
        r_purge = client.post("/api/trash/purge", json={"ids": None})
        self.assertEqual(r_purge.status_code, 200)
        self.assertEqual(r_purge.json()["purged"], 2)
        self.assertEqual(db.get_stats()["total_items"], 1)

        # Capture the exact .db.gz bytes transmitted over HTTP to Telegram during flush!
        captured_gz: list[bytes] = []

        def _capture_backup(method: str, params: dict, req: httpx.Request):
            raw = req.content or b""
            if b"tg_cloud_backup_" in raw and b"\x1f\x8b" in raw:
                start = raw.index(b"\x1f\x8b")
                # Multipart boundary begins with \r\n--
                end = raw.rfind(b"\r\n--")
                if end > start:
                    captured_gz.append(raw[start:end])
            return None

        self.fake_tg.hooks["sendDocument"] = _capture_backup
        try:
            # Simulate closing the app immediately before the 3s timer fires -> flush_pending_auto_backup MUST upload Backup #2!
            self._reset_http_client()
            flushed = asyncio.run(self.bm.flush_pending_auto_backup(timeout_sec=10.0))
            self.assertTrue(flushed)
        finally:
            self.fake_tg.hooks.pop("sendDocument", None)

        latest_bkp_msg_id = config.load_config()["backup_msg_ids"][-1]
        self.assertNotEqual(latest_bkp_msg_id, bkp1["msg_id"])
        self.assertEqual(len(captured_gz), 1)
        bkp_gz_bytes = captured_gz[0]

        # Wipe local DB (simulate fresh computer) and restore Backup #2
        db.reset_database_safely(config.OLD_DB_DIR)
        self.assertEqual(db.get_stats()["total_items"], 0)
        r_restore = client.post(
            "/api/backup/restore",
            files={"file": ("tg_cloud_backup_2026-12-17_23-45.db.gz", bkp_gz_bytes, "application/gzip")},
        )
        self.assertEqual(r_restore.status_code, 200)
        self.assertEqual(r_restore.json()["restored_items"], 1)
        items_after = client.get("/api/items").json()["items"]
        self.assertEqual([it["filename"] for it in items_after], ["z_2.jpg"])

    def test_progress_file_reader_httpx_and_byte_progress(self) -> None:
        """Verifies real byte-level upload streaming with httpx (seek peek does not fake 100%, Content-Length intact)."""
        payload = b"0123456789" * 20000  # 200 KB
        fp = self.root / "sample_video.mp4"
        fp.write_bytes(payload)

        events: list[tuple[int, int]] = []
        captured_len: list[int] = []

        async def _run() -> None:
            def handler(request: httpx.Request) -> httpx.Response:
                body = request.read()
                captured_len.append(len(body))
                return httpx.Response(200, json={"ok": True, "result": {"message_id": 42}})

            transport = httpx.MockTransport(handler)
            async with httpx.AsyncClient(transport=transport) as client:
                with fp.open("rb") as raw:
                    reader = bot_client._ProgressFileReader(
                        raw,
                        len(payload),
                        lambda sent, total: events.append((sent, total)),
                        throttle_sec=0.0,
                    )
                    # Simulate httpx peek_filelike_length: MUST NOT emit 100% progress.
                    reader.seek(0, 2)
                    self.assertEqual(reader.tell(), len(payload))
                    reader.seek(0, 0)
                    self.assertEqual(events, [])

                    resp = await client.post(
                        "https://api.telegram.org/bottest/sendDocument",
                        data={"chat_id": "1"},
                        files={"document": (fp.name, reader, "video/mp4")},
                    )
                    self.assertEqual(resp.status_code, 200)

        asyncio.run(_run())
        self.assertTrue(len(events) >= 2, f"Expected multiple incremental progress events, got {events}")
        sent_values = [s for s, _ in events]
        self.assertEqual(sent_values, sorted(sent_values))
        self.assertLess(sent_values[0], len(payload))
        self.assertEqual(sent_values[-1], len(payload))
        self.assertTrue(all(t == len(payload) for _, t in events))
        self.assertGreater(captured_len[0], len(payload))

    def test_stop_cancels_inflight_upload_immediately_and_resume_clears_paused_text(self) -> None:
        """
        Regression test for the real 39 MB video report:
        - Pause sets 'На паузе', Resume MUST immediately restore the active status text.
        - Stop MUST immediately cancel an in-flight sendDocument HTTP call instead of hanging on timeout.
        """
        self._connect_default_bot()
        self._reset_http_client()
        client = TestClient(server.app)

        folder = self.root / "slow_vid"
        folder.mkdir()
        p = folder / "clip.jpg"
        _write_jpeg(p, (80, 120, 180), exif_dt="2024:06:01 12:00:00")

        started_send = asyncio.Event()
        orig_call = self.bm._call

        async def _slow_send(token, method, params=None, files=None, timeout=120.0):
            if method == "sendDocument":
                started_send.set()
                await asyncio.sleep(30.0)
            return await orig_call(token, method, params=params, files=files, timeout=timeout)

        self.bm._call = _slow_send

        async def _run() -> float:
            task = asyncio.create_task(self.bm.process_folder_background(folder, preserve_folders=False))
            await asyncio.wait_for(started_send.wait(), timeout=5.0)

            # Pause -> status says paused; Resume -> status MUST NOT stay 'На паузе'
            r_pause = client.post("/api/upload/toggle-pause")
            self.assertEqual(r_pause.status_code, 200)
            self.assertTrue(r_pause.json()["paused"])
            self.assertIn("пауз", self.bm.upload_state["status_text"].lower())

            r_resume = client.post("/api/upload/toggle-pause")
            self.assertEqual(r_resume.status_code, 200)
            self.assertFalse(r_resume.json()["paused"])
            self.assertNotIn("пауз", self.bm.upload_state["status_text"].lower())

            # Stop while sendDocument is hanging in-flight -> MUST finish in < 1.5s
            t0 = time.monotonic()
            stop_res = self.bm.request_stop_upload()
            self.assertTrue(stop_res["was_running"])
            await asyncio.wait_for(task, timeout=2.0)
            return time.monotonic() - t0

        try:
            elapsed = asyncio.run(_run())
        finally:
            self.bm._call = orig_call

        self.assertLess(elapsed, 1.5)
        self.assertFalse(self.bm.upload_state["running"])
        self.assertTrue(self.bm.upload_state["stopped"])
        self.assertEqual(self.bm.upload_state["failed"], 0)
        self.assertEqual(self.bm.upload_state["bytes_sent"], 0)
        self.assertEqual(self.bm.upload_state["bytes_total"], 0)


if __name__ == "__main__":
    unittest.main()
