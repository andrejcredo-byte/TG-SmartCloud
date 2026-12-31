from __future__ import annotations

import base64
import io
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from fastapi.testclient import TestClient  # noqa: E402

from backend import cloud_sync, config as cfg_mod, db  # noqa: E402
from backend.server import app  # noqa: E402


class TestCloudSyncE2E(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self.tmp.name)
        self.data_dir = self.tmp_dir / "data"
        self.thumbs_dir = self.data_dir / "thumbs"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.thumbs_dir.mkdir(parents=True, exist_ok=True)

        self.orig_db_path = db.DB_PATH
        self.orig_cfg_path = cfg_mod.CONFIG_PATH
        self.orig_thumbs_dir = cloud_sync.THUMBS_DIR
        self.orig_cfg_data_dir = cfg_mod.DATA_DIR
        self.orig_db_thumbs = cfg_mod.THUMBS_DIR

        db.DB_PATH = self.data_dir / "tg_cloud.db"
        cfg_mod.CONFIG_PATH = self.data_dir / "config.json"
        cfg_mod.DATA_DIR = self.data_dir
        cfg_mod.THUMBS_DIR = self.thumbs_dir
        cloud_sync.THUMBS_DIR = self.thumbs_dir
        cfg_mod._LAST_GOOD_CONFIG = None
        cfg_mod._CONFIG_CORRUPT_LOCKED = False

        db.init_db()
        cfg_mod.save_config(
            {
                **cfg_mod.DEFAULT_CONFIG,
                "bot_token": "123456:FAKE_TOKEN_FOR_TEST",
                "bot_chat_id": -1001234567890,
                "cloud_url": "https://test-cloud.workers.dev",
                "cloud_sync_token": "sync_secret_test",
                "cloud_auto_sync": True,
            }
        )
        self.mgr = cloud_sync.CloudSyncManager()

    def tearDown(self) -> None:
        db.DB_PATH = self.orig_db_path
        cfg_mod.CONFIG_PATH = self.orig_cfg_path
        cfg_mod.DATA_DIR = self.orig_cfg_data_dir
        cfg_mod.THUMBS_DIR = self.orig_db_thumbs
        cloud_sync.THUMBS_DIR = self.orig_thumbs_dir
        cfg_mod._LAST_GOOD_CONFIG = None
        cfg_mod._CONFIG_CORRUPT_LOCKED = False
        self.tmp.cleanup()

    def _seed_library(self, count: int = 230, thumbs_count: int = 3) -> None:
        with db.get_conn() as conn:
            conn.execute(
                "INSERT INTO topics (topic_id, title, kind, year, month) VALUES (10, 'Январь 2025', 'month', 2025, 1)"
            )
            conn.execute("INSERT INTO albums (id, name) VALUES (1, 'Trip')")
            for i in range(1, count + 1):
                t_name = f"thumb_{i}.jpg" if i <= thumbs_count else None
                if t_name:
                    im = Image.new("RGB", (1024, 768), (i * 40 % 255, 120, 200))
                    im.save(self.thumbs_dir / t_name, format="JPEG", quality=92)
                conn.execute(
                    """INSERT INTO items (
                        id, msg_id, topic_id, filename, media_type, mime_type, file_size,
                        taken_at, is_screenshot, is_favorite, tags, thumb_path
                    ) VALUES (?, ?, 10, ?, 'photo', 'image/jpeg', 123456, '2025-01-10T12:00:00', 0, 0, '', ?)""",
                    (i, 1000 + i, f"IMG_{i:04d}.jpg", t_name),
                )
            conn.execute("INSERT INTO album_items (album_id, item_id) VALUES (1, 1)")

    def _wait_done(self, timeout: float = 5.0) -> dict:
        deadline = time.time() + timeout
        while time.time() < deadline:
            st = self.mgr.get_status()
            if not st["running"]:
                return st
            time.sleep(0.02)
        self.fail("Cloud sync did not finish in time")

    def test_validate_cloud_url(self) -> None:
        self.assertEqual(
            cloud_sync.validate_cloud_url("https://telegram-gallery.user.workers.dev/some/path"),
            "https://telegram-gallery.user.workers.dev",
        )
        self.assertEqual(
            cloud_sync.validate_cloud_url("http://127.0.0.1:8787/"),
            "http://127.0.0.1:8787",
        )
        with self.assertRaises(ValueError):
            cloud_sync.validate_cloud_url("http://evil.example.com")
        with self.assertRaises(ValueError):
            cloud_sync.validate_cloud_url("ftp://example.com")

    def test_resumable_sync_survives_quota_429_and_restarts_cleanly(self) -> None:
        self._seed_library(count=230, thumbs_count=3)
        sent_item_ids: list[int] = []
        sent_thumbs: list[dict] = []
        finalized = {"count": 0}
        cloud_items: set[int] = set()
        fail_on_second_item_batch = {"armed": True}

        def fake_http(url: str, token: str, method: str = "GET", payload=None):
            self.assertEqual(token, "sync_secret_test")
            if url.endswith("/api/sync/state"):
                return {
                    "ok": True,
                    "max_item_id": max(cloud_items) if cloud_items else 0,
                    "item_count": len(cloud_items),
                    "max_thumb_id": 0,
                    "thumb_count": 0,
                }
            if url.endswith("/api/sync/topics"):
                return {"ok": True, "synced": len(payload["topics"])}
            if url.endswith("/api/sync/items"):
                batch = payload["items"]
                if fail_on_second_item_batch["armed"] and len(cloud_items) >= 100:
                    fail_on_second_item_batch["armed"] = False
                    raise cloud_sync.CloudSyncError("Daily limit", status=429, quota_exceeded=True)
                for it in batch:
                    sent_item_ids.append(it["id"])
                    cloud_items.add(it["id"])
                return {"ok": True, "synced": len(batch)}
            if url.endswith("/api/sync/albums"):
                return {"ok": True, "synced": len(payload.get("albums", []))}
            if url.endswith("/api/sync/thumbs"):
                sent_thumbs.extend(payload["thumbs"])
                return {"ok": True, "synced": len(payload["thumbs"])}
            if url.endswith("/api/sync/finalize"):
                finalized["count"] += 1
                return {"ok": True}
            raise AssertionError(f"Unexpected URL: {url}")

        ok, _ = self.mgr.start_sync(http_fn=fake_http)
        self.assertTrue(ok)
        st1 = self._wait_done()
        self.assertTrue(st1["paused_quota"])
        self.assertEqual(st1["last_item_id"], 100)
        self.assertEqual(finalized["count"], 0)
        self.assertEqual(sent_item_ids, list(range(1, 101)))

        # Simulate app restart: new manager instance reads persisted cursor from db_meta!
        self.mgr = cloud_sync.CloudSyncManager()
        ok2, _ = self.mgr.start_sync(http_fn=fake_http)
        self.assertTrue(ok2)
        st2 = self._wait_done()
        self.assertEqual(st2["phase"], "done")
        self.assertFalse(st2["paused_quota"])
        self.assertEqual(st2["last_item_id"], 230)
        self.assertEqual(st2["last_thumb_id"], 3)
        self.assertEqual(finalized["count"], 1)
        # Never re-sent items 1..100!
        self.assertEqual(sent_item_ids, list(range(1, 231)))
        # Verify compressed 400px JPEG <= 42 KB
        self.assertEqual(len(sent_thumbs), 3)
        for th in sent_thumbs:
            raw = base64.b64decode(th["data_b64"])
            self.assertLessEqual(len(raw), cloud_sync.MAX_BLOB_BYTES)
            with Image.open(io.BytesIO(raw)) as img:
                self.assertLessEqual(max(img.size), 400)

    def test_empty_cloud_resets_cursor_and_storage_full_is_non_fatal(self) -> None:
        self._seed_library(count=5, thumbs_count=2)
        db.set_db_meta(cloud_sync.META_LAST_ITEM_ID, "50")
        db.set_db_meta(cloud_sync.META_LAST_THUMB_ID, "50")
        seen_items: list[int] = []
        finalized = {"ok": False}

        def fake_http(url: str, token: str, method: str = "GET", payload=None):
            if url.endswith("/api/sync/state"):
                return {"ok": True, "max_item_id": 0, "item_count": 0, "max_thumb_id": 0, "thumb_count": 0}
            if url.endswith("/api/sync/items"):
                seen_items.extend(it["id"] for it in payload["items"])
                return {"ok": True}
            if url.endswith("/api/sync/thumbs"):
                raise cloud_sync.CloudSyncError("Full", status=507, storage_full=True)
            if url.endswith("/api/sync/finalize"):
                finalized["ok"] = True
                return {"ok": True}
            return {"ok": True}

        self.mgr.start_sync(http_fn=fake_http)
        st = self._wait_done()
        self.assertEqual(seen_items, [1, 2, 3, 4, 5])
        self.assertTrue(st["storage_full"])
        self.assertTrue(finalized["ok"])
        self.assertEqual(st["phase"], "done")

    def test_cloud_endpoints_are_localhost_only_and_mask_token(self) -> None:
        with patch("backend.server._is_local_request", return_value=False):
            client = TestClient(app)
            for m, p in [
                ("GET", "/api/cloud/config"),
                ("POST", "/api/cloud/config"),
                ("GET", "/api/cloud/sync/status"),
                ("POST", "/api/cloud/sync/start"),
                ("POST", "/api/cloud/sync/stop"),
                ("POST", "/api/cloud/sync/reset"),
            ]:
                r = client.request(m, p, json={} if m == "POST" else None)
                self.assertEqual(r.status_code, 403, f"{m} {p} must reject remote clients")

        with patch("backend.server._is_local_request", return_value=True):
            client = TestClient(app)
            r = client.get("/api/cloud/config")
            self.assertEqual(r.status_code, 200)
            body = r.json()
            self.assertEqual(body["bot_token"], "123456:FAKE_TOKEN_FOR_TEST")
            self.assertTrue(body["has_sync_token"])
            self.assertNotIn("cloud_sync_token", body)

    def test_id_map_remapping_dirty_edits_deletes_and_webhook_conflict_guard(self) -> None:
        from backend.bot_client import _is_webhook_conflict_error

        self.assertTrue(_is_webhook_conflict_error(RuntimeError("Conflict: can't use getUpdates method while webhook is active")))
        self.assertTrue(_is_webhook_conflict_error(RuntimeError("HTTP 409 from Telegram")))
        self.assertFalse(_is_webhook_conflict_error(RuntimeError("timeout reading response")))

        self._seed_library(count=3, thumbs_count=2)
        with db.get_conn() as conn:
            msgs = {int(r["id"]): int(r["msg_id"]) for r in conn.execute("SELECT id, msg_id FROM items").fetchall()}

        uploaded_thumbs: list[int] = []
        deleted_msgs: list[int] = []
        dirty_pushed_msgs: list[int] = []

        def fake_http_initial(url: str, token: str, method: str = "GET", payload=None):
            if url.endswith("/api/sync/state"):
                return {"ok": True, "max_item_id": 0, "item_count": 0, "max_thumb_id": 0, "thumb_count": 0}
            if url.endswith("/api/sync/items"):
                # Simulate phone uploads already occupying cloud IDs 1..2 -> server assigns 101..103
                return {"ok": True, "id_map": {str(it["id"]): int(it["id"]) + 100 for it in payload["items"]}}
            if url.endswith("/api/sync/thumbs"):
                uploaded_thumbs.extend(th["id"] for th in payload["thumbs"])
                return {"ok": True}
            return {"ok": True}

        self.mgr.start_sync(http_fn=fake_http_initial)
        st = self._wait_done()
        self.assertEqual(st["phase"], "done")
        # Thumbs must use authoritative cloud IDs from id_map (101, 102), NOT local IDs (1, 2)
        self.assertEqual(sorted(uploaded_thumbs), [101, 102])

        # Mutate favorite, tags, soft-delete/restore, and permanently delete item 3
        db.toggle_favorite(1)
        db.update_item_tags(1, "trip summer")
        db.soft_delete_items([2])
        db.restore_trash_items([2])
        db.delete_items_by_ids([3])

        self.assertIn(str(msgs[1]), db.get_db_meta(cloud_sync.META_DIRTY_MSG_IDS) or "")
        self.assertIn(str(msgs[2]), db.get_db_meta(cloud_sync.META_DIRTY_MSG_IDS) or "")
        self.assertIn(str(msgs[3]), db.get_db_meta(cloud_sync.META_DELETED_MSG_IDS) or "")

        def fake_http_delta(url: str, token: str, method: str = "GET", payload=None):
            if url.endswith("/api/sync/state"):
                return {"ok": True, "max_item_id": 103, "item_count": 3, "max_thumb_id": 102, "thumb_count": 2}
            if url.endswith("/api/sync/delete-items"):
                deleted_msgs.extend(payload["msg_ids"])
                return {"ok": True}
            if url.endswith("/api/sync/items"):
                dirty_pushed_msgs.extend(it["msg_id"] for it in payload["items"])
                return {"ok": True}
            return {"ok": True}

        self.mgr.start_sync(http_fn=fake_http_delta)
        st2 = self._wait_done()
        self.assertEqual(st2["phase"], "done")
        self.assertEqual(deleted_msgs, [msgs[3]])
        self.assertEqual(sorted(dirty_pushed_msgs), sorted([msgs[1], msgs[2]]))
        self.assertEqual(db.get_db_meta(cloud_sync.META_DIRTY_MSG_IDS), "")
        self.assertEqual(db.get_db_meta(cloud_sync.META_DELETED_MSG_IDS), "")


if __name__ == "__main__":
    unittest.main()
