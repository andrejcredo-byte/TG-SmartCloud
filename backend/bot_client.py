from __future__ import annotations

import asyncio
import gzip
import json
import os
import re
import shutil
import ssl
import tempfile
import threading
import time
import unicodedata
import uuid
import weakref
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Dict, List, Optional, Tuple

import certifi
import httpx

from . import db
from .i18n import (
    bt,
    deleted_caption,
    heavy_topic_title,
    normalize_lang,
    screenshot_tag,
    screenshots_topic_title,
    set_request_lang,
)
from .config import (
    DATA_DIR,
    INBOX_DIR,
    OLD_DB_DIR,
    HEAVY_DIR,
    SUPPORTED_EXTS,
    THUMBS_DIR,
    UPLOADED_DIR,
    VIDEO_CACHE_DIR,
    ensure_directories,
    format_telegram_link,
    format_telegram_topic_link,
    load_config,
    update_config,
)
from .media import (
    LOCAL_THUMB_MAX_DIM,
    compute_sha256,
    format_month_topic_title,
    generate_thumb_from_bytes,
    generate_thumbnail,
    inspect_media_file,
    make_telegram_thumb_bytes,
)

SCREENSHOTS_TOPIC_TITLE = "Скриншоты"
HEAVY_TOPIC_TITLE = "📥 Файлы более 50 МБ"
_RESERVED_SYSTEM_TOPIC_NAMES = {
    "backup",
    "скриншоты",
    "screenshots",
    "📥 файлы более 50 мб",
    "📥 files > 50 mb",
    "📥 files over 50 mb",
    "general",
}


class _UploadStoppedError(Exception):
    """Internal signal raised when the user explicitly clicks Stop during an upload job."""


def resolve_folder_album_name(root_folder: Path, file_path: Path) -> str:
    """
    Determines the human album/folder name for a file inside a picked folder:
      - Files directly in root_folder -> root_folder.name
      - Files inside subfolders -> relative subfolder path joined by ' / ' (e.g. '2014 Турция' or '2016 Свадьба / День 2')
    """
    try:
        rel_parent = file_path.parent.relative_to(root_folder)
    except ValueError:
        rel_parent = Path(".")
    if rel_parent == Path(".") or not rel_parent.parts:
        raw = root_folder.name or "Archive"
    else:
        raw = " / ".join(p.strip() for p in rel_parent.parts if p.strip())
    clean = re.sub(r"\s+", " ", raw).strip() or "Archive"
    return clean[:120]


def format_folder_topic_title(album_name: str) -> str:
    """Formats a Telegram Forum Topic title for a folder album, safely avoiding system topic name collisions."""
    clean = re.sub(r"\s+", " ", (album_name or "").strip()) or "Archive"
    if clean.casefold() in _RESERVED_SYSTEM_TOPIC_NAMES:
        return f"📁 {clean}"[:128]
    return clean[:128]
MAX_BOT_UPLOAD_BYTES = 47 * 1024 * 1024  # 47 MiB (~49.28 MB decimal) safely under Telegram 50M byte limit
MAX_BOT_DOWNLOAD_BYTES = 20 * 1024 * 1024  # 20 MB Telegram Bot API getFile limit
HEAVY_COPY_BATCH_SIZE = 50  # Max files copied to OS clipboard per click (Cmd+V / Ctrl+V into Telegram)
TELEGRAM_STD_MAX_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB standard Telegram user limit
TELEGRAM_PREMIUM_MAX_BYTES = 4 * 1024 * 1024 * 1024  # 4 GiB Telegram Premium hard limit
MIN_FREE_DISK_BYTES = 512 * 1024 * 1024  # Keep at least 512 MiB free when writing physical copies to heavy_files/
LOG_PATH = DATA_DIR / "upload.log"
LOG_MAX_BYTES = 2 * 1024 * 1024  # 2 MB auto-rotation


def has_enough_disk_space(
    target_dir: Path,
    needed_bytes: int,
    min_free_bytes: int = MIN_FREE_DISK_BYTES,
) -> bool:
    """Returns True if target_dir's volume has enough free space for needed_bytes + safety margin."""
    try:
        probe = target_dir
        while not probe.exists() and probe.parent != probe:
            probe = probe.parent
        free = shutil.disk_usage(probe).free
        return free >= max(0, int(needed_bytes)) + max(0, int(min_free_bytes))
    except OSError:
        return True

_BOT_TOKEN_RE = re.compile(r"bot\d+:[A-Za-z0-9_-]{16,}")
_DEST_PATH_LOCK = threading.Lock()


class RetryableNetworkError(RuntimeError):
    """Raised on transient HTTP/proxy errors (e.g. 502/504 HTML responses)."""


class TelegramUploadTooLargeError(RuntimeError):
    """Raised when Telegram rejects an upload with HTTP 413 (Request Entity Too Large)."""


class TelegramTooLargeError(RuntimeError):
    """Raised when a file exceeds Telegram Bot API 20 MB getFile download limit or belongs to another bot."""

    def __init__(self, message: str, telegram_url: Optional[str] = None) -> None:
        super().__init__(message)
        self.telegram_url = telegram_url


def redact_token(text: str, token: Optional[str] = None) -> str:
    """Strips Telegram bot tokens from any error string or log message."""
    s = str(text or "")
    if token and token.strip():
        s = s.replace(token.strip(), "<REDACTED>")
    s = _BOT_TOKEN_RE.sub("bot<REDACTED>", s)
    return s


def _unique_dest_path(target_dir: Path, filename: str) -> Path:
    """Returns a guaranteed-unique destination path inside target_dir without overwriting existing files."""
    target_dir.mkdir(parents=True, exist_ok=True)
    base = Path(filename).name or "file.bin"
    stem = Path(base).stem
    suffix = Path(base).suffix
    with _DEST_PATH_LOCK:
        cand = target_dir / base
        if not cand.exists():
            return cand
        ts = int(time.time())
        for seq in range(1, 10000):
            cand = target_dir / f"{stem}_{ts}_{seq}{suffix}"
            if not cand.exists():
                return cand
        return target_dir / f"{stem}_{uuid.uuid4().hex[:8]}{suffix}"


_LOG_LOCK = threading.Lock()


def _log_event(msg: str) -> None:
    try:
        ensure_directories()
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        safe_msg = redact_token(msg)
        with _LOG_LOCK:
            if LOG_PATH.exists() and LOG_PATH.stat().st_size > LOG_MAX_BYTES:
                rotated = LOG_PATH.with_name("upload.log.1")
                try:
                    os.replace(LOG_PATH, rotated)
                except OSError:
                    pass
            with LOG_PATH.open("a", encoding="utf-8") as f:
                f.write(f"[{ts}] {safe_msg}\n")
    except Exception:
        pass


def _norm_filename(name: str) -> str:
    return unicodedata.normalize("NFC", (name or "").strip()).casefold()


def _is_webhook_conflict_error(err: Exception) -> bool:
    low = str(err).lower()
    return (
        "webhook is active" in low
        or "can't use getupdates" in low
        or "http 409" in low
        or "409 conflict" in low
    )


def _is_missing_thread_error(err: Exception) -> bool:
    low = str(err).lower()
    return "message thread not found" in low or "topic_deleted" in low


def _is_topic_closed_error(err: Exception) -> bool:
    low = str(err).lower()
    return "topic_closed" in low or "topic is closed" in low


def _is_chat_or_auth_error(err: Exception) -> bool:
    low = str(err).lower()
    markers = (
        "chat not found",
        "not enough rights",
        "have no rights",
        "need administrator",
        "chat_write_forbidden",
        "forbidden",
        "unauthorized",
        "bot was kicked",
        "bot was blocked",
        "group chat was upgraded",
    )
    return any(m in low for m in markers)


def _utf16_units(text: str) -> int:
    """Returns Telegram UTF-16 code unit length (surrogate pairs / emojis count as 2)."""
    return sum(1 if ord(ch) <= 0xFFFF else 2 for ch in text)


def _truncate_utf16(text: str, max_units: int) -> str:
    """Truncates text strictly within max_units UTF-16 code units without splitting surrogate pairs."""
    if max_units <= 0:
        return ""
    if _utf16_units(text) <= max_units:
        return text
    limit = max(0, max_units - 1) if max_units >= 2 else max_units
    out: List[str] = []
    used = 0
    for ch in text:
        u = 1 if ord(ch) <= 0xFFFF else 2
        if used + u > limit:
            break
        out.append(ch)
        used += u
    return ("".join(out) + "…") if max_units >= 2 else "".join(out)


def _build_tgcloud_caption(
    taken_dt: datetime,
    filename: str,
    tags_str: str,
    meta_payload: Dict[str, Any],
    max_utf16: int = 1020,
) -> str:
    """Builds a Telegram caption <= 1024 UTF-16 units while guaranteeing the trailing [tgcloud:{...}] JSON is never truncated."""
    payload = dict(meta_payload)
    if isinstance(payload.get("cam"), str) and len(payload["cam"]) > 48:
        payload["cam"] = payload["cam"][:48]
    if isinstance(payload.get("album"), str) and len(payload["album"]) > 64:
        payload["album"] = payload["album"][:64]
    meta_suffix = f"\n[tgcloud:{json.dumps(payload, ensure_ascii=False)}]"
    head = (
        f"📅 {taken_dt.strftime('%Y-%m-%d %H:%M')} | {filename}"
        + (f"\n{tags_str}" if tags_str else "")
    )
    budget = max(16, max_utf16 - _utf16_units(meta_suffix))
    return _truncate_utf16(head, budget) + meta_suffix


def _require_dict_result(val: Any, required_key: Optional[str] = None) -> Dict[str, Any]:
    if not isinstance(val, dict) or (required_key is not None and val.get(required_key) is None):
        raise RetryableNetworkError(bt("err_tg_unexpected", body=str(val)[:120]))
    return val


def _create_ssl_context() -> ssl.SSLContext:
    return ssl.create_default_context(cafile=certifi.where())


class _ProgressFileReader:
    """Wraps a binary file object to report bytes read during multipart upload streaming."""

    def __init__(
        self,
        raw_file: Any,
        total_size: int,
        on_progress: Callable[[int, int], None],
        throttle_sec: float = 0.12,
    ) -> None:
        self._raw = raw_file
        self._total = max(0, int(total_size or 0))
        self._on_progress = on_progress
        self._throttle_sec = throttle_sec
        self._sent = 0
        self._last_emit = 0.0

    def read(self, size: int = -1) -> bytes:
        chunk = self._raw.read(size)
        if chunk:
            self._sent += len(chunk)
            if self._total > 0 and self._sent > self._total:
                self._sent = self._total
            now = time.monotonic()
            if (now - self._last_emit) >= self._throttle_sec or (self._total > 0 and self._sent >= self._total):
                self._last_emit = now
                self._on_progress(self._sent, self._total)
        return chunk

    def seek(self, offset: int, whence: int = 0) -> int:
        pos = self._raw.seek(offset, whence)
        # When httpx peeks length via seek(0, 2) + seek(0, 0), do not report seek position as sent bytes.
        if offset == 0 and whence == 0:
            self._sent = 0
        return pos

    def tell(self) -> int:
        return self._raw.tell()

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def close(self) -> None:
        self._raw.close()


