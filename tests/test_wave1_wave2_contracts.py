from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import bot_client, cloud_sync, config as cfg_mod, db, server


class TestWave1Wave2Contracts(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="tg_wave_test_")
        self._tmp_path = Path(self._tmp.name)
        self._orig_db = db.DB_PATH
        self._orig_cfg_db = cfg_mod.DB_PATH
        self._orig_thumbs = cloud_sync.THUMBS_DIR
        self._orig_cfg_path = cfg_mod.CONFIG_PATH
        self._orig_last_good = cfg_mod._LAST_GOOD_CONFIG
        self._orig_corrupt = cfg_mod._CONFIG_CORRUPT_LOCKED

        data_dir = self._tmp_path / "data"
        thumbs_dir = data_dir / "thumbs"
        thumbs_dir.mkdir(parents=True, exist_ok=True)
        db.DB_PATH = data_dir / "tg_cloud.db"
        cfg_mod.DB_PATH = db.DB_PATH
        cfg_mod.CONFIG_PATH = data_dir / "config.json"
        cloud_sync.THUMBS_DIR = thumbs_dir
        cfg_mod._LAST_GOOD_CONFIG = None
        cfg_mod._CONFIG_CORRUPT_LOCKED = False
        db.init_db()
        cfg_mod.save_config({
            "bot_token": "123456:TEST_TOKEN_ABCDEFGHIJKLMNOP",
            "bot_chat_id": -1001234567890,
            "last_update_id": 42,
        })

    def tearDown(self) -> None:
        db.DB_PATH = self._orig_db
        cfg_mod.DB_PATH = self._orig_cfg_db
        cfg_mod.CONFIG_PATH = self._orig_cfg_path
        cloud_sync.THUMBS_DIR = self._orig_thumbs
        cfg_mod._LAST_GOOD_CONFIG = self._orig_last_good
        cfg_mod._CONFIG_CORRUPT_LOCKED = self._orig_corrupt
        self._tmp.cleanup()

    def test_web_and_cloud_public_are_synced_and_clean(self) -> None:
        web_dir = ROOT / "web"
        cloud_pub = ROOT / "cloud" / "public"
        keep_only_cloud = {"_headers", "robots.txt"}
        self.assertTrue((cloud_pub / "_headers").is_file())
        self.assertTrue((cloud_pub / "robots.txt").is_file())

        web_files = {
            p.relative_to(web_dir).as_posix()
            for p in web_dir.rglob("*")
            if p.is_file() and p.name not in {".DS_Store", "Thumbs.db"}
        }
        cloud_files = {
            p.relative_to(cloud_pub).as_posix()
            for p in cloud_pub.rglob("*")
            if p.is_file() and p.name not in {".DS_Store", "Thumbs.db"}
        }
        self.assertEqual(web_files, cloud_files - keep_only_cloud)
        for rel in sorted(web_files):
            wb = (web_dir / rel).read_bytes()
            cb = (cloud_pub / rel).read_bytes()
            if rel.endswith(".css"):
                wb = wb.replace(b"\r\n", b"\n")
            self.assertEqual(wb, cb, f"Drift detected in {rel} between web/ and cloud/public/")

        idx = (web_dir / "index.html").read_text(encoding="utf-8")
        manifest = (web_dir / "manifest.json").read_text(encoding="utf-8")
        css = (web_dir / "styles.css").read_text(encoding="utf-8")
        app_js = (web_dir / "app.js").read_text(encoding="utf-8")
        cloud_auth_js = (web_dir / "cloud-auth.js").read_text(encoding="utf-8")

        self.assertNotIn("/static/", idx)
        self.assertNotIn("/static/", manifest)
        self.assertNotIn("macOcrBox", idx)
        self.assertNotIn("/api/ocr/", app_js)
        self.assertIn("maximum-scale=1.0, user-scalable=no", idx)
        self.assertIn("gesturestart", app_js)
        self.assertIn("bindGridPinchZoom", app_js)
        self.assertIn("batchMoreMenu", idx)
        self.assertIn("menuGalleryOptions", idx)
        self.assertIn("cloudUploadNotice", idx)
        self.assertIn("heavyRestoreCloudNote", idx)
        self.assertIn("switch_from_webhook", app_js)
        self.assertIn("if (!res.ok)", app_js)
        self.assertRegex(css, r"\.input\s*\{")
        self.assertIn("Content-Type", app_js)
        self.assertIn("formatApiErrorDetail", app_js)
        self.assertIn('() => openInfoSheet()', app_js)
        self.assertIn("state.infoItem || state.items[state.lightboxIndex]", app_js)
        self.assertNotIn('t("cloud.webhookOk")', app_js)
        self.assertIn('t("cloud.tokenRegened")', cloud_auth_js)
        self.assertNotIn("renderCollectionsMobile", app_js)

    def test_cloud_backend_static_and_runtime_contracts(self) -> None:
        worker_js = (ROOT / "cloud" / "src" / "worker.js").read_text(encoding="utf-8")
        api_js = (ROOT / "cloud" / "src" / "api.js").read_text(encoding="utf-8")
        server_py = (ROOT / "backend" / "server.py").read_text(encoding="utf-8")
        bot_py = (ROOT / "backend" / "bot_client.py").read_text(encoding="utf-8")

        self.assertIn("maximum db size", worker_js)
        self.assertIn("k != 'ui_lang'", worker_js)
        self.assertNotIn('pathname.startsWith("/static/")', worker_js)
        self.assertNotIn("Number(ai.album_id)", worker_js)
        self.assertNotIn("Number(ai.item_id)", worker_js)
        self.assertIn("thumbMsgIds", worker_js)
        self.assertIn("MAX_CLOUD_THUMB_BYTES", worker_js)
        self.assertIn("secretToken", worker_js.split("async function ensureTelegramWebhook")[0].split("shortTokenKey")[1])
        save_lang_fn = api_js.split("async function saveStoredLang")[1].split("const CLOUD_I18N")[0]
        self.assertNotIn("expires_at", save_lang_fn)
        self.assertIn("updated_at", save_lang_fn)
        self.assertNotIn("api.qrserver.com", api_js)
        self.assertNotIn("handleHeavyInboxMessage", api_js)
        self.assertNotIn("$dlg.UseDescriptionForTitle", server_py)
        self.assertNotIn("log.warning(", bot_py)

    def test_recover_bot_file_id_error_does_not_raise_name_error(self) -> None:
        mgr = bot_client.TGBotManager()
        with patch.object(mgr, "_call", new=AsyncMock(side_effect=RuntimeError("boom"))):
            res = asyncio.run(mgr._recover_bot_file_id("tok", -1001, 1, 10))
        self.assertIsNone(res)

    def test_sha_mismatch_not_false_duplicate_and_shared_thumb_safe(self) -> None:
        db.upsert_topic(100, "2025 — January", "month", 2025, 1)
        tid = 100
        id1 = db.upsert_item({
            "msg_id": 1001,
            "topic_id": tid,
            "filename": "IMG_0001.JPG",
            "media_type": "photo",
            "file_size": 12345,
            "sha256": "aaa111",
            "taken_at": "2025-01-01T10:00:00",
            "thumb_path": "shared_hash.jpg",
        })
        self.assertIsNone(db.find_item_id_by_sha_or_meta("bbb222", "IMG_0001.JPG", 12345))
        self.assertEqual(db.find_item_id_by_sha_or_meta("aaa111", "OTHER.JPG", 999), id1)

        id2 = db.upsert_item({
            "msg_id": 1002,
            "topic_id": tid,
            "filename": "IMG_0001.JPG",
            "media_type": "photo",
            "file_size": 12345,
            "sha256": "aaa111",
            "taken_at": "2025-01-01T10:00:00",
            "thumb_path": "shared_hash.jpg",
        })
        self.assertTrue(db.has_other_item_with_thumb("shared_hash.jpg", [id1]))
        self.assertFalse(db.has_other_item_with_thumb("shared_hash.jpg", [id1, id2]))

    def test_atomic_remove_meta_msg_ids_and_remote_admin_guards(self) -> None:
        db.set_db_meta("cloud_sync_dirty_msg_ids", "10,20,30")
        db.remove_meta_msg_ids("cloud_sync_dirty_msg_ids", [20])
        self.assertEqual(db.get_db_meta("cloud_sync_dirty_msg_ids"), "10,30")

        remote = TestClient(server.app, client=("192.168.1.99", 55555))
        hdr = {"Host": "192.168.1.10:8765", "X-Requested-With": "TGSmartCloud"}
        for ep in ("/api/inbox/upload", "/api/heavy/prepare", "/api/heavy/stop"):
            self.assertEqual(remote.post(ep, headers=hdr).status_code, 403, f"{ep} must reject LAN clients")

        local = TestClient(server.app)
        self.assertEqual(local.get("/styles.css").status_code, 200)
        self.assertEqual(local.get("/cloud-auth.js").status_code, 200)
        self.assertEqual(local.get("/client-zip.js").status_code, 200)
        self.assertEqual(local.patch("/api/items/999999/tags", json={"tags": "#x"}).status_code, 404)
        self.assertEqual(local.post("/api/cloud/config", json={"cloud_url": "https://example.workers.dev", "cloud_auto_sync": True}).status_code, 200)

    def test_cloud_sync_sends_msg_id_for_thumbs_and_resets_empty_thumbs_db(self) -> None:
        db.upsert_topic(200, "2025 — Feb", "month", 2025, 2)
        tid = 200
        iid = db.upsert_item({
            "msg_id": 5005,
            "topic_id": tid,
            "filename": "p.jpg",
            "media_type": "photo",
            "file_size": 1000,
            "taken_at": "2025-02-01T12:00:00",
            "thumb_path": "t1.jpg",
        })
        from PIL import Image
        Image.new("RGB", (64, 64), (20, 90, 200)).save(cloud_sync.THUMBS_DIR / "t1.jpg", format="JPEG")
        db.set_db_meta(cloud_sync.META_LAST_ITEM_ID, str(iid))
        db.set_db_meta(cloud_sync.META_LAST_THUMB_ID, str(iid))
        cfg_mod.update_config({"cloud_url": "https://demo.workers.dev", "cloud_sync_token": "tok123"})

        thumb_payloads = []
        def fake_http(url, token, method="GET", payload=None, timeout=45.0):
            if url.endswith("/api/sync/state"):
                return {"max_item_id": 10, "item_count": 1, "max_thumb_id": 0, "thumb_count": 0}
            if url.endswith("/api/sync/thumbs"):
                thumb_payloads.append(payload)
                return {"ok": True}
            return {"ok": True}

        mgr = cloud_sync.CloudSyncManager()
        ok, _ = mgr.start_sync(http_fn=fake_http)
        self.assertTrue(ok)
        assert mgr._thread is not None
        mgr._thread.join(timeout=5.0)
        self.assertEqual(len(thumb_payloads), 1)
        self.assertEqual(thumb_payloads[0]["thumbs"][0]["msg_id"], 5005)

    def test_heavy_prepare_detects_active_webhook_even_with_last_update_id(self) -> None:
        mgr = bot_client.TGBotManager()
        fp = self._tmp_path / "big.mp4"
        fp.write_bytes(b"\x00" * 1024)
        db.upsert_heavy_pending({
            "local_path": str(fp.resolve()),
            "filename": "big.mp4",
            "norm_name": "big.mp4",
            "file_size": 60 * 1024 * 1024,
            "media_type": "video",
            "taken_at": "2025-02-01T12:00:00",
            "source_mode": "external",
            "prepared": True,
            "sha256": "deadbeef" * 8,
            "thumb_path": "x.jpg",
        })
        with patch.object(mgr, "get_or_create_topic", new=AsyncMock(return_value=777)), \
             patch.object(mgr, "_call", new=AsyncMock(return_value={"url": "https://my.workers.dev/api/tg-webhook"})):
            res = asyncio.run(mgr.prepare_heavy_inbox())
        self.assertFalse(res.get("ok"))
        self.assertTrue(res.get("webhook_conflict"))
        self.assertTrue(mgr.heavy_state.get("webhook_conflict"))
        self.assertIn("cloudflare", str(res.get("detail") or "").lower())
        self.assertNotIn("webhook", str(res.get("detail") or "").lower())

    def test_heavy_prepare_switch_from_webhook_detaches_and_reminds_on_stop_or_done(self) -> None:
        mgr = bot_client.TGBotManager()
        fp = self._tmp_path / "big2.mp4"
        fp.write_bytes(b"\x00" * 1024)
        db.upsert_heavy_pending({
            "local_path": str(fp.resolve()),
            "filename": "big2.mp4",
            "norm_name": "big2.mp4",
            "file_size": 60 * 1024 * 1024,
            "media_type": "video",
            "taken_at": "2025-02-01T12:00:00",
            "source_mode": "external",
            "prepared": True,
            "sha256": "cafebabe" * 8,
            "thumb_path": "y.jpg",
        })
        calls = []
        async def fake_call(token, method, params=None, **kwargs):
            calls.append(method)
            if method == "getWebhookInfo":
                return {"url": "https://my.workers.dev/api/tg-webhook"}
            if method == "deleteWebhook":
                return True
            if method == "sendMessage":
                return {"message_id": 99}
            return []

        async def run_flow():
            with patch.object(mgr, "get_or_create_topic", new=AsyncMock(return_value=777)), \
                 patch.object(mgr, "_call", side_effect=fake_call):
                res = await mgr.prepare_heavy_inbox(switch_from_webhook=True)
                self.assertTrue(res.get("ok"))
                self.assertIn("deleteWebhook", calls)
                self.assertFalse(mgr.heavy_state.get("webhook_conflict"))
                self.assertTrue(mgr.heavy_state.get("webhook_detached"))
                stop_res = await mgr.stop_heavy_poller()
                self.assertTrue(stop_res["heavy"].get("restore_cloud_hint"))
                self.assertFalse(stop_res["heavy"].get("webhook_detached"))
                self.assertIn("cloudflare", str(stop_res["heavy"].get("status_text") or "").lower())

        asyncio.run(run_flow())

        # Also verify the REST endpoint accepts optional switch_from_webhook JSON payload
        local = TestClient(server.app)
        with patch.object(server.bot_manager, "prepare_heavy_inbox", new=AsyncMock(return_value={"ok": False, "webhook_conflict": True, "heavy": {}})) as mock_prep:
            r = local.post("/api/heavy/prepare", json={"switch_from_webhook": True})
            self.assertEqual(r.status_code, 200)
            mock_prep.assert_awaited_once_with(switch_from_webhook=True)


if __name__ == "__main__":
    unittest.main()
