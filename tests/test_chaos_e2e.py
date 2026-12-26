from __future__ import annotations

import asyncio
import gzip
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx
from fastapi.testclient import TestClient
from PIL import Image

from backend import bot_client, config, db, media, server, similarity


def _make_jpeg_bytes(color: Tuple[int, int, int] = (40, 120, 220), size: Tuple[int, int] = (64, 48)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG", quality=85)
    return buf.getvalue()


class FakeTelegramBotAPI:
    """In-process Fake Telegram Bot API server powered by httpx.MockTransport for deterministic Chaos E2E tests."""

    def __init__(self) -> None:
        self.bots: Dict[str, Dict[str, Any]] = {
            "111111:AAFakeBotTokenOne_1234567890": {"id": 111111, "username": "test_cloud_bot"},
            "222222:AAFakeBotTokenTwo_0987654321": {"id": 222222, "username": "second_cloud_bot"},
        }
        self.chats: Dict[int, Dict[str, Any]] = {
            -1001001001001: {"id": -1001001001001, "type": "supergroup", "title": "My SmartCloud", "is_forum": True},
            -1002002002002: {"id": -1002002002002, "type": "supergroup", "title": "Second Group", "is_forum": True},
            -1003003003003: {"id": -1003003003003, "type": "channel", "title": "News Channel", "is_forum": False},
            -1004004004004: {"id": -1004004004004, "type": "supergroup", "title": "Kicked Forum", "is_forum": True},
        }
        self.members: Dict[Tuple[int, int], Dict[str, Any]] = {
            (-1001001001001, 111111): {"status": "administrator", "can_manage_topics": True, "can_delete_messages": True},
            (-1001001001001, 222222): {"status": "administrator", "can_manage_topics": True, "can_delete_messages": True},
            (-1002002002002, 111111): {"status": "administrator", "can_manage_topics": True, "can_delete_messages": True},
            (-1004004004004, 111111): {"status": "kicked"},
        }
        self.updates_by_bot: Dict[int, List[Dict[str, Any]]] = {111111: [], 222222: []}
        self.topics: Dict[Tuple[int, int], Dict[str, Any]] = {}
        self.messages: Dict[Tuple[int, int], Dict[str, Any]] = {}
        self.files_by_id: Dict[str, Dict[str, Any]] = {}
        self.files_by_path: Dict[str, bytes] = {}
        self.next_topic_id = 10
        self.next_msg_id = 500
        self.calls: List[Tuple[str, str, Dict[str, Any]]] = []
        self.hooks: Dict[str, Callable[[str, Dict[str, Any], httpx.Request], Optional[httpx.Response]]] = {}
        self.network_down: bool = False
        self.download_count_by_path: Dict[str, int] = {}
        self.download_delay_sec: float = 0.0
        self.lock = threading.Lock()

    def build_transport(self) -> httpx.MockTransport:
        def _handler(request: httpx.Request) -> httpx.Response:
            return self.handle_request(request)

        return httpx.MockTransport(_handler)

    def _json_resp(self, payload: Dict[str, Any], status_code: int = 200) -> httpx.Response:
        return httpx.Response(status_code=status_code, json=payload)

    def _parse_params(self, request: httpx.Request) -> Tuple[Dict[str, Any], bytes]:
        ctype = (request.headers.get("content-type") or "").lower()
        raw = request.content or b""
        if "application/json" in ctype:
            try:
                return json.loads(raw.decode("utf-8")), raw
            except Exception:
                return {}, raw
        # Lightweight multipart field extraction for key form fields
        params: Dict[str, Any] = {}
        text = raw.decode("utf-8", errors="ignore")
        for m in re.finditer(r'name="([^"]+)"\r\n\r\n([^\r\n]*)', text):
            params[m.group(1)] = m.group(2)
        return params, raw

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if self.network_down:
            raise httpx.ConnectError(f"Simulated network outage for {request.url}")

        path = request.url.path
        # File download endpoint: /file/bot<token>/<file_path>
        m_file = re.match(r"^/file/bot([^/]+)/(.+)$", path)
        if m_file:
            token, fpath = m_file.group(1), m_file.group(2)
            if "file_download" in self.hooks:
                custom = self.hooks["file_download"](token, {"file_path": fpath}, request)
                if custom is not None:
                    return custom
            if self.download_delay_sec > 0:
                time.sleep(self.download_delay_sec)
            with self.lock:
                self.download_count_by_path[fpath] = self.download_count_by_path.get(fpath, 0) + 1
                blob = self.files_by_path.get(fpath)
            if blob is None:
                return httpx.Response(status_code=404, text="File not found")
            return httpx.Response(status_code=200, content=blob)

        # Bot API method endpoint: /bot<token>/<method>
        m_api = re.match(r"^/bot([^/]+)/([A-Za-z0-9_]+)$", path)
        if not m_api:
            return self._json_resp({"ok": False, "description": "Not Found"}, status_code=404)

        token, method = m_api.group(1), m_api.group(2)
        bot_info = self.bots.get(token)
        if not bot_info:
            return self._json_resp({"ok": False, "description": "Unauthorized"}, status_code=401)
        bot_id = int(bot_info["id"])
        params, raw = self._parse_params(request)

        with self.lock:
            self.calls.append((token, method, dict(params)))

        if method in self.hooks:
            custom = self.hooks[method](token, params, request)
            if custom is not None:
                return custom

        if method == "getMe":
            return self._json_resp({"ok": True, "result": dict(bot_info)})

        if method == "deleteWebhook":
            return self._json_resp({"ok": True, "result": True})

        if method == "getUpdates":
            offset = int(params.get("offset") or 0)
            upds = list(self.updates_by_bot.get(bot_id, []))
            if offset < 0:
                upds = upds[offset:]
            elif offset > 0:
                upds = [u for u in upds if int(u["update_id"]) >= offset]
            return self._json_resp({"ok": True, "result": upds})

        if method == "getChat":
            cid = int(params["chat_id"])
            chat = self.chats.get(cid)
            if not chat:
                return self._json_resp({"ok": False, "description": "Bad Request: chat not found"}, status_code=400)
            return self._json_resp({"ok": True, "result": dict(chat)})

        if method == "getChatMember":
            cid = int(params["chat_id"])
            uid = int(params["user_id"])
            mem = self.members.get((cid, uid))
            if not mem:
                return self._json_resp({"ok": True, "result": {"status": "left"}})
            return self._json_resp({"ok": True, "result": dict(mem)})

        if method == "createForumTopic":
            cid = int(params["chat_id"])
            name = str(params["name"])
            with self.lock:
                tid = self.next_topic_id
                self.next_topic_id += 1
                self.topics[(cid, tid)] = {"title": name, "closed": False, "deleted": False}
            return self._json_resp({"ok": True, "result": {"message_thread_id": tid, "name": name}})

        if method == "reopenForumTopic":
            cid = int(params["chat_id"])
            tid = int(params["message_thread_id"])
            top = self.topics.get((cid, tid))
            if not top or top.get("deleted"):
                return self._json_resp({"ok": False, "description": "Bad Request: message thread not found"}, status_code=400)
            top["closed"] = False
            return self._json_resp({"ok": True, "result": True})

        if method == "deleteForumTopic":
            cid = int(params["chat_id"])
            tid = int(params["message_thread_id"])
            top = self.topics.get((cid, tid))
            if not top or top.get("deleted"):
                return self._json_resp({"ok": False, "description": "Bad Request: message thread not found"}, status_code=400)
            top["deleted"] = True
            return self._json_resp({"ok": True, "result": True})

        if method == "sendMessage":
            cid = int(params["chat_id"])
            tid = int(params.get("message_thread_id") or 0)
            if tid > 1:
                top = self.topics.get((cid, tid))
                if not top or top.get("deleted"):
                    return self._json_resp({"ok": False, "description": "Bad Request: message thread not found"}, status_code=400)
                if top.get("closed"):
                    return self._json_resp({"ok": False, "description": "Bad Request: TOPIC_CLOSED"}, status_code=400)
            with self.lock:
                mid = self.next_msg_id
                self.next_msg_id += 1
                self.messages[(cid, mid)] = {"chat_id": cid, "topic_id": tid, "text": params.get("text", ""), "deleted": False}
            return self._json_resp({"ok": True, "result": {"message_id": mid}})

        if method == "sendDocument":
            cid = int(params["chat_id"])
            tid = int(params.get("message_thread_id") or 0)
            if tid > 1:
                top = self.topics.get((cid, tid))
                if not top or top.get("deleted"):
                    return self._json_resp({"ok": False, "description": "Bad Request: message thread not found"}, status_code=400)
                if top.get("closed"):
                    return self._json_resp({"ok": False, "description": "Bad Request: TOPIC_CLOSED"}, status_code=400)
            with self.lock:
                mid = self.next_msg_id
                self.next_msg_id += 1
                fid = f"fid_bot{bot_id}_{mid}"
                tfid = f"tfid_bot{bot_id}_{mid}"
                fpath = f"docs/file_{mid}.bin"
                tpath = f"thumbs/thumb_{mid}.jpg"
                self.files_by_id[fid] = {"bot_id": bot_id, "file_path": fpath, "file_size": len(raw)}
                self.files_by_id[tfid] = {"bot_id": bot_id, "file_path": tpath, "file_size": 1024}
                self.files_by_path[fpath] = _make_jpeg_bytes((80, 140, 200), (128, 128))
                self.files_by_path[tpath] = _make_jpeg_bytes((100, 100, 100), (32, 32))
                self.messages[(cid, mid)] = {"chat_id": cid, "topic_id": tid, "bot_id": bot_id, "deleted": False, "edited": False}
            return self._json_resp(
                {
                    "ok": True,
                    "result": {
                        "message_id": mid,
                        "document": {"file_id": fid, "thumbnail": {"file_id": tfid}},
                    },
                }
            )

        if method == "copyMessage":
            cid = int(params["chat_id"])
            tid = int(params.get("message_thread_id") or 0)
            if tid > 1:
                top = self.topics.get((cid, tid))
                if not top or top.get("deleted"):
                    return self._json_resp({"ok": False, "description": "Bad Request: message thread not found"}, status_code=400)
                if top.get("closed"):
                    return self._json_resp({"ok": False, "description": "Bad Request: TOPIC_CLOSED"}, status_code=400)
            with self.lock:
                mid = self.next_msg_id
                self.next_msg_id += 1
                self.messages[(cid, mid)] = {"chat_id": cid, "topic_id": tid, "bot_id": bot_id, "deleted": False}
            return self._json_resp({"ok": True, "result": {"message_id": mid}})

        if method == "getFile":
            fid = str(params["file_id"])
            finfo = self.files_by_id.get(fid)
            if not finfo:
                return self._json_resp({"ok": False, "description": "Bad Request: wrong file_id"}, status_code=400)
            if int(finfo["bot_id"]) != bot_id:
                return self._json_resp({"ok": False, "description": "Bad Request: wrong file identifier/HTTP URL specified"}, status_code=400)
            return self._json_resp(
                {"ok": True, "result": {"file_id": fid, "file_path": finfo["file_path"], "file_size": finfo["file_size"]}}
            )

        if method == "deleteMessages":
            cid = int(params["chat_id"])
            mids = params.get("message_ids") or []
            for mid in mids:
                m = self.messages.get((cid, int(mid)))
                # Real Telegram deleteMessages silently skips >48h messages and still returns ok=True!
                if m and not m.get("older_than_48h"):
                    m["deleted"] = True
            return self._json_resp({"ok": True, "result": True})

        if method == "deleteMessage":
            cid = int(params["chat_id"])
            mid = int(params["message_id"])
            m = self.messages.get((cid, mid))
            if not m or m.get("deleted"):
                return self._json_resp({"ok": False, "description": "Bad Request: message to delete not found"}, status_code=400)
            if m.get("older_than_48h"):
                return self._json_resp({"ok": False, "description": "Bad Request: message can't be deleted"}, status_code=400)
            m["deleted"] = True
            return self._json_resp({"ok": True, "result": True})

        if method == "editMessageMedia":
            cid = int(params["chat_id"])
            mid = int(params["message_id"])
            m = self.messages.get((cid, mid))
            if not m:
                return self._json_resp({"ok": False, "description": "Bad Request: message not found"}, status_code=400)
            m["edited"] = True
            return self._json_resp({"ok": True, "result": {"message_id": mid}})

        return self._json_resp({"ok": False, "description": f"Unsupported fake method: {method}"}, status_code=400)


class ChaosE2ETestBase(unittest.TestCase):
    """Fully isolated sandbox redirecting all storage paths into a TemporaryDirectory (never touches live data/)."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.orig = {
            "config.INBOX_DIR": config.INBOX_DIR,
            "config.UPLOADED_DIR": config.UPLOADED_DIR,
            "config.HEAVY_DIR": config.HEAVY_DIR,
            "config.DATA_DIR": config.DATA_DIR,
            "config.THUMBS_DIR": config.THUMBS_DIR,
            "config.VIDEO_CACHE_DIR": config.VIDEO_CACHE_DIR,
            "config.OLD_DB_DIR": config.OLD_DB_DIR,
            "config.TMP_UPLOADS_DIR": config.TMP_UPLOADS_DIR,
            "config.DB_PATH": config.DB_PATH,
            "config.CONFIG_PATH": config.CONFIG_PATH,
            "config._LAST_GOOD_CONFIG": config._LAST_GOOD_CONFIG,
            "config._CONFIG_CORRUPT_LOCKED": config._CONFIG_CORRUPT_LOCKED,
            "db.DB_PATH": db.DB_PATH,
            "media.THUMBS_DIR": media.THUMBS_DIR,
            "similarity.THUMBS_DIR": similarity.THUMBS_DIR,
            "bot_client.DATA_DIR": bot_client.DATA_DIR,
            "bot_client.INBOX_DIR": bot_client.INBOX_DIR,
            "bot_client.UPLOADED_DIR": bot_client.UPLOADED_DIR,
            "bot_client.HEAVY_DIR": bot_client.HEAVY_DIR,
            "bot_client.THUMBS_DIR": bot_client.THUMBS_DIR,
            "bot_client.VIDEO_CACHE_DIR": bot_client.VIDEO_CACHE_DIR,
            "bot_client.OLD_DB_DIR": bot_client.OLD_DB_DIR,
            "bot_client.LOG_PATH": bot_client.LOG_PATH,
            "server.INBOX_DIR": server.INBOX_DIR,
            "server.UPLOADED_DIR": server.UPLOADED_DIR,
            "server.HEAVY_DIR": server.HEAVY_DIR,
            "server.THUMBS_DIR": server.THUMBS_DIR,
            "server.VIDEO_CACHE_DIR": server.VIDEO_CACHE_DIR,
            "server.OLD_DB_DIR": server.OLD_DB_DIR,
            "server.TMP_UPLOADS_DIR": server.TMP_UPLOADS_DIR,
        }

        inbox = self.root / "inbox"
        uploaded = self.root / "uploaded"
        heavy = self.root / "heavy_files"
        data_dir = self.root / "data"
        thumbs = data_dir / "thumbs"
        vcache = data_dir / "video_cache"
        old_db = data_dir / "old_databases"
        tmp_up = data_dir / ".tmp_uploads"
        db_path = data_dir / "tg_cloud.db"
        cfg_path = data_dir / "config.json"

        config.INBOX_DIR = inbox
        config.UPLOADED_DIR = uploaded
        config.HEAVY_DIR = heavy
        config.DATA_DIR = data_dir
        config.THUMBS_DIR = thumbs
        config.VIDEO_CACHE_DIR = vcache
        config.OLD_DB_DIR = old_db
        config.TMP_UPLOADS_DIR = tmp_up
        config.DB_PATH = db_path
        config.CONFIG_PATH = cfg_path
        config._LAST_GOOD_CONFIG = None
        config._CONFIG_CORRUPT_LOCKED = False

        db.DB_PATH = db_path
        media.THUMBS_DIR = thumbs
        similarity.THUMBS_DIR = thumbs

        bot_client.DATA_DIR = data_dir
        bot_client.INBOX_DIR = inbox
        bot_client.UPLOADED_DIR = uploaded
        bot_client.HEAVY_DIR = heavy
        bot_client.THUMBS_DIR = thumbs
        bot_client.VIDEO_CACHE_DIR = vcache
        bot_client.OLD_DB_DIR = old_db
        bot_client.LOG_PATH = data_dir / "upload.log"

        server.INBOX_DIR = inbox
        server.UPLOADED_DIR = uploaded
        server.HEAVY_DIR = heavy
        server.THUMBS_DIR = thumbs
        server.VIDEO_CACHE_DIR = vcache
        server.OLD_DB_DIR = old_db
        server.TMP_UPLOADS_DIR = tmp_up
        server._video_stream_locks.clear()

        config.ensure_directories()
        db.init_db()

        self.fake_tg = FakeTelegramBotAPI()
        self.token1 = "111111:AAFakeBotTokenOne_1234567890"
        self.token2 = "222222:AAFakeBotTokenTwo_0987654321"
        self.chat1 = -1001001001001
        self.chat2 = -1002002002002

        self.bm = bot_client.bot_manager
        self.bm.flood_until = 0.0
        self.bm.paused = False
        self.bm._active_uploads = 0
        self.bm._inflight_hashes.clear()
        self.bm._thumb_locks.clear()
        self.bm.upload_state["running"] = False
        self.bm.heavy_state["running"] = False
        self.bm._client = httpx.AsyncClient(transport=self.fake_tg.build_transport())

    def tearDown(self) -> None:
        try:
            asyncio.run(self.bm.close())
        except Exception:
            pass
        self.bm._client = None

        config.INBOX_DIR = self.orig["config.INBOX_DIR"]
        config.UPLOADED_DIR = self.orig["config.UPLOADED_DIR"]
        config.HEAVY_DIR = self.orig["config.HEAVY_DIR"]
        config.DATA_DIR = self.orig["config.DATA_DIR"]
        config.THUMBS_DIR = self.orig["config.THUMBS_DIR"]
        config.VIDEO_CACHE_DIR = self.orig["config.VIDEO_CACHE_DIR"]
        config.OLD_DB_DIR = self.orig["config.OLD_DB_DIR"]
        config.TMP_UPLOADS_DIR = self.orig["config.TMP_UPLOADS_DIR"]
        config.DB_PATH = self.orig["config.DB_PATH"]
        config.CONFIG_PATH = self.orig["config.CONFIG_PATH"]
        config._LAST_GOOD_CONFIG = self.orig["config._LAST_GOOD_CONFIG"]
        config._CONFIG_CORRUPT_LOCKED = self.orig["config._CONFIG_CORRUPT_LOCKED"]
        db.DB_PATH = self.orig["db.DB_PATH"]
        media.THUMBS_DIR = self.orig["media.THUMBS_DIR"]
        similarity.THUMBS_DIR = self.orig["similarity.THUMBS_DIR"]
        bot_client.DATA_DIR = self.orig["bot_client.DATA_DIR"]
        bot_client.INBOX_DIR = self.orig["bot_client.INBOX_DIR"]
        bot_client.UPLOADED_DIR = self.orig["bot_client.UPLOADED_DIR"]
        bot_client.HEAVY_DIR = self.orig["bot_client.HEAVY_DIR"]
        bot_client.THUMBS_DIR = self.orig["bot_client.THUMBS_DIR"]
        bot_client.VIDEO_CACHE_DIR = self.orig["bot_client.VIDEO_CACHE_DIR"]
        bot_client.OLD_DB_DIR = self.orig["bot_client.OLD_DB_DIR"]
        bot_client.LOG_PATH = self.orig["bot_client.LOG_PATH"]
        server.INBOX_DIR = self.orig["server.INBOX_DIR"]
        server.UPLOADED_DIR = self.orig["server.UPLOADED_DIR"]
        server.HEAVY_DIR = self.orig["server.HEAVY_DIR"]
        server.THUMBS_DIR = self.orig["server.THUMBS_DIR"]
        server.VIDEO_CACHE_DIR = self.orig["server.VIDEO_CACHE_DIR"]
        server.OLD_DB_DIR = self.orig["server.OLD_DB_DIR"]
        server.TMP_UPLOADS_DIR = self.orig["server.TMP_UPLOADS_DIR"]
        self.tmp.cleanup()

    def _connect_default_bot(self) -> Dict[str, Any]:
        self.fake_tg.updates_by_bot[111111].append(
            {
                "update_id": 1001,
                "message": {
                    "message_id": 1,
                    "chat": {"id": self.chat1, "type": "supergroup", "title": "My SmartCloud"},
                    "text": "Привет",
                },
            }
        )
        return asyncio.run(self.bm.connect_bot(self.token1))

    def _write_aged_file(self, path: Path, content: bytes, age_sec: float = 10.0) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        old_t = time.time() - age_sec
        os.utime(path, (old_t, old_t))
        return path


class TestChaosLifecycle(ChaosE2ETestBase):
    """1. Reinstall, 24h empty getUpdates, channels/kicked filter, backup restore, bot switch, group switch."""

    def test_reinstall_empty_updates_then_connect_and_no_duplicate_topics(self) -> None:
        # 1) Empty getUpdates (24h expired) -> clear error telling user to send a message in the group
        with self.assertRaises(RuntimeError) as ctx:
            asyncio.run(self.bm.connect_bot(self.token1))
        self.assertIn("в чат вашей группы", str(ctx.exception))
        self.assertIn("24 часа", str(ctx.exception))

        # 2) Noise updates: Telegram channel + kicked supergroup + valid forum supergroup
        self.fake_tg.updates_by_bot[111111] = [
            {
                "update_id": 500,
                "message": {"message_id": 1, "chat": {"id": self.chat1, "type": "supergroup", "title": "My SmartCloud"}, "text": "Привет"},
            },
            {
                "update_id": 501,
                "my_chat_member": {
                    "chat": {"id": -1004004004004, "type": "supergroup", "title": "Kicked Forum"},
                    "new_chat_member": {"status": "kicked"},
                },
            },
            {
                "update_id": 502,
                "channel_post": {"message_id": 2, "chat": {"id": -1003003003003, "type": "channel", "title": "News Channel"}},
            },
        ]
        res = asyncio.run(self.bm.connect_bot(self.token1))
        self.assertTrue(res["ok"])
        self.assertEqual(res["chat_id"], self.chat1)
        # Must NOT pre-create any topics on connect
        create_calls = [c for c in self.fake_tg.calls if c[1] == "createForumTopic"]
        self.assertEqual(len(create_calls), 0)
        # db_meta records bot_id and bot_chat_id
        self.assertEqual(db.get_db_meta("bot_id"), "111111")
        self.assertEqual(db.get_db_meta("bot_chat_id"), str(self.chat1))

    def test_bot_switch_resets_last_update_id_and_handles_wrong_file_id(self) -> None:
        self._connect_default_bot()
        config.update_config({"last_update_id": 999999})
        # Upload one photo with Bot 1
        img_p = self._write_aged_file(config.INBOX_DIR / "IMG_20250601_001.jpg", _make_jpeg_bytes())
        up = asyncio.run(self.bm.upload_single_file(img_p, move_after=True))
        self.assertEqual(up["status"], "uploaded")
        item_id = up["item_id"]

        # Switch to Bot 2 on the SAME group -> first asks for confirmation
        self.fake_tg.updates_by_bot[222222] = [
            {
                "update_id": 42,
                "message": {"message_id": 2, "chat": {"id": self.chat1, "type": "supergroup", "title": "My SmartCloud"}, "text": "Hi"},
            }
        ]
        conf = asyncio.run(self.bm.connect_bot(self.token2))
        self.assertTrue(conf["needs_confirmation"])
        self.assertTrue(conf["different_bot"])

        # Force switch to Bot 2 -> last_update_id MUST reset from 999999 down to 42 (P0-11)!
        res2 = asyncio.run(self.bm.connect_bot(self.token2, force_new_bot=True))
        self.assertTrue(res2["ok"])
        self.assertEqual(config.load_config()["last_update_id"], 42)

        # Downloading old Bot 1 item via Bot 2 -> HTTP 413 with clickable telegram_url (NOT HTTP 500!)
        client = TestClient(server.app)
        resp = client.get(f"/api/items/{item_id}/download")
        self.assertEqual(resp.status_code, 413)
        body = resp.json()
        self.assertIn("telegram_url", body)
        self.assertTrue(str(body["telegram_url"]).startswith("https://t.me/c/1001001001/"))

        # Logout resets last_update_id to 0
        asyncio.run(self.bm.logout())
        self.assertEqual(config.load_config()["last_update_id"], 0)


class TestChaosUploadsAndConcurrency(ChaosE2ETestBase):
    """2. Parallel workers dedup, same-second collisions, web upload sanitization, 429, 413, TOPIC_CLOSED, cleanup race."""

    def test_parallel_workers_dedup_and_same_second_filename_collision(self) -> None:
        self._connect_default_bot()
        # Same exact photo in 3 subfolders -> in-flight SHA-256 dedup must upload ONCE (P0-12)
        same_bytes = _make_jpeg_bytes((10, 200, 30))
        self._write_aged_file(config.INBOX_DIR / "subA" / "DUP.JPG", same_bytes)
        self._write_aged_file(config.INBOX_DIR / "subB" / "DUP.JPG", same_bytes)
        self._write_aged_file(config.INBOX_DIR / "subC" / "DUP.JPG", same_bytes)

        # Two DIFFERENT photos both named IMG_0001.JPG in different subfolders -> both uploaded AND preserved uniquely in uploaded/ (P1-2)
        self._write_aged_file(config.INBOX_DIR / "cam1" / "IMG_0001.JPG", _make_jpeg_bytes((255, 0, 0)))
        self._write_aged_file(config.INBOX_DIR / "cam2" / "IMG_0001.JPG", _make_jpeg_bytes((0, 0, 255)))

        asyncio.run(self.bm.process_inbox_background())
        self.assertEqual(self.bm.upload_state["done"], 3)
        self.assertEqual(self.bm.upload_state["skipped"], 2)
        self.assertEqual(db.get_stats()["total_items"], 3)

        # Both distinct IMG_0001.JPG originals must exist in uploaded/ (zero overwrite!)
        moved_imgs = [p for p in config.UPLOADED_DIR.rglob("*.JPG") if "IMG_0001" in p.name]
        self.assertEqual(len(moved_imgs), 2)

    def test_web_upload_sanitizes_colon_and_rejects_aae_txt_zero_byte(self) -> None:
        self._connect_default_bot()
        client = TestClient(server.app)

        # GET /api/ping works fast; GET /api/status must NOT delete .AAE files (P1-3)
        aae_file = self._write_aged_file(config.INBOX_DIR / "IMG_1234.AAE", b"<plist></plist>", age_sec=30.0)
        self.assertEqual(client.get("/api/ping").json()["app_name"], "TG SmartCloud")
        st = client.get("/api/status")
        self.assertEqual(st.status_code, 200)
        self.assertTrue(aae_file.exists(), "GET /api/status must NOT mutate .AAE files!")

        # Upload Photo 12:30.jpg + .AAE + .txt + 0-byte jpg
        jpg = _make_jpeg_bytes((200, 100, 50))
        files = [
            ("files", ("Photo 12:30.jpg", jpg, "image/jpeg")),
            ("files", ("IMG_99.AAE", b"<plist/>", "application/octet-stream")),
            ("files", ("notes.txt", b"hello", "text/plain")),
            ("files", ("empty.jpg", b"", "image/jpeg")),
        ]
        resp = client.post("/api/upload/files", files=files)
        self.assertEqual(resp.status_code, 200)
        results = resp.json()["results"]
        self.assertEqual(results[0]["status"], "uploaded")
        self.assertEqual(results[0]["filename"], "Photo 12_30.jpg")
        self.assertEqual(results[1]["status"], "skipped")
        self.assertEqual(results[1]["reason"], "unsupported")
        self.assertEqual(results[2]["status"], "skipped")
        self.assertEqual(results[3]["status"], "error")

    def test_429_413_topic_closed_missing_thread_and_cleanup_race(self) -> None:
        self._connect_default_bot()
        # 1) Simulate 429 RETRY_AFTER once, then TOPIC_CLOSED -> auto reopenForumTopic -> success!
        send_attempt = {"n": 0}
        reopened_flag = {"called": False}

        def _send_doc_hook(token: str, params: Dict[str, Any], req: httpx.Request) -> Optional[httpx.Response]:
            send_attempt["n"] += 1
            if send_attempt["n"] == 1:
                return httpx.Response(429, json={"ok": False, "description": "Too Many Requests", "parameters": {"retry_after": 0}})
            if send_attempt["n"] == 2:
                return httpx.Response(400, json={"ok": False, "description": "Bad Request: TOPIC_CLOSED"})
            return None

        def _reopen_hook(token: str, params: Dict[str, Any], req: httpx.Request) -> Optional[httpx.Response]:
            reopened_flag["called"] = True
            return None

        self.fake_tg.hooks["sendDocument"] = _send_doc_hook
        self.fake_tg.hooks["reopenForumTopic"] = _reopen_hook
        # Avoid 2s flood sleep in test
        orig_record_flood = self.bm._record_flood
        self.bm._record_flood = lambda sec: setattr(self.bm, "flood_until", time.monotonic() + 0.01)
        try:
            p1 = self._write_aged_file(config.INBOX_DIR / "IMG_20250701_1.jpg", _make_jpeg_bytes((11, 22, 33)))
            r1 = asyncio.run(self.bm.upload_single_file(p1, move_after=True))
            self.assertEqual(r1["status"], "uploaded")
            self.assertTrue(reopened_flag["called"])
            self.assertEqual(list((config.HEAVY_DIR / "errors").glob("*")) if (config.HEAVY_DIR / "errors").exists() else [], [])
        finally:
            self.bm._record_flood = orig_record_flood
            self.fake_tg.hooks.clear()

        # 2) HTTP 413 must NOT retry 5 times; moves straight to heavy_files/
        calls_413 = {"n": 0}

        def _hook_413(token: str, params: Dict[str, Any], req: httpx.Request) -> Optional[httpx.Response]:
            calls_413["n"] += 1
            return httpx.Response(413, text="Request Entity Too Large")

        self.fake_tg.hooks["sendDocument"] = _hook_413
        p2 = self._write_aged_file(config.INBOX_DIR / "BIG_413.jpg", _make_jpeg_bytes((44, 55, 66)))
        r2 = asyncio.run(self.bm.upload_single_file(p2, move_after=True))
        self.assertEqual(r2["status"], "heavy_file")
        self.assertEqual(calls_413["n"], 1)
        self.assertTrue((config.HEAVY_DIR / "BIG_413.jpg").exists())
        self.fake_tg.hooks.clear()

        # 3) Chat permission error must NOT quarantine file into heavy_files/errors/
        self.fake_tg.hooks["sendDocument"] = lambda t, p, r: httpx.Response(403, json={"ok": False, "description": "Forbidden: not enough rights"})
        p3 = self._write_aged_file(config.INBOX_DIR / "PERM_ERR.jpg", _make_jpeg_bytes((77, 88, 99)))
        with self.assertRaises(RuntimeError):
            asyncio.run(self.bm.upload_single_file(p3, move_after=True))
        self.assertTrue(p3.exists(), "Healthy file must stay in inbox/ on permission error!")
        self.fake_tg.hooks.clear()

        # 4) Deleted topic in Telegram -> auto recreate & succeed
        topics_before = db.get_topics_with_counts()
        old_tid = topics_before[0]["topic_id"]
        self.fake_tg.topics[(self.chat1, old_tid)]["deleted"] = True
        p4 = self._write_aged_file(config.INBOX_DIR / "IMG_20250701_2.jpg", _make_jpeg_bytes((12, 34, 56)))
        r4 = asyncio.run(self.bm.upload_single_file(p4, move_after=True))
        self.assertEqual(r4["status"], "uploaded")

        # 5) Race: cleanup_empty_month_topics() during active upload must NOT delete newly created empty month topic!
        db.upsert_topic(777, "2024 — Январь", kind="month", year=2024, month=1)
        self.fake_tg.topics[(self.chat1, 777)] = {"title": "2024 — Январь", "closed": False, "deleted": False}
        self.bm._active_uploads = 1
        removed_during_upload = asyncio.run(self.bm.cleanup_empty_month_topics())
        self.bm._active_uploads = 0
        self.assertEqual(removed_during_upload, 0)
        self.assertIsNotNone(db.find_topic_by_title("2024 — Январь"))

        # 6) If deleteForumTopic fails with network error, DB topic record must NOT be deleted!
        self.fake_tg.network_down = True
        removed_on_net_err = asyncio.run(self.bm.cleanup_empty_month_topics())
        self.fake_tg.network_down = False
        self.assertEqual(removed_on_net_err, 0)
        self.assertIsNotNone(db.find_topic_by_title("2024 — Январь"))

    def test_inbox_keep_and_delete_after_without_move(self) -> None:
        self._connect_default_bot()
        config.update_config({"move_after_upload": False, "delete_after_upload": False})
        p1 = self._write_aged_file(config.INBOX_DIR / "KEEP_IN_INBOX.jpg", _make_jpeg_bytes((15, 25, 35)))
        asyncio.run(self.bm.process_inbox_background())
        self.assertTrue(p1.exists())

        # Now test move_after_upload=False + delete_after_upload=True -> source MUST be deleted!
        config.update_config({"move_after_upload": False, "delete_after_upload": True})
        p2 = self._write_aged_file(config.INBOX_DIR / "DELETE_ME.jpg", _make_jpeg_bytes((90, 80, 70)))
        asyncio.run(self.bm.process_inbox_background())
        self.assertFalse(p2.exists(), "delete_after_upload=True must delete source even when move_after_upload=False")

    def test_external_folder_readonly_upload_and_zero_copy_heavy_queue(self) -> None:
        self._connect_default_bot()
        # Even if inbox config has move/delete enabled, external folder upload MUST stay strictly read-only!
        config.update_config({"move_after_upload": True, "delete_after_upload": True})

        ext_dir = self.root / "UserPhotos_External"
        nested_dir = ext_dir / "Trip"
        nested_dir.mkdir(parents=True, exist_ok=True)

        img1_bytes = _make_jpeg_bytes((120, 40, 200))
        img2_bytes = _make_jpeg_bytes((30, 180, 90))
        p_root = ext_dir / "IMG_0001.jpg"
        p_nested = nested_dir / "IMG_0002.jpg"
        p_aae = ext_dir / "IMG_0001.AAE"
        p_empty = ext_dir / "EMPTY_ZERO.jpg"
        p_heavy = ext_dir / "BIG_MOVIE.mp4"

        p_root.write_bytes(img1_bytes)
        p_nested.write_bytes(img2_bytes)
        p_aae.write_text("<plist>adjustments</plist>", encoding="utf-8")
        p_empty.write_bytes(b"")
        heavy_payload = b"FAKE_MP4_DATA_" * 4096  # ~57 KB, will exceed patched threshold below
        p_heavy.write_bytes(heavy_payload)

        orig_limit = bot_client.MAX_BOT_UPLOAD_BYTES
        orig_server_limit = server.MAX_BOT_UPLOAD_BYTES
        try:
            bot_client.MAX_BOT_UPLOAD_BYTES = 20_000
            server.MAX_BOT_UPLOAD_BYTES = 20_000

            # Verify /api/pick-folder summary helper counts supported media without modifying anything
            summary = server._scan_picked_folder_summary(ext_dir)
            self.assertTrue(summary["ok"])
            self.assertEqual(summary["name"], "UserPhotos_External")
            self.assertEqual(summary["count"], 4)  # 2 jpg + 1 empty jpg + 1 mp4 (.AAE excluded)
            self.assertEqual(summary["heavy_count"], 1)

            # Run strictly read-only upload from external folder
            asyncio.run(self.bm.process_folder_background(ext_dir))

            # 1) All user originals (including .AAE, 0-byte, and heavy video) remain untouched in place
            self.assertTrue(p_root.exists() and p_root.read_bytes() == img1_bytes)
            self.assertTrue(p_nested.exists() and p_nested.read_bytes() == img2_bytes)
            self.assertTrue(p_aae.exists() and "adjustments" in p_aae.read_text(encoding="utf-8"))
            self.assertTrue(p_empty.exists() and p_empty.stat().st_size == 0)
            self.assertTrue(p_heavy.exists() and p_heavy.read_bytes() == heavy_payload)
            self.assertFalse((config.UPLOADED_DIR / "_aae").exists(), ".AAE must never be moved in read-only mode")
            self.assertFalse((config.HEAVY_DIR / "errors").exists(), "0-byte file must not be moved in read-only mode")

            # 2) Both valid photos were uploaded into DB
            items, _ = db.list_items(limit=20)
            uploaded_names = {it["filename"] for it in items}
            self.assertIn("IMG_0001.jpg", uploaded_names)
            self.assertIn("IMG_0002.jpg", uploaded_names)

            # 3) Zero-copy guarantee: NOTHING is copied or linked into heavy_files/; queued directly in DB as external
            self.assertEqual(self.bm.scan_heavy_files(), [], "External heavy files must NEVER be copied/linked into heavy_files/")
            q_summary = self.bm.get_heavy_queue_summary()
            self.assertEqual(q_summary["total_count"], 1)
            self.assertEqual(q_summary["external_count"], 1)
            self.assertEqual(q_summary["heavy_dir_count"], 0)

            # 4) Re-running read-only upload deduplicates external heavy queue cleanly
            asyncio.run(self.bm.process_folder_background(ext_dir))
            self.assertEqual(self.bm.get_heavy_queue_summary()["total_count"], 1)

            # 5) Batch clipboard copy (56 files -> 1-50, then 51-56, then reset) + localhost guard + offline check
            for idx in range(55):
                extra = nested_dir / f"VID_{idx:03d}.mp4"
                extra.write_bytes(b"EXTRA_MP4_" * 3000)
                self.bm._register_external_heavy(
                    extra,
                    {
                        "filename": extra.name,
                        "file_size": extra.stat().st_size,
                        "media_type": "video",
                        "mime_type": "video/mp4",
                        "taken_at": datetime(2025, 6, 1, 12, 0, 0),
                        "is_screenshot": False,
                    },
                )
            self.assertEqual(self.bm.get_heavy_queue_summary()["total_count"], 56)

            copied_batches: List[List[Path]] = []
            orig_copy_fn = server._copy_files_to_clipboard_native
            server._copy_files_to_clipboard_native = lambda paths: copied_batches.append(list(paths))
            try:
                local_client = TestClient(server.app, client=("127.0.0.1", 50000))
                remote_client = TestClient(server.app, client=("192.168.1.55", 50000))

                # Remote phone client must be blocked from computer clipboard & clear-external
                self.assertEqual(remote_client.post("/api/heavy/copy-batch", json={}).status_code, 403)
                self.assertEqual(remote_client.post("/api/heavy/clear-external").status_code, 403)

                # Batch 1: 1..50
                r1 = local_client.post("/api/heavy/copy-batch", json={"reset": False})
                self.assertEqual(r1.status_code, 200, r1.text)
                j1 = r1.json()
                self.assertEqual(j1["copied_count"], 50)
                self.assertEqual(j1["batch_start"], 1)
                self.assertEqual(j1["batch_end"], 50)
                self.assertEqual(j1["heavy"]["next_batch_start"], 51)
                self.assertEqual(j1["heavy"]["next_batch_end"], 56)
                self.assertFalse(j1["heavy"]["all_copied"])

                # Batch 2 immediately without waiting: 51..56 (6 files)
                r2 = local_client.post("/api/heavy/copy-batch", json={"reset": False})
                self.assertEqual(r2.status_code, 200, r2.text)
                j2 = r2.json()
                self.assertEqual(j2["copied_count"], 6)
                self.assertEqual(j2["batch_start"], 51)
                self.assertEqual(j2["batch_end"], 56)
                self.assertTrue(j2["heavy"]["all_copied"])
                self.assertEqual(len(copied_batches), 2)
                self.assertEqual(len(copied_batches[0]), 50)
                self.assertEqual(len(copied_batches[1]), 6)

                # Clear external removes queue entries without deleting any user files on disk
                rc = local_client.post("/api/heavy/clear-external")
                self.assertEqual(rc.status_code, 200, rc.text)
                self.assertEqual(rc.json()["removed"], 56)
                self.assertEqual(self.bm.get_heavy_queue_summary()["total_count"], 0)
                self.assertTrue(p_heavy.exists() and p_heavy.read_bytes() == heavy_payload)

                # 6) Poller sorting an external heavy file MUST NEVER delete or move the external original (even with delete_after_upload=True)
                self.bm._register_external_heavy(
                    p_heavy,
                    {
                        "filename": p_heavy.name,
                        "file_size": len(heavy_payload),
                        "media_type": "video",
                        "mime_type": "video/mp4",
                        "taken_at": datetime(2025, 6, 1, 12, 0, 0),
                        "is_screenshot": False,
                    },
                )
                async def _run_ext_poller() -> None:
                    prep = await self.bm.prepare_heavy_inbox()
                    self.assertEqual(prep["count"], 1)
                    htid = int(prep["topic_id"])
                    self.fake_tg.updates_by_bot[111111].append(
                        {
                            "update_id": 99001,
                            "message": {
                                "message_id": 8801,
                                "chat": {"id": self.chat1, "type": "supergroup"},
                                "from": {"id": 999999},
                                "message_thread_id": htid,
                                "document": {
                                    "file_id": "doc_ext_heavy_1",
                                    "file_name": p_heavy.name,
                                    "file_size": len(heavy_payload),
                                },
                            },
                        }
                    )
                    if self.bm._heavy_task and not self.bm._heavy_task.done():
                        await asyncio.wait_for(self.bm._heavy_task, timeout=6.0)

                asyncio.run(_run_ext_poller())
                self.assertEqual(self.bm.get_heavy_queue_summary()["total_count"], 0)
                self.assertTrue(p_heavy.exists() and p_heavy.read_bytes() == heavy_payload, "External original MUST remain untouched after heavy poller finishes")

                # 7) Offline external drive guard: if external file disappears, /api/heavy/copy-batch returns clear 400
                ghost = ext_dir / "UNPLUGGED_DRIVE_VIDEO.mp4"
                ghost.write_bytes(heavy_payload)
                self.bm._register_external_heavy(
                    ghost,
                    {
                        "filename": ghost.name,
                        "file_size": len(heavy_payload),
                        "media_type": "video",
                        "mime_type": "video/mp4",
                        "taken_at": datetime(2025, 6, 1, 12, 0, 0),
                        "is_screenshot": False,
                    },
                )
                ghost.unlink()
                r_off = local_client.post("/api/heavy/copy-batch", json={"reset": False})
                self.assertEqual(r_off.status_code, 400)
                self.assertEqual(self.bm.get_heavy_queue_summary()["missing_count"], 1)
                db.clear_heavy_pending(source_mode="external")
            finally:
                server._copy_files_to_clipboard_native = orig_copy_fn
        finally:
            bot_client.MAX_BOT_UPLOAD_BYTES = orig_limit
            server.MAX_BOT_UPLOAD_BYTES = orig_server_limit


class TestChaosTrashBackupRestore(ChaosE2ETestBase):
    """3. Trash restore-vs-purge lock, network outage preservation, >48h editMessageMedia, WAL restore, crafted thumb_path, bot/chat mismatch."""

    def test_trash_network_outage_and_over_48h_edit_fallback_and_restore_lock(self) -> None:
        self._connect_default_bot()
        p1 = self._write_aged_file(config.INBOX_DIR / "T1.jpg", _make_jpeg_bytes((10, 20, 30)))
        p2 = self._write_aged_file(config.INBOX_DIR / "T2.jpg", _make_jpeg_bytes((40, 50, 60)))
        r1 = asyncio.run(self.bm.upload_single_file(p1, move_after=True))
        r2 = asyncio.run(self.bm.upload_single_file(p2, move_after=True))
        id1, mid1 = r1["item_id"], r1["msg_id"]
        id2, mid2 = r2["item_id"], r2["msg_id"]

        db.soft_delete_items([id1, id2])
        item1 = db.get_item_by_id(id1)
        thumb1 = config.THUMBS_DIR / item1["thumb_path"]
        self.assertTrue(thumb1.exists())

        # 1) Network outage during purge -> MUST keep items in DB and preserve local thumbnail!
        self.fake_tg.network_down = True
        res_net = asyncio.run(self.bm.purge_trash_items(item_ids=[id1]))
        self.fake_tg.network_down = False
        self.assertFalse(res_net["ok"])
        self.assertEqual(res_net["purged"], 0)
        self.assertEqual(len(res_net["failed_telegram"]), 1)
        self.assertIsNotNone(db.get_item_by_id(id1))
        self.assertTrue(thumb1.exists(), "Local thumbnail must NOT be deleted on network outage!")

        # 2) Mark item 1 as >48h old in both DB and Fake TG -> must trigger editMessageMedia fallback!
        old_utc = (datetime.now(timezone.utc) - timedelta(hours=72)).strftime("%Y-%m-%d %H:%M:%S")
        with db.get_conn() as conn:
            conn.execute("UPDATE items SET uploaded_at = ? WHERE id = ?", (old_utc, id1))
        self.fake_tg.messages[(self.chat1, mid1)]["older_than_48h"] = True

        res_48h = asyncio.run(self.bm.purge_trash_items(item_ids=[id1]))
        self.assertTrue(res_48h["ok"])
        self.assertEqual(res_48h["purged"], 1)
        self.assertEqual(res_48h["replaced_via_edit"], 1)
        self.assertTrue(self.fake_tg.messages[(self.chat1, mid1)]["edited"])
        self.assertIsNone(db.get_item_by_id(id1))

        # 3) Concurrent restore vs purge serialized under _trash_lock: restore wins if started first
        async def _race_restore_then_purge() -> Tuple[int, Dict[str, Any]]:
            restored = await self.bm.restore_trash_items([id2])
            purged = await self.bm.purge_trash_items(item_ids=[id2])
            return restored, purged

        restored_cnt, purged_res = asyncio.run(_race_restore_then_purge())
        self.assertEqual(restored_cnt, 1)
        self.assertEqual(purged_res["purged"], 0)
        self.assertIsNotNone(db.get_item_by_id(id2))
        self.assertIsNone(db.get_item_by_id(id2)["deleted_at"])

    def test_wal_restore_under_parallel_readers_crafted_thumb_reject_and_bot_mismatch_warning(self) -> None:
        self._connect_default_bot()
        p1 = self._write_aged_file(config.INBOX_DIR / "BKP.jpg", _make_jpeg_bytes((120, 80, 40)))
        asyncio.run(self.bm.upload_single_file(p1, move_after=True))

        # Create valid gzipped backup from a DIFFERENT bot_id/chat_id to test mismatch warning
        snap_path = self.root / "foreign_snap.db"
        db.backup_sqlite_to_file(snap_path)
        conn = sqlite3.connect(str(snap_path))
        conn.execute("INSERT OR REPLACE INTO db_meta (key, value) VALUES ('bot_id', '999999')")
        conn.execute("INSERT OR REPLACE INTO db_meta (key, value) VALUES ('bot_chat_id', '-1009999999999')")
        conn.commit()
        conn.close()

        gz_buf = io.BytesIO()
        with gzip.GzipFile(fileobj=gz_buf, mode="wb") as gz:
            gz.write(snap_path.read_bytes())
        gz_bytes = gz_buf.getvalue()

        # Crafted backup with path traversal thumb_path -> MUST be rejected (HTTP 400)!
        evil_path = self.root / "evil_snap.db"
        shutil.copy2(snap_path, evil_path)
        conn = sqlite3.connect(str(evil_path))
        conn.execute("UPDATE items SET thumb_path = '../../etc/passwd'")
        conn.commit()
        conn.close()

        client = TestClient(server.app)
        bad_resp = client.post("/api/backup/restore", files={"file": ("evil.db", evil_path.read_bytes(), "application/octet-stream")})
        self.assertEqual(bad_resp.status_code, 400)
        self.assertIn("thumb_path", bad_resp.json()["detail"])

        # Restore valid foreign backup WHILE parallel reader threads hammer /api/status!
        stop_evt = threading.Event()
        reader_errors: List[Exception] = []

        def _reader() -> None:
            while not stop_evt.is_set():
                try:
                    db.get_stats()
                except Exception as e:
                    reader_errors.append(e)
                time.sleep(0.005)

        threads = [threading.Thread(target=_reader, daemon=True) for _ in range(3)]
        for t in threads:
            t.start()
        try:
            ok_resp = client.post(
                "/api/backup/restore",
                files={"file": ("tg_cloud_backup_2026-12-12_18-30.db.gz", gz_bytes, "application/gzip")},
            )
        finally:
            stop_evt.set()
            for t in threads:
                t.join(timeout=2.0)

        self.assertEqual(ok_resp.status_code, 200)
        body = ok_resp.json()
        self.assertTrue(body["ok"])
        self.assertTrue(body["chat_mismatch"])
        self.assertTrue(body["bot_mismatch"])
        self.assertIsNotNone(body["warning"])
        self.assertEqual(reader_errors, [], f"Parallel DB readers failed during WAL restore: {reader_errors}")


class TestChaosStreamingSearchLiveAndMedia(ChaosE2ETestBase):
    """4. Concurrent Safari Range streaming + CancelledError cleanup, Cyrillic search, Live Photo strict 1-to-1, media/OCR/similarity."""

    def test_concurrent_safari_range_streaming_and_cancelled_tmp_cleanup(self) -> None:
        self._connect_default_bot()
        fake_mp4 = b"0000ftypmp42" + (b"ABCDEFGH" * 2048)
        db.upsert_topic(50, "2026 — Июнь", kind="month", year=2026, month=6)
        item_id = db.upsert_item(
            {
                "msg_id": 8801,
                "topic_id": 50,
                "filename": "clip.mp4",
                "media_type": "video",
                "mime_type": "video/mp4",
                "file_size": len(fake_mp4),
                "taken_at": "2026-06-01T10:00:00",
                "bot_file_id": "vid_fid_1",
            }
        )
        self.fake_tg.files_by_id["vid_fid_1"] = {"bot_id": 111111, "file_path": "videos/clip.mp4", "file_size": len(fake_mp4)}
        self.fake_tg.files_by_path["videos/clip.mp4"] = fake_mp4
        self.fake_tg.download_delay_sec = 0.05

        # Fire 5 concurrent Range requests through ASGI transport
        async def _fire_5_ranges() -> List[httpx.Response]:
            transport = httpx.ASGITransport(app=server.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as ac:
                tasks = [
                    ac.get(f"/api/items/{item_id}/stream", headers={"Range": f"bytes={i * 100}-{i * 100 + 99}"})
                    for i in range(5)
                ]
                return await asyncio.gather(*tasks)

        responses = asyncio.run(_fire_5_ranges())
        for i, r in enumerate(responses):
            self.assertEqual(r.status_code, 206)
            self.assertEqual(r.content, fake_mp4[i * 100 : i * 100 + 100])

        # Must have downloaded from Telegram ONCE thanks to per-msg_id lock!
        self.assertEqual(self.fake_tg.download_count_by_path.get("videos/clip.mp4"), 1)
        self.assertEqual((config.VIDEO_CACHE_DIR / "8801.mp4").read_bytes(), fake_mp4)
        self.assertEqual(list(config.VIDEO_CACHE_DIR.glob(".tmp_*")), [])

        # CancelledError during download must clean up .tmp_* completely
        (config.VIDEO_CACHE_DIR / "8801.mp4").unlink()
        orig_stream = self.bm.stream_from_url

        async def _cancelling_stream(_url: str):
            yield b"partial"
            raise asyncio.CancelledError()

        self.bm.stream_from_url = _cancelling_stream  # type: ignore[assignment]
        try:
            with self.assertRaises(asyncio.CancelledError):
                asyncio.run(server.api_stream_video(item_id))
        finally:
            self.bm.stream_from_url = orig_stream
        self.assertEqual(list(config.VIDEO_CACHE_DIR.glob(".tmp_*")), [])

    def test_lazy_thumb_does_not_poison_with_320px_on_retry_after(self) -> None:
        self._connect_default_bot()
        db.upsert_topic(51, "2026 — Июль", kind="month", year=2026, month=7)
        db.upsert_item(
            {
                "msg_id": 8901,
                "topic_id": 51,
                "filename": "CRISP.JPG",
                "media_type": "photo",
                "file_size": 500_000,
                "taken_at": "2026-07-01T12:00:00",
                "thumb_path": "crisp_test.jpg",
                "bot_file_id": "orig_photo_fid",
                "thumb_file_id": "blurry_320_fid",
            }
        )
        self.fake_tg.files_by_id["blurry_320_fid"] = {"bot_id": 111111, "file_path": "thumbs/blurry.jpg", "file_size": 500}
        self.fake_tg.files_by_path["thumbs/blurry.jpg"] = _make_jpeg_bytes((1, 2, 3), (32, 32))
        self.fake_tg.hooks["getFile"] = lambda t, p, r: (
            httpx.Response(429, json={"ok": False, "description": "Flood wait", "parameters": {"retry_after": 1}})
            if p.get("file_id") == "orig_photo_fid"
            else None
        )
        res = asyncio.run(self.bm.ensure_thumbnail_on_disk("crisp_test.jpg"))
        self.assertIsNone(res)
        self.assertFalse((config.THUMBS_DIR / "crisp_test.jpg").exists(), "Must NOT poison disk cache with blurry 320px on RETRY_AFTER!")

    def test_cyrillic_case_insensitive_search_wildcard_escape_and_live_photo_strict(self) -> None:
        db.upsert_topic(60, "2025 — Январь", kind="month", year=2025, month=1)
        p_id = db.upsert_item(
            {
                "msg_id": 9001,
                "topic_id": 60,
                "filename": "IMG_1.HEIC",
                "media_type": "photo",
                "file_size": 2_000_000,
                "taken_at": "2025-01-10T14:00:00",
                "tags": "#Отпуск",
            }
        )
        db.set_item_ocr_text(p_id, "КАССОВЫЙ ЧЕК №42")
        db.upsert_item(
            {
                "msg_id": 9002,
                "topic_id": 60,
                "filename": "IMGX1.JPG",
                "media_type": "photo",
                "file_size": 1_000_000,
                "taken_at": "2025-01-10T14:00:02",
            }
        )
        # Same stem .MOV (valid Live companion) + same stem .MP4 (must NOT be paired!) + 2nd photo with same stem (must NOT share 1 video!)
        db.upsert_item(
            {
                "msg_id": 9003,
                "topic_id": 60,
                "filename": "IMG_1.MOV",
                "media_type": "video",
                "file_size": 2_500_000,
                "duration": 2.3,
                "taken_at": "2025-01-10T14:00:01",
            }
        )
        db.upsert_item(
            {
                "msg_id": 9004,
                "topic_id": 60,
                "filename": "IMG_1.MP4",
                "media_type": "video",
                "file_size": 3_000_000,
                "duration": 3.0,
                "taken_at": "2025-01-10T14:00:01",
            }
        )
        p2_id = db.upsert_item(
            {
                "msg_id": 9005,
                "topic_id": 60,
                "filename": "IMG_1.JPG",
                "media_type": "photo",
                "file_size": 1_800_000,
                "taken_at": "2025-01-10T14:00:02",
            }
        )

        paired = db.pair_live_photos()
        self.assertEqual(paired, 1)
        self.assertIsNotNone(db.get_item_by_id(p_id)["live_video_id"])
        self.assertIsNone(db.get_item_by_id(p2_id)["live_video_id"], "Two photos must NEVER share one live_video_id!")

        # Videos tab MUST hide paired Live Photo .MOV companion (only IMG_1.MP4 should show, matching stats.total_videos == 1)
        vids, vtotal = db.list_items(media_type="video")
        self.assertEqual(vtotal, 1)
        self.assertEqual(vids[0]["filename"], "IMG_1.MP4")
        self.assertEqual(db.get_stats()["total_videos"], 1)

        # Cyrillic case-insensitive search (P1-1)
        items_jan, total_jan = db.list_items(search="январь")
        self.assertGreaterEqual(total_jan, 3)
        items_tag, total_tag = db.list_items(search="отпуск")
        self.assertEqual([i["id"] for i in items_tag], [p_id])
        items_ocr, total_ocr = db.list_items(search="чек")
        self.assertEqual([i["id"] for i in items_ocr], [p_id])

        # Underscore wildcard escape: IMG_1 must NOT match IMGX1!
        items_esc, _ = db.list_items(search="IMG_1")
        self.assertNotIn("IMGX1.JPG", [i["filename"] for i in items_esc])

    def test_media_edge_cases_ocr_null_preservation_and_similarity_no_starvation(self) -> None:
        # Invalid EXIF dates rejected
        self.assertIsNone(media._parse_video_datetime("1904-01-01T00:00:00Z"))
        self.assertIsNone(media._parse_video_datetime("2099-05-01T10:00:00Z"))
        # Null Island filtered
        self.assertEqual(media._clean_gps(0.0, 0.0), (None, None))

        # 16-bit grayscale PNG + PA PNG thumbnail rendering
        p16 = self.root / "gray16.png"
        Image.new("I;16", (64, 64), 32000).save(p16)
        out16 = media._render_jpeg(p16, self.root / "gray16_out.jpg", 256, 82)
        self.assertIsNotNone(out16)

        # Embedded RAW JPEG with nested EXIF FF D9 must not truncate preview
        inner_thumb = _make_jpeg_bytes((255, 0, 0), (16, 16))
        main_jpg = _make_jpeg_bytes((0, 200, 100), (320, 240))
        # Inject an APP1 segment containing inner_thumb right after SOI (FF D8) of main_jpg
        app1_body = b"Exif\x00\x00" + inner_thumb
        app1_seg = b"\xff\xe1" + (len(app1_body) + 2).to_bytes(2, "big") + app1_body
        # Pad raw file so JPEG chunk > 8KB
        pad_seg = b"\xff\xfe" + (9000 + 2).to_bytes(2, "big") + (b"X" * 9000)
        crafted_raw = b"RAWHEADER" + main_jpg[:2] + app1_seg + pad_seg + main_jpg[2:] + b"RAWFOOTER"
        raw_path = self.root / "sample.dng"
        raw_path.write_bytes(crafted_raw)
        raw_thumb = media._extract_embedded_raw_jpeg(raw_path, self.root / "raw_out.jpg", 512, 82)
        self.assertIsNotNone(raw_thumb)
        with Image.open(raw_thumb) as im:
            self.assertEqual(im.size, (320, 240))

        # Similarity ensure_dhashes_sync must not starve behind missing thumb files
        db.upsert_topic(70, "2025 — Май", kind="month", year=2025, month=5)
        for i in range(5):
            db.upsert_item(
                {
                    "msg_id": 9500 + i,
                    "topic_id": 70,
                    "filename": f"MISSING_{i}.JPG",
                    "media_type": "photo",
                    "taken_at": f"2025-05-10T10:00:0{i}",
                    "thumb_path": f"missing_{i}.jpg",
                }
            )
        real_thumb = config.THUMBS_DIR / "exists_real.jpg"
        real_thumb.write_bytes(_make_jpeg_bytes((10, 20, 30), (64, 64)))
        real_id = db.upsert_item(
            {
                "msg_id": 9600,
                "topic_id": 70,
                "filename": "REAL.JPG",
                "media_type": "photo",
                "taken_at": "2025-05-01T10:00:00",
                "thumb_path": "exists_real.jpg",
            }
        )
        computed = similarity.ensure_dhashes_sync(limit_missing=1)
        self.assertEqual(computed, 1)
        self.assertIsNotNone(db.get_item_by_id(real_id)["dhash"])


class TestChaosHeavySecurityAndPackaging(ChaosE2ETestBase):
    """5. heavy_files strict size match & deleted topic recovery, CSRF, localhost-only admin, token redaction, launchers & web audit."""

    def test_heavy_strict_size_match_and_deleted_heavy_topic_recovery(self) -> None:
        self._connect_default_bot()
        # 1) Strict size match: 300 MB pending file must NOT match a 15 MB incoming document with the same name!
        db.upsert_heavy_pending(
            {
                "local_path": str(config.HEAVY_DIR / "VID_BIG.MOV"),
                "filename": "VID_BIG.MOV",
                "norm_name": "vid_big.mov",
                "file_size": 300_000_000,
                "media_type": "video",
                "taken_at": "2025-08-01T12:00:00",
            }
        )
        self.assertIsNone(db.match_heavy_pending("vid_big.mov", 15_000_000))
        self.assertIsNotNone(db.match_heavy_pending("vid_big.mov", 300_000_000))

        # 2) prepare_heavy_inbox() recovers if stored heavy_inbox topic was deleted in Telegram!
        db.upsert_topic(888, bot_client.HEAVY_TOPIC_TITLE, kind="heavy_inbox")
        self.fake_tg.topics[(self.chat1, 888)] = {"title": bot_client.HEAVY_TOPIC_TITLE, "closed": False, "deleted": True}
        self._write_aged_file(config.HEAVY_DIR / "BIG_PANORAMA.JPG", _make_jpeg_bytes((20, 30, 40)))

        async def _run_prepare_and_stop() -> Dict[str, Any]:
            r = await self.bm.prepare_heavy_inbox()
            await self.bm.stop_heavy_poller()
            return r

        res = asyncio.run(_run_prepare_and_stop())
        self.assertTrue(res["ok"])
        self.assertNotEqual(res["topic_id"], 888, "Deleted heavy_inbox topic must be recreated with a fresh topic_id!")

    def test_csrf_localhost_guard_thumb_traversal_and_token_redaction(self) -> None:
        self._connect_default_bot()
        client = TestClient(server.app)

        # 1) CSRF blocks foreign Origin and cross-site Sec-Fetch-Site
        r_origin = client.post("/api/sync", headers={"Origin": "https://evil.example", "Host": "localhost:8765"})
        self.assertEqual(r_origin.status_code, 403)
        r_fetch = client.post("/api/sync", headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(r_fetch.status_code, 403)
        # Same-origin succeeds
        r_ok = client.post("/api/sync", headers={"Origin": "http://localhost:8765", "Host": "localhost:8765", "Sec-Fetch-Site": "same-origin"})
        self.assertEqual(r_ok.status_code, 200)

        # 2) Non-local LAN client blocked on admin endpoints (P0-14)
        remote_client = TestClient(server.app, client=("192.168.1.55", 54321))
        self.assertEqual(remote_client.post("/api/auth/logout").status_code, 403)
        self.assertEqual(remote_client.post("/api/trash/purge", json={"ids": None}).status_code, 403)
        self.assertEqual(remote_client.post("/api/pick-folder").status_code, 403)
        self.assertEqual(remote_client.post("/api/folder/upload", json={"folder_path": str(self.root)}).status_code, 403)
        self.assertEqual(
            remote_client.post("/api/backup/restore", files={"file": ("b.db", b"123", "application/octet-stream")}).status_code,
            403,
        )

        # 3) Path traversal / ".." on /api/thumbs must NOT return HTTP 500
        self.assertIn(client.get("/api/thumbs/..").status_code, (400, 404))
        self.assertIn(client.get("/api/thumbs/%2e%2e").status_code, (400, 404))

        # 4) bot_token NEVER leaks in HTTP 500 detail or upload.log
        db.upsert_topic(90, "2026 — Август", kind="month", year=2026, month=8)
        item_id = db.upsert_item(
            {
                "msg_id": 9991,
                "topic_id": 90,
                "filename": "secret.mp4",
                "media_type": "video",
                "file_size": 1000,
                "taken_at": "2026-08-01T12:00:00",
                "bot_file_id": "secret_fid",
            }
        )
        self.fake_tg.files_by_id["secret_fid"] = {"bot_id": 111111, "file_path": "docs/fail.mp4", "file_size": 1000}
        self.fake_tg.hooks["file_download"] = lambda t, p, r: httpx.Response(500, text=f"upstream fail for {r.url}")
        resp_500 = client.get(f"/api/items/{item_id}/stream")
        self.assertEqual(resp_500.status_code, 500)
        self.assertNotIn(self.token1, resp_500.text)

        bot_client._log_event(f"Error calling https://api.telegram.org/bot{self.token1}/getFile")
        log_text = bot_client.LOG_PATH.read_text(encoding="utf-8")
        self.assertNotIn(self.token1, log_text)
        self.assertIn("bot<REDACTED>", log_text)

    def test_launchers_and_frontend_static_audit(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent

        # 1) index.html: #restoreBackupInput has NO accept= attribute (fixes iOS Safari!) and modals are cleanly split
        idx_html = (repo_root / "web" / "index.html").read_text(encoding="utf-8")
        m_input = re.search(r'<input[^>]+id="restoreBackupInput"[^>]*>', idx_html)
        self.assertIsNotNone(m_input)
        self.assertNotIn("accept=", m_input.group(0))
        for required_id in ("uploadModal", "backupModal", "pickFolderBtn", "startPickedFolderBtn", "pcUploadSection", "heavyBox"):
            self.assertIn(f'id="{required_id}"', idx_html)
        for removed_id in ("deleteAfterToggle", "autoWatchToggle", "uploadTagsInput", "macOcrBox", "stopOcrBtn"):
            self.assertNotIn(f'id="{removed_id}"', idx_html)
        self.assertIn('data-lang-btn="ru"', idx_html)
        self.assertIn('data-lang-btn="en"', idx_html)

        # 1b) Bilingual README switcher & i18n.js dictionary integrity (zero missing keys, zero Cyrillic in EN)
        readme_ru = (repo_root / "README.md").read_text(encoding="utf-8")
        readme_en = (repo_root / "README.en.md").read_text(encoding="utf-8")
        self.assertIn("README.en.md", readme_ru)
        self.assertIn("README.md", readme_en)

        node_audit = (
            "const fs = require('fs'), vm = require('vm');\n"
            "const code = fs.readFileSync('web/i18n.js', 'utf8');\n"
            "const html = fs.readFileSync('web/index.html', 'utf8');\n"
            "const ctx = { window: { navigator: { language: 'en-US' } }, document: { documentElement: {}, querySelectorAll: () => [] } };\n"
            "vm.runInNewContext(code, ctx);\n"
            "const { ru, en } = ctx.window.I18N.DICT;\n"
            "const nonPl = (obj) => Object.keys(obj).filter((k) => !k.startsWith('pl.'));\n"
            "const missingEn = nonPl(ru).filter((k) => !(k in en));\n"
            "const missingRu = nonPl(en).filter((k) => !(k in ru));\n"
            "const cyrEn = Object.entries(en).filter(([, v]) => /[А-Яа-яЁё]/.test(v)).map(([k]) => k);\n"
            "const htmlKeys = [...html.matchAll(/data-i18n(?:-(?:html|placeholder|title|aria))?=\"([^\"]+)\"/g)].map((m) => m[1]);\n"
            "const missingHtml = htmlKeys.filter((k) => !(k in ru) || !(k in en));\n"
            "if (missingEn.length || missingRu.length || cyrEn.length || missingHtml.length) {\n"
            "  console.error({ missingEn, missingRu, cyrEn, missingHtml });\n"
            "  process.exit(1);\n"
            "}\n"
        )
        node_proc = subprocess.run(["node", "-e", node_audit], cwd=str(repo_root), capture_output=True, text=True)
        self.assertEqual(node_proc.returncode, 0, node_proc.stderr)

        # 2) Start-Mac.command passes bash -n, uses /api/ping and -m pip --version
        start_sh = repo_root / "Start-Mac.command"
        proc = subprocess.run(["bash", "-n", str(start_sh)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        sh_text = start_sh.read_text(encoding="utf-8")
        self.assertIn("/api/ping", sh_text)
        self.assertIn("-m pip --version", sh_text)

        # 3) Start-Windows.bat has strict CRLF endings, avoids cmd /c quote-stripping in for /f, uses /api/ping & -m pip --version
        bat_bytes = (repo_root / "Start-Windows.bat").read_bytes()
        self.assertIn(b"\r\n", bat_bytes)
        self.assertNotIn(b"\n", bat_bytes.replace(b"\r\n", b""), "Start-Windows.bat must use CRLF on every line!")
        bat_text = bat_bytes.decode("utf-8")
        self.assertIn("/api/ping", bat_text)
        self.assertIn("-m pip --version", bat_text)
        self.assertNotIn("for /f \"delims=\" %%I in ('\".venv", bat_text)
        self.assertNotIn("timeout /t 2 /nobreak", bat_text)

    def test_language_switch_no_duplicate_month_topics_and_bilingual_search(self) -> None:
        self._connect_default_bot()
        client = TestClient(server.app)

        # Invalid language rejected
        self.assertEqual(client.post("/api/language", json={"language": "fr"}).status_code, 400)

        # 1) Start in RU -> create Dec 2025 topic
        self.assertEqual(client.post("/api/language", json={"language": "ru"}).status_code, 200)
        tid_ru = asyncio.run(self.bm.get_or_create_topic("2025 — Декабрь", kind="month", year=2025, month=12))
        db.upsert_item(
            {
                "msg_id": 8101,
                "topic_id": tid_ru,
                "filename": "WINTER_RU.jpg",
                "media_type": "photo",
                "file_size": 5000,
                "taken_at": "2025-12-15T10:00:00",
                "bot_file_id": "fid_ru",
            }
        )

        # 2) Switch to EN -> Dec 2025 MUST reuse the exact same topic_id (zero duplicate topics!)
        r_en = client.post("/api/language", json={"language": "en"})
        self.assertEqual(r_en.status_code, 200)
        self.assertEqual(r_en.json()["language"], "en")
        tid_en_same = asyncio.run(self.bm.get_or_create_topic("2025 — December", kind="month", year=2025, month=12))
        self.assertEqual(tid_en_same, tid_ru, "Switching RU->EN must reuse existing (year, month) Telegram topic")

        # 3) New month created in EN gets English title
        tid_jan_en = asyncio.run(self.bm.get_or_create_topic("2026 — January", kind="month", year=2026, month=1))
        db.upsert_item(
            {
                "msg_id": 8102,
                "topic_id": tid_jan_en,
                "filename": "NEWYEAR_EN.jpg",
                "media_type": "photo",
                "file_size": 5000,
                "taken_at": "2026-01-05T10:00:00",
                "bot_file_id": "fid_en",
            }
        )

        # 4) Bilingual month search works in BOTH directions regardless of Telegram topic title language!
        items_dec, _ = db.list_items(search="December")
        self.assertIn("WINTER_RU.jpg", {it["filename"] for it in items_dec})
        items_jan, _ = db.list_items(search="Январь")
        self.assertIn("NEWYEAR_EN.jpg", {it["filename"] for it in items_jan})

        # 5) Backend i18n dictionary integrity: RU/EN keys match 1:1 and EN has ZERO Cyrillic
        from backend import i18n as backend_i18n

        ru_keys = set(backend_i18n.STRINGS["ru"].keys())
        en_keys = set(backend_i18n.STRINGS["en"].keys())
        self.assertEqual(ru_keys, en_keys, "backend/i18n.py RU and EN keys must match 1:1")
        for k, v in backend_i18n.STRINGS["en"].items():
            self.assertIsNone(re.search(r"[А-Яа-яЁё]", v), f"Cyrillic leak in backend/i18n.py EN[{k}]: {v}")

        # 6) Per-request X-Lang: en header overrides saved RU config immediately (zero Cyrillic leaks in errors!)
        self.assertEqual(client.post("/api/language", json={"language": "ru"}).status_code, 200)
        r_empty_tok = client.post("/api/auth/bot-connect", json={"bot_token": ""}, headers={"X-Lang": "en"})
        self.assertEqual(r_empty_tok.status_code, 400)
        self.assertIsNone(re.search(r"[А-Яа-яЁё]", r_empty_tok.json()["detail"]), r_empty_tok.text)

        r_bad_folder = client.post("/api/folder/upload", json={"folder_path": ""}, headers={"X-Lang": "en"})
        self.assertEqual(r_bad_folder.status_code, 400)
        self.assertIsNone(re.search(r"[А-Яа-яЁё]", r_bad_folder.json()["detail"]), r_bad_folder.text)

        r_bad_album = client.post("/api/albums", json={"name": "   "}, headers={"X-Lang": "en"})
        self.assertEqual(r_bad_album.status_code, 400)
        self.assertIsNone(re.search(r"[А-Яа-яЁё]", r_bad_album.json()["detail"]), r_bad_album.text)

        remote_en = TestClient(server.app, client=("192.168.1.99", 54321))
        r_remote = remote_en.post("/api/pick-folder", headers={"X-Lang": "en"})
        self.assertEqual(r_remote.status_code, 403)
        self.assertIsNone(re.search(r"[А-Яа-яЁё]", r_remote.json()["detail"]), r_remote.text)


if __name__ == "__main__":
    unittest.main()