class TGBotManager:
    """Hardened Telegram Bot API backend for macOS & Windows (Bot API only)."""

    def __init__(self) -> None:
        self.api_base_url: str = os.environ.get("TG_API_BASE_URL", "https://api.telegram.org").rstrip("/")
        self.topic_lock = asyncio.Lock()
        self._backup_lock = asyncio.Lock()
        self._trash_lock = asyncio.Lock()
        self._inflight_lock = asyncio.Lock()
        self._upload_start_lock = asyncio.Lock()
        self._heavy_prepare_lock = asyncio.Lock()
        self._upload_done_event = asyncio.Event()
        self._upload_done_event.set()
        self._inflight_hashes: Dict[str, asyncio.Event] = {}
        self._active_uploads: int = 0
        self.paused: bool = False
        self.stop_requested: bool = False
        self._stop_event: Optional[asyncio.Event] = None
        self._active_upload_tasks: List[asyncio.Task[Any]] = []
        self._last_active_status_text: str = ""
        self.flood_until: float = 0.0
        self._client: Optional[httpx.AsyncClient] = None
        self._thumb_sem = asyncio.Semaphore(6)
        self._large_photo_thumb_sem = asyncio.Semaphore(2)
        self._thumb_locks: weakref.WeakValueDictionary[str, asyncio.Lock] = weakref.WeakValueDictionary()
        self._heavy_task: Optional[asyncio.Task] = None
        self._heavy_copied_paths: set[str] = set()
        self._auto_backup_task: Optional[asyncio.Task] = None

        self.upload_state: Dict[str, Any] = {
            "running": False,
            "paused": False,
            "stopped": False,
            "total": 0,
            "done": 0,
            "skipped": 0,
            "failed": 0,
            "heavy": 0,
            "bytes_sent": 0,
            "bytes_total": 0,
            "current_file": "",
            "status_text": "",
            "last_error": "",
        }
        self.heavy_state: Dict[str, Any] = {
            "running": False,
            "total": 0,
            "done": 0,
            "pending": 0,
            "topic_id": None,
            "topic_title": "",
            "status_text": "",
            "last_event": "",
            "webhook_conflict": False,
            "webhook_detached": False,
            "restore_cloud_hint": False,
        }

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                verify=_create_ssl_context(),
                timeout=httpx.Timeout(connect=20.0, read=120.0, write=240.0, pool=30.0),
                limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
                follow_redirects=True,
            )
        return self._client

    def cancel_auto_backup(self) -> None:
        task = self._auto_backup_task
        if task and not task.done():
            task.cancel()
        self._auto_backup_task = None

    def schedule_auto_backup(self, delay_sec: float = 10.0) -> None:
        """Schedules a debounced background DB backup to Telegram after uploads finish."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self.cancel_auto_backup()

        async def _runner() -> None:
            try:
                if delay_sec > 0:
                    await asyncio.sleep(delay_sec)
                if self.upload_state.get("running"):
                    return
                cfg = load_config()
                if normalize_lang(cfg.get("language")):
                    set_request_lang("")
                if not (cfg.get("bot_token") or "").strip() or not cfg.get("bot_chat_id"):
                    return
                if db.get_stats().get("total_items", 0) <= 0 and not cfg.get("last_backup_ts"):
                    return
                res = await self.backup_db_to_telegram(force=False)
                if not res.get("skipped"):
                    _log_event(f"Post-upload auto-backup completed: {res.get('filename')}")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                _log_event(f"Post-upload auto-backup error: {e}")

        self._auto_backup_task = loop.create_task(_runner())

    async def stop_and_wait_uploads(self, timeout_sec: float = 8.0) -> None:
        """Stops any active background upload job and waits briefly for workers to finish cleanly."""
        if self.upload_state.get("running"):
            self.request_stop_upload()
            try:
                await asyncio.wait_for(self._upload_done_event.wait(), timeout=timeout_sec)
            except asyncio.TimeoutError:
                _log_event("Shutdown upload drain timed out")

    async def flush_pending_auto_backup(
        self,
        timeout_sec: float = 12.0,
        force_even_if_running: bool = False,
    ) -> bool:
        """Flushes any pending debounced DB backup immediately (e.g. before clean server shutdown)."""
        had_pending = bool(self._auto_backup_task and not self._auto_backup_task.done())
        self.cancel_auto_backup()
        if self.upload_state.get("running") and not force_even_if_running:
            return False
        cfg = load_config()
        if not (cfg.get("bot_token") or "").strip() or not cfg.get("bot_chat_id"):
            return False
        if db.get_stats().get("total_items", 0) <= 0 and not cfg.get("last_backup_ts"):
            return False
        if not had_pending and db.get_db_change_signature() == (cfg.get("last_backup_sig") or ""):
            return False
        try:
            res = await asyncio.wait_for(self.backup_db_to_telegram(force=False), timeout=timeout_sec)
            if not res.get("skipped"):
                _log_event(f"Shutdown flush auto-backup completed: {res.get('filename')}")
                return True
        except Exception as e:
            _log_event(f"Shutdown flush auto-backup skipped/error: {e}")
        return False

    def request_stop_upload(self) -> Dict[str, Any]:
        """Requests immediate clean stop of any running background folder/inbox upload."""
        if not self.upload_state.get("running"):
            self.stop_requested = False
            self.paused = False
            self.upload_state["paused"] = False
            return {"ok": True, "was_running": False, "upload": self.upload_state}
        self.stop_requested = True
        self.paused = False
        self.upload_state["paused"] = False
        self.upload_state["status_text"] = bt("upload_stopping")
        if self._stop_event is not None:
            self._stop_event.set()
        for task in list(self._active_upload_tasks):
            if not task.done():
                task.cancel()
        _log_event("Upload stop requested by user")
        return {"ok": True, "was_running": True, "upload": self.upload_state}

    async def close(self) -> None:
        self.cancel_auto_backup()
        await self.stop_heavy_poller()
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    def _api_url(self, token: str, method: str) -> str:
        return f"{self.api_base_url}/bot{token.strip()}/{method}"

    def _file_url(self, token: str, file_path: str) -> str:
        return f"{self.api_base_url}/file/bot{token.strip()}/{file_path.lstrip('/')}"

    async def _sleep_interruptible(self, seconds: float, check_stop: bool = False) -> None:
        if seconds <= 0:
            return
        if check_stop and self._stop_event is not None:
            if self.stop_requested:
                raise _UploadStoppedError()
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=seconds)
            except asyncio.TimeoutError:
                pass
            if self.stop_requested:
                raise _UploadStoppedError()
            return
        await asyncio.sleep(seconds)

    async def _wait_flood_if_needed(self, check_stop: bool = False) -> None:
        now = time.monotonic()
        if self.flood_until > now:
            await self._sleep_interruptible(self.flood_until - now, check_stop=check_stop)
        elif check_stop and self.stop_requested:
            raise _UploadStoppedError()

    def _record_flood(self, seconds: int) -> None:
        target = time.monotonic() + max(1, seconds) + 2.0
        if target > self.flood_until:
            self.flood_until = target

    async def _call(
        self,
        token: str,
        method: str,
        params: Optional[Dict[str, Any]] = None,
        files: Optional[Dict[str, Any]] = None,
        timeout: float = 120.0,
    ) -> Any:
        client = self._get_client()
        req_timeout = httpx.Timeout(connect=20.0, read=timeout, write=max(timeout, 240.0), pool=30.0)
        try:
            if files:
                resp = await client.post(
                    self._api_url(token, method),
                    data=params or {},
                    files=files,
                    timeout=req_timeout,
                )
            else:
                resp = await client.post(
                    self._api_url(token, method),
                    json=params or {},
                    timeout=req_timeout,
                )
        except (httpx.HTTPError, OSError) as e:
            raise RetryableNetworkError(redact_token(str(e), token)) from e

        if resp.status_code == 413:
            raise TelegramUploadTooLargeError(bt("err_tg_413"))

        if resp.status_code in (500, 502, 503, 504):
            raise RetryableNetworkError(bt("err_tg_http", status=resp.status_code))

        try:
            data = resp.json()
        except (ValueError, json.JSONDecodeError) as e:
            if resp.status_code == 429:
                raise RuntimeError(f"RETRY_AFTER:5:{bt('err_tg_http', status=429)}") from None
            raise RetryableNetworkError(
                redact_token(bt("err_tg_bad_response", status=resp.status_code, body=resp.text[:160]), token)
            ) from e

        if not isinstance(data, dict):
            raise RetryableNetworkError(redact_token(bt("err_tg_unexpected", body=str(data)[:120]), token))

        if not data.get("ok"):
            retry_after = (data.get("parameters") or {}).get("retry_after")
            desc = redact_token(data.get("description") or bt("err_tg_api"), token)
            if retry_after is not None:
                raise RuntimeError(f"RETRY_AFTER:{int(retry_after)}:{desc}")
            if resp.status_code == 429:
                raise RuntimeError(f"RETRY_AFTER:5:{desc}")
            raise RuntimeError(desc)
        if "result" not in data or data["result"] is None:
            raise RetryableNetworkError(redact_token(bt("err_tg_unexpected", body=str(data)[:120]), token))
        return data["result"]

    async def get_auth_status(self) -> Dict[str, Any]:
        cfg = load_config()
        token = (cfg.get("bot_token") or "").strip()
        chat_id = cfg.get("bot_chat_id")
        if not token or not chat_id:
            return {
                "mode": "bot",
                "has_keys": bool(token),
                "authorized": False,
                "user": None,
                "forum_id": chat_id,
                "forum_title": cfg.get("forum_title", "Telegram Gallery"),
            }
        return {
            "mode": "bot",
            "has_keys": True,
            "authorized": True,
            "user": {
                "id": cfg.get("bot_id"),
                "username": cfg.get("bot_username") or "bot",
                "first_name": bt("bot_display_name", bot=(cfg.get("bot_username") or "bot")),
            },
            "forum_id": chat_id,
            "forum_title": cfg.get("forum_title", "Telegram Gallery"),
        }

    async def check_bot_token(self, token: str) -> Dict[str, Any]:
        """Validate a BotFather token via getMe without changing active state or config."""
        token = (token or "").strip()
        if not token:
            raise RuntimeError(bt("err_token_empty"))
        try:
            me = _require_dict_result(await self._call(token, "getMe", timeout=15.0), "id")
        except RuntimeError as e:
            low = str(e).lower()
            if "unauthorized" in low or "not found" in low:
                raise RuntimeError(bt("err_token_invalid")) from None
            raise
        username = str(me.get("username") or "").strip().lstrip("@")
        first_name = str(me.get("first_name") or "").strip()
        return {
            "ok": True,
            "bot_id": int(me["id"]),
            "bot_username": username,
            "bot_first_name": first_name,
        }

    async def connect_bot(
        self,
        token: str,
        manual_chat_id: Optional[str] = None,
        reset_local_db: bool = False,
        force_new_bot: bool = False,
    ) -> Dict[str, Any]:
        self.cancel_auto_backup()
        await self.stop_heavy_poller()
        token = token.strip()
        if not token:
            raise RuntimeError(bt("err_token_empty"))

        try:
            me = _require_dict_result(await self._call(token, "getMe", timeout=20.0), "id")
        except RuntimeError as e:
            low = str(e).lower()
            if "unauthorized" in low or "not found" in low:
                raise RuntimeError(bt("err_token_invalid")) from None
            raise
        bot_id = int(me["id"])
        bot_username = me.get("username", "")

        # Only delete an existing webhook if we actually need getUpdates to auto-discover chat_id.
        if not (manual_chat_id and manual_chat_id.strip()):
            prev_webhook_url = ""
            try:
                wh_info = await self._call(token, "getWebhookInfo", timeout=10.0)
                if isinstance(wh_info, dict):
                    prev_webhook_url = str(wh_info.get("url") or "").strip()
            except Exception:
                pass
            if prev_webhook_url:
                _log_event(
                    f"Existing webhook detected ({prev_webhook_url}) while discovering chat_id; "
                    "clearing temporarily for getUpdates."
                )
            try:
                await self._call(token, "deleteWebhook", {"drop_pending_updates": False}, timeout=15.0)
            except Exception:
                pass

        chat_id: Optional[int] = None
        chat_title = "Telegram Gallery"
        latest_update_id = 0
        saw_private_msg = False
        candidate_list: List[Tuple[int, str]] = []

        if manual_chat_id and manual_chat_id.strip():
            candidate_list.append((int(manual_chat_id.strip()), chat_title))
        else:
            updates = await self._call(
                token,
                "getUpdates",
                {
                    "offset": -20,
                    "limit": 50,
                    "allowed_updates": ["message", "edited_message", "my_chat_member"],
                },
                timeout=20.0,
            )
            supergroup_candidates: List[Tuple[int, str]] = []
            group_candidates: List[Tuple[int, str]] = []
            migrated_ids: Dict[int, int] = {}
            latest_member_status: Dict[int, str] = {}

            for upd in updates or []:
                uid = int(upd.get("update_id") or 0)
                if uid > latest_update_id:
                    latest_update_id = uid
                msg = upd.get("message")
                if msg and msg.get("migrate_to_chat_id"):
                    old_cid = int((msg.get("chat") or {}).get("id") or 0)
                    new_cid = int(msg["migrate_to_chat_id"])
                    if old_cid and new_cid:
                        migrated_ids[old_cid] = new_cid

            for upd in updates or []:
                mcm = upd.get("my_chat_member")
                if mcm:
                    chat = mcm.get("chat") or {}
                    cid = int(chat.get("id") or 0)
                    cid = migrated_ids.get(cid, cid)
                    new_status = (mcm.get("new_chat_member") or {}).get("status", "")
                    if cid and new_status:
                        latest_member_status[cid] = new_status

            excluded_cids = {cid for cid, st in latest_member_status.items() if st in ("left", "kicked")}

            for upd in reversed(updates or []):
                mcm = upd.get("my_chat_member")
                if mcm:
                    new_status = (mcm.get("new_chat_member") or {}).get("status", "")
                    if new_status in ("left", "kicked"):
                        continue
                    chat = mcm.get("chat") or {}
                    cid = int(chat.get("id") or 0)
                    cid = migrated_ids.get(cid, cid)
                    if not cid or cid in excluded_cids:
                        continue
                    ctype = chat.get("type", "")
                    ctitle = chat.get("title") or chat_title
                    if ctype == "supergroup":
                        supergroup_candidates.append((cid, ctitle))
                    elif ctype == "group":
                        group_candidates.append((cid, ctitle))

                for key in ("message", "edited_message"):
                    obj = upd.get(key)
                    if not obj:
                        continue
                    chat = obj.get("chat") or {}
                    cid = int(chat.get("id") or 0)
                    cid = migrated_ids.get(cid, cid)
                    ctype = chat.get("type", "")
                    if ctype == "channel":
                        continue
                    if cid and cid in excluded_cids:
                        continue
                    ctitle = chat.get("title") or chat_title
                    if ctype == "supergroup" and cid:
                        supergroup_candidates.append((cid, ctitle))
                    elif ctype == "group" and cid:
                        group_candidates.append((cid, ctitle))
                    elif ctype == "private":
                        saw_private_msg = True

            seen_cids: set[int] = set()
            for cid, ctitle in supergroup_candidates + group_candidates:
                if cid and cid not in seen_cids:
                    seen_cids.add(cid)
                    candidate_list.append((cid, ctitle))

            if not candidate_list:
                # Fallback: if reconnecting the same bot on this PC after logout and getUpdates is empty/expired
                existing_cfg = load_config()
                prev_cid = existing_cfg.get("last_bot_chat_id")
                prev_bid = existing_cfg.get("last_bot_id")
                if prev_cid is not None and prev_bid is not None and int(prev_bid) == bot_id:
                    candidate_list.append((int(prev_cid), existing_cfg.get("forum_title") or chat_title))

        if not candidate_list:
            if saw_private_msg:
                raise RuntimeError(bt("err_bot_private_only", bot=bot_username))
            raise RuntimeError(bt("err_bot_no_group", bot=bot_username))

        # Verify supergroup + Topics (Forum) + bot admin permissions across all candidates
        last_candidate_err: Optional[str] = None
        for cand_cid, cand_title in candidate_list:
            try:
                chat_info = _require_dict_result(
                    await self._call(token, "getChat", {"chat_id": int(cand_cid)}, timeout=20.0),
                    "id",
                )
            except Exception as e:
                last_candidate_err = bt("err_bot_check_chat", chat=cand_cid, err=e)
                continue
            cur_title = chat_info.get("title") or cand_title
            is_supergroup = chat_info.get("type") == "supergroup" and str(cand_cid).startswith("-100")
            is_forum = bool(chat_info.get("is_forum"))
            if not is_supergroup or not is_forum:
                last_candidate_err = bt("err_bot_no_topics", title=cur_title)
                continue

            try:
                member = _require_dict_result(
                    await self._call(
                        token,
                        "getChatMember",
                        {"chat_id": int(cand_cid), "user_id": bot_id},
                        timeout=20.0,
                    ),
                    "status",
                )
            except Exception as e:
                last_candidate_err = bt("err_bot_check_rights", title=cur_title, err=e)
                continue

            status = member.get("status", "")
            if status != "creator":
                if status != "administrator":
                    last_candidate_err = bt("err_bot_not_admin", bot=bot_username, title=cur_title)
                    continue
                missing_rights: List[str] = []
                if not member.get("can_manage_topics"):
                    missing_rights.append(bt("right_manage_topics"))
                if not member.get("can_delete_messages"):
                    missing_rights.append(bt("right_delete_messages"))
                if missing_rights:
                    last_candidate_err = bt(
                        "err_bot_missing_rights",
                        bot=bot_username,
                        title=cur_title,
                        rights=", ".join(missing_rights),
                    )
                    continue

            chat_id = int(cand_cid)
            chat_title = cur_title
            break

        if chat_id is None:
            raise RuntimeError(last_candidate_err or bt("err_bot_no_forum"))

        # Safe group/bot switch check BEFORE overwriting config.json
        cfg = load_config()
        prev_chat_id = cfg.get("bot_chat_id") or cfg.get("last_bot_chat_id")
        prev_bot_id = cfg.get("bot_id") or cfg.get("last_bot_id")
        existing_items = db.get_total_items_including_trash()

        if (
            prev_chat_id is not None
            and int(prev_chat_id) != int(chat_id)
            and existing_items > 0
            and not reset_local_db
        ):
            return {
                "ok": False,
                "needs_confirmation": True,
                "different_chat": True,
                "different_bot": bool(prev_bot_id is not None and int(prev_bot_id) != bot_id),
                "prev_chat_id": int(prev_chat_id),
                "new_chat_id": int(chat_id),
                "chat_title": chat_title,
                "bot_username": bot_username,
                "existing_items": existing_items,
            }

        if (
            prev_bot_id is not None
            and int(prev_bot_id) != bot_id
            and (prev_chat_id is None or int(prev_chat_id) == int(chat_id))
            and existing_items > 0
            and not force_new_bot
            and not reset_local_db
        ):
            return {
                "ok": False,
                "needs_confirmation": True,
                "different_chat": False,
                "different_bot": True,
                "prev_bot_id": int(prev_bot_id),
                "new_bot_id": bot_id,
                "chat_title": chat_title,
                "bot_username": bot_username,
                "existing_items": existing_items,
            }

        archived_db_name: Optional[str] = None
        if reset_local_db:
            if self.upload_state["running"] or self.heavy_state["running"]:
                raise RuntimeError(bt("err_busy_reset_db"))
            archived = await asyncio.to_thread(db.reset_database_safely, OLD_DB_DIR)
            archived_db_name = archived.name if archived else None
            # Clear video cache so msg_ids of the new group never collide with cached files from the old group
            for vp in VIDEO_CACHE_DIR.glob("*"):
                try:
                    if vp.is_file():
                        vp.unlink(missing_ok=True)
                except OSError:
                    pass
        chat_switched = prev_chat_id is not None and int(prev_chat_id) != int(chat_id)
        bot_switched = prev_bot_id is None or int(prev_bot_id) != bot_id
        cfg_updates: Dict[str, Any] = {
            "bot_token": token,
            "bot_chat_id": int(chat_id),
            "bot_id": bot_id,
            "bot_username": bot_username,
            "last_bot_chat_id": int(chat_id),
            "last_bot_id": bot_id,
            "forum_title": chat_title,
        }
        if reset_local_db:
            cfg_updates["last_backup_ts"] = None
            cfg_updates["last_backup_sig"] = ""
            cfg_updates["backup_msg_ids"] = []
            cfg_updates["backup_topic_id"] = None
            cfg_updates["backup_telegram_url"] = ""
            cfg_updates["last_update_id"] = latest_update_id
        elif chat_switched:
            # Never carry over old group's Backup topic/link into a different group
            cfg_updates["backup_msg_ids"] = []
            cfg_updates["backup_topic_id"] = None
            cfg_updates["backup_telegram_url"] = ""
            cfg_updates["last_update_id"] = latest_update_id
        elif bot_switched:
            # Always reset update_id offset when switching bots so heavy_files poller never goes deaf!
            cfg_updates["last_update_id"] = latest_update_id
        elif latest_update_id and not cfg.get("last_update_id"):
            cfg_updates["last_update_id"] = latest_update_id
        update_config(cfg_updates)

        db.set_db_meta("bot_id", str(bot_id))
        db.set_db_meta("bot_chat_id", str(int(chat_id)))

        # Do NOT pre-create "Скриншоты" or other topics on connect:
        # on a fresh reinstall before restoring a backup, pre-creating would spawn duplicate
        # topics in Telegram. All topics are created lazily on first actual upload.

        return {
            "ok": True,
            "bot_username": bot_username,
            "bot_id": bot_id,
            "chat_id": int(chat_id),
            "chat_title": chat_title,
            "archived_db": archived_db_name,
        }

    async def logout(self) -> None:
        self.cancel_auto_backup()
        await self.stop_heavy_poller()
        cfg = load_config()
        updates: Dict[str, Any] = {
            "bot_token": "",
            "bot_chat_id": None,
            "bot_id": None,
            "bot_username": "",
            "last_update_id": 0,
        }
        # Preserve last_bot_chat_id & last_bot_id so reconnecting another group triggers safe confirmation
        if cfg.get("bot_chat_id"):
            updates["last_bot_chat_id"] = cfg["bot_chat_id"]
        if cfg.get("bot_id"):
            updates["last_bot_id"] = cfg["bot_id"]
        update_config(updates)
        if not self.upload_state.get("running"):
            self.upload_state["status_text"] = ""
            self.upload_state["last_error"] = ""
        if not self.heavy_state.get("running"):
            self.heavy_state["status_text"] = ""
            self.heavy_state["last_event"] = ""
            self.heavy_state["topic_title"] = ""
            self.heavy_state["webhook_conflict"] = False
            self.heavy_state["webhook_detached"] = False
            self.heavy_state["restore_cloud_hint"] = False
        self._heavy_copied_paths.clear()

    def get_active_heavy_topic_title(self) -> str:
        """Returns the real heavy-inbox topic title existing in Telegram/DB, or the current language default."""
        try:
            existing = db.find_topic_by_kind("heavy_inbox")
            if existing and existing.get("title"):
                return str(existing["title"])
        except Exception:
            pass
        return heavy_topic_title()

    async def get_or_create_topic(
        self,
        title: str,
        kind: str = "month",
        year: Optional[int] = None,
        month: Optional[int] = None,
        check_stop: bool = False,
    ) -> int:
        async with self.topic_lock:
            if kind == "month" and year is not None and month is not None:
                existing_ym = db.find_topic_by_year_month(int(year), int(month))
                if existing_ym:
                    return int(existing_ym["topic_id"])
            if kind == "folder":
                existing_folder = db.find_topic_by_title_and_kind(title, "folder")
                if existing_folder:
                    return int(existing_folder["topic_id"])
            elif kind in ("screenshots", "backup", "heavy_inbox"):
                existing_kind = db.find_topic_by_kind(kind)
                if existing_kind:
                    return int(existing_kind["topic_id"])
                existing_same = db.find_topic_by_title_and_kind(title, kind)
                if existing_same:
                    return int(existing_same["topic_id"])
            else:
                existing = db.find_topic_by_title(title)
                if existing and existing.get("kind") not in ("backup", "heavy_inbox", "screenshots"):
                    return int(existing["topic_id"])

            cfg = load_config()
            token = (cfg.get("bot_token") or "").strip()
            chat_id = cfg.get("bot_chat_id")
            if not token or not chat_id:
                raise RuntimeError(bt("err_bot_disconnected"))

            last_err: Optional[Exception] = None
            for attempt in range(5):
                await self._wait_flood_if_needed(check_stop=check_stop)
                try:
                    res = _require_dict_result(
                        await self._call(
                            token,
                            "createForumTopic",
                            {"chat_id": int(chat_id), "name": title[:128]},
                            timeout=25.0,
                        ),
                        "message_thread_id",
                    )
                    topic_id = int(res["message_thread_id"])
                    db.upsert_topic(topic_id, title[:128], kind=kind, year=year, month=month)
                    if kind == "backup":
                        bkp_url = format_telegram_topic_link(int(chat_id), topic_id) or ""
                        update_config({"backup_topic_id": topic_id, "backup_telegram_url": bkp_url})
                    return topic_id
                except RuntimeError as e:
                    if str(e).startswith("RETRY_AFTER:"):
                        sec = int(str(e).split(":")[1])
                        self._record_flood(sec)
                        self.upload_state["status_text"] = bt("err_create_topic_wait", sec=sec, title=title)
                        _log_event(f"createForumTopic RETRY_AFTER {sec}s for {title}")
                        await self._wait_flood_if_needed(check_stop=check_stop)
                        continue
                    last_err = e
                    _log_event(f"createForumTopic API error for {title}: {e}")
                    break
                except RetryableNetworkError as e:
                    last_err = e
                    _log_event(f"createForumTopic network retry {attempt + 1}/5 for {title}: {e}")
                    await self._sleep_interruptible(3 * (attempt + 1), check_stop=check_stop)

            # Never silently fall back to topic_id=0 on transient error
            raise RuntimeError(bt("err_create_topic_fail", title=title, err=last_err))

    @staticmethod
    def _ensure_item_in_album(album_name: Optional[str], item_id: Optional[int]) -> Optional[int]:
        clean = (album_name or "").strip()
        if not clean or not item_id:
            return None
        alb = db.create_album(clean)
        db.add_items_to_album(int(alb["id"]), [int(item_id)])
        return int(alb["id"])

    async def upload_single_file(
        self,
        file_path: Path,
        force_screenshot: Optional[bool] = None,
        custom_tags: str = "",
        move_after: bool = False,
        delete_after: Optional[bool] = None,
        read_only: bool = False,
        folder_album: Optional[str] = None,
        folder_hint: Optional[str] = None,
        check_stop: bool = False,
        progress_cb: Optional[Callable[[int, int], None]] = None,
    ) -> Dict[str, Any]:
        cfg = load_config()
        token = (cfg.get("bot_token") or "").strip()
        chat_id = cfg.get("bot_chat_id")
        if not token or not chat_id:
            raise RuntimeError(bt("err_bot_not_connected"))

        if check_stop and self.stop_requested:
            raise _UploadStoppedError()

        if not file_path.exists():
            return {"status": "skipped", "reason": "missing", "filename": file_path.name}

        if read_only:
            effective_delete = False
            should_finalize = False
        else:
            effective_delete = bool(cfg.get("delete_after_upload", False)) if delete_after is None else bool(delete_after)
            should_finalize = bool(move_after or effective_delete)

        clean_album = (folder_album or "").strip() or None
        auto_scr = bool(cfg.get("auto_detect_screenshots", True))
        meta = await asyncio.to_thread(
            inspect_media_file,
            file_path,
            auto_scr,
            folder_hint or clean_album,
        )
        if force_screenshot is not None:
            meta["is_screenshot"] = force_screenshot

        if meta["file_size"] == 0:
            if should_finalize:
                self._move_to_heavy(file_path, subdir="errors")
                raise RuntimeError(bt("err_empty_file_moved"))
            raise RuntimeError(bt("err_empty_file_skipped"))

        if meta["file_size"] > MAX_BOT_UPLOAD_BYTES:
            mb = round(meta["file_size"] / (1024 * 1024), 1)
            if read_only:
                self._register_external_heavy(
                    file_path,
                    meta,
                    custom_tags=custom_tags,
                    folder_album=clean_album,
                )
                heavy_msg = bt("err_too_large_queued", mb=mb)
            elif should_finalize:
                self._move_to_heavy(file_path)
                heavy_msg = bt("err_too_large_moved", mb=mb)
            else:
                heavy_msg = bt("err_too_large_limit", mb=mb)
            _log_event(f"SKIP >47MiB: {meta['filename']} ({mb} MB)")
            return {
                "status": "heavy_file",
                "reason": "too_large",
                "filename": meta["filename"],
                "file_size": meta["file_size"],
                "message": heavy_msg,
            }

        sha = await asyncio.to_thread(compute_sha256, file_path)
        while True:
            wait_evt: Optional[asyncio.Event] = None
            async with self._inflight_lock:
                existing_id = db.find_item_id_by_sha_or_meta(sha, meta["filename"], meta["file_size"])
                if existing_id is not None:
                    if clean_album:
                        await asyncio.to_thread(self._ensure_item_in_album, clean_album, existing_id)
                    if should_finalize:
                        self._finalize_local_file(file_path, meta, delete_after=effective_delete)
                    return {"status": "skipped", "reason": "duplicate", "filename": meta["filename"]}
                wait_evt = self._inflight_hashes.get(sha)
                if wait_evt is None:
                    self._inflight_hashes[sha] = asyncio.Event()
                    break
            # Another worker is uploading the exact same file right now — wait so we don't drop its album link or finalize early
            await wait_evt.wait()

        self._active_uploads += 1
        try:
            taken_dt: datetime = meta["taken_at"]
            if clean_album:
                topic_title = format_folder_topic_title(clean_album)
                topic_id = await self.get_or_create_topic(
                    topic_title,
                    kind="folder",
                    check_stop=check_stop,
                )
            elif meta["is_screenshot"]:
                scr_title = screenshots_topic_title()
                topic_id = await self.get_or_create_topic(scr_title, kind="screenshots", check_stop=check_stop)
                topic_title = scr_title
            else:
                topic_title = format_month_topic_title(taken_dt)
                topic_id = await self.get_or_create_topic(
                    topic_title,
                    kind="month",
                    year=taken_dt.year,
                    month=taken_dt.month,
                    check_stop=check_stop,
                )

            # Generate crisp 1024px local thumbnail + compact <=320px/<=190KB thumbnail for Telegram
            thumb_path = await asyncio.to_thread(generate_thumbnail, file_path, sha[:20], LOCAL_THUMB_MAX_DIM)
            tg_thumb_bytes: Optional[bytes] = None
            if thumb_path and thumb_path.exists():
                tg_thumb_bytes = await asyncio.to_thread(make_telegram_thumb_bytes, thumb_path)

            tags_list = [t.strip() for t in re.split(r"[\s,]+", custom_tags) if t.strip()]
            normalized_tags = [t if t.startswith("#") else f"#{t}" for t in tags_list]
            scr_tag = screenshot_tag()
            if meta["is_screenshot"] and scr_tag not in normalized_tags and "#скриншот" not in normalized_tags and "#screenshot" not in normalized_tags:
                normalized_tags.append(scr_tag)
            tags_str = " ".join(normalized_tags)

            meta_payload = {
                "taken": taken_dt.isoformat(timespec="seconds"),
                "w": meta["width"],
                "h": meta["height"],
                "screen": bool(meta["is_screenshot"]),
                "sha": sha[:24],
                "type": meta["media_type"],
                "cam": meta.get("camera"),
                "dur": meta.get("duration"),
            }
            if clean_album:
                meta_payload["album"] = clean_album
            caption = _build_tgcloud_caption(taken_dt, meta["filename"], tags_str, meta_payload)

            params: Dict[str, Any] = {
                "chat_id": str(chat_id),
                "caption": caption,
                "disable_content_type_detection": "true",
            }
            if topic_id > 0:
                params["message_thread_id"] = str(topic_id)

            msg = None
            net_retries = 0
            topic_recreated = False
            topic_reopened = False
            while True:
                await self._wait_flood_if_needed(check_stop=check_stop)
                if progress_cb is not None:
                    progress_cb(0, meta["file_size"])
                try:
                    with file_path.open("rb") as doc_f:
                        upload_stream: Any = (
                            _ProgressFileReader(doc_f, meta["file_size"], progress_cb)
                            if progress_cb is not None
                            else doc_f
                        )
                        files: Dict[str, Any] = {
                            "document": (meta["filename"], upload_stream, meta["mime_type"]),
                        }
                        if tg_thumb_bytes:
                            files["thumbnail"] = ("thumb.jpg", tg_thumb_bytes, "image/jpeg")
                        msg = _require_dict_result(
                            await self._call(token, "sendDocument", params=params, files=files, timeout=240.0),
                            "message_id",
                        )
                    break
                except TelegramUploadTooLargeError as e:
                    _log_event(f"sendDocument HTTP 413 on {meta['filename']}: {e}")
                    mb = round(meta["file_size"] / (1024 * 1024), 1)
                    if read_only:
                        self._register_external_heavy(
                            file_path,
                            meta,
                            custom_tags=custom_tags,
                            folder_album=clean_album,
                        )
                        err_413_msg = bt("err_upload_413_queued", mb=mb)
                    else:
                        self._move_to_heavy(file_path)
                        err_413_msg = bt("err_upload_413_moved", mb=mb)
                    return {
                        "status": "heavy_file",
                        "reason": "too_large",
                        "filename": meta["filename"],
                        "file_size": meta["file_size"],
                        "message": err_413_msg,
                    }
                except RetryableNetworkError as e:
                    net_retries += 1
                    _log_event(f"sendDocument network retry {net_retries}/5 on {meta['filename']}: {e}")
                    if net_retries >= 5:
                        raise RuntimeError(bt("err_network_retries", err=e)) from e
                    wait_sec = min(60, 4 * net_retries)
                    self.upload_state["status_text"] = bt("status_net_retry", sec=wait_sec, name=meta["filename"])
                    await self._sleep_interruptible(wait_sec, check_stop=check_stop)
                except RuntimeError as e:
                    if str(e).startswith("RETRY_AFTER:"):
                        sec = int(str(e).split(":")[1])
                        self._record_flood(sec)
                        self.upload_state["status_text"] = bt("status_flood_wait", sec=sec)
                        _log_event(f"sendDocument RETRY_AFTER {sec}s on {meta['filename']}")
                        await self._wait_flood_if_needed(check_stop=check_stop)
                        continue
                    if not topic_reopened and topic_id > 0 and _is_topic_closed_error(e):
                        topic_reopened = True
                        _log_event(f"Topic {topic_title} ({topic_id}) closed in Telegram; reopening...")
                        try:
                            await self._call(
                                token,
                                "reopenForumTopic",
                                {"chat_id": int(chat_id), "message_thread_id": int(topic_id)},
                                timeout=20.0,
                            )
                            continue
                        except Exception as reopen_err:
                            _log_event(f"reopenForumTopic failed for {topic_title} ({topic_id}): {reopen_err}")
                            raise
                    if not topic_recreated and topic_id > 0 and _is_missing_thread_error(e):
                        topic_recreated = True
                        _log_event(f"Topic {topic_title} ({topic_id}) missing in Telegram; recreating...")
                        db.delete_topic_record(topic_id)
                        if clean_album:
                            topic_id = await self.get_or_create_topic(topic_title, kind="folder", check_stop=check_stop)
                        elif meta["is_screenshot"]:
                            topic_id = await self.get_or_create_topic(screenshots_topic_title(), kind="screenshots", check_stop=check_stop)
                        else:
                            topic_id = await self.get_or_create_topic(
                                topic_title,
                                kind="month",
                                year=taken_dt.year,
                                month=taken_dt.month,
                                check_stop=check_stop,
                            )
                        params["message_thread_id"] = str(topic_id)
                        continue
                    _log_event(f"sendDocument API error on {meta['filename']}: {e}")
                    # Never quarantine healthy non-empty files into hidden heavy_files/errors/ on API errors
                    raise

            doc_obj = (
                msg.get("document")
                or msg.get("animation")
                or msg.get("video")
                or msg.get("sticker")
                or msg.get("audio")
                or {}
            )
            bot_file_id = doc_obj.get("file_id", "")
            thumb_obj = doc_obj.get("thumbnail") or doc_obj.get("thumb") or {}
            thumb_file_id = thumb_obj.get("file_id", "")

            item_id = db.upsert_item(
                {
                    "msg_id": int(msg["message_id"]),
                    "topic_id": topic_id,
                    "filename": meta["filename"],
                    "media_type": meta["media_type"],
                    "mime_type": meta["mime_type"],
                    "file_size": meta["file_size"],
                    "sha256": sha,
                    "width": meta["width"],
                    "height": meta["height"],
                    "taken_at": taken_dt.isoformat(timespec="seconds"),
                    "is_screenshot": meta["is_screenshot"],
                    "tags": tags_str,
                    "thumb_path": thumb_path.name if thumb_path else None,
                    "duration": meta.get("duration"),
                    "camera": meta.get("camera"),
                    "gps_lat": meta.get("gps_lat"),
                    "gps_lon": meta.get("gps_lon"),
                    "bot_file_id": bot_file_id or None,
                    "thumb_file_id": thumb_file_id or None,
                }
            )
            if clean_album:
                await asyncio.to_thread(self._ensure_item_in_album, clean_album, item_id)

            if cfg.get("bot_id") and not db.get_db_meta("bot_id"):
                db.set_db_meta("bot_id", str(cfg["bot_id"]))
            if cfg.get("bot_chat_id") and not db.get_db_meta("bot_chat_id"):
                db.set_db_meta("bot_chat_id", str(cfg["bot_chat_id"]))

            if should_finalize:
                self._finalize_local_file(file_path, meta, delete_after=effective_delete)

            return {
                "status": "uploaded",
                "item_id": item_id,
                "msg_id": int(msg["message_id"]),
                "topic_title": topic_title,
                "album_name": clean_album,
                "filename": meta["filename"],
            }
        finally:
            self._active_uploads = max(0, self._active_uploads - 1)
            async with self._inflight_lock:
                evt = self._inflight_hashes.pop(sha, None)
                if evt is not None:
                    evt.set()

    def _get_bot_file_id(self, msg_id: int) -> Optional[str]:
        with db.get_conn() as conn:
            row = conn.execute("SELECT bot_file_id FROM items WHERE msg_id = ?", (msg_id,)).fetchone()
            if row and row["bot_file_id"]:
                return str(row["bot_file_id"])
        return None

    async def _recover_bot_file_id(
        self,
        token: str,
        chat_id: int,
        item_id: Optional[int],
        msg_id: int,
    ) -> Optional[str]:
        """Тихо восстанавливает bot_file_id через forwardMessage + deleteMessage и сохраняет в БД."""
        fwd_msg_id: Optional[int] = None
        try:
            fwd = _require_dict_result(await self._call(
                token,
                "forwardMessage",
                {
                    "chat_id": chat_id,
                    "from_chat_id": chat_id,
                    "message_id": msg_id,
                    "disable_notification": True,
                },
                timeout=30.0,
            ))
            fwd_msg_id = fwd.get("message_id")
            file_id: Optional[str] = None
            for key in ("document", "video", "animation", "audio", "voice", "video_note"):
                obj = fwd.get(key)
                if isinstance(obj, dict) and obj.get("file_id"):
                    file_id = str(obj["file_id"])
                    break
            if not file_id and isinstance(fwd.get("photo"), list) and fwd["photo"]:
                best = fwd["photo"][-1]
                if isinstance(best, dict) and best.get("file_id"):
                    file_id = str(best["file_id"])
            if file_id:
                with db.write_conn() as conn:
                    if item_id is not None:
                        conn.execute("UPDATE items SET bot_file_id = ? WHERE id = ?", (file_id, int(item_id)))
                    else:
                        conn.execute("UPDATE items SET bot_file_id = ? WHERE msg_id = ?", (file_id, int(msg_id)))
                    db._append_meta_msg_ids(conn, "cloud_sync_dirty_msg_ids", [int(msg_id)])
                return file_id
            return None
        except Exception as e:
            _log_event(f"Failed to recover bot_file_id for msg_id={msg_id}: {e}")
            return None
        finally:
            if fwd_msg_id:
                try:
                    await self._call(
                        token,
                        "deleteMessage",
                        {"chat_id": chat_id, "message_id": int(fwd_msg_id)},
                        timeout=15.0,
                    )
                except Exception:
                    pass

    @staticmethod
    def _finalize_local_file(file_path: Path, meta: Dict[str, Any], delete_after: bool = False) -> None:
        try:
            if not file_path.exists():
                return
            if delete_after:
                file_path.unlink(missing_ok=True)
                return
            taken_dt = meta["taken_at"]
            if isinstance(taken_dt, str):
                taken_dt = datetime.fromisoformat(taken_dt[:19])
            sub = screenshots_topic_title() if meta.get("is_screenshot") else f"{taken_dt.year}-{taken_dt.month:02d}"
            target_dir = UPLOADED_DIR / sub
            dst = _unique_dest_path(target_dir, file_path.name)
            shutil.move(str(file_path), str(dst))
        except Exception as e:
            _log_event(f"Finalize local file error ({file_path.name}): {e}")

    @staticmethod
    def _is_inside_heavy_dir(file_path: Path) -> bool:
        """Defense-in-depth guard: True only if file_path physically lives inside HEAVY_DIR."""
        try:
            heavy_root = HEAVY_DIR.resolve()
            resolved = file_path.resolve()
            return heavy_root in resolved.parents
        except OSError:
            return False

    @staticmethod
    def _move_to_heavy(file_path: Path, subdir: Optional[str] = None) -> Path:
        target = (HEAVY_DIR / subdir) if subdir else HEAVY_DIR
        target.mkdir(parents=True, exist_ok=True)
        # Check disk space if moving across volumes (same-volume rename uses 0 bytes)
        try:
            src_st = file_path.stat()
            dst_st = target.stat()
            if src_st.st_dev != dst_st.st_dev and not has_enough_disk_space(target, src_st.st_size):
                raise RuntimeError(bt("err_disk_full"))
        except RuntimeError:
            raise
        except OSError:
            pass
        dst = _unique_dest_path(target, file_path.name)
        try:
            shutil.move(str(file_path), str(dst))
        except Exception:
            if dst.exists() and file_path.exists():
                dst.unlink(missing_ok=True)
            raise
        return dst

    @staticmethod
    def _register_external_heavy(
        file_path: Path,
        meta: Dict[str, Any],
        custom_tags: str = "",
        folder_album: Optional[str] = None,
    ) -> int:
        """Zero-copy registration of an external/picked-folder >47 MiB file into heavy_pending (strictly read-only)."""
        taken_dt = meta["taken_at"]
        taken_iso = taken_dt.isoformat(timespec="seconds") if isinstance(taken_dt, datetime) else str(taken_dt)[:19]
        tags_list = [t.strip() for t in re.split(r"[\s,]+", custom_tags or "") if t.strip()]
        normalized_tags = [t if t.startswith("#") else f"#{t}" for t in tags_list]
        scr_tag = screenshot_tag()
        if meta.get("is_screenshot") and scr_tag not in normalized_tags and "#скриншот" not in normalized_tags and "#screenshot" not in normalized_tags:
            normalized_tags.append(scr_tag)
        return db.upsert_heavy_pending(
            {
                "local_path": str(file_path.resolve()),
                "filename": meta["filename"],
                "norm_name": _norm_filename(meta["filename"]),
                "file_size": int(meta["file_size"]),
                "media_type": meta["media_type"],
                "mime_type": meta.get("mime_type"),
                "width": meta.get("width"),
                "height": meta.get("height"),
                "taken_at": taken_iso,
                "is_screenshot": bool(meta.get("is_screenshot")),
                "duration": meta.get("duration"),
                "camera": meta.get("camera"),
                "gps_lat": meta.get("gps_lat"),
                "gps_lon": meta.get("gps_lon"),
                "tags": " ".join(normalized_tags),
                "source_mode": "external",
                "prepared": False,
                "folder_album": (folder_album or "").strip() or None,
            }
        )

    def _collect_unified_heavy_entries(self) -> List[Dict[str, Any]]:
        """
        Builds the unified ordered queue of large (>47 MiB) files across:
          1) External read-only paths queued in DB (zero-copy — originals stay untouched on external drives/folders)
          2) Physical files in heavy_files/ (from inbox/ or browser uploads)
        """
        disk_files = self.scan_heavy_files()
        disk_map: Dict[str, Path] = {}
        for fp in disk_files:
            try:
                disk_map[str(fp.resolve())] = fp
            except OSError:
                disk_map[str(fp)] = fp

        entries: List[Dict[str, Any]] = []
        seen_paths: set[str] = set()

        for row in db.list_heavy_pending():
            lp = str(row["local_path"])
            mode = row.get("source_mode") or "heavy_dir"
            if mode == "heavy_dir":
                if lp not in disk_map:
                    # File was removed/moved out of heavy_files/ manually
                    continue
                fp = disk_map[lp]
                try:
                    fsize = fp.stat().st_size
                except OSError:
                    continue
                entries.append(
                    {
                        "path": lp,
                        "filename": fp.name,
                        "file_size": fsize,
                        "source_mode": "heavy_dir",
                        "exists": True,
                        "pending_id": int(row["id"]),
                    }
                )
                seen_paths.add(lp)
            else:
                p = Path(lp)
                exists = False
                fsize = int(row.get("file_size") or 0)
                try:
                    if p.is_file():
                        exists = True
                        fsize = p.stat().st_size
                except OSError:
                    exists = False
                entries.append(
                    {
                        "path": lp,
                        "filename": row.get("filename") or p.name,
                        "file_size": fsize,
                        "source_mode": "external",
                        "exists": exists,
                        "pending_id": int(row["id"]),
                    }
                )
                seen_paths.add(lp)

        for lp, fp in disk_map.items():
            if lp in seen_paths:
                continue
            try:
                fsize = fp.stat().st_size
            except OSError:
                continue
            entries.append(
                {
                    "path": lp,
                    "filename": fp.name,
                    "file_size": fsize,
                    "source_mode": "heavy_dir",
                    "exists": True,
                    "pending_id": None,
                }
            )
            seen_paths.add(lp)

        # Prune copied-session cache so completed/removed files never skew counts
        if self._heavy_copied_paths:
            self._heavy_copied_paths.intersection_update(seen_paths)

        return entries

    def get_heavy_queue_summary(self) -> Dict[str, Any]:
        entries = self._collect_unified_heavy_entries()
        total = len(entries)
        heavy_dir_count = sum(1 for e in entries if e["source_mode"] == "heavy_dir")
        external_count = total - heavy_dir_count
        missing_count = sum(1 for e in entries if not e["exists"])
        over_2gb_count = sum(1 for e in entries if e["file_size"] > TELEGRAM_STD_MAX_BYTES and e["file_size"] <= TELEGRAM_PREMIUM_MAX_BYTES)
        over_4gb_count = sum(1 for e in entries if e["file_size"] > TELEGRAM_PREMIUM_MAX_BYTES)

        uncopied = [e for e in entries if e["path"] not in self._heavy_copied_paths]
        copied_count = total - len(uncopied)
        remaining_to_copy = len(uncopied)
        next_batch_count = min(HEAVY_COPY_BATCH_SIZE, remaining_to_copy)
        if next_batch_count > 0:
            next_batch_start = copied_count + 1
            next_batch_end = copied_count + next_batch_count
        else:
            next_batch_start = 0
            next_batch_end = 0

        return {
            "total_count": total,
            "heavy_dir_count": heavy_dir_count,
            "external_count": external_count,
            "missing_count": missing_count,
            "over_2gb_count": over_2gb_count,
            "over_4gb_count": over_4gb_count,
            "batch_size": HEAVY_COPY_BATCH_SIZE,
            "copied_count": copied_count,
            "remaining_to_copy": remaining_to_copy,
            "next_batch_start": next_batch_start,
            "next_batch_end": next_batch_end,
            "next_batch_count": next_batch_count,
            "all_copied": total > 0 and remaining_to_copy == 0,
            "topic_telegram_url": self.get_heavy_topic_telegram_url(),
            "files": [
                {
                    "index": idx,
                    "pending_id": e.get("pending_id"),
                    "name": e["filename"],
                    "folder": Path(e["path"]).parent.name or "",
                    "size": int(e["file_size"]),
                    "copied": e["path"] in self._heavy_copied_paths,
                    "exists": bool(e["exists"]),
                    "source_mode": e["source_mode"],
                }
                for idx, e in enumerate(entries)
            ],
        }

    def get_next_heavy_copy_batch(
        self,
        reset: bool = False,
        batch_size: int = HEAVY_COPY_BATCH_SIZE,
    ) -> Tuple[List[Path], List[Path], int, int, int]:
        """Returns (existing_paths, missing_paths, batch_start, batch_end, total_count) without mutating cursor yet."""
        if reset:
            self._heavy_copied_paths.clear()
        entries = self._collect_unified_heavy_entries()
        total = len(entries)
        uncopied = [e for e in entries if e["path"] not in self._heavy_copied_paths]
        if not uncopied and total > 0:
            # All batches were already copied; restart cleanly over whichever files are still remaining
            self._heavy_copied_paths.clear()
            uncopied = entries
        copied_before = total - len(uncopied)
        batch = uncopied[: max(1, int(batch_size))]
        existing: List[Path] = []
        missing: List[Path] = []
        for e in batch:
            p = Path(e["path"])
            if e["exists"] and p.is_file():
                existing.append(p)
            else:
                missing.append(p)
        batch_start = copied_before + 1 if batch else 0
        batch_end = copied_before + len(batch) if batch else 0
        return existing, missing, batch_start, batch_end, total

    def mark_heavy_paths_copied(self, paths: List[Path]) -> None:
        for p in paths:
            self._heavy_copied_paths.add(str(p))

    async def clear_external_heavy_queue(self) -> Dict[str, Any]:
        """Clears external read-only entries from the heavy queue without touching any files on disk."""
        removed = db.clear_heavy_pending(source_mode="external")
        summary = self.get_heavy_queue_summary()
        if summary["total_count"] == 0 and self.heavy_state.get("running"):
            await self.stop_heavy_poller()
        self.heavy_state["pending"] = summary["total_count"]
        if summary["total_count"] == 0:
            self.heavy_state["webhook_conflict"] = False
            if not self.heavy_state.get("restore_cloud_hint"):
                self.heavy_state["status_text"] = ""
            self.heavy_state["last_event"] = ""
            self._heavy_copied_paths.clear()
        return {"ok": True, "removed": removed, "summary": summary, "heavy": self.heavy_state}

    def scan_folder_report(self, folder_path: Path) -> Dict[str, Any]:
        """
        Strictly read-only recursive scan of any user folder. Never modifies, moves, or deletes any files (incl. .aae).
        Returns supported files, heavy count, unsupported non-hidden/non-AAE count & top extensions, and detected folder albums.
        """
        root = Path(folder_path)
        if not root.exists() or not root.is_dir():
            return {
                "files": [],
                "heavy_count": 0,
                "heavy_files": [],
                "unsupported_count": 0,
                "unsupported_exts": [],
                "album_names": [],
                "has_subfolders": False,
            }
        files: List[Path] = []
        heavy_count = 0
        heavy_files: List[Dict[str, Any]] = []
        unsupported_count = 0
        unsupported_ext_counts: Counter[str] = Counter()
        album_names: List[str] = []
        seen_albums: set[str] = set()
        has_subfolders = False

        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            # Skip hidden directories in-place (e.g. .git, .Spotlight-V100, .Trashes)
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            for fname in sorted(filenames):
                if fname.startswith("."):
                    continue
                p = Path(dirpath) / fname
                if not p.is_file():
                    continue
                ext = p.suffix.lower()
                if ext == ".aae":
                    continue
                if ext not in SUPPORTED_EXTS:
                    unsupported_count += 1
                    unsupported_ext_counts[ext or "(no ext)"] += 1
                    continue
                files.append(p)
                try:
                    fsize = p.stat().st_size
                    if fsize > MAX_BOT_UPLOAD_BYTES:
                        heavy_count += 1
                        heavy_files.append({"name": p.name, "size": int(fsize)})
                except OSError:
                    pass
                try:
                    rel_parent = p.parent.relative_to(root)
                    if rel_parent != Path(".") and rel_parent.parts:
                        has_subfolders = True
                except ValueError:
                    pass
                alb_name = resolve_folder_album_name(root, p)
                if alb_name not in seen_albums:
                    seen_albums.add(alb_name)
                    album_names.append(alb_name)

        heavy_files.sort(key=lambda item: item["size"], reverse=True)
        top_unsupported = [ext for ext, _ in unsupported_ext_counts.most_common(3)]
        return {
            "files": files,
            "heavy_count": heavy_count,
            "heavy_files": heavy_files,
            "unsupported_count": unsupported_count,
            "unsupported_exts": top_unsupported,
            "album_names": album_names,
            "has_subfolders": has_subfolders,
        }

    def scan_folder_files(self, folder_path: Path) -> List[Path]:
        """Strictly read-only recursive scan of any user folder. Never modifies, moves, or deletes any files (incl. .aae)."""
        return self.scan_folder_report(folder_path)["files"]

    def scan_inbox_files(self, tidy_aae: bool = False) -> List[Path]:
        """Scans inbox/ ignoring files still being copied (<3s old). Only tidies Apple .AAE when tidy_aae=True."""
        ensure_directories()
        now = time.time()
        delete_after = bool(load_config().get("delete_after_upload", False)) if tidy_aae else False
        files: List[Path] = []
        for p in sorted(INBOX_DIR.rglob("*")):
            if not p.is_file() or p.name.startswith("."):
                continue
            if p.suffix.lower() == ".aae":
                if tidy_aae:
                    try:
                        age = now - p.stat().st_mtime
                        if not (-2.0 <= age < 5.0):
                            if delete_after:
                                p.unlink(missing_ok=True)
                            else:
                                aae_dir = UPLOADED_DIR / "_aae"
                                dst = _unique_dest_path(aae_dir, p.name)
                                shutil.move(str(p), str(dst))
                    except OSError:
                        pass
                continue
            if p.suffix.lower() not in SUPPORTED_EXTS:
                continue
            try:
                age = now - p.stat().st_mtime
                # Only skip files actively being written now ([-2s, +3s)); never block files
                # whose mtime is ahead because a phone/camera clock is faster than the PC clock.
                if -2.0 <= age < 3.0:
                    continue
            except OSError:
                continue
            files.append(p)
        return files

    def scan_heavy_files(self) -> List[Path]:
        """Scans heavy_files/ excluding heavy_files/errors/ and hidden files."""
        ensure_directories()
        errors_dir = (HEAVY_DIR / "errors").resolve()
        files: List[Path] = []
        for p in sorted(HEAVY_DIR.rglob("*")):
            if not p.is_file() or p.name.startswith("."):
                continue
            try:
                if errors_dir in p.resolve().parents:
                    continue
            except OSError:
                continue
            if p.suffix.lower() in SUPPORTED_EXTS:
                files.append(p)
        return files

    async def _run_upload_batch_background(
        self,
        *,
        files: List[Path],
        tags: str,
        start_text: str,
        move_after: bool,
        delete_after: bool,
        read_only: bool,
        source_folder: Optional[Path],
        preserve_folders: bool,
        initial_heavy_count: int = 0,
    ) -> None:
        """Shared background uploader for both inbox/ and read-only external folders."""
        if not files:
            return
        cfg = load_config()
        concurrency = max(1, min(4, int(cfg.get("upload_concurrency", 3))))
        total_with_heavy = len(files) + max(0, int(initial_heavy_count))
        file_sizes: Dict[str, int] = {}
        for fp in files:
            try:
                file_sizes[str(fp)] = max(0, int(fp.stat().st_size))
            except OSError:
                file_sizes[str(fp)] = 0
        batch_total_bytes = sum(file_sizes.values())
        completed_bytes = 0
        active_bytes: Dict[str, int] = {}

        def _refresh_byte_progress(active_name: str = "") -> None:
            sent_total = min(batch_total_bytes, completed_bytes + sum(active_bytes.values()))
            self.upload_state["bytes_sent"] = sent_total
            self.upload_state["bytes_total"] = batch_total_bytes

        self._last_active_status_text = start_text
        self.paused = False
        self.stop_requested = False
        self._stop_event = asyncio.Event()
        self.upload_state.update(
            {
                "running": True,
                "paused": False,
                "stopped": False,
                "total": total_with_heavy,
                "done": 0,
                "skipped": 0,
                "failed": 0,
                "heavy": max(0, int(initial_heavy_count)),
                "bytes_sent": 0,
                "bytes_total": batch_total_bytes,
                "current_file": "",
                "status_text": start_text,
                "last_error": "",
            }
        )

        heavy_added = max(0, int(initial_heavy_count))
        queue: asyncio.Queue[Path] = asyncio.Queue()
        for fp in files:
            queue.put_nowait(fp)

        async def _worker() -> None:
            nonlocal heavy_added, completed_bytes
            while not self.stop_requested:
                try:
                    fp = queue.get_nowait()
                except asyncio.QueueEmpty:
                    return
                try:
                    while self.paused and not self.stop_requested:
                        self.upload_state["paused"] = True
                        done_so_far = (
                            self.upload_state["done"]
                            + self.upload_state["skipped"]
                            + self.upload_state["failed"]
                            + self.upload_state["heavy"]
                        )
                        self.upload_state["status_text"] = bt("upload_paused_progress", done=done_so_far, total=total_with_heavy)
                        try:
                            await self._sleep_interruptible(0.5, check_stop=True)
                        except _UploadStoppedError:
                            return
                    if self.stop_requested:
                        return
                    self.upload_state["paused"] = False
                    try:
                        await self._wait_flood_if_needed(check_stop=True)
                    except _UploadStoppedError:
                        return

                    self.upload_state["current_file"] = fp.name
                    file_key = str(fp)
                    file_size = file_sizes.get(file_key, 0)
                    folder_hint = resolve_folder_album_name(source_folder, fp) if source_folder else None
                    folder_album = folder_hint if (source_folder and preserve_folders) else None

                    def _on_file_progress(sent: int, total: int, _k: str = file_key, _name: str = fp.name, _sz: int = file_size) -> None:
                        clamped = max(0, min(int(sent), int(total or _sz or sent)))
                        active_bytes[_k] = clamped
                        _refresh_byte_progress(_name)

                    try:
                        res = await self.upload_single_file(
                            fp,
                            custom_tags=tags,
                            move_after=move_after,
                            delete_after=delete_after,
                            read_only=read_only,
                            folder_album=folder_album,
                            folder_hint=folder_hint,
                            check_stop=True,
                            progress_cb=_on_file_progress,
                        )
                        st = res.get("status")
                        if st == "skipped":
                            self.upload_state["skipped"] += 1
                        elif st == "heavy_file":
                            heavy_added += 1
                            self.upload_state["heavy"] += 1
                        else:
                            self.upload_state["done"] += 1
                    except (asyncio.CancelledError, _UploadStoppedError):
                        active_bytes.pop(file_key, None)
                        return
                    except Exception as e:
                        self.upload_state["failed"] += 1
                        self.upload_state["last_error"] = f"{fp.name}: {redact_token(str(e))}"
                    active_bytes.pop(file_key, None)
                    completed_bytes += file_size
                    self.upload_state["bytes_sent"] = min(batch_total_bytes, completed_bytes + sum(active_bytes.values()))
                    processed = (
                        self.upload_state["done"]
                        + self.upload_state["skipped"]
                        + self.upload_state["failed"]
                        + self.upload_state["heavy"]
                    )
                    next_status = bt("upload_progress", processed=processed, total=total_with_heavy, name=fp.name)
                    self._last_active_status_text = next_status
                    if not self.stop_requested and not self.paused:
                        self.upload_state["status_text"] = next_status
                finally:
                    queue.task_done()

        try:
            workers = [asyncio.create_task(_worker()) for _ in range(min(concurrency, len(files)))]
            self._active_upload_tasks = workers
            await asyncio.gather(*workers, return_exceptions=True)
            if self.upload_state["done"] > 0 and not self.stop_requested:
                await asyncio.to_thread(db.pair_live_photos)
        finally:
            self._active_upload_tasks = []
            was_stopped = self.stop_requested
            self.stop_requested = False
            self.paused = False
            self._stop_event = None
            self._last_active_status_text = ""
            self.upload_state["running"] = False
            self.upload_state["paused"] = False
            self.upload_state["stopped"] = was_stopped
            self.upload_state["bytes_sent"] = 0
            self.upload_state["bytes_total"] = 0
            self.upload_state["current_file"] = ""
            if was_stopped:
                key = "upload_stopped_heavy" if heavy_added > 0 else "upload_stopped"
            else:
                key = "upload_done_heavy" if heavy_added > 0 else "upload_done"
            self.upload_state["status_text"] = bt(
                key,
                done=self.upload_state["done"],
                skipped=self.upload_state["skipped"],
                failed=self.upload_state["failed"],
                heavy=heavy_added,
            )
            _log_event(self.upload_state["status_text"])
            if self.upload_state["done"] > 0:
                self.schedule_auto_backup(delay_sec=5.0)
                try:
                    from .cloud_sync import cloud_sync_manager
                    cloud_sync_manager.maybe_start_auto_sync()
                except Exception:
                    pass

    async def process_inbox_background(self, tags: str = "") -> None:
        async with self._upload_start_lock:
            if self.upload_state["running"]:
                return
            self.upload_state["running"] = True
            self.upload_state["bytes_sent"] = 0
            self.upload_state["bytes_total"] = 0
            self._upload_done_event.clear()
        try:
            files = await asyncio.to_thread(self.scan_inbox_files, True)
            if not files:
                return
            cfg = load_config()
            concurrency = max(1, min(4, int(cfg.get("upload_concurrency", 3))))
            await self._run_upload_batch_background(
                files=files,
                tags=tags,
                start_text=bt("upload_starting_inbox", total=len(files), conc=concurrency),
                move_after=bool(cfg.get("move_after_upload", True)),
                delete_after=bool(cfg.get("delete_after_upload", False)),
                read_only=False,
                source_folder=None,
                preserve_folders=False,
            )
        finally:
            self.upload_state["running"] = False
            self._upload_done_event.set()

    async def process_folder_background(
        self,
        folder_path: Path,
        tags: str = "",
        preserve_folders: bool = False,
        pre_scanned_files: Optional[List[Path]] = None,
    ) -> None:
        """Uploads all supported media from an external folder in strict read-only mode (originals stay untouched)."""
        async with self._upload_start_lock:
            if self.upload_state["running"]:
                return
            self.upload_state["running"] = True
            self.upload_state["bytes_sent"] = 0
            self.upload_state["bytes_total"] = 0
            self._upload_done_event.clear()
        try:
            folder = Path(folder_path)
            files = (
                list(pre_scanned_files)
                if pre_scanned_files is not None
                else await asyncio.to_thread(self.scan_folder_files, folder)
            )
            if not files:
                return
            cfg = load_config()
            auto_scr = bool(cfg.get("auto_detect_screenshots", True))
            normal_files: List[Path] = []
            heavy_candidates: List[Path] = []
            for fp in files:
                try:
                    if fp.stat().st_size > MAX_BOT_UPLOAD_BYTES:
                        heavy_candidates.append(fp)
                        continue
                except OSError:
                    pass
                normal_files.append(fp)

            pre_registered_heavy = 0
            if heavy_candidates:
                for hfp in heavy_candidates:
                    folder_hint = resolve_folder_album_name(folder, hfp)
                    folder_album = folder_hint if preserve_folders else None
                    try:
                        meta = await asyncio.to_thread(
                            inspect_media_file,
                            hfp,
                            auto_scr,
                            folder_hint,
                        )
                        self._register_external_heavy(
                            hfp,
                            meta,
                            custom_tags=tags,
                            folder_album=folder_album,
                        )
                        pre_registered_heavy += 1
                    except Exception as e:
                        _log_event(f"WARN pre-register heavy {hfp.name}: {redact_token(str(e))}")
                        normal_files.append(hfp)
                if pre_registered_heavy > 0:
                    try:
                        await self.get_or_create_topic(self.get_active_heavy_topic_title(), kind="heavy_inbox")
                    except Exception as e:
                        _log_event(f"WARN pre-create heavy topic: {redact_token(str(e))}")

            if not normal_files:
                self.upload_state.update(
                    {
                        "total": pre_registered_heavy,
                        "done": 0,
                        "skipped": 0,
                        "failed": 0,
                        "heavy": pre_registered_heavy,
                        "current_file": "",
                        "status_text": bt(
                            "upload_done_heavy",
                            done=0,
                            skipped=0,
                            failed=0,
                            heavy=pre_registered_heavy,
                        ),
                    }
                )
                return

            await self._run_upload_batch_background(
                files=normal_files,
                tags=tags,
                start_text=bt("upload_starting_folder", total=len(normal_files) + pre_registered_heavy, name=(folder.name or str(folder))),
                move_after=False,
                delete_after=False,
                read_only=True,
                source_folder=folder,
                preserve_folders=preserve_folders,
                initial_heavy_count=pre_registered_heavy,
            )
        finally:
            self.upload_state["running"] = False
            self._upload_done_event.set()

    async def resolve_download_url(self, item: Dict[str, Any]) -> Tuple[str, Optional[int]]:
        """Pre-validates 20 MB Bot API download limit and calls getFile BEFORE streaming."""
        cfg = load_config()
        token = (cfg.get("bot_token") or "").strip()
        chat_id = cfg.get("bot_chat_id")
        tg_url = format_telegram_link(chat_id, item.get("msg_id"), item.get("topic_id"))

        if int(item.get("file_size") or 0) > MAX_BOT_DOWNLOAD_BYTES:
            raise TelegramTooLargeError(
                bt("err_file_over_20mb"),
                telegram_url=tg_url,
            )

        file_id = item.get("bot_file_id") or self._get_bot_file_id(int(item["msg_id"]))
        if not file_id and chat_id and item.get("msg_id"):
            file_id = await self._recover_bot_file_id(token, int(chat_id), item.get("id"), int(item["msg_id"]))
        if not file_id:
            raise TelegramTooLargeError(bt("err_no_file_id"), telegram_url=tg_url)

        try:
            info = _require_dict_result(await self._call(token, "getFile", {"file_id": file_id}, timeout=30.0))
        except RuntimeError as e:
            low = str(e).lower()
            if "too big" in low or "file is too big" in low:
                raise TelegramTooLargeError(
                    bt("err_tg_reject_20mb"),
                    telegram_url=tg_url,
                ) from e
            if "wrong file_id" in low or "wrong file identifier" in low or "invalid file_id" in low:
                raise TelegramTooLargeError(
                    bt("err_wrong_bot_file"),
                    telegram_url=tg_url,
                ) from e
            raise

        file_path = info.get("file_path")
        if not file_path:
            raise TelegramTooLargeError(
                bt("err_no_file_path"),
                telegram_url=tg_url,
            )

        url = self._file_url(token, file_path)
        return url, info.get("file_size")

    async def stream_from_url(self, url: str) -> AsyncIterator[bytes]:
        client = self._get_client()
        try:
            async with client.stream(
                "GET", url, timeout=httpx.Timeout(connect=20.0, read=180.0, write=60.0, pool=30.0)
            ) as resp:
                resp.raise_for_status()
                raw_cl = (resp.headers.get("content-length") or "").strip()
                expected_bytes = int(raw_cl) if raw_cl.isdigit() else 0
                received = 0
                async for chunk in resp.aiter_bytes(chunk_size=256 * 1024):
                    received += len(chunk)
                    yield chunk
                if expected_bytes > 0 and received < expected_bytes:
                    raise RuntimeError(
                        bt("err_tg_download", err=f"truncated stream ({received}/{expected_bytes})")
                    )
        except httpx.HTTPError as e:
            raise RuntimeError(bt("err_tg_download", err=redact_token(str(e)))) from None

    async def _download_file_id_bytes(self, file_id: str) -> Optional[bytes]:
        cfg = load_config()
        token = (cfg.get("bot_token") or "").strip()
        if not token or not file_id:
            return None
        info = _require_dict_result(await self._call(token, "getFile", {"file_id": file_id}, timeout=25.0))
        file_path = info.get("file_path")
        if not file_path:
            return None
        url = self._file_url(token, file_path)
        client = self._get_client()
        try:
            resp = await client.get(url, timeout=60.0)
            resp.raise_for_status()
            return resp.content
        except httpx.HTTPError as e:
            raise RetryableNetworkError(redact_token(str(e), token)) from None

    async def ensure_thumbnail_on_disk(self, safe_name: str) -> Optional[Path]:
        """Lazily recovers a missing local thumbnail (1024px from original photo <=20MB, else thumb_file_id/thumb_blob)."""
        if not safe_name or "/" in safe_name or "\\" in safe_name or ".." in safe_name or Path(safe_name).name != safe_name:
            return None
        dst_path = THUMBS_DIR / safe_name
        if dst_path.exists() and dst_path.stat().st_size > 0:
            return dst_path

        # Check DB before creating a lock so random 404 requests never populate _thumb_locks
        info = db.get_item_thumb_info(safe_name)
        if not info:
            return None

        lock = self._thumb_locks.get(safe_name)
        if lock is None:
            lock = asyncio.Lock()
            self._thumb_locks[safe_name] = lock
        async with lock:
            if dst_path.exists() and dst_path.stat().st_size > 0:
                return dst_path

            async with self._thumb_sem:
                ensure_directories()
                media_type = info.get("media_type")
                file_size = int(info.get("file_size") or 0)
                bot_file_id = info.get("bot_file_id")
                thumb_file_id = info.get("thumb_file_id")
                thumb_blob = info.get("thumb_blob")

                # 1) Photos <= 20 MB: regenerate crisp 1024px thumbnail from original
                if media_type == "photo" and bot_file_id and 0 < file_size <= MAX_BOT_DOWNLOAD_BYTES:
                    try:
                        await self._wait_flood_if_needed()
                        if file_size > 5 * 1024 * 1024:
                            async with self._large_photo_thumb_sem:
                                raw = await self._download_file_id_bytes(bot_file_id)
                                out = (
                                    await asyncio.to_thread(generate_thumb_from_bytes, raw, dst_path, LOCAL_THUMB_MAX_DIM)
                                    if raw
                                    else None
                                )
                        else:
                            raw = await self._download_file_id_bytes(bot_file_id)
                            out = (
                                await asyncio.to_thread(generate_thumb_from_bytes, raw, dst_path, LOCAL_THUMB_MAX_DIM)
                                if raw
                                else None
                            )
                        if out and out.exists():
                            return out
                    except RetryableNetworkError as e:
                        # Transient network error: do NOT permanently cache blurry 320px thumb on disk
                        _log_event(f"Lazy 1024px thumb network retry needed for {safe_name}: {e}")
                        return None
                    except Exception as e:
                        if str(e).startswith("RETRY_AFTER:"):
                            sec = int(str(e).split(":")[1])
                            self._record_flood(sec)
                            _log_event(f"Lazy 1024px thumb RETRY_AFTER {sec}s for {safe_name}; skipping 320px poison")
                            return None
                        _log_event(f"Lazy 1024px thumb regen failed for {safe_name}: {e}")

                # 2) Videos / >20 MB / fallback: download thumb_file_id
                if thumb_file_id:
                    tmp = dst_path.with_name(f".{dst_path.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp.jpg")
                    try:
                        raw = await self._download_file_id_bytes(thumb_file_id)
                        if raw:
                            tmp.write_bytes(raw)
                            os.replace(tmp, dst_path)
                            return dst_path
                    except Exception as e:
                        _log_event(f"Lazy thumb_file_id fetch failed for {safe_name}: {e}")
                    finally:
                        tmp.unlink(missing_ok=True)

                # 3) Embedded SQLite thumb_blob (used for >47 MiB heavy videos without Telegram thumb_file_id)
                if thumb_blob:
                    tmp = dst_path.with_name(f".{dst_path.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp.jpg")
                    try:
                        tmp.write_bytes(bytes(thumb_blob))
                        os.replace(tmp, dst_path)
                        return dst_path
                    except Exception:
                        pass
                    finally:
                        tmp.unlink(missing_ok=True)

            return None

    async def restore_trash_items(self, item_ids: Optional[List[int]] = None) -> int:
        """Restores trashed items serialized under _trash_lock so it never races with purge_trash_items."""
        async with self._trash_lock:
            return await asyncio.to_thread(db.restore_trash_items, item_ids)

    @staticmethod
    def _is_older_than_47h(item: Dict[str, Any]) -> bool:
        raw = str(item.get("uploaded_at") or "").strip()
        if not raw:
            return True
        try:
            dt = datetime.fromisoformat(raw[:19].replace(" ", "T"))
            # SQLite CURRENT_TIMESTAMP is UTC; if PC clock jumped backward (>60s), treat as old to stay safe
            age_sec = (datetime.now(timezone.utc).replace(tzinfo=None) - dt).total_seconds()
            return age_sec < -60.0 or age_sec >= 47 * 3600
        except Exception:
            return True

    async def purge_trash_items(
        self,
        item_ids: Optional[List[int]] = None,
        older_than_hours: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Permanently removes trashed items from Telegram (deleteMessages + >48h editMessageMedia) and local DB."""
        async with self._trash_lock:
            items = db.get_trash_items_for_purge(item_ids=item_ids, older_than_hours=older_than_hours)
            if not items:
                return {"ok": True, "purged": 0, "replaced_via_edit": 0, "failed_telegram": []}

            cfg = load_config()
            token = (cfg.get("bot_token") or "").strip()
            chat_id = cfg.get("bot_chat_id")
            replaced_via_edit = 0
            failed_telegram: List[Dict[str, Any]] = []
            succeeded_msg_ids: set[int] = set()
            failed_msg_ids: set[int] = set()

            if token and chat_id:
                by_msg_id = {int(it["msg_id"]): it for it in items if it.get("msg_id")}
                fresh_msg_ids = [mid for mid, it in by_msg_id.items() if not self._is_older_than_47h(it)]
                old_msg_ids = [mid for mid, it in by_msg_id.items() if self._is_older_than_47h(it)]

                sem = asyncio.Semaphore(6)

                async def _delete_or_replace(mid: int) -> None:
                    nonlocal replaced_via_edit
                    async with sem:
                        try:
                            await self._call(
                                token,
                                "deleteMessage",
                                {"chat_id": int(chat_id), "message_id": mid},
                                timeout=15.0,
                            )
                            succeeded_msg_ids.add(mid)
                            return
                        except RetryableNetworkError as net_err:
                            # Network outage: NEVER wipe DB/local thumbs — leave safely in Trash for retry!
                            _log_event(f"deleteMessage network failure for {mid}: {net_err}")
                            failed_msg_ids.add(mid)
                            it = by_msg_id.get(mid, {})
                            failed_telegram.append(
                                {
                                    "id": it.get("id"),
                                    "msg_id": mid,
                                    "filename": it.get("filename", str(mid)),
                                    "telegram_url": format_telegram_link(chat_id, mid, it.get("topic_id")),
                                    "error": str(net_err),
                                }
                            )
                            return
                        except Exception as del_err:
                            low = str(del_err).lower()
                            if "message to delete not found" in low or "message not found" in low:
                                succeeded_msg_ids.add(mid)
                                return
                            if str(del_err).startswith("RETRY_AFTER:") or _is_chat_or_auth_error(del_err):
                                failed_msg_ids.add(mid)
                                it = by_msg_id.get(mid, {})
                                failed_telegram.append(
                                    {
                                        "id": it.get("id"),
                                        "msg_id": mid,
                                        "filename": it.get("filename", str(mid)),
                                        "telegram_url": format_telegram_link(chat_id, mid, it.get("topic_id")),
                                        "error": str(del_err),
                                    }
                                )
                                return
                            _log_event(f"deleteMessage failed for {mid}: {del_err}; trying editMessageMedia fallback")
                            # Fallback for old (>48h) messages if Telegram rejects deletion: overwrite media
                            try:
                                media_json = json.dumps(
                                    {
                                        "type": "document",
                                        "media": "attach://deleted_stub",
                                        "caption": deleted_caption(),
                                    },
                                    ensure_ascii=False,
                                )
                                await self._call(
                                    token,
                                    "editMessageMedia",
                                    params={
                                        "chat_id": str(chat_id),
                                        "message_id": str(mid),
                                        "media": media_json,
                                    },
                                    files={
                                        "deleted_stub": (
                                            "deleted.txt",
                                            b"Deleted via Telegram Gallery\n",
                                            "text/plain",
                                        )
                                    },
                                    timeout=20.0,
                                )
                                replaced_via_edit += 1
                                succeeded_msg_ids.add(mid)
                                _log_event(f"editMessageMedia fallback succeeded for {mid}")
                            except Exception as edit_err:
                                _log_event(f"editMessageMedia fallback failed for {mid}: {edit_err}")
                                failed_msg_ids.add(mid)
                                it = by_msg_id.get(mid, {})
                                failed_telegram.append(
                                    {
                                        "id": it.get("id"),
                                        "msg_id": mid,
                                        "filename": it.get("filename", str(mid)),
                                        "telegram_url": format_telegram_link(chat_id, mid, it.get("topic_id")),
                                        "error": str(edit_err),
                                    }
                                )

                # Fresh (<47h) messages: fast batch deleteMessages with per-message fallback
                for i in range(0, len(fresh_msg_ids), 100):
                    chunk = fresh_msg_ids[i : i + 100]
                    try:
                        await self._call(
                            token,
                            "deleteMessages",
                            {"chat_id": int(chat_id), "message_ids": chunk},
                            timeout=30.0,
                        )
                        succeeded_msg_ids.update(chunk)
                        _log_event(f"deleteMessages chunk ok ({len(chunk)} msgs)")
                    except RetryableNetworkError as net_err:
                        _log_event(f"deleteMessages chunk network failure ({len(chunk)} msgs): {net_err}")
                        for mid in chunk:
                            failed_msg_ids.add(mid)
                            it = by_msg_id.get(mid, {})
                            failed_telegram.append(
                                {
                                    "id": it.get("id"),
                                    "msg_id": mid,
                                    "filename": it.get("filename", str(mid)),
                                    "telegram_url": format_telegram_link(chat_id, mid, it.get("topic_id")),
                                    "error": str(net_err),
                                }
                            )
                    except Exception as batch_err:
                        _log_event(f"deleteMessages chunk fallback ({len(chunk)} msgs): {batch_err}")
                        await asyncio.gather(*[_delete_or_replace(mid) for mid in chunk])

                # Older (>=47h) messages: NEVER use deleteMessages (Telegram silently skips >48h!); go per-message
                if old_msg_ids:
                    await asyncio.gather(*[_delete_or_replace(mid) for mid in old_msg_ids])

                # Only purge locally items whose Telegram deletion/overwrite succeeded (or had no msg_id)
                purgeable_items = [
                    it
                    for it in items
                    if not it.get("msg_id") or (int(it["msg_id"]) in succeeded_msg_ids and int(it["msg_id"]) not in failed_msg_ids)
                ]
            else:
                # Bot is disconnected: allow local DB cleanup of Trash
                purgeable_items = list(items)

            # Clean local thumbs & video cache ONLY for purgeable_items whose thumb isn't shared with an active item
            found_ids = [int(it["id"]) for it in purgeable_items]
            for item in purgeable_items:
                if item.get("thumb_path"):
                    safe_tp = Path(str(item["thumb_path"])).name
                    if safe_tp == str(item["thumb_path"]) and not db.has_other_item_with_thumb(safe_tp, found_ids):
                        p = THUMBS_DIR / safe_tp
                        try:
                            p.unlink(missing_ok=True)
                        except OSError:
                            pass
                if item.get("msg_id"):
                    for vp in VIDEO_CACHE_DIR.glob(f"{item['msg_id']}.*"):
                        try:
                            vp.unlink(missing_ok=True)
                        except OSError:
                            pass

            if found_ids:
                db.delete_items_by_ids(found_ids)
                await self.cleanup_empty_month_topics()

            _log_event(
                f"Trash purged: {len(found_ids)} items (replaced_via_edit={replaced_via_edit}, "
                f"failed_telegram={len(failed_telegram)})"
            )
            return {
                "ok": len(failed_telegram) == 0,
                "purged": len(found_ids),
                "replaced_via_edit": replaced_via_edit,
                "failed_telegram": failed_telegram,
            }

    async def cleanup_empty_month_topics(self) -> int:
        """Deletes empty month topics safely (serialized with topic_lock, skipped during active uploads)."""
        if self._active_uploads > 0 or self.upload_state.get("running") or self.heavy_state.get("running"):
            return 0
        async with self.topic_lock:
            if self._active_uploads > 0 or self.upload_state.get("running") or self.heavy_state.get("running"):
                return 0
            cfg = load_config()
            token = (cfg.get("bot_token") or "").strip()
            chat_id = cfg.get("bot_chat_id")
            empty_topics = db.get_empty_month_topics()
            removed = 0
            for t in empty_topics:
                tid = int(t["topic_id"])
                if token and chat_id and tid > 1:
                    try:
                        await self._call(
                            token,
                            "deleteForumTopic",
                            {"chat_id": int(chat_id), "message_thread_id": tid},
                            timeout=15.0,
                        )
                    except Exception as e:
                        if not _is_missing_thread_error(e):
                            _log_event(f"deleteForumTopic failed for {t['title']} ({tid}); keeping DB record: {e}")
                            continue
                db.delete_topic_record(tid)
                removed += 1
            if removed:
                _log_event(f"Auto-cleaned empty month topics: removed {removed}")
            return removed

    async def backup_db_to_telegram(self, force: bool = False) -> Dict[str, Any]:
        """Creates a WAL-safe SQLite snapshot, uploads gzipped copy to Backup topic, rotates old copies (>3)."""
        async with self._backup_lock:
            cfg = load_config()
            token = (cfg.get("bot_token") or "").strip()
            chat_id = cfg.get("bot_chat_id")
            if not token or not chat_id:
                raise RuntimeError(bt("err_bot_disconnected"))

            sig = db.get_db_change_signature()
            if not force and sig == (cfg.get("last_backup_sig") or ""):
                return {
                    "ok": True,
                    "skipped": True,
                    "reason": "no_changes",
                    "last_backup_ts": cfg.get("last_backup_ts"),
                    "backup_telegram_url": self.get_backup_telegram_url(),
                }

            topic_id = await self.get_or_create_topic("Backup", kind="backup")
            # Recompute signature AFTER ensuring Backup topic exists, right before snapshotting DB
            sig = db.get_db_change_signature()
            stamp = datetime.now().strftime("%Y-%m-%d_%H-%M")
            backup_name = f"tg_cloud_backup_{stamp}.db.gz"

            with tempfile.TemporaryDirectory() as tmpdir:
                snap_path = Path(tmpdir) / "snapshot.db"
                gz_path = Path(tmpdir) / backup_name
                await asyncio.to_thread(db.backup_sqlite_to_file, snap_path)

                def _compress() -> None:
                    with snap_path.open("rb") as src, gzip.open(gz_path, "wb", compresslevel=6) as dst:
                        shutil.copyfileobj(src, dst)

                await asyncio.to_thread(_compress)

                params: Dict[str, Any] = {
                    "chat_id": str(chat_id),
                    "caption": bt("backup_caption", stamp=stamp),
                }
                if topic_id > 0:
                    params["message_thread_id"] = str(topic_id)

                try:
                    with gz_path.open("rb") as f:
                        msg = _require_dict_result(
                            await self._call(
                                token,
                                "sendDocument",
                                params=params,
                                files={"document": (backup_name, f, "application/gzip")},
                                timeout=120.0,
                            ),
                            "message_id",
                        )
                except RuntimeError as e:
                    if topic_id > 0 and _is_topic_closed_error(e):
                        _log_event(f"Backup topic ({topic_id}) closed; reopening...")
                        await self._call(
                            token,
                            "reopenForumTopic",
                            {"chat_id": int(chat_id), "message_thread_id": int(topic_id)},
                            timeout=20.0,
                        )
                        with gz_path.open("rb") as f:
                            msg = _require_dict_result(
                                await self._call(
                                    token,
                                    "sendDocument",
                                    params=params,
                                    files={"document": (backup_name, f, "application/gzip")},
                                    timeout=120.0,
                                ),
                                "message_id",
                            )
                    elif topic_id > 0 and _is_missing_thread_error(e):
                        _log_event(f"Backup topic ({topic_id}) missing in Telegram; recreating...")
                        db.delete_topic_record(topic_id)
                        topic_id = await self.get_or_create_topic("Backup", kind="backup")
                        params["message_thread_id"] = str(topic_id)
                        with gz_path.open("rb") as f:
                            msg = _require_dict_result(
                                await self._call(
                                    token,
                                    "sendDocument",
                                    params=params,
                                    files={"document": (backup_name, f, "application/gzip")},
                                    timeout=120.0,
                                ),
                                "message_id",
                            )
                    else:
                        raise

            new_msg_id = int(msg["message_id"])
            latest_cfg = load_config()
            backup_ids: List[int] = [int(x) for x in (latest_cfg.get("backup_msg_ids") or []) if str(x).isdigit()]
            backup_ids.append(new_msg_id)

            # Keep last 3 backups; retain failed-to-delete old IDs for retry on next run (capped to 10)
            if len(backup_ids) > 3:
                to_remove = backup_ids[:-3]
                kept = backup_ids[-3:]
                retry_later: List[int] = []
                for old_mid in to_remove:
                    try:
                        await self._call(
                            token,
                            "deleteMessage",
                            {"chat_id": int(chat_id), "message_id": int(old_mid)},
                            timeout=15.0,
                        )
                        _log_event(f"Backup rotation: deleted old backup msg_id={old_mid}")
                    except Exception as e:
                        low = str(e).lower()
                        if (
                            "message to delete not found" not in low
                            and "message not found" not in low
                            and "message can't be deleted" not in low
                        ):
                            retry_later.append(old_mid)
                        _log_event(f"Backup rotation: could not delete msg_id={old_mid}: {e}")
                backup_ids = (retry_later[-7:] + kept)

            now_ts = int(time.time())
            backup_url = format_telegram_topic_link(int(chat_id), int(topic_id)) or ""
            update_config(
                {
                    "backup_msg_ids": backup_ids,
                    "backup_topic_id": int(topic_id),
                    "backup_telegram_url": backup_url,
                    "last_backup_ts": now_ts,
                    "last_backup_sig": sig,
                }
            )
            _log_event(f"DB backup uploaded: {backup_name} (msg_id={new_msg_id})")
            return {
                "ok": True,
                "filename": backup_name,
                "msg_id": new_msg_id,
                "topic_id": int(topic_id),
                "backup_telegram_url": backup_url or None,
                "last_backup_ts": now_ts,
            }

    def get_backup_telegram_url(self) -> Optional[str]:
        """Pure read-only lookup of the dynamic Telegram link to this group's Backup topic (never mixes different groups)."""
        cfg = load_config()
        chat_id = cfg.get("bot_chat_id")
        if not chat_id:
            return None
        db_chat_id = db.get_db_meta("bot_chat_id")
        db_matches_chat = not db_chat_id or str(db_chat_id) == str(int(chat_id))

        topic_id: Optional[int] = None
        if db_matches_chat:
            backup_topic = db.find_topic_by_kind("backup")
            if backup_topic and backup_topic.get("topic_id"):
                topic_id = int(backup_topic["topic_id"])
        if topic_id is None and cfg.get("backup_topic_id"):
            try:
                topic_id = int(cfg["backup_topic_id"])
            except (TypeError, ValueError):
                topic_id = None
        if not topic_id or topic_id <= 1:
            return None
        return format_telegram_topic_link(int(chat_id), topic_id)

    def get_heavy_topic_telegram_url(self) -> Optional[str]:
        """Pure read-only lookup of the dynamic Telegram link to this group's heavy_inbox topic (never mixes different groups)."""
        cfg = load_config()
        chat_id = cfg.get("bot_chat_id")
        if not chat_id:
            return None
        db_chat_id = db.get_db_meta("bot_chat_id")
        if db_chat_id and str(db_chat_id) != str(int(chat_id)):
            return None
        heavy_topic = db.find_topic_by_kind("heavy_inbox")
        topic_id = int(heavy_topic["topic_id"]) if (heavy_topic and heavy_topic.get("topic_id")) else None
        if not topic_id or topic_id <= 1:
            return None
        return format_telegram_topic_link(int(chat_id), topic_id)

    # --- Heavy files (>50 MB) unified auto-organizer via "📥 Файлы более 50 МБ" ---
    async def prepare_heavy_inbox(self, switch_from_webhook: bool = False) -> Dict[str, Any]:
        async with self._heavy_prepare_lock:
            return await self._prepare_heavy_inbox_locked(switch_from_webhook=switch_from_webhook)

    async def _prepare_heavy_inbox_locked(self, switch_from_webhook: bool = False) -> Dict[str, Any]:
        cfg = load_config()
        token = (cfg.get("bot_token") or "").strip()
        chat_id = cfg.get("bot_chat_id")
        if not token or not chat_id:
            raise RuntimeError(bt("err_bot_not_connected"))

        # 1) Prune stale heavy_dir rows whose physical file no longer exists in heavy_files/
        disk_files = self.scan_heavy_files()
        disk_paths = {str(fp.resolve()): fp for fp in disk_files}
        existing_rows = {str(r["local_path"]): r for r in db.list_heavy_pending()}
        for lp, row in list(existing_rows.items()):
            if (row.get("source_mode") or "heavy_dir") == "heavy_dir" and lp not in disk_paths:
                db.delete_heavy_pending(int(row["id"]))
                existing_rows.pop(lp, None)

        # Build unified candidate list (existing external rows + current heavy_files/ files)
        candidates: List[Tuple[Path, str, Optional[Dict[str, Any]]]] = []
        seen_lp: set[str] = set()
        for lp, row in existing_rows.items():
            mode = row.get("source_mode") or "heavy_dir"
            candidates.append((Path(lp), mode, row))
            seen_lp.add(lp)
        for lp, fp in disk_paths.items():
            if lp not in seen_lp:
                candidates.append((fp, "heavy_dir", None))
                seen_lp.add(lp)

        if not candidates:
            self._heavy_copied_paths.clear()
            self.heavy_state.update(
                {
                    "running": False,
                    "total": 0,
                    "done": 0,
                    "pending": 0,
                    "topic_title": self.get_active_heavy_topic_title(),
                    "status_text": bt("heavy_empty"),
                }
            )
            return {"ok": True, "count": 0, "heavy": self.heavy_state}

        # Create/reuse the dedicated heavy inbox topic (NEVER pre-creates empty month topics!)
        desired_heavy_title = self.get_active_heavy_topic_title()
        heavy_topic_id = await self.get_or_create_topic(desired_heavy_title, kind="heavy_inbox")
        active_heavy_title = self.get_active_heavy_topic_title()
        auto_scr = bool(cfg.get("auto_detect_screenshots", True))

        prepared = 0
        missing_count = 0
        for fp, mode, prev_row in candidates:
            try:
                if not fp.is_file():
                    if mode == "external":
                        missing_count += 1
                    continue
                st_size = fp.stat().st_size
                if st_size == 0:
                    continue
                # Fast path: skip re-hashing huge files on external drives if already prepared and size unchanged
                if (
                    prev_row
                    and int(prev_row.get("prepared") or 0) == 1
                    and prev_row.get("sha256")
                    and int(prev_row.get("file_size") or 0) == st_size
                ):
                    prepared += 1
                    continue
                existing_folder_album = ((prev_row.get("folder_album") if prev_row else None) or "").strip() or None
                meta = await asyncio.to_thread(inspect_media_file, fp, auto_scr, existing_folder_album)
                if meta["file_size"] == 0:
                    continue
                sha = await asyncio.to_thread(compute_sha256, fp)
                thumb_path = await asyncio.to_thread(generate_thumbnail, fp, sha[:20], LOCAL_THUMB_MAX_DIM)
                existing_tags = (prev_row.get("tags") if prev_row else "") or ""
                if not existing_tags and meta["is_screenshot"]:
                    existing_tags = screenshot_tag()
                db.upsert_heavy_pending(
                    {
                        "local_path": str(fp.resolve()),
                        "filename": meta["filename"],
                        "norm_name": _norm_filename(meta["filename"]),
                        "file_size": meta["file_size"],
                        "sha256": sha,
                        "media_type": meta["media_type"],
                        "mime_type": meta["mime_type"],
                        "width": meta["width"],
                        "height": meta["height"],
                        "taken_at": meta["taken_at"].isoformat(timespec="seconds"),
                        "is_screenshot": meta["is_screenshot"],
                        "duration": meta.get("duration"),
                        "camera": meta.get("camera"),
                        "gps_lat": meta.get("gps_lat"),
                        "gps_lon": meta.get("gps_lon"),
                        "thumb_path": thumb_path.name if thumb_path else None,
                        "tags": existing_tags,
                        "source_mode": mode,
                        "prepared": True,
                        "folder_album": existing_folder_album,
                    }
                )
                prepared += 1
            except Exception as e:
                _log_event(f"Heavy prepare error on {fp.name}: {e}")

        if prepared == 0:
            if missing_count > 0:
                raise RuntimeError(bt("err_heavy_drive_offline"))
            return {"ok": True, "count": 0, "heavy": self.heavy_state}

        self._heavy_copied_paths.clear()

        # Stop any active heavy poller before calling getUpdates to avoid Telegram 409 Conflict
        if self._heavy_task is not None and not self._heavy_task.done():
            old_task = self._heavy_task
            self._heavy_task = None
            old_task.cancel()
            try:
                await old_task
            except asyncio.CancelledError:
                pass

        # Always probe getWebhookInfo (safe, non-destructive) so an active Cloudflare webhook is caught even if last_update_id is set
        try:
            wh_info = await self._call(token, "getWebhookInfo", {}, timeout=10.0)
            wh_url = str(wh_info.get("url") or "").strip() if isinstance(wh_info, dict) else ""
            if wh_url:
                if switch_from_webhook:
                    _log_event(f"Heavy prepare: temporarily clearing active webhook ({wh_url}) at user request.")
                    from . import cloud_sync
                    await asyncio.to_thread(cloud_sync.notify_cloud_heavy_mode, True, 7200)
                    try:
                        await self._call(token, "deleteWebhook", {"drop_pending_updates": False}, timeout=15.0)
                    except Exception:
                        await asyncio.to_thread(cloud_sync.notify_cloud_heavy_mode, False)
                        raise
                    self.heavy_state["webhook_conflict"] = False
                    self.heavy_state["webhook_detached"] = True
                    self.heavy_state["restore_cloud_hint"] = False
                else:
                    _log_event(f"Heavy prepare blocked: webhook active ({wh_url})")
                    self.heavy_state["webhook_conflict"] = True
                    self.heavy_state["status_text"] = bt("heavy_webhook_conflict")
                    return {
                        "ok": False,
                        "webhook_conflict": True,
                        "count": prepared,
                        "prepared": prepared,
                        "topic_id": heavy_topic_id,
                        "topic_title": active_heavy_title,
                        "detail": bt("heavy_webhook_conflict"),
                        "heavy": self.heavy_state,
                    }
        except Exception as e:
            if _is_webhook_conflict_error(e):
                if switch_from_webhook:
                    raise
                self.heavy_state["webhook_conflict"] = True
                self.heavy_state["status_text"] = bt("heavy_webhook_conflict")
                return {
                    "ok": False,
                    "webhook_conflict": True,
                    "count": prepared,
                    "prepared": prepared,
                    "topic_id": heavy_topic_id,
                    "topic_title": active_heavy_title,
                    "detail": bt("heavy_webhook_conflict"),
                    "heavy": self.heavy_state,
                }
            if switch_from_webhook:
                raise

        # Advance update_id past old updates before listening
        if not cfg.get("last_update_id"):
            try:
                old_upds = await self._call(
                    token,
                    "getUpdates",
                    {"offset": -1, "limit": 1, "allowed_updates": ["message", "my_chat_member"]},
                    timeout=15.0,
                )
                if old_upds:
                    update_config({"last_update_id": int(old_upds[-1]["update_id"])})
            except Exception as e:
                if _is_webhook_conflict_error(e):
                    _log_event(f"Heavy prepare getUpdates conflict (webhook active): {e}")
                    self.heavy_state["webhook_conflict"] = True
                    self.heavy_state["status_text"] = bt("heavy_webhook_conflict")
                    return {
                        "ok": False,
                        "webhook_conflict": True,
                        "count": prepared,
                        "prepared": prepared,
                        "topic_id": heavy_topic_id,
                        "topic_title": active_heavy_title,
                        "detail": bt("heavy_webhook_conflict"),
                        "heavy": self.heavy_state,
                    }

        # Post brief instruction message to the heavy inbox topic — auto-recover deleted or closed heavy topic!
        intro_text = bt("heavy_intro", count=prepared)
        try:
            await self._call(
                token,
                "sendMessage",
                {
                    "chat_id": int(chat_id),
                    "message_thread_id": int(heavy_topic_id),
                    "text": intro_text,
                },
                timeout=15.0,
            )
        except Exception as e:
            if _is_missing_thread_error(e):
                _log_event(f"Heavy inbox topic ({heavy_topic_id}) missing in Telegram; recreating...")
                db.delete_topic_record(heavy_topic_id)
                heavy_topic_id = await self.get_or_create_topic(heavy_topic_title(), kind="heavy_inbox")
                active_heavy_title = self.get_active_heavy_topic_title()
                try:
                    await self._call(
                        token,
                        "sendMessage",
                        {
                            "chat_id": int(chat_id),
                            "message_thread_id": int(heavy_topic_id),
                            "text": intro_text,
                        },
                        timeout=15.0,
                    )
                except Exception as e2:
                    _log_event(f"Heavy intro message failed after recreate: {e2}")
            elif _is_topic_closed_error(e):
                _log_event(f"Heavy inbox topic ({heavy_topic_id}) closed; reopening...")
                try:
                    await self._call(
                        token,
                        "reopenForumTopic",
                        {"chat_id": int(chat_id), "message_thread_id": int(heavy_topic_id)},
                        timeout=15.0,
                    )
                    await self._call(
                        token,
                        "sendMessage",
                        {
                            "chat_id": int(chat_id),
                            "message_thread_id": int(heavy_topic_id),
                            "text": intro_text,
                        },
                        timeout=15.0,
                    )
                except Exception as e2:
                    _log_event(f"Heavy intro message failed after reopen: {e2}")
            else:
                _log_event(f"Heavy intro message failed: {e}")

        self.heavy_state.update(
            {
                "running": True,
                "total": prepared,
                "done": 0,
                "pending": prepared,
                "topic_id": heavy_topic_id,
                "topic_title": active_heavy_title,
                "status_text": bt("heavy_waiting", topic=active_heavy_title, count=prepared),
                "last_event": "",
                "webhook_conflict": False,
                "restore_cloud_hint": False,
            }
        )

        if self._heavy_task is None or self._heavy_task.done():
            self._heavy_task = asyncio.create_task(self._heavy_poller_loop(heavy_topic_id))

        return {"ok": True, "count": prepared, "topic_id": heavy_topic_id, "heavy": self.heavy_state}

    async def stop_heavy_poller(self) -> Dict[str, Any]:
        task = self._heavy_task
        self._heavy_task = None
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        pending = len(db.list_heavy_pending())
        detached = bool(self.heavy_state.get("webhook_detached"))
        if detached:
            from . import cloud_sync
            hm_res = await asyncio.to_thread(cloud_sync.notify_cloud_heavy_mode, False)
            if isinstance(hm_res, dict) and hm_res.get("webhook_restored"):
                detached = False
        self.heavy_state["running"] = False
        self.heavy_state["pending"] = pending
        self.heavy_state["topic_title"] = self.get_active_heavy_topic_title()
        self.heavy_state["webhook_detached"] = False
        self.heavy_state["restore_cloud_hint"] = detached
        if detached:
            self.heavy_state["status_text"] = (
                bt("heavy_stopped_left_restore_cloud", pending=pending)
                if pending
                else bt("heavy_stopped_restore_cloud")
            )
        else:
            self.heavy_state["status_text"] = (
                bt("heavy_stopped_left", pending=pending) if pending else bt("heavy_stopped")
            )
        return {"ok": True, "heavy": self.heavy_state}

    async def _send_heavy_reply(
        self,
        token: str,
        chat_id: int,
        topic_id: int,
        text: str,
        reply_to: Optional[int] = None,
    ) -> None:
        params: Dict[str, Any] = {
            "chat_id": int(chat_id),
            "message_thread_id": int(topic_id),
            "text": text,
        }
        if reply_to:
            params["reply_to_message_id"] = int(reply_to)
        try:
            await self._call(token, "sendMessage", params, timeout=15.0)
        except Exception:
            pass

    async def _heavy_poller_loop(self, heavy_topic_id: int) -> None:
        _log_event(f"Heavy poller started on topic {heavy_topic_id}")
        try:
            while True:
                cfg = load_config()
                if normalize_lang(cfg.get("language")):
                    set_request_lang("")
                token = (cfg.get("bot_token") or "").strip()
                chat_id = cfg.get("bot_chat_id")
                own_bot_id = cfg.get("bot_id")
                if not token or not chat_id:
                    break

                pending_rows = db.list_heavy_pending()
                self.heavy_state["pending"] = len(pending_rows)
                if not pending_rows:
                    detached = bool(self.heavy_state.get("webhook_detached"))
                    if detached:
                        from . import cloud_sync
                        hm_res = await asyncio.to_thread(cloud_sync.notify_cloud_heavy_mode, False)
                        if isinstance(hm_res, dict) and hm_res.get("webhook_restored"):
                            detached = False
                    tg_done_text = (
                        bt("heavy_all_done") + "\n" + bt("heavy_restore_cloud_note")
                        if detached
                        else bt("heavy_all_done")
                    )
                    await self._send_heavy_reply(
                        token, int(chat_id), heavy_topic_id, tg_done_text
                    )
                    self.heavy_state["status_text"] = (
                        bt("heavy_all_done_restore_cloud") if detached else bt("heavy_all_done")
                    )
                    self.heavy_state["webhook_conflict"] = False
                    self.heavy_state["webhook_detached"] = False
                    self.heavy_state["restore_cloud_hint"] = detached
                    await asyncio.to_thread(db.pair_live_photos)
                    break

                offset = int(cfg.get("last_update_id") or 0) + 1
                try:
                    updates = await self._call(
                        token,
                        "getUpdates",
                        {
                            "offset": offset,
                            "timeout": 20,
                            "allowed_updates": ["message", "my_chat_member", "channel_post"],
                        },
                        timeout=30.0,
                    )
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    if _is_webhook_conflict_error(e):
                        _log_event(f"Heavy getUpdates stopped (webhook active): {e}")
                        self.heavy_state["webhook_conflict"] = True
                        self.heavy_state["webhook_detached"] = False
                        self.heavy_state["restore_cloud_hint"] = False
                        self.heavy_state["status_text"] = bt("heavy_webhook_conflict")
                        break
                    _log_event(f"Heavy getUpdates error: {e}")
                    await asyncio.sleep(3)
                    continue

                if not updates:
                    await asyncio.sleep(0.05)
                    continue

                max_uid = int(cfg.get("last_update_id") or 0)
                for upd in updates:
                    uid = int(upd.get("update_id") or 0)
                    if uid > max_uid:
                        max_uid = uid
                    msg = upd.get("message")
                    if not msg:
                        continue
                    msg_chat_id = int((msg.get("chat") or {}).get("id") or 0)
                    if msg_chat_id != int(chat_id):
                        continue
                    if int(msg.get("message_thread_id") or 0) != int(heavy_topic_id):
                        continue

                    # Ignore ONLY messages from our own bot (allow owner AND anonymous admin sender_chat == chat_id)
                    from_id = (msg.get("from") or {}).get("id")
                    if own_bot_id and from_id is not None and int(from_id) == int(own_bot_id):
                        continue

                    msg_id = int(msg["message_id"])

                    # Detect accidental compressed send (video/photo/animation without document)
                    if not msg.get("document") and (msg.get("video") or msg.get("photo") or msg.get("animation")):
                        await self._send_heavy_reply(
                            token,
                            int(chat_id),
                            heavy_topic_id,
                            bt("heavy_bot_compressed"),
                            reply_to=msg_id,
                        )
                        continue

                    doc = msg.get("document")
                    if not doc:
                        continue

                    doc_name = doc.get("file_name") or ""
                    doc_size = int(doc.get("file_size") or 0)
                    file_id = doc.get("file_id") or ""
                    thumb_obj = doc.get("thumbnail") or doc.get("thumb") or {}
                    thumb_file_id = thumb_obj.get("file_id") or None

                    match = db.match_heavy_pending(_norm_filename(doc_name), doc_size)
                    if not match:
                        mb = round(doc_size / (1024 * 1024), 2) if doc_size else 0
                        await self._send_heavy_reply(
                            token,
                            int(chat_id),
                            heavy_topic_id,
                            bt("heavy_bot_no_match", name=(doc_name or bt("unnamed_file")), mb=mb, size=doc_size),
                            reply_to=msg_id,
                        )
                        continue

                    # Lazily get/create target topic ONLY when file arrives
                    taken_dt = datetime.fromisoformat(str(match["taken_at"])[:19])
                    heavy_folder_album = (match.get("folder_album") or "").strip() or None
                    if heavy_folder_album:
                        target_title = format_folder_topic_title(heavy_folder_album)
                        target_topic_id = await self.get_or_create_topic(target_title, kind="folder")
                    elif match["is_screenshot"]:
                        scr_title = screenshots_topic_title()
                        target_topic_id = await self.get_or_create_topic(scr_title, kind="screenshots")
                        target_title = scr_title
                    else:
                        target_title = format_month_topic_title(taken_dt)
                        target_topic_id = await self.get_or_create_topic(
                            target_title,
                            kind="month",
                            year=taken_dt.year,
                            month=taken_dt.month,
                        )

                    meta_payload = {
                        "taken": taken_dt.isoformat(timespec="seconds"),
                        "w": match.get("width"),
                        "h": match.get("height"),
                        "screen": bool(match.get("is_screenshot")),
                        "sha": (match.get("sha256") or "")[:24],
                        "type": match.get("media_type"),
                        "cam": match.get("camera"),
                        "dur": match.get("duration"),
                    }
                    if heavy_folder_album:
                        meta_payload["album"] = heavy_folder_album
                    tags_str = match.get("tags") or ""
                    caption = _build_tgcloud_caption(taken_dt, match["filename"], tags_str, meta_payload)

                    # Copy message into target topic with RETRY_AFTER, TOPIC_CLOSED, missing-thread & 5 retries
                    copied_msg_id: Optional[int] = None
                    heavy_topic_recreated = False
                    heavy_topic_reopened = False
                    for attempt in range(5):
                        await self._wait_flood_if_needed()
                        try:
                            cp_res = _require_dict_result(
                                await self._call(
                                    token,
                                    "copyMessage",
                                    {
                                        "chat_id": int(chat_id),
                                        "from_chat_id": int(chat_id),
                                        "message_id": msg_id,
                                        "message_thread_id": int(target_topic_id),
                                        "caption": caption,
                                    },
                                    timeout=30.0,
                                ),
                                "message_id",
                            )
                            copied_msg_id = int(cp_res["message_id"])
                            break
                        except RuntimeError as e:
                            if str(e).startswith("RETRY_AFTER:"):
                                sec = int(str(e).split(":")[1])
                                self._record_flood(sec)
                                await self._wait_flood_if_needed()
                                continue
                            if not heavy_topic_reopened and target_topic_id > 0 and _is_topic_closed_error(e):
                                heavy_topic_reopened = True
                                _log_event(f"Heavy target topic {target_title} ({target_topic_id}) closed; reopening...")
                                try:
                                    await self._call(
                                        token,
                                        "reopenForumTopic",
                                        {"chat_id": int(chat_id), "message_thread_id": int(target_topic_id)},
                                        timeout=20.0,
                                    )
                                    continue
                                except Exception as reopen_err:
                                    _log_event(f"Heavy reopenForumTopic error: {reopen_err}")
                                    break
                            if not heavy_topic_recreated and target_topic_id > 0 and _is_missing_thread_error(e):
                                heavy_topic_recreated = True
                                _log_event(f"Heavy target topic {target_title} ({target_topic_id}) missing; recreating...")
                                db.delete_topic_record(target_topic_id)
                                if heavy_folder_album:
                                    target_topic_id = await self.get_or_create_topic(target_title, kind="folder")
                                elif match["is_screenshot"]:
                                    target_topic_id = await self.get_or_create_topic(screenshots_topic_title(), kind="screenshots")
                                else:
                                    target_topic_id = await self.get_or_create_topic(
                                        target_title,
                                        kind="month",
                                        year=taken_dt.year,
                                        month=taken_dt.month,
                                    )
                                continue
                            _log_event(f"Heavy copyMessage error for {match['filename']}: {e}")
                            break
                        except RetryableNetworkError as e:
                            _log_event(f"Heavy copyMessage network retry {attempt + 1}/5: {e}")
                            await asyncio.sleep(3 * (attempt + 1))

                    if not copied_msg_id:
                        await self._send_heavy_reply(
                            token,
                            int(chat_id),
                            heavy_topic_id,
                            bt("heavy_bot_move_fail", name=match["filename"], topic=target_title),
                            reply_to=msg_id,
                        )
                        update_config({"last_update_id": max_uid})
                        continue

                    # Store compact <=320px thumb_blob in SQLite ONLY if Telegram gave no thumb_file_id
                    thumb_blob: Optional[bytes] = None
                    if not thumb_file_id and match.get("thumb_path"):
                        tp = THUMBS_DIR / match["thumb_path"]
                        if tp.exists():
                            thumb_blob = await asyncio.to_thread(make_telegram_thumb_bytes, tp)

                    heavy_item_id = db.upsert_item(
                        {
                            "msg_id": copied_msg_id,
                            "topic_id": target_topic_id,
                            "filename": match["filename"],
                            "media_type": match["media_type"],
                            "mime_type": match.get("mime_type"),
                            "file_size": match["file_size"],
                            "sha256": match.get("sha256"),
                            "width": match.get("width"),
                            "height": match.get("height"),
                            "taken_at": match["taken_at"],
                            "is_screenshot": bool(match.get("is_screenshot")),
                            "tags": tags_str,
                            "thumb_path": match.get("thumb_path"),
                            "duration": match.get("duration"),
                            "camera": match.get("camera"),
                            "gps_lat": match.get("gps_lat"),
                            "gps_lon": match.get("gps_lon"),
                            "bot_file_id": file_id or None,
                            "thumb_file_id": thumb_file_id,
                            "thumb_blob": thumb_blob,
                        }
                    )
                    if heavy_folder_album:
                        await asyncio.to_thread(self._ensure_item_in_album, heavy_folder_album, heavy_item_id)

                    # Delete temporary message from heavy inbox topic
                    try:
                        await self._call(
                            token,
                            "deleteMessage",
                            {"chat_id": int(chat_id), "message_id": msg_id},
                            timeout=15.0,
                        )
                    except Exception as e:
                        _log_event(f"Heavy delete temp msg {msg_id} failed: {e}")

                    # Finalize local file ONLY for physical copies inside heavy_files/ — NEVER touch external originals!
                    local_fp = Path(match["local_path"])
                    self._heavy_copied_paths.discard(str(match["local_path"]))
                    if (match.get("source_mode") or "heavy_dir") != "external" and self._is_inside_heavy_dir(local_fp):
                        self._finalize_local_file(
                            local_fp,
                            {"taken_at": taken_dt, "is_screenshot": bool(match.get("is_screenshot"))},
                            delete_after=bool(cfg.get("delete_after_upload", False)),
                        )
                    db.delete_heavy_pending(int(match["id"]))

                    self.heavy_state["done"] += 1
                    remaining = len(db.list_heavy_pending())
                    self.heavy_state["pending"] = remaining
                    self.heavy_state["last_event"] = f"{match['filename']} → {target_title}"
                    self.heavy_state["status_text"] = bt(
                        "heavy_progress",
                        done=self.heavy_state["done"],
                        total=self.heavy_state["total"],
                        remaining=remaining,
                    )
                    _log_event(f"Heavy organized: {match['filename']} -> {target_title} (msg_id={copied_msg_id})")
                    # Persist update_id incrementally so a mid-batch cancel/restart never reprocesses this file
                    update_config({"last_update_id": max_uid})
                    self.schedule_auto_backup(delay_sec=12.0)

                update_config({"last_update_id": max_uid})

        except asyncio.CancelledError:
            _log_event("Heavy poller cancelled")
            raise
        finally:
            self.heavy_state["running"] = False
            if self.heavy_state.get("done", 0) > 0:
                self.schedule_auto_backup(delay_sec=5.0)


bot_manager = TGBotManager()
