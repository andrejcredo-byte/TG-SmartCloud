from __future__ import annotations

import asyncio
import gzip
import io
import json
import os
import re
import sqlite3
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from PIL import Image

from backend import bot_client, config, db, i18n, media, server
from tests.test_chaos_e2e import ChaosE2ETestBase, _make_jpeg_bytes

CYRILLIC_RE = re.compile(r"[А-Яа-яЁё]")

# Allowed technical/brand English words inside Russian UI/error strings
ALLOWED_EN_IN_RU = {
    "tg", "smartcloud", "telegram", "gallery", "botfather", "newbot", "live", "photo", "heic", "heif",
    "raw", "jpg", "jpeg", "png", "mov", "mp4", "hevc", "gps", "zip", "wi", "fi", "ip",
    "local", "mac", "macos", "windows", "iphone", "safari", "android", "chrome", "tailscale",
    "openstreetmap", "icloud", "onedrive", "dropbox", "inbox", "uploaded", "heavy_files", "errors",
    "backup", "data", "old_databases", "db", "gz", "http", "https", "mb", "kb", "gb", "ai",
    "apple", "vision", "ocr", "xcode", "command", "line", "tools", "general", "sqlite",
    "api", "localhost", "vpn", "bot", "csrf", "sec", "fetch", "site", "origin", "null",
    "pragma", "quick_check", "items", "topics", "thumb_path", "hd_thumb_path",
    "heavy_pending", "file_id", "tg_cloud_backup_", "ru", "en", "finder", "ctrl", "premium",
    "test_cloud_bot", "second_cloud_bot", "my", "second", "group", "private", "notopics",
    "noadmin", "norights", "chat", "img", "vid", "txt", "aae", "big", "heavy",
}


def _make_dated_jpeg(color: Tuple[int, int, int], exif_dt: str, size: Tuple[int, int] = (120, 90)) -> bytes:
    """Creates a valid JPEG with EXIF DateTimeOriginal so taken_at is deterministic."""
    img = Image.new("RGB", size, color)
    exif = img.getexif()
    exif[306] = exif_dt  # DateTime
    exif[36867] = exif_dt  # DateTimeOriginal
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85, exif=exif.tobytes())
    return buf.getvalue()


def _make_png_bytes(color: Tuple[int, int, int] = (30, 180, 90), size: Tuple[int, int] = (1170, 2532)) -> bytes:
    """Creates an iPhone-resolution PNG (auto-detected as screenshot)."""
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def _make_fake_mp4(size_bytes: int, tag: bytes = b"MP4") -> bytes:
    header = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + tag
    if size_bytes <= len(header):
        return header[:size_bytes]
    return header + (b"\x01" * (size_bytes - len(header)))


def _set_mtime(path: Path, y: int, m: int, d: int, hh: int = 12, mm: int = 0, ss: int = 0) -> None:
    ts = time.mktime((y, m, d, hh, mm, ss, 0, 0, -1))
    os.utime(path, (ts, ts))


def _assert_no_cyrillic(tc: unittest.TestCase, text: str, context: str = "") -> None:
    m = CYRILLIC_RE.search(text or "")
    tc.assertIsNone(m, f"Unexpected Cyrillic in EN ({context}): {text!r}")


def _assert_no_unexpected_english_in_ru(tc: unittest.TestCase, text: str, context: str = "") -> None:
    # Must actually contain Russian text
    tc.assertIsNotNone(CYRILLIC_RE.search(text or ""), f"Expected Russian text ({context}): {text!r}")
    # Strip filenames / @usernames / URLs before checking English tokens
    cleaned = re.sub(r"https?://\S+", " ", text or "")
    cleaned = re.sub(r"@[A-Za-z0-9_]+", " ", cleaned)
    cleaned = re.sub(r"\b[A-Za-z0-9_.-]+\.(?:jpg|jpeg|png|mov|mp4|heic|txt|aae|db|gz)\b", " ", cleaned, flags=re.I)
    words = re.findall(r"[A-Za-z_]{3,}", cleaned)
    bad = [w for w in words if w.lower() not in ALLOWED_EN_IN_RU]
    tc.assertEqual(bad, [], f"Unexpected untranslated English words in RU ({context}): {bad} in {text!r}")


def _collect_strings(obj: Any, prefix: str = "") -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []
    if isinstance(obj, str):
        out.append((prefix, obj))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            out.extend(_collect_strings(v, f"{prefix}.{k}" if prefix else str(k)))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out.extend(_collect_strings(v, f"{prefix}[{i}]"))
    return out


class TestI18nErrorMatrixAndAudit(ChaosE2ETestBase):
    """Exhaustive RU/EN error-leak audit (including X-Lang before config.json) + frontend plurals/dates."""

    def setUp(self) -> None:
        super().setUp()
        self.bm.upload_state["status_text"] = ""
        self.bm.upload_state["last_error"] = ""
        self.bm.heavy_state["status_text"] = ""
        self.bm.heavy_state["last_event"] = ""
        self.bm.heavy_state["topic_title"] = ""

    def _run_heavy_single_match(self, client: TestClient, headers: Dict[str, str], filename: str, file_size: int) -> List[str]:
        """Runs heavy_files prepare + poller until 1 file is matched and sorted; returns bot replies in heavy topic."""
        prep = client.post("/api/heavy/prepare", headers=headers)
        self.assertEqual(prep.status_code, 200, prep.text)
        heavy_tid = int(prep.json()["topic_id"])

        async def _drive() -> None:
            # 1) Simulate compressed send (video without document) -> bot warns
            # 2) Simulate unmatched document -> bot warns
            # 3) Simulate matching document -> bot moves to target month/screenshots topic & finishes
            uid_base = int(config.load_config().get("last_update_id") or 0) + 10
            self.fake_tg.updates_by_bot[111111].extend(
                [
                    {
                        "update_id": uid_base,
                        "message": {
                            "message_id": 9101,
                            "chat": {"id": self.chat1, "type": "supergroup"},
                            "from": {"id": 999999},
                            "message_thread_id": heavy_tid,
                            "video": {"file_id": "vid_compressed", "file_size": 1000},
                        },
                    },
                    {
                        "update_id": uid_base + 1,
                        "message": {
                            "message_id": 9102,
                            "chat": {"id": self.chat1, "type": "supergroup"},
                            "from": {"id": 999999},
                            "message_thread_id": heavy_tid,
                            "document": {
                                "file_id": "doc_wrong_size",
                                "file_name": "OTHER_UNKNOWN.mp4",
                                "file_size": 123456,
                            },
                        },
                    },
                    {
                        "update_id": uid_base + 2,
                        "message": {
                            "message_id": 9103,
                            "chat": {"id": self.chat1, "type": "supergroup"},
                            "from": {"id": 999999},
                            "message_thread_id": heavy_tid,
                            "document": {
                                "file_id": f"doc_heavy_{uid_base}",
                                "file_name": filename,
                                "file_size": file_size,
                            },
                        },
                    },
                ]
            )
            # Re-bind poller cleanly on current event loop
            if self.bm._heavy_task and not self.bm._heavy_task.done():
                self.bm._heavy_task.cancel()
                try:
                    await self.bm._heavy_task
                except asyncio.CancelledError:
                    pass
            self.bm._heavy_task = asyncio.create_task(self.bm._heavy_poller_loop(heavy_tid))
            await asyncio.wait_for(self.bm._heavy_task, timeout=8.0)

        asyncio.run(_drive())
        return [
            str(params.get("text", ""))
            for _, method, params in self.fake_tg.calls
            if method == "sendMessage" and int(params.get("message_thread_id") or 0) == heavy_tid
        ]

    def test_error_matrix_pre_config_x_lang_and_both_languages(self) -> None:
        client = TestClient(server.app)
        remote_client = TestClient(server.app, client=("192.168.1.77", 51234))

        # --- 0) BEFORE config.json exists: X-Lang: en MUST produce ZERO Cyrillic everywhere ---
        self.assertFalse(config.CONFIG_PATH.exists())
        st_en = client.get("/api/status", headers={"X-Lang": "en"})
        self.assertEqual(st_en.status_code, 200)
        for path_k, val in _collect_strings(st_en.json()):
            _assert_no_cyrillic(self, val, f"pre-config /api/status {path_k}")

        # Install location warnings in RU & EN
        with patch.object(i18n, "get_lang", return_value="en"):
            w_dl_en = config.get_install_location_warning(Path("/Users/test/Downloads/Telegram-Gallery"))
            w_cl_en = config.get_install_location_warning(Path("/Users/test/OneDrive/Telegram-Gallery"))
            _assert_no_cyrillic(self, w_dl_en or "", "warn_downloads EN")
            _assert_no_cyrillic(self, w_cl_en or "", "warn_cloud EN")
        with patch.object(i18n, "get_lang", return_value="ru"):
            w_dl_ru = config.get_install_location_warning(Path("/Users/test/Downloads/Telegram-Gallery"))
            w_cl_ru = config.get_install_location_warning(Path("/Users/test/OneDrive/Telegram-Gallery"))
            _assert_no_unexpected_english_in_ru(self, w_dl_ru or "", "warn_downloads RU")
            _assert_no_unexpected_english_in_ru(self, w_cl_ru or "", "warn_cloud RU")

        # --- 1) Bot connect error matrix in BOTH EN (pre-config X-Lang) & RU ---
        no_topics_cid = -1005005005005
        no_admin_cid = -1006006006006
        no_rights_cid = -1007007007007
        self.fake_tg.chats[no_topics_cid] = {"id": no_topics_cid, "type": "supergroup", "title": "NoTopics", "is_forum": False}
        self.fake_tg.chats[no_admin_cid] = {"id": no_admin_cid, "type": "supergroup", "title": "NoAdmin", "is_forum": True}
        self.fake_tg.chats[no_rights_cid] = {"id": no_rights_cid, "type": "supergroup", "title": "NoRights", "is_forum": True}
        self.fake_tg.members[(no_admin_cid, 111111)] = {"status": "member"}
        self.fake_tg.members[(no_rights_cid, 111111)] = {
            "status": "administrator",
            "can_manage_topics": False,
            "can_delete_messages": False,
        }

        def _check_msg(lang: str, msg: str, ctx: str) -> None:
            self.assertTrue(bool(msg.strip()), f"Empty message for {ctx} ({lang})")
            if lang == "en":
                _assert_no_cyrillic(self, msg, ctx)
            else:
                _assert_no_unexpected_english_in_ru(self, msg, ctx)

        for lang in ("en", "ru"):
            hdr = {"X-Lang": lang}
            # 1a-pre) /api/auth/bot-check: empty, invalid, and valid getMe
            r_chk_empty = client.post("/api/auth/bot-check", json={"bot_token": ""}, headers=hdr)
            self.assertEqual(r_chk_empty.status_code, 400)
            _check_msg(lang, r_chk_empty.json()["detail"], "bot-check empty token")

            r_chk_inv = client.post("/api/auth/bot-check", json={"bot_token": "999999:AAInvalidToken123456"}, headers=hdr)
            self.assertEqual(r_chk_inv.status_code, 400)
            _check_msg(lang, r_chk_inv.json()["detail"], "bot-check invalid token")

            r_chk_ok = client.post("/api/auth/bot-check", json={"bot_token": self.token1}, headers=hdr)
            self.assertEqual(r_chk_ok.status_code, 200, r_chk_ok.text)
            chk_body = r_chk_ok.json()
            self.assertTrue(chk_body.get("ok"))
            self.assertEqual(chk_body.get("bot_id"), 111111)
            self.assertTrue(bool(chk_body.get("bot_username")))

            # 1a) Empty token
            r = client.post("/api/auth/bot-connect", json={"bot_token": ""}, headers=hdr)
            self.assertEqual(r.status_code, 400)
            _check_msg(lang, r.json()["detail"], "empty token")

            # 1b) Invalid token (getMe -> 401 Unauthorized)
            r = client.post("/api/auth/bot-connect", json={"bot_token": "999999:AAInvalidToken123456"}, headers=hdr)
            self.assertEqual(r.status_code, 400)
            _check_msg(lang, r.json()["detail"], "invalid token")

            # 1c) Private DM only
            self.fake_tg.updates_by_bot[111111] = [
                {"update_id": 10, "message": {"message_id": 1, "chat": {"id": 42, "type": "private"}, "text": "hi"}}
            ]
            r = client.post("/api/auth/bot-connect", json={"bot_token": self.token1}, headers=hdr)
            self.assertEqual(r.status_code, 400)
            _check_msg(lang, r.json()["detail"], "private only")

            # 1d) Bot sees no group (>24h / empty updates)
            self.fake_tg.updates_by_bot[111111] = []
            r = client.post("/api/auth/bot-connect", json={"bot_token": self.token1}, headers=hdr)
            self.assertEqual(r.status_code, 400)
            _check_msg(lang, r.json()["detail"], "no group >24h")

            # 1e) Topics disabled
            self.fake_tg.updates_by_bot[111111] = [
                {"update_id": 11, "message": {"message_id": 2, "chat": {"id": no_topics_cid, "type": "supergroup", "title": "NoTopics"}, "text": "1"}}
            ]
            r = client.post("/api/auth/bot-connect", json={"bot_token": self.token1}, headers=hdr)
            self.assertEqual(r.status_code, 400)
            _check_msg(lang, r.json()["detail"], "no topics")

            # 1f) Bot not admin
            self.fake_tg.updates_by_bot[111111] = [
                {"update_id": 12, "message": {"message_id": 3, "chat": {"id": no_admin_cid, "type": "supergroup", "title": "NoAdmin"}, "text": "1"}}
            ]
            r = client.post("/api/auth/bot-connect", json={"bot_token": self.token1}, headers=hdr)
            self.assertEqual(r.status_code, 400)
            _check_msg(lang, r.json()["detail"], "not admin")

            # 1g) Bot missing Manage Topics + Delete Messages
            self.fake_tg.updates_by_bot[111111] = [
                {"update_id": 13, "message": {"message_id": 4, "chat": {"id": no_rights_cid, "type": "supergroup", "title": "NoRights"}, "text": "1"}}
            ]
            r = client.post("/api/auth/bot-connect", json={"bot_token": self.token1}, headers=hdr)
            self.assertEqual(r.status_code, 400)
            _check_msg(lang, r.json()["detail"], "missing rights")

        # Connect valid bot now
        self._connect_default_bot()
        tid_base = asyncio.run(self.bm.get_or_create_topic("2025 — Декабрь", kind="month", year=2025, month=12))
        item_small_id = db.upsert_item(
            {
                "msg_id": 5001,
                "topic_id": tid_base,
                "filename": "SMALL_WRONG_BOT.jpg",
                "media_type": "photo",
                "file_size": 4096,
                "taken_at": "2025-12-10T10:00:00",
                "bot_file_id": "fid_from_other_bot",
            }
        )
        self.fake_tg.files_by_id["fid_from_other_bot"] = {"bot_id": 222222, "file_path": "docs/other.jpg", "file_size": 4096}
        item_over20_id = db.upsert_item(
            {
                "msg_id": 5002,
                "topic_id": tid_base,
                "filename": "BIG_25MB.mp4",
                "media_type": "video",
                "file_size": 25 * 1024 * 1024,
                "taken_at": "2025-12-10T11:00:00",
                "bot_file_id": "fid_over_20",
            }
        )

        # --- 2) Full API error matrix in RU and EN ---
        for lang in ("en", "ru"):
            hdr = {"X-Lang": lang}
            r_lang = client.post("/api/language", json={"language": lang}, headers=hdr)
            self.assertEqual(r_lang.status_code, 200)

            # /api/status must have zero leaks
            st = client.get("/api/status", headers=hdr)
            self.assertEqual(st.status_code, 200)
            if lang == "en":
                for path_k, val in _collect_strings(st.json()):
                    _assert_no_cyrillic(self, val, f"/api/status EN {path_k}")

            # 2a) Unsupported language
            r = client.post("/api/language", json={"language": "de"}, headers=hdr)
            self.assertEqual(r.status_code, 400)
            _check_msg(lang, r.json()["detail"], "unsupported lang")

            # 2b) Group switch confirmation & busy reset error
            self.fake_tg.updates_by_bot[111111] = [
                {"update_id": 200, "message": {"message_id": 20, "chat": {"id": self.chat2, "type": "supergroup", "title": "Second Group"}, "text": "hi"}}
            ]
            r_sw = client.post("/api/auth/bot-connect", json={"bot_token": self.token1}, headers=hdr)
            self.assertEqual(r_sw.status_code, 200)
            self.assertTrue(r_sw.json().get("needs_confirmation"))
            self.assertTrue(r_sw.json().get("different_chat"))

            self.bm.upload_state["running"] = True
            try:
                r_busy = client.post("/api/auth/bot-connect", json={"bot_token": self.token1, "reset_local_db": True}, headers=hdr)
                self.assertEqual(r_busy.status_code, 400)
                _check_msg(lang, r_busy.json()["detail"], "busy reset db")
            finally:
                self.bm.upload_state["running"] = False

            # 2c) Web upload: empty file, unsupported file, >49 MB file, HTTP 413
            r_up = client.post(
                "/api/upload/files",
                files=[
                    ("files", ("empty.jpg", b"", "image/jpeg")),
                    ("files", ("notes.txt", b"hello", "text/plain")),
                    ("files", ("sidecar.AAE", b"<plist/>", "application/xml")),
                ],
                headers=hdr,
            )
            self.assertEqual(r_up.status_code, 200)
            res_map = {x["filename"]: x for x in r_up.json()["results"]}
            _check_msg(lang, res_map["empty.jpg"]["error"], "web empty file")
            _check_msg(lang, res_map["notes.txt"]["message"], "web unsupported txt")
            _check_msg(lang, res_map["sidecar.AAE"]["message"], "web unsupported aae")

            with patch.object(server, "MAX_BOT_UPLOAD_BYTES", 1024):
                r_big = client.post(
                    "/api/upload/files",
                    files=[("files", (f"phone_heavy_{lang}.mp4", _make_fake_mp4(2048), "video/mp4"))],
                    headers=hdr,
                )
                self.assertEqual(r_big.status_code, 200)
                big_item = r_big.json()["results"][0]
                self.assertEqual(big_item["status"], "heavy_file")
                active_heavy = self.bm.get_active_heavy_topic_title()
                self.assertIn(active_heavy, big_item["message"])
                _check_msg(lang, big_item["message"].replace(active_heavy, ""), "web >49MB heavy")
                # Clean up created heavy file
                for f in config.HEAVY_DIR.glob(f"phone_heavy_{lang}*"):
                    f.unlink(missing_ok=True)

            # External folder & inbox heavy + HTTP 413 + pause/resume
            with tempfile.TemporaryDirectory() as ext_tmp:
                ext_dir = Path(ext_tmp)
                heavy_src = ext_dir / f"ext_heavy_{lang}.mp4"
                heavy_src.write_bytes(_make_fake_mp4(2048))
                with patch.object(bot_client, "MAX_BOT_UPLOAD_BYTES", 1024):
                    tok = i18n.set_request_lang(lang)
                    try:
                        res_ro = asyncio.run(self.bm.upload_single_file(heavy_src, read_only=True))
                        self.assertEqual(res_ro["status"], "heavy_file")
                        _check_msg(lang, res_ro["message"], "external folder heavy")
                        self.assertTrue(heavy_src.exists())

                        inbox_heavy = self._write_aged_file(config.INBOX_DIR / f"inbox_heavy_{lang}.mp4", _make_fake_mp4(2048))
                        res_in = asyncio.run(self.bm.upload_single_file(inbox_heavy, move_after=True))
                        self.assertEqual(res_in["status"], "heavy_file")
                        _check_msg(lang, res_in["message"], "inbox heavy")
                    finally:
                        i18n.reset_request_lang(tok)
                for f in config.HEAVY_DIR.glob("*heavy_*"):
                    f.unlink(missing_ok=True)
                db.clear_heavy_pending(source_mode="external")

                # HTTP 413 on read_only external folder & inbox
                self.fake_tg.hooks["sendDocument"] = lambda t, p, req: httpx.Response(413, text="Entity Too Large")
                try:
                    p413_ext = ext_dir / f"p413_ext_{lang}.jpg"
                    p413_ext.write_bytes(_make_jpeg_bytes((90, 90, 90)))
                    tok = i18n.set_request_lang(lang)
                    try:
                        r413_ro = asyncio.run(self.bm.upload_single_file(p413_ext, read_only=True))
                        _check_msg(lang, r413_ro["message"], "HTTP 413 read_only")
                        self.assertTrue(p413_ext.exists())

                        p413_in = self._write_aged_file(config.INBOX_DIR / f"p413_in_{lang}.jpg", _make_jpeg_bytes((91, 91, 91)))
                        r413_mv = asyncio.run(self.bm.upload_single_file(p413_in, move_after=True))
                        _check_msg(lang, r413_mv["message"], "HTTP 413 inbox")
                    finally:
                        i18n.reset_request_lang(tok)
                finally:
                    self.fake_tg.hooks.pop("sendDocument", None)
                    for f in config.HEAVY_DIR.glob("p413_*"):
                        f.unlink(missing_ok=True)
                    db.clear_heavy_pending(source_mode="external")

            # Pause / resume
            self.bm.paused = False
            rp1 = client.post("/api/upload/toggle-pause", headers=hdr)
            self.assertTrue(rp1.json()["paused"])
            _check_msg(lang, self.bm.upload_state["status_text"], "upload paused")
            rp2 = client.post("/api/upload/toggle-pause", headers=hdr)
            self.assertFalse(rp2.json()["paused"])

            # 2d) Download & ZIP errors
            r_dl20 = client.get(f"/api/items/{item_over20_id}/download", headers=hdr)
            self.assertEqual(r_dl20.status_code, 413)
            _check_msg(lang, r_dl20.json()["detail"], "download >20MB")

            r_st20 = client.get(f"/api/items/{item_over20_id}/stream", headers=hdr)
            self.assertEqual(r_st20.status_code, 413)
            _check_msg(lang, r_st20.json()["detail"], "stream >20MB")

            r_wrong = client.get(f"/api/items/{item_small_id}/download", headers=hdr)
            self.assertEqual(r_wrong.status_code, 413)
            _check_msg(lang, r_wrong.json()["detail"], "download wrong bot file_id")

            r_404 = client.get("/api/items/999999/download", headers=hdr)
            self.assertEqual(r_404.status_code, 404)
            _check_msg(lang, r_404.json()["detail"], "missing item download")

            r_zip_empty_sel = client.post("/api/items/batch-zip", json={"ids": []}, headers=hdr)
            self.assertEqual(r_zip_empty_sel.status_code, 400)
            _check_msg(lang, r_zip_empty_sel.json()["detail"], "zip empty selection")

            r_zip_over20 = client.post("/api/items/batch-zip", json={"ids": [item_over20_id]}, headers=hdr)
            self.assertEqual(r_zip_over20.status_code, 413)
            _check_msg(lang, r_zip_over20.json()["detail"], "zip all >20MB")

            r_zip_wrong = client.post("/api/items/batch-zip", json={"ids": [item_small_id]}, headers=hdr)
            self.assertEqual(r_zip_wrong.status_code, 413)
            _check_msg(lang, r_zip_wrong.json()["detail"], "zip wrong file_id")

            # 2e) Backup & restore errors
            # Empty file
            r_b_empty = client.post("/api/backup/restore", files={"file": ("empty.db.gz", b"", "application/gzip")}, headers=hdr)
            self.assertEqual(r_b_empty.status_code, 400)
            _check_msg(lang, r_b_empty.json()["detail"], "restore empty")

            # Corrupt gzip archive
            r_b_gz = client.post("/api/backup/restore", files={"file": ("broken.db.gz", b"\x1f\x8b\x08\x00BROKEN", "application/gzip")}, headers=hdr)
            self.assertEqual(r_b_gz.status_code, 400)
            _check_msg(lang, r_b_gz.json()["detail"], "restore corrupt gzip")

            # Non-SQLite file
            r_b_nonsql = client.post("/api/backup/restore", files={"file": ("fake.db", b"X" * 200, "application/octet-stream")}, headers=hdr)
            self.assertEqual(r_b_nonsql.status_code, 400)
            _check_msg(lang, r_b_nonsql.json()["detail"], "restore non-sqlite")

            # Corrupt SQLite with valid header
            r_b_corrupt = client.post("/api/backup/restore", files={"file": ("corrupt.db", b"SQLite format 3\x00" + b"\xff" * 4096, "application/octet-stream")}, headers=hdr)
            self.assertEqual(r_b_corrupt.status_code, 400)
            _check_msg(lang, r_b_corrupt.json()["detail"], "restore corrupt sqlite")

            # Too big upload
            with patch.object(server, "MAX_BACKUP_UPLOAD_BYTES", 64):
                r_b_big = client.post("/api/backup/restore", files={"file": ("huge.db", b"A" * 128, "application/octet-stream")}, headers=hdr)
                self.assertEqual(r_b_big.status_code, 413)
                _check_msg(lang, r_b_big.json()["detail"], "restore too big")

            # Too big uncompressed gzip
            with patch.object(server, "MAX_BACKUP_UNCOMPRESSED_BYTES", 64):
                gz_big = gzip.compress(b"B" * 256)
                r_b_ubig = client.post("/api/backup/restore", files={"file": ("bomb.db.gz", gz_big, "application/gzip")}, headers=hdr)
                self.assertEqual(r_b_ubig.status_code, 413)
                _check_msg(lang, r_b_ubig.json()["detail"], "restore unpacked too big")

            # Restore busy while upload running
            self.bm.upload_state["running"] = True
            try:
                r_b_busy = client.post("/api/backup/restore", files={"file": ("b.db", b"123", "application/octet-stream")}, headers=hdr)
                self.assertEqual(r_b_busy.status_code, 409)
                _check_msg(lang, r_b_busy.json()["detail"], "restore while uploading")
            finally:
                self.bm.upload_state["running"] = False

            # Restore warnings: different chat & different bot
            for kind_warn, meta_chat, meta_bot in (
                ("diff_chat", str(self.chat2), "111111"),
                ("diff_bot", str(self.chat1), "222222"),
            ):
                snap = self.root / f"snap_{kind_warn}_{lang}.db"
                db.backup_sqlite_to_file(snap)
                c = sqlite3.connect(str(snap))
                try:
                    c.execute("INSERT OR REPLACE INTO db_meta(key, value) VALUES('bot_chat_id', ?)", (meta_chat,))
                    c.execute("INSERT OR REPLACE INTO db_meta(key, value) VALUES('bot_id', ?)", (meta_bot,))
                    c.commit()
                    c.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                finally:
                    c.close()
                r_w = client.post(
                    "/api/backup/restore",
                    files={"file": (f"tg_cloud_backup_2025-12-15_12-00.db.gz", gzip.compress(snap.read_bytes()), "application/gzip")},
                    headers=hdr,
                )
                self.assertEqual(r_w.status_code, 200, r_w.text)
                self.assertTrue(bool(r_w.json().get("warning")))
                _check_msg(lang, r_w.json()["warning"], f"restore warning {kind_warn}")

            # 2f) Local-only 403 from phone IP on ALL admin endpoints
            admin_calls = [
                ("POST", "/api/auth/bot-check", {"json": {"bot_token": "x"}}),
                ("POST", "/api/auth/bot-connect", {"json": {"bot_token": "x"}}),
                ("POST", "/api/auth/logout", {}),
                ("POST", "/api/open-folder", {"json": {"folder": "inbox"}}),
                ("POST", "/api/pick-folder", {}),
                ("POST", "/api/folder/upload", {"json": {"folder_path": "/tmp"}}),
                ("POST", "/api/backup/restore", {"files": {"file": ("a.db", b"1", "application/octet-stream")}}),
                ("POST", "/api/trash/purge", {"json": {"ids": []}}),
                ("POST", "/api/heavy/copy-batch", {"json": {"reset": False}}),
                ("POST", "/api/heavy/clear-external", {}),
            ]
            for method, path, kw in admin_calls:
                rr = remote_client.request(method, path, headers=hdr, **kw)
                self.assertEqual(rr.status_code, 403, f"{path} should return 403 for remote")
                _check_msg(lang, rr.json()["detail"], f"remote 403 {path}")

            # 2g) CSRF guards
            for csrf_hdrs, tag in (
                ({"Sec-Fetch-Site": "cross-site", **hdr}, "csrf sec-fetch"),
                ({"Origin": "https://evil.example", "Host": "localhost:8765", **hdr}, "csrf origin"),
                ({"Origin": "null", **hdr}, "csrf origin null"),
            ):
                rc = client.post("/api/albums", json={"name": "Test"}, headers=csrf_hdrs)
                self.assertEqual(rc.status_code, 403)
                _check_msg(lang, rc.json()["detail"], tag)

            # 2h) Album & folder errors
            r_alb = client.post("/api/albums", json={"name": "   "}, headers=hdr)
            self.assertEqual(r_alb.status_code, 400)
            _check_msg(lang, r_alb.json()["detail"], "empty album name")

            r_open = client.post("/api/open-folder", json={"folder": "secret"}, headers=hdr)
            self.assertEqual(r_open.status_code, 404)

            r_f1 = client.post("/api/folder/upload", json={"folder_path": ""}, headers=hdr)
            self.assertEqual(r_f1.status_code, 400)
            _check_msg(lang, r_f1.json()["detail"], "empty folder path")

            r_f2 = client.post("/api/folder/upload", json={"folder_path": str(self.root / "does_not_exist")}, headers=hdr)
            self.assertEqual(r_f2.status_code, 400)
            _check_msg(lang, r_f2.json()["detail"], "missing folder")

            empty_dir = self.root / f"empty_dir_{lang}"
            empty_dir.mkdir(exist_ok=True)
            r_f3 = client.post("/api/folder/upload", json={"folder_path": str(empty_dir)}, headers=hdr)
            self.assertEqual(r_f3.status_code, 400)
            _check_msg(lang, r_f3.json()["detail"], "empty folder")

            # Native folder picker failure with empty stderr (no hardcoded English in RU!)
            fake_fail = subprocess.CompletedProcess(args=["osascript"], returncode=1, stdout="", stderr="")
            with patch.object(server.subprocess, "run", return_value=fake_fail):
                r_pf = client.post("/api/pick-folder", headers=hdr)
                self.assertEqual(r_pf.status_code, 500)
                _check_msg(lang, r_pf.json()["detail"], "pick-folder native failure")

            # 2i) Telegram bot replies (heavy_intro, heavy_bot_compressed, heavy_bot_no_match, heavy_all_done)
            heavy_file = config.HEAVY_DIR / f"BOT_REPLY_{lang}.mp4"
            heavy_bytes = _make_fake_mp4(4096, tag=lang.encode())
            heavy_file.write_bytes(heavy_bytes)
            _set_mtime(heavy_file, 2025, 12, 16)
            self.fake_tg.calls.clear()
            replies = self._run_heavy_single_match(client, hdr, heavy_file.name, len(heavy_bytes))
            self.assertGreaterEqual(len(replies), 4, f"Expected intro+compressed+nomatch+done replies, got: {replies}")
            for rep in replies:
                _check_msg(lang, rep, f"bot telegram reply ({lang})")

            # 2j) Backup caption in Telegram
            self.fake_tg.calls.clear()
            r_bkp = client.post("/api/backup", headers=hdr)
            self.assertEqual(r_bkp.status_code, 200)
            bkp_captions = [p.get("caption", "") for _, m, p in self.fake_tg.calls if m == "sendDocument"]
            self.assertTrue(bkp_captions)
            _check_msg(lang, bkp_captions[-1], f"backup caption ({lang})")

    def test_frontend_plurals_dates_and_static_leaks(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        node_script = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');

const i18nCode = fs.readFileSync('web/i18n.js', 'utf8');
const html = fs.readFileSync('web/index.html', 'utf8');
const appJs = fs.readFileSync('web/app.js', 'utf8');

const storage = {};
const ctx = {
  window: {},
  document: { documentElement: { lang: 'ru' }, querySelectorAll: () => [] },
  navigator: { language: 'ru-RU' },
  localStorage: {
    getItem: (k) => (k in storage ? storage[k] : null),
    setItem: (k, v) => { storage[k] = String(v); },
  },
  Intl, Date, console, String, Number, Object, Array, Map, Set, RegExp, Math, Error,
};
ctx.window = ctx;
vm.runInNewContext(i18nCode, ctx);
const I18N = ctx.I18N;

// 1) Plurals for 0, 1, 2, 5, 11, 21 in RU & EN
I18N.setLang('ru');
assert.deepStrictEqual(
  [0, 1, 2, 5, 11, 21].map((n) => I18N.tPlural('pl.file', n)),
  ['0 файлов', '1 файл', '2 файла', '5 файлов', '11 файлов', '21 файл']
);
assert.deepStrictEqual(
  [0, 1, 2, 5, 11, 21].map((n) => I18N.tPlural('pl.copy', n)),
  ['0 копий', '1 копию', '2 копии', '5 копий', '11 копий', '21 копию']
);
assert.deepStrictEqual(
  [0, 1, 2, 5, 11, 21].map((n) => I18N.tPlural('pl.yearAgo', n)),
  ['0 лет назад', '1 год назад', '2 года назад', '5 лет назад', '11 лет назад', '21 год назад']
);

I18N.setLang('en');
assert.deepStrictEqual(
  [0, 1, 2, 5, 11, 21].map((n) => I18N.tPlural('pl.file', n)),
  ['0 files', '1 file', '2 files', '5 files', '11 files', '21 files']
);
assert.deepStrictEqual(
  [0, 1, 2, 5, 11, 21].map((n) => I18N.tPlural('pl.copy', n)),
  ['0 copies', '1 copy', '2 copies', '5 copies', '11 copies', '21 copies']
);
assert.deepStrictEqual(
  [0, 1, 2, 5, 11, 21].map((n) => I18N.tPlural('pl.yearAgo', n)),
  ['0 years ago', '1 year ago', '2 years ago', '5 years ago', '11 years ago', '21 years ago']
);

// 2) Date formatting & topic titles in RU & EN
const d = new Date('2025-12-17T14:30:00');
I18N.setLang('ru');
const dayRu = d.toLocaleDateString(I18N.getLocale(), { day: 'numeric', month: 'long', year: 'numeric' });
assert.ok(/[А-Яа-яЁё]/.test(dayRu), 'RU date must contain Cyrillic month: ' + dayRu);
assert.strictEqual(I18N.formatTopicTitle({ kind: 'month', year: 2025, month: 12, title: '2025 — December' }), '2025 — Декабрь');
assert.strictEqual(I18N.formatTopicTitle({ kind: 'screenshots', title: 'Screenshots' }), 'Скриншоты');

I18N.setLang('en');
const dayEn = d.toLocaleDateString(I18N.getLocale(), { day: 'numeric', month: 'long', year: 'numeric' });
assert.ok(!/[А-Яа-яЁё]/.test(dayEn) && /December/i.test(dayEn), 'EN date must be English: ' + dayEn);
assert.strictEqual(I18N.formatTopicTitle({ kind: 'month', year: 2025, month: 12, title: '2025 — Декабрь' }), '2025 — December');
assert.strictEqual(I18N.formatTopicTitle({ kind: 'screenshots', title: 'Скриншоты' }), 'Screenshots');

// 3) Every t() call in app.js and data-i18n* in index.html exists in both RU & EN + placeholders match
const { ru, en } = I18N.DICT;
const phRe = /\{[^{}]+\}/g;
for (const k of Object.keys(ru)) {
  if (k.startsWith('pl.')) continue;
  assert.ok(k in en, 'Missing EN key: ' + k);
  const rPh = (ru[k].match(phRe) || []).sort().join(',');
  const ePh = (en[k].match(phRe) || []).sort().join(',');
  assert.strictEqual(rPh, ePh, 'Placeholder mismatch for ' + k);
  assert.ok(!/[А-Яа-яЁё]/.test(en[k]), 'Cyrillic leak in EN key: ' + k);
}
for (const m of html.matchAll(/data-i18n(?:-(?:html|placeholder|title|aria))?="([^"]+)"/g)) {
  assert.ok(m[1] in ru && m[1] in en, 'Missing HTML i18n key: ' + m[1]);
}
for (const m of appJs.matchAll(/\b(?:I18N\.)?t\(\s*["']([^"']+)["']/g)) {
  assert.ok(m[1] in ru && m[1] in en, 'Missing app.js t() key: ' + m[1]);
}

// 4) Every direct fetch() in app.js (except inside api() which injects X-Lang) sends X-Lang
const appLines = appJs.split('\n');
appLines.forEach((line, i) => {
  if (/\bfetch\s*\(/.test(line) && !line.includes('...options, headers')) {
    const snippet = appLines.slice(i, i + 6).join('\n');
    assert.ok(snippet.includes('X-Lang'), `fetch() at app.js:${i + 1} missing X-Lang header`);
  }
});
"""
        proc = subprocess.run(["node", "-e", node_script], cwd=str(repo_root), capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


class TestLanguageSwitchSyncStress(ChaosE2ETestBase):
    """Stress tests for RU->EN, EN->RU, and cross-language backup/restore sync with Telegram."""

    def setUp(self) -> None:
        super().setUp()
        self.bm.upload_state["status_text"] = ""
        self.bm.upload_state["last_error"] = ""
        self.bm.heavy_state["status_text"] = ""
        self.bm.heavy_state["last_event"] = ""
        self.bm.heavy_state["topic_title"] = ""

    def _run_heavy_match(self, client: TestClient, lang: str, filename: str, file_size: int) -> Tuple[int, List[str]]:
        hdr = {"X-Lang": lang}
        prep = client.post("/api/heavy/prepare", headers=hdr)
        self.assertEqual(prep.status_code, 200, prep.text)
        heavy_tid = int(prep.json()["topic_id"])

        async def _drive() -> None:
            uid = int(config.load_config().get("last_update_id") or 0) + 10
            self.fake_tg.updates_by_bot[111111].append(
                {
                    "update_id": uid,
                    "message": {
                        "message_id": 8500 + uid,
                        "chat": {"id": self.chat1, "type": "supergroup"},
                        "from": {"id": 999999},
                        "message_thread_id": heavy_tid,
                        "document": {
                            "file_id": f"fid_heavy_{uid}",
                            "file_name": filename,
                            "file_size": file_size,
                        },
                    },
                }
            )
            if self.bm._heavy_task and not self.bm._heavy_task.done():
                self.bm._heavy_task.cancel()
                try:
                    await self.bm._heavy_task
                except asyncio.CancelledError:
                    pass
            self.bm._heavy_task = asyncio.create_task(self.bm._heavy_poller_loop(heavy_tid))
            await asyncio.wait_for(self.bm._heavy_task, timeout=8.0)

        before_calls = len(self.fake_tg.calls)
        asyncio.run(_drive())
        replies = [
            str(params.get("text", ""))
            for _, method, params in self.fake_tg.calls[before_calls:]
            if method == "sendMessage" and int(params.get("message_thread_id") or 0) == heavy_tid
        ]
        return heavy_tid, replies

    def _run_bidirectional_stress(self, start_lang: str, next_lang: str) -> None:
        self._connect_default_bot()
        client = TestClient(server.app)

        # === PHASE 1: start_lang ===
        self.assertEqual(client.post("/api/language", json={"language": start_lang}).status_code, 200)
        hdr1 = {"X-Lang": start_lang}

        # 1) Photo Dec 2025
        dec1_bytes = _make_dated_jpeg((20, 90, 200), "2025:12:15 10:00:00")
        r1 = client.post(
            "/api/upload/files",
            files=[("files", (f"DEC_PHOTO_{start_lang}.jpg", dec1_bytes, "image/jpeg"))],
            headers=hdr1,
        )
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()["results"][0]["status"], "uploaded")

        # 2) Screenshot (neutral filename so search MUST rely on bilingual screenshot matching!)
        scr1_bytes = _make_png_bytes((10, 200, 120))
        r_scr1 = client.post(
            "/api/upload/files",
            files=[("files", (f"IMG_CAP_{start_lang}.png", scr1_bytes, "image/png"))],
            data={"force_screenshot": "true"},
            headers=hdr1,
        )
        self.assertEqual(r_scr1.status_code, 200)
        self.assertEqual(r_scr1.json()["results"][0]["status"], "uploaded")

        # 3) Live Photo (Dec 2025: JPG + short MOV with matching stem via read-only external folder so mtime is preserved)
        live_dir = self.root / f"live_src_{start_lang}"
        live_dir.mkdir(exist_ok=True)
        live_jpg_path = live_dir / f"IMG_LIVE_{start_lang}.jpg"
        live_jpg_path.write_bytes(_make_dated_jpeg((200, 140, 30), "2025:12:16 14:20:00"))
        _set_mtime(live_jpg_path, 2025, 12, 16, 14, 20, 0)
        live_mov_path = live_dir / f"IMG_LIVE_{start_lang}.mov"
        live_mov_path.write_bytes(_make_fake_mp4(4096, tag=b"LIV"))
        _set_mtime(live_mov_path, 2025, 12, 16, 14, 20, 2)
        asyncio.run(self.bm.process_folder_background(live_dir))
        with db.get_conn() as conn:
            conn.execute(
                "UPDATE items SET duration = 2.5 WHERE filename = ?",
                (f"IMG_LIVE_{start_lang}.mov",),
            )
            live_row = conn.execute(
                "SELECT live_video_id FROM items WHERE filename = ?",
                (f"IMG_LIVE_{start_lang}.jpg",),
            ).fetchone()
        self.assertIsNotNone(live_row)
        if not live_row["live_video_id"]:
            sync1 = client.post("/api/sync", headers=hdr1)
            self.assertEqual(sync1.status_code, 200)
            self.assertGreaterEqual(sync1.json()["paired_live"], 1)
        with db.get_conn() as conn:
            paired_row = conn.execute(
                "SELECT live_video_id FROM items WHERE filename = ?",
                (f"IMG_LIVE_{start_lang}.jpg",),
            ).fetchone()
            self.assertIsNotNone(paired_row["live_video_id"])

        # 4) Heavy video >49 MB for Dec 2025
        config.HEAVY_DIR.mkdir(parents=True, exist_ok=True)
        heavy1_path = config.HEAVY_DIR / f"HEAVY_DEC_{start_lang}.mp4"
        heavy1_bytes = _make_fake_mp4(8192, tag=f"H1{start_lang}".encode())
        heavy1_path.write_bytes(heavy1_bytes)
        _set_mtime(heavy1_path, 2025, 12, 18, 15, 0, 0)
        heavy_tid_1, replies_1 = self._run_heavy_match(client, start_lang, heavy1_path.name, len(heavy1_bytes))
        self.assertTrue(replies_1)
        if start_lang == "en":
            for rep in replies_1:
                _assert_no_cyrillic(self, rep, "heavy reply start_lang=en")

        # 5) Backup in start_lang
        bkp1 = client.post("/api/backup", headers=hdr1)
        self.assertEqual(bkp1.status_code, 200)

        expected_heavy_title = "📥 Файлы более 50 МБ" if start_lang == "ru" else "📥 Files > 50 MB"
        expected_dec_title = "2025 — Декабрь" if start_lang == "ru" else "2025 — December"
        expected_scr_title = "Скриншоты" if start_lang == "ru" else "Screenshots"

        # === PHASE 2: Switch language start_lang -> next_lang ===
        r_sw = client.post("/api/language", json={"language": next_lang}, headers={"X-Lang": next_lang})
        self.assertEqual(r_sw.status_code, 200)
        self.assertEqual(r_sw.json()["heavy_topic_title"], expected_heavy_title)

        hdr2 = {"X-Lang": next_lang}
        st_after_sw = client.get("/api/status", headers=hdr2).json()
        # UI hint for heavy_files/ MUST display the REAL existing topic name from Telegram!
        self.assertEqual(st_after_sw["heavy"]["topic_title"], expected_heavy_title)

        # 6) Upload second photo for SAME month (Dec 2025)
        dec2_bytes = _make_dated_jpeg((190, 50, 90), "2025:12:20 11:30:00")
        r2 = client.post(
            "/api/upload/files",
            files=[("files", (f"DEC_PHOTO_{next_lang}.jpg", dec2_bytes, "image/jpeg"))],
            headers=hdr2,
        )
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()["results"][0]["status"], "uploaded")

        # 7) Upload second screenshot
        scr2_bytes = _make_png_bytes((220, 40, 140))
        r_scr2 = client.post(
            "/api/upload/files",
            files=[("files", (f"IMG_CAP_{next_lang}.png", scr2_bytes, "image/png"))],
            data={"force_screenshot": "true"},
            headers=hdr2,
        )
        self.assertEqual(r_scr2.status_code, 200)

        # 8) Sort second heavy video for Dec 2025
        heavy2_path = config.HEAVY_DIR / f"HEAVY_DEC_{next_lang}.mp4"
        heavy2_bytes = _make_fake_mp4(9216, tag=f"H2{next_lang}".encode())
        heavy2_path.write_bytes(heavy2_bytes)
        _set_mtime(heavy2_path, 2025, 12, 22, 16, 0, 0)
        heavy_tid_2, replies_2 = self._run_heavy_match(client, next_lang, heavy2_path.name, len(heavy2_bytes))
        self.assertEqual(heavy_tid_2, heavy_tid_1, "heavy_inbox topic MUST be reused without duplicate")
        self.assertTrue(replies_2)
        if next_lang == "en":
            for rep in replies_2:
                _assert_no_cyrillic(self, rep, "heavy reply next_lang=en")
        else:
            for rep in replies_2:
                _assert_no_unexpected_english_in_ru(self, rep, "heavy reply next_lang=ru")

        # 9) Upload photo for a NEW month (Jan 2026) -> created in next_lang!
        jan_bytes = _make_dated_jpeg((50, 210, 230), "2026:01:10 09:15:00")
        r_jan = client.post(
            "/api/upload/files",
            files=[("files", (f"JAN_PHOTO_{next_lang}.jpg", jan_bytes, "image/jpeg"))],
            headers=hdr2,
        )
        self.assertEqual(r_jan.status_code, 200)
        jan_item_id = int(r_jan.json()["results"][0]["item_id"])

        # 10) Second backup in next_lang -> reuses single Backup topic
        bkp2 = client.post("/api/backup", headers=hdr2)
        self.assertEqual(bkp2.status_code, 200)

        # === ASSERTIONS: ZERO DUPLICATE TOPICS IN TELEGRAM ===
        tg_topics_active = [
            (tid, info["title"])
            for (cid, tid), info in self.fake_tg.topics.items()
            if cid == self.chat1 and not info.get("deleted")
        ]
        expected_jan_title = "2026 — January" if next_lang == "en" else "2026 — Январь"
        titles = sorted(t for _, t in tg_topics_active)
        self.assertEqual(
            titles,
            sorted([expected_dec_title, expected_jan_title, expected_scr_title, expected_heavy_title, "Backup"]),
            f"Duplicate or unexpected Telegram topics found: {tg_topics_active}",
        )

        # === ASSERTIONS: BILINGUAL SEARCH ===
        dec_expected = {
            f"DEC_PHOTO_{start_lang}.jpg",
            f"DEC_PHOTO_{next_lang}.jpg",
            f"IMG_LIVE_{start_lang}.jpg",
            f"HEAVY_DEC_{start_lang}.mp4",
            f"HEAVY_DEC_{next_lang}.mp4",
        }
        for q in ("December", "December 2025", "Декабрь", "Декабрь 2025", "декабря"):
            found_names = {it["filename"] for it in client.get("/api/items", params={"search": q}, headers=hdr2).json()["items"]}
            self.assertTrue(dec_expected.issubset(found_names), f"Query {q!r} missed Dec items: {dec_expected - found_names}")
            self.assertNotIn(f"JAN_PHOTO_{next_lang}.jpg", found_names, f"Query {q!r} falsely matched Jan item")

        for q in ("Январь", "Январь 2026", "January", "January 2026"):
            found_names = {it["filename"] for it in client.get("/api/items", params={"search": q}, headers=hdr2).json()["items"]}
            self.assertIn(f"JAN_PHOTO_{next_lang}.jpg", found_names, f"Query {q!r} missed Jan item")
            self.assertNotIn(f"DEC_PHOTO_{start_lang}.jpg", found_names, f"Query {q!r} falsely matched Dec item")

        scr_expected = {f"IMG_CAP_{start_lang}.png", f"IMG_CAP_{next_lang}.png"}
        for q in ("screenshot", "screenshots", "#screenshot", "скриншот", "скриншоты", "#скриншот", "снимок экрана"):
            found_names = {it["filename"] for it in client.get("/api/items", params={"search": q}, headers=hdr2).json()["items"]}
            self.assertEqual(found_names, scr_expected, f"Screenshot query {q!r} returned {found_names}")

        # === ASSERTIONS: TRASH -> RESTORE -> PERMANENT PURGE + EMPTY TOPIC CLEANUP ===
        jan_topic_id = int(db.find_topic_by_year_month(2026, 1)["topic_id"])
        # Move Jan 2026 photo to Trash
        self.assertEqual(client.delete(f"/api/items/{jan_item_id}", headers=hdr2).status_code, 200)
        # Sync while in Trash MUST NOT delete Jan 2026 topic!
        sync_trash = client.post("/api/sync", headers=hdr2)
        self.assertEqual(sync_trash.json()["removed_topics"], 0)
        self.assertFalse(self.fake_tg.topics[(self.chat1, jan_topic_id)].get("deleted"))

        # Restore from Trash -> visible again & searchable
        r_rest = client.post("/api/trash/restore", json={"ids": [jan_item_id]}, headers=hdr2)
        self.assertEqual(r_rest.json()["restored"], 1)
        found_after_restore = {it["filename"] for it in client.get("/api/items", params={"search": "January"}, headers=hdr2).json()["items"]}
        self.assertIn(f"JAN_PHOTO_{next_lang}.jpg", found_after_restore)

        # Delete & permanently purge -> empty Jan 2026 topic IS removed in Telegram & DB, others untouched!
        self.assertEqual(client.delete(f"/api/items/{jan_item_id}", headers=hdr2).status_code, 200)
        r_purge = client.post("/api/trash/purge", json={"ids": [jan_item_id]}, headers=hdr2)
        self.assertTrue(r_purge.json()["ok"])
        self.assertEqual(r_purge.json()["purged"], 1)
        self.assertIsNone(db.find_topic_by_year_month(2026, 1))
        self.assertTrue(self.fake_tg.topics[(self.chat1, jan_topic_id)].get("deleted"))
        # Screenshots, Dec 2025, heavy_inbox, Backup remain untouched!
        self.assertIsNotNone(db.find_topic_by_year_month(2025, 12))
        self.assertIsNotNone(db.find_topic_by_kind("screenshots"))
        self.assertIsNotNone(db.find_topic_by_kind("heavy_inbox"))
        self.assertIsNotNone(db.find_topic_by_kind("backup"))

    def test_stress_sync_ru_to_en(self) -> None:
        self._run_bidirectional_stress("ru", "en")

    def test_stress_sync_en_to_ru(self) -> None:
        self._run_bidirectional_stress("en", "ru")

    def test_backup_and_restore_across_languages_no_duplicate_topics(self) -> None:
        self._connect_default_bot()
        client = TestClient(server.app)

        # --- Cycle 1: Upload & Backup in RU -> Wipe DB -> Switch to EN -> Restore -> Upload more ---
        self.assertEqual(client.post("/api/language", json={"language": "ru"}).status_code, 200)
        r1 = client.post(
            "/api/upload/files",
            files=[
                ("files", ("BKP_DEC_RU.jpg", _make_dated_jpeg((15, 80, 190), "2025:12:12 12:00:00"), "image/jpeg")),
                ("files", ("BKP_SCR_RU.png", _make_png_bytes((20, 170, 90)), "image/png")),
            ],
            headers={"X-Lang": "ru"},
        )
        self.assertEqual(r1.status_code, 200)
        # Create heavy_inbox topic in RU
        config.HEAVY_DIR.mkdir(parents=True, exist_ok=True)
        heavy_ru = config.HEAVY_DIR / "BKP_HEAVY_RU.mp4"
        heavy_ru_bytes = _make_fake_mp4(4096, tag=b"BRU")
        heavy_ru.write_bytes(heavy_ru_bytes)
        _set_mtime(heavy_ru, 2025, 12, 13, 12, 0, 0)
        self._run_heavy_match(client, "ru", heavy_ru.name, len(heavy_ru_bytes))
        self.assertEqual(client.post("/api/backup", headers={"X-Lang": "ru"}).status_code, 200)

        # Snapshot RU backup bytes
        snap_ru = self.root / "bkp_ru.db"
        db.backup_sqlite_to_file(snap_ru)
        gz_ru = gzip.compress(snap_ru.read_bytes())

        # Simulate fresh PC install in EN: reset DB + switch language to EN
        db.reset_database_safely(config.OLD_DB_DIR)
        self.assertEqual(client.post("/api/language", json={"language": "en"}).status_code, 200)
        # Restore RU backup while in EN
        r_rest_en = client.post(
            "/api/backup/restore",
            files={"file": ("tg_cloud_backup_2025-12-15_10-00.db.gz", gz_ru, "application/gzip")},
            headers={"X-Lang": "en"},
        )
        self.assertEqual(r_rest_en.status_code, 200, r_rest_en.text)
        self.assertIsNone(r_rest_en.json().get("warning"))

        # Heavy topic hint MUST immediately show the restored RU Telegram topic name!
        st_en = client.get("/api/status", headers={"X-Lang": "en"}).json()
        self.assertEqual(st_en["heavy"]["topic_title"], "📥 Файлы более 50 МБ")

        # Upload more Dec 2025 photo + screenshot + Jan 2026 photo in EN
        r2 = client.post(
            "/api/upload/files",
            files=[
                ("files", ("BKP_DEC_EN.jpg", _make_dated_jpeg((200, 90, 40), "2025:12:24 18:00:00"), "image/jpeg")),
                ("files", ("BKP_SCR_EN.png", _make_png_bytes((200, 50, 150)), "image/png")),
                ("files", ("BKP_JAN_EN.jpg", _make_dated_jpeg((40, 190, 210), "2026:01:08 08:30:00"), "image/jpeg")),
            ],
            headers={"X-Lang": "en"},
        )
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(client.post("/api/backup", headers={"X-Lang": "en"}).status_code, 200)

        # ZERO duplicates after RU->EN restore!
        topics_after_1 = sorted(
            info["title"] for (cid, _), info in self.fake_tg.topics.items() if cid == self.chat1 and not info.get("deleted")
        )
        self.assertEqual(
            topics_after_1,
            sorted(["2025 — Декабрь", "2026 — January", "Скриншоты", "📥 Файлы более 50 МБ", "Backup"]),
        )

        # --- Cycle 2: Backup in EN -> Wipe DB -> Switch to RU -> Restore -> Upload more ---
        snap_en = self.root / "bkp_en.db"
        db.backup_sqlite_to_file(snap_en)
        gz_en = gzip.compress(snap_en.read_bytes())

        db.reset_database_safely(config.OLD_DB_DIR)
        self.assertEqual(client.post("/api/language", json={"language": "ru"}).status_code, 200)
        r_rest_ru = client.post(
            "/api/backup/restore",
            files={"file": ("tg_cloud_backup_2026-01-08_09-00.db.gz", gz_en, "application/gzip")},
            headers={"X-Lang": "ru"},
        )
        self.assertEqual(r_rest_ru.status_code, 200, r_rest_ru.text)
        self.assertIsNone(r_rest_ru.json().get("warning"))

        # Upload more files into BOTH existing months (Dec 2025 & Jan 2026) + screenshot in RU
        r3 = client.post(
            "/api/upload/files",
            files=[
                ("files", ("BKP_DEC_RU2.jpg", _make_dated_jpeg((90, 90, 220), "2025:12:28 21:00:00"), "image/jpeg")),
                ("files", ("BKP_JAN_RU2.jpg", _make_dated_jpeg((120, 220, 70), "2026:01:15 15:00:00"), "image/jpeg")),
                ("files", ("BKP_SCR_RU2.png", _make_png_bytes((70, 70, 210)), "image/png")),
            ],
            headers={"X-Lang": "ru"},
        )
        self.assertEqual(r3.status_code, 200)

        # Still ZERO duplicate topics!
        topics_after_2 = sorted(
            info["title"] for (cid, _), info in self.fake_tg.topics.items() if cid == self.chat1 and not info.get("deleted")
        )
        self.assertEqual(topics_after_2, topics_after_1)

        # Bilingual search finds all items across both cycles
        dec2025_names = {it["filename"] for it in client.get("/api/items", params={"search": "December 2025"}).json()["items"]}
        self.assertEqual(dec2025_names, {"BKP_DEC_RU.jpg", "BKP_HEAVY_RU.mp4", "BKP_DEC_EN.jpg", "BKP_DEC_RU2.jpg"})
        dec_names = {it["filename"] for it in client.get("/api/items", params={"search": "December"}).json()["items"]}
        self.assertTrue({"BKP_DEC_RU.jpg", "BKP_HEAVY_RU.mp4", "BKP_DEC_EN.jpg", "BKP_DEC_RU2.jpg"}.issubset(dec_names))
        jan_names = {it["filename"] for it in client.get("/api/items", params={"search": "Январь"}).json()["items"]}
        self.assertEqual(jan_names, {"BKP_JAN_EN.jpg", "BKP_JAN_RU2.jpg"})
        scr_names = {it["filename"] for it in client.get("/api/items", params={"search": "screenshot"}).json()["items"]}
        self.assertEqual(scr_names, {"BKP_SCR_RU.png", "BKP_SCR_EN.png", "BKP_SCR_RU2.png"})


if __name__ == "__main__":
    unittest.main()
