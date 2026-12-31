from __future__ import annotations

import asyncio
import ctypes
import gzip
import io
import ipaddress
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import weakref
import zipfile
import zlib
from contextlib import asynccontextmanager
from datetime import datetime
from email.utils import formatdate
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import quote, urlparse

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import cloud_sync, db, similarity
from .i18n import SUPPORTED_LANGUAGES, bt, reset_request_lang, set_request_lang
from .bot_client import (
    HEAVY_COPY_BATCH_SIZE,
    MAX_BOT_DOWNLOAD_BYTES,
    MAX_BOT_UPLOAD_BYTES,
    TELEGRAM_PREMIUM_MAX_BYTES,
    RetryableNetworkError,
    TelegramTooLargeError,
    _log_event,
    _unique_dest_path,
    bot_manager,
    has_enough_disk_space,
    redact_token,
)
from .config import (
    HEAVY_DIR,
    OLD_DB_DIR,
    SUPPORTED_EXTS,
    THUMBS_DIR,
    TMP_UPLOADS_DIR,
    VIDEO_CACHE_DIR,
    WEB_DIR,
    ensure_directories,
    format_telegram_link,
    format_telegram_topic_link,
    get_install_location_warning,
    load_config,
    update_config,
)

_watcher_task: Optional[asyncio.Task] = None
_win_sleep_stop: Optional[threading.Event] = None
_win_sleep_thread: Optional[threading.Thread] = None
_video_stream_locks: weakref.WeakValueDictionary[int, asyncio.Lock] = weakref.WeakValueDictionary()
_zip_jobs: Dict[str, Dict[str, Any]] = {}
ZIP_DOWNLOAD_CONCURRENCY = 5
ZIP_JOB_TTL_SEC = 900.0

_WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def sanitize_filename(raw_name: Optional[str], fallback: str = "upload.bin") -> str:
    """Cross-platform filename sanitizer safe on both macOS and Windows (strips path traversal & forbidden chars)."""
    s = (raw_name or "").replace("\\", "/").split("/")[-1]
    s = re.sub(r'[\x00-\x1f<>:"/\\|?*]', "_", s).strip(" .")
    if not s or s in (".", ".."):
        return fallback
    stem = Path(s).stem
    suffix = Path(s).suffix
    if stem.upper() in _WINDOWS_RESERVED_NAMES:
        s = f"_{stem}{suffix}"
    return s[:220]

# TTL-cached disk usage for data/thumbs + data/video_cache (avoids stat() on 10k+ files every 2s)
_cache_stats_memo: Dict[str, Any] = {"ts": 0.0, "thumbs_bytes": 0, "video_cache_bytes": 0, "total_bytes": 0}
_CACHE_STATS_TTL_SEC = 60.0


def _dir_size_bytes(directory: Path) -> int:
    total = 0
    if not directory.exists():
        return 0
    try:
        with os.scandir(directory) as it:
            for entry in it:
                try:
                    if entry.is_file(follow_symlinks=False):
                        total += entry.stat(follow_symlinks=False).st_size
                except OSError:
                    continue
    except OSError:
        pass
    return total


def _invalidate_cache_stats() -> None:
    _cache_stats_memo["ts"] = 0.0


def _get_cache_stats_sync() -> Dict[str, int]:
    now = time.monotonic()
    if now - float(_cache_stats_memo["ts"]) < _CACHE_STATS_TTL_SEC:
        return {
            "thumbs_bytes": int(_cache_stats_memo["thumbs_bytes"]),
            "video_cache_bytes": int(_cache_stats_memo["video_cache_bytes"]),
            "total_bytes": int(_cache_stats_memo["total_bytes"]),
        }
    tb = _dir_size_bytes(THUMBS_DIR)
    vb = _dir_size_bytes(VIDEO_CACHE_DIR)
    _cache_stats_memo.update({"ts": now, "thumbs_bytes": tb, "video_cache_bytes": vb, "total_bytes": tb + vb})
    return {"thumbs_bytes": tb, "video_cache_bytes": vb, "total_bytes": tb + vb}


def _windows_prevent_sleep_worker(stop_evt: threading.Event) -> None:
    """Keeps Windows awake during overnight uploads while allowing the monitor to turn off."""
    ES_CONTINUOUS = 0x80000000
    ES_SYSTEM_REQUIRED = 0x00000001
    try:
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
        while not stop_evt.wait(30.0):
            kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
    except Exception:
        return
    finally:
        try:
            ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)  # type: ignore[attr-defined]
        except Exception:
            pass


def _start_windows_keepawake() -> None:
    global _win_sleep_stop, _win_sleep_thread
    if sys.platform != "win32":
        return
    _win_sleep_stop = threading.Event()
    _win_sleep_thread = threading.Thread(
        target=_windows_prevent_sleep_worker,
        args=(_win_sleep_stop,),
        name="win-keepawake",
        daemon=True,
    )
    _win_sleep_thread.start()


def _stop_windows_keepawake() -> None:
    global _win_sleep_stop, _win_sleep_thread
    if _win_sleep_stop is not None:
        _win_sleep_stop.set()
    if _win_sleep_thread is not None and _win_sleep_thread.is_alive():
        _win_sleep_thread.join(timeout=2.0)
    _win_sleep_stop = None
    _win_sleep_thread = None


async def _background_maintenance_loop() -> None:
    await asyncio.sleep(2)
    last_trash_check = 0.0
    try:
        await asyncio.to_thread(db.pair_live_photos)
        auth = await bot_manager.get_auth_status()
        if auth.get("authorized"):
            cfg_boot = load_config()
            cloud_configured = bool(
                str(cfg_boot.get("cloud_url") or "").strip()
                and str(cfg_boot.get("cloud_sync_token") or "").strip()
            )
            cloud_pull_ok = True
            if cloud_configured:
                try:
                    await asyncio.to_thread(cloud_sync.cloud_sync_manager.pull_changes_once)
                except Exception as pull_err:
                    cloud_pull_ok = False
                    _log_event(f"Boot cloud pull skipped (offline/error): {pull_err}")
            res = await bot_manager.purge_trash_items(older_than_hours=db.TRASH_RETENTION_HOURS)
            last_trash_check = time.monotonic()
            # Never delete empty month topics on PC while a configured Cloudflare site could not be queried
            removed = await bot_manager.cleanup_empty_month_topics() if cloud_pull_ok else 0
            if res.get("purged") or removed:
                _invalidate_cache_stats()
            if (
                (db.get_stats().get("total_items", 0) > 0 or cfg_boot.get("last_backup_ts"))
                and db.get_db_change_signature() != (cfg_boot.get("last_backup_sig") or "")
            ):
                bot_manager.schedule_auto_backup(delay_sec=8.0)
    except Exception as e:
        _log_event(f"Background boot maintenance error: {e}")

    while True:
        try:
            await asyncio.sleep(6)
            cfg = load_config()
            auth = await bot_manager.get_auth_status()
            if not auth.get("authorized"):
                continue

            # Hourly auto-purge of trashed items older than 24 hours
            now_mono = time.monotonic()
            if now_mono - last_trash_check >= 3600.0 and not bot_manager.upload_state.get("running"):
                last_trash_check = now_mono
                try:
                    res = await bot_manager.purge_trash_items(older_than_hours=db.TRASH_RETENTION_HOURS)
                    if res.get("purged"):
                        _invalidate_cache_stats()
                        bot_manager.schedule_auto_backup(delay_sec=15.0)
                except Exception as e:
                    _log_event(f"Hourly trash auto-purge error: {e}")

            # Daily automatic DB backup to Telegram (every 24h, only when DB actually changed)
            last_bkp = int(cfg.get("last_backup_ts") or 0)
            if (
                not bot_manager.upload_state.get("running")
                and time.time() - last_bkp > 86400
                and (db.get_stats().get("total_items", 0) > 0 or bool(cfg.get("last_backup_ts")))
            ):
                try:
                    await bot_manager.backup_db_to_telegram(force=False)
                except Exception as e:
                    _log_event(f"Daily auto-backup error: {e}")
        except asyncio.CancelledError:
            break
        except Exception as e:
            _log_event(f"Background maintenance loop error: {e}")
            await asyncio.sleep(5)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _watcher_task
    ensure_directories()
    db.init_db()
    _start_windows_keepawake()
    _watcher_task = asyncio.create_task(_background_maintenance_loop())
    try:
        yield
    finally:
        if _watcher_task:
            _watcher_task.cancel()
            try:
                await _watcher_task
            except asyncio.CancelledError:
                pass
        for jid in list(_zip_jobs.keys()):
            _cleanup_zip_job(jid)
        await bot_manager.stop_and_wait_uploads(timeout_sec=8.0)
        await bot_manager.flush_pending_auto_backup(timeout_sec=12.0, force_even_if_running=True)
        await bot_manager.close()
        _stop_windows_keepawake()


app = FastAPI(title="Telegram Gallery", version="1.0.0", lifespan=lifespan)


def _normalize_host_port(host_str: str) -> str:
    h = (host_str or "").strip().lower()
    if h.startswith("127.0.0.1:"):
        return "localhost:" + h.split(":", 1)[1]
    if h == "127.0.0.1":
        return "localhost"
    if h.startswith("[::1]:"):
        return "localhost:" + h.split("]:", 1)[1]
    if h == "[::1]":
        return "localhost"
    return h


def _extract_host_only(host_header: str) -> str:
    h = (host_header or "").strip().lower()
    if not h:
        return ""
    if h.startswith("[") and "]" in h:
        h = h[1 : h.index("]")]
    else:
        h = h.split(":", 1)[0]
    return h.rstrip(".")


def _is_loopback_host_header(host_header: str, client_host: str = "") -> bool:
    h = _extract_host_only(host_header)
    if not h or h in ("localhost", "127.0.0.1", "::1"):
        return True
    if h == "testserver" and (client_host == "testclient" or "unittest" in sys.modules):
        return True
    return False


def _is_trusted_host(host_header: str, client_host: str = "") -> bool:
    """Blocks DNS rebinding by allowing only loopback, private LAN/Tailscale IPs, .local mDNS, and *.ts.net."""
    if _is_loopback_host_header(host_header, client_host):
        return True
    h = _extract_host_only(host_header)
    try:
        ip = ipaddress.ip_address(h)
        if ip.is_loopback or ip.is_private or ip.is_link_local:
            return True
        if isinstance(ip, ipaddress.IPv4Address) and ip in ipaddress.IPv4Network("100.64.0.0/10"):
            return True
        return False
    except ValueError:
        pass
    if re.fullmatch(r"[a-z0-9-]+(\.local)", h):
        return True
    if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+\.ts\.net", h):
        return True
    try:
        own_host = socket.gethostname().strip().lower().rstrip(".")
        if own_host and h == own_host:
            return True
    except Exception:
        pass
    return False


def _is_loopback_client(request: Request) -> bool:
    host = (request.client.host if request.client else "") or ""
    if host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        return False
    return _is_loopback_host_header(request.headers.get("host") or "", host)


@app.middleware("http")
async def csrf_origin_guard(request: Request, call_next):
    """Sets per-request language, restricts access strictly to loopback, and blocks cross-site state changes."""
    lang_token = set_request_lang(request.headers.get("x-lang"))
    try:
        if not _is_loopback_client(request):
            return JSONResponse(
                status_code=403,
                content={"detail": bt("csrf_bad_host")},
            )
        req_host = (request.headers.get("host") or "").strip()

        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            sec_fetch = (request.headers.get("sec-fetch-site") or "").strip().lower()
            if sec_fetch and sec_fetch not in ("same-origin", "none"):
                return JSONResponse(
                    status_code=403,
                    content={"detail": bt("csrf_sec_fetch")},
                )
            origin = (request.headers.get("origin") or "").strip()
            referer = (request.headers.get("referer") or "").strip()
            if origin and origin.lower() != "null":
                origin_netloc = urlparse(origin).netloc
                if not origin_netloc or (req_host and _normalize_host_port(origin_netloc) != _normalize_host_port(req_host)):
                    return JSONResponse(
                        status_code=403,
                        content={"detail": bt("csrf_origin")},
                    )
            elif origin.lower() == "null":
                return JSONResponse(
                    status_code=403,
                    content={"detail": bt("csrf_origin_null")},
                )
            elif referer:
                ref_netloc = urlparse(referer).netloc
                if not ref_netloc or (req_host and _normalize_host_port(ref_netloc) != _normalize_host_port(req_host)):
                    return JSONResponse(
                        status_code=403,
                        content={"detail": bt("csrf_origin")},
                    )
            else:
                x_req = (request.headers.get("x-requested-with") or "").strip()
                if sec_fetch != "same-origin" and x_req != "TGSmartCloud":
                    ua = (request.headers.get("user-agent") or "").lower()
                    if any(sig in ua for sig in ("mozilla/", "applewebkit", "chrome/", "safari/", "gecko/")):
                        return JSONResponse(
                            status_code=403,
                            content={"detail": bt("csrf_origin")},
                        )

        return await call_next(request)
    finally:
        reset_request_lang(lang_token)


_LOCAL_ONLY_EXACT_PATHS = {
    "/api/auth/bot-check",
    "/api/auth/bot-connect",
    "/api/auth/logout",
    "/api/pick-folder",
    "/api/pick-files",
    "/api/backup/restore",
    "/api/trash/purge",
    "/api/folder/upload",
    "/api/files/upload",
}
_LOCAL_ONLY_PREFIXES = (
    "/api/heavy/",
    "/api/cloud/",
)


def _is_local_only_api_path(path: str) -> bool:
    if path in _LOCAL_ONLY_EXACT_PATHS:
        return True
    return any(path.startswith(pref) for pref in _LOCAL_ONLY_PREFIXES)


def _is_local_request(request: Request) -> bool:
    return _is_loopback_client(request)


def _require_local_request(request: Request, action_key: str = "action_default") -> None:
    if not _is_local_request(request):
        raise HTTPException(
            status_code=403,
            detail=bt("local_only", action=bt(action_key)),
        )


class BotTokenCheckPayload(BaseModel):
    bot_token: str


class BotConnectPayload(BaseModel):
    bot_token: str
    chat_id: Optional[str] = None
    reset_local_db: bool = False
    force_new_bot: bool = False


class TagsPayload(BaseModel):
    tags: str


class BatchIdsPayload(BaseModel):
    ids: List[int]


class OptionalIdsPayload(BaseModel):
    ids: Optional[List[int]] = None


class BatchTagPayload(BaseModel):
    ids: List[int]
    tag: str


class AlbumCreatePayload(BaseModel):
    name: str


class FolderUploadPayload(BaseModel):
    folder_path: str
    preserve_folders: bool = False


class FilesUploadPayload(BaseModel):
    paths: List[str]


class LanguagePayload(BaseModel):
    language: str  # "ru" | "en"


class HeavyCopyBatchPayload(BaseModel):
    reset: bool = False


@app.get("/api/ping")
async def api_ping() -> Dict[str, Any]:
    """Ultra-lightweight healthcheck for macOS/Windows launchers (zero disk scans or subprocesses)."""
    return {"ok": True, "app_name": "Telegram Gallery"}


@app.get("/api/status")
async def api_status(request: Request) -> Dict[str, Any]:
    is_local = _is_local_request(request)
    auth = await bot_manager.get_auth_status()
    cfg = load_config()
    heavy_summary, cache_stats, stats, backup_tg_url = await asyncio.gather(
        asyncio.to_thread(bot_manager.get_heavy_queue_summary),
        asyncio.to_thread(_get_cache_stats_sync),
        asyncio.to_thread(db.get_stats),
        asyncio.to_thread(bot_manager.get_backup_telegram_url),
    )
    port = int(cfg.get("port", 8765))

    heavy_info = dict(bot_manager.heavy_state)
    heavy_info["topic_title"] = bot_manager.get_active_heavy_topic_title()
    heavy_info.update(heavy_summary)

    cloud_url = str(cfg.get("cloud_url") or "").strip()
    cloud_configured = bool(cloud_url and str(cfg.get("cloud_sync_token") or "").strip())

    return {
        "app_name": "Telegram Gallery",
        "language": cfg.get("language") or "",
        "auth": auth,
        "platform": sys.platform,
        "is_local_client": is_local,
        "stats": stats,
        "upload": bot_manager.upload_state,
        "heavy": heavy_info,
        "heavy_files_count": int(heavy_summary["total_count"]),
        "heavy_dir_count": int(heavy_summary["heavy_dir_count"]),
        "heavy_external_count": int(heavy_summary["external_count"]),
        "port": port,
        "install_warning": get_install_location_warning() if is_local else None,
        "cache_stats": cache_stats,
        "last_backup_ts": cfg.get("last_backup_ts"),
        "backup_telegram_url": backup_tg_url,
        "cloud_url": cloud_url,
        "cloud_configured": cloud_configured,
    }


@app.post("/api/auth/bot-check")
async def api_bot_check(payload: BotTokenCheckPayload, request: Request) -> Dict[str, Any]:
    _require_local_request(request, "action_connect")
    try:
        return await bot_manager.check_bot_token(payload.bot_token)
    except Exception as e:
        detail = redact_token(str(e), payload.bot_token).strip()
        if not detail:
            detail = bt("err_bot_connect_fallback")
        raise HTTPException(status_code=400, detail=detail)


@app.post("/api/auth/bot-connect")
async def api_bot_connect(payload: BotConnectPayload, request: Request) -> Dict[str, Any]:
    _require_local_request(request, "action_connect")
    try:
        res = await bot_manager.connect_bot(
            payload.bot_token,
            manual_chat_id=payload.chat_id,
            reset_local_db=payload.reset_local_db,
            force_new_bot=payload.force_new_bot,
        )
        if payload.reset_local_db:
            _invalidate_cache_stats()
        return res
    except Exception as e:
        detail = redact_token(str(e), payload.bot_token).strip()
        if not detail:
            detail = bt("err_bot_connect_fallback")
        raise HTTPException(status_code=400, detail=detail)


@app.post("/api/auth/logout")
async def api_logout(request: Request) -> Dict[str, Any]:
    _require_local_request(request, "action_logout")
    await bot_manager.logout()
    return {"ok": True}


@app.post("/api/language")
async def api_set_language(payload: LanguagePayload) -> Dict[str, Any]:
    lang = (payload.language or "").strip().lower()
    if lang not in SUPPORTED_LANGUAGES:
        raise HTTPException(status_code=400, detail=bt("err_unsupported_lang"))
    update_config({"language": lang})
    lang_token = set_request_lang(lang)
    try:
        active_heavy_title = bot_manager.get_active_heavy_topic_title()
        bot_manager.heavy_state["topic_title"] = active_heavy_title
        if not bot_manager.upload_state.get("running"):
            bot_manager.upload_state["status_text"] = ""
            bot_manager.upload_state["last_error"] = ""
        if not bot_manager.heavy_state.get("running"):
            bot_manager.heavy_state["status_text"] = ""
    finally:
        reset_request_lang(lang_token)
    return {"ok": True, "language": lang, "heavy_topic_title": active_heavy_title}


_SUBPROC_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0


def _pick_files_native() -> List[str]:
    """Opens a native OS multi-file picker dialog and returns selected file paths (empty if cancelled)."""
    prompt_text = bt("pick_files_prompt").replace("\\", "").replace('"', "").replace("'", "")
    if sys.platform == "darwin":
        script = (
            'try\n'
            f'  set chosen to choose file with prompt "{prompt_text}" with multiple selections allowed\n'
            '  set out to ""\n'
            '  repeat with f in chosen\n'
            '    set out to out & (POSIX path of f) & linefeed\n'
            '  end repeat\n'
            '  return out\n'
            'on error number -128\n'
            '  return ""\n'
            'end try'
        )
        proc = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )
        if proc.returncode != 0:
            err = (proc.stderr or "").strip()
            if "-128" in err or "canceled" in err.lower() or "cancelled" in err.lower():
                return []
            raise RuntimeError(err or bt("err_pick_finder"))
        return [line.strip() for line in (proc.stdout or "").splitlines() if line.strip()]

    if sys.platform == "win32":
        win_exts = ";".join(f"*{ext}" for ext in sorted(SUPPORTED_EXTS))
        ps_script = (
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$owner = New-Object System.Windows.Forms.Form; "
            "$owner.TopMost = $true; $owner.StartPosition = 'CenterScreen'; "
            "$owner.ShowInTaskbar = $false; $owner.Opacity = 0; $owner.Show(); $owner.Activate(); "
            "$dlg = New-Object System.Windows.Forms.OpenFileDialog; "
            f"$dlg.Title = '{prompt_text}'; "
            "$dlg.Multiselect = $true; "
            f"$dlg.Filter = 'Photos & Videos|{win_exts}|All files|*.*'; "
            "$res = $dlg.ShowDialog($owner); "
            "$owner.Close(); $owner.Dispose(); "
            "if ($res -eq [System.Windows.Forms.DialogResult]::OK) { foreach ($f in $dlg.FileNames) { [Console]::WriteLine($f) } }"
        )
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-Command", ps_script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_SUBPROC_FLAGS,
            timeout=300,
        )
        if proc.returncode != 0:
            err = (proc.stderr or "").strip()
            raise RuntimeError(err or bt("err_pick_explorer"))
        return [line.strip() for line in (proc.stdout or "").splitlines() if line.strip()]

    # Linux fallback (zenity or kdialog)
    for cmd in (
        ["zenity", "--file-selection", "--multiple", "--separator=\n", f"--title={prompt_text}"],
        ["kdialog", "--getopenfilename", "--multiple", "--separate-output", str(Path.home())],
    ):
        if shutil.which(cmd[0]):
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
            if proc.returncode != 0:
                return []
            return [line.strip() for line in (proc.stdout or "").splitlines() if line.strip()]
    raise RuntimeError(bt("err_pick_unsupported"))


def _scan_picked_files_summary(raw_paths: List[str]) -> Dict[str, Any]:
    supported: List[Path] = []
    heavy_files: List[Dict[str, Any]] = []
    unsupported_exts_map: Dict[str, int] = {}
    unsupported_count = 0
    total_bytes = 0
    seen: set[str] = set()
    for raw in raw_paths:
        try:
            p = Path(raw).expanduser().resolve()
        except Exception:
            continue
        key = str(p)
        if key in seen or not p.exists() or not p.is_file():
            continue
        seen.add(key)
        ext = p.suffix.lower()
        if ext in (".aae",):
            continue
        if ext not in SUPPORTED_EXTS:
            unsupported_count += 1
            label = ext or "(no ext)"
            unsupported_exts_map[label] = unsupported_exts_map.get(label, 0) + 1
            continue
        try:
            sz = p.stat().st_size
        except OSError:
            continue
        supported.append(p)
        total_bytes += sz
        if sz > MAX_BOT_UPLOAD_BYTES:
            heavy_files.append({"name": p.name, "size": sz, "path": key})
    top_exts = [k for k, _ in sorted(unsupported_exts_map.items(), key=lambda kv: (-kv[1], kv[0]))[:6]]
    return {
        "ok": True,
        "cancelled": False,
        "mode": "files",
        "paths": [str(p) for p in supported],
        "count": len(supported),
        "total_bytes": total_bytes,
        "heavy_count": len(heavy_files),
        "heavy_files": heavy_files[:200],
        "unsupported_count": unsupported_count,
        "unsupported_exts": top_exts,
    }


@app.post("/api/pick-files")
async def api_pick_files(request: Request) -> Dict[str, Any]:
    _require_local_request(request, "action_pick_files")
    try:
        picked = await asyncio.to_thread(_pick_files_native)
    except subprocess.TimeoutExpired:
        return {"ok": True, "cancelled": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=bt("err_pick_folder", err=redact_token(str(e))))

    if not picked:
        return {"ok": True, "cancelled": True}
    return await asyncio.to_thread(_scan_picked_files_summary, picked)


def _pick_folder_native() -> Optional[str]:
    """Opens a native OS folder picker dialog and returns the selected path, or None if cancelled."""
    prompt_text = bt("pick_folder_prompt").replace("\\", "").replace('"', "").replace("'", "")
    if sys.platform == "darwin":
        script = (
            'try\n'
            f'  POSIX path of (choose folder with prompt "{prompt_text}")\n'
            'on error number -128\n'
            '  return ""\n'
            'end try'
        )
        proc = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )
        if proc.returncode != 0:
            err = (proc.stderr or "").strip()
            if "-128" in err or "canceled" in err.lower() or "cancelled" in err.lower():
                return None
            raise RuntimeError(err or bt("err_pick_finder"))
        out = (proc.stdout or "").strip()
        return out or None

    if sys.platform == "win32":
        # Note: FolderBrowserDialog.UseDescriptionForTitle is .NET Core 3+ only; omit for PowerShell 5.1 / .NET 4.8 compat.
        ps_script = (
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$owner = New-Object System.Windows.Forms.Form; "
            "$owner.TopMost = $true; $owner.StartPosition = 'CenterScreen'; "
            "$owner.ShowInTaskbar = $false; $owner.Opacity = 0; $owner.Show(); $owner.Activate(); "
            "$dlg = New-Object System.Windows.Forms.FolderBrowserDialog; "
            f"$dlg.Description = '{prompt_text}'; "
            "$res = $dlg.ShowDialog($owner); "
            "$owner.Close(); $owner.Dispose(); "
            "if ($res -eq [System.Windows.Forms.DialogResult]::OK) { [Console]::Write($dlg.SelectedPath) }"
        )
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-Command", ps_script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_SUBPROC_FLAGS,
            timeout=300,
        )
        if proc.returncode != 0:
            err = (proc.stderr or "").strip()
            raise RuntimeError(err or bt("err_pick_explorer"))
        out = (proc.stdout or "").strip()
        return out or None

    # Linux fallback (zenity or kdialog)
    for cmd in (
        ["zenity", "--file-selection", "--directory", f"--title={prompt_text}"],
        ["kdialog", "--getexistingdirectory", str(Path.home())],
    ):
        if shutil.which(cmd[0]):
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
            if proc.returncode != 0:
                return None
            out = (proc.stdout or "").strip()
            return out or None
    raise RuntimeError(bt("err_pick_unsupported"))


def _scan_picked_folder_summary(folder: Path) -> Dict[str, Any]:
    report = bot_manager.scan_folder_report(folder)
    return {
        "ok": True,
        "cancelled": False,
        "path": str(folder),
        "name": folder.name or str(folder),
        "count": len(report["files"]),
        "heavy_count": int(report["heavy_count"]),
        "heavy_files": list(report.get("heavy_files") or []),
        "unsupported_count": int(report["unsupported_count"]),
        "unsupported_exts": list(report["unsupported_exts"]),
        "album_names": list(report["album_names"]),
        "has_subfolders": bool(report["has_subfolders"]),
    }


@app.post("/api/pick-folder")
async def api_pick_folder(request: Request) -> Dict[str, Any]:
    _require_local_request(request, "action_pick_folder")
    try:
        picked = await asyncio.to_thread(_pick_folder_native)
    except subprocess.TimeoutExpired:
        return {"ok": True, "cancelled": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=bt("err_pick_folder", err=redact_token(str(e))))

    if not picked:
        return {"ok": True, "cancelled": True}

    folder = Path(picked).expanduser().resolve()
    if not folder.exists() or not folder.is_dir():
        raise HTTPException(status_code=400, detail=bt("err_folder_not_found"))

    return await asyncio.to_thread(_scan_picked_folder_summary, folder)


@app.post("/api/cache/clear-video")
async def api_clear_video_cache() -> Dict[str, Any]:
    freed = 0
    removed = 0
    if VIDEO_CACHE_DIR.exists():
        for p in VIDEO_CACHE_DIR.glob("*"):
            if p.is_file():
                try:
                    freed += p.stat().st_size
                    p.unlink(missing_ok=True)
                    removed += 1
                except OSError:
                    pass
    _invalidate_cache_stats()
    return {"ok": True, "removed": removed, "freed_bytes": freed}


@app.get("/api/topics")
async def api_topics() -> List[Dict[str, Any]]:
    return db.get_topics_with_counts()


@app.get("/api/years")
async def api_years() -> List[Dict[str, Any]]:
    return db.get_years()


@app.get("/api/memories")
async def api_memories() -> Dict[str, Any]:
    items = db.get_memories()
    return {"items": items, "count": len(items)}


@app.get("/api/places")
async def api_places() -> Dict[str, Any]:
    items = db.get_places()
    return {"items": items, "count": len(items)}


@app.get("/api/albums")
async def api_list_albums() -> List[Dict[str, Any]]:
    return db.list_albums()


@app.post("/api/albums")
async def api_create_album(payload: AlbumCreatePayload) -> Dict[str, Any]:
    try:
        res = db.create_album(payload.name)
        bot_manager.schedule_auto_backup(delay_sec=20.0)
        return res
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/albums/{album_id}")
async def api_delete_album(album_id: int) -> Dict[str, Any]:
    db.delete_album(album_id)
    bot_manager.schedule_auto_backup(delay_sec=20.0)
    return {"ok": True}


@app.post("/api/albums/{album_id}/items")
async def api_add_album_items(album_id: int, payload: BatchIdsPayload) -> Dict[str, Any]:
    added = db.add_items_to_album(album_id, payload.ids)
    if added:
        bot_manager.schedule_auto_backup(delay_sec=20.0)
    return {"ok": True, "added": added}


@app.post("/api/albums/{album_id}/items/remove")
async def api_remove_album_items(album_id: int, payload: BatchIdsPayload) -> Dict[str, Any]:
    removed = db.remove_items_from_album(album_id, payload.ids)
    if removed:
        bot_manager.schedule_auto_backup(delay_sec=20.0)
    return {"ok": True, "removed": removed}


@app.get("/api/similar")
async def api_similar(
    mode: str = Query(default="normal"),
    include_screenshots: bool = Query(default=False),
) -> Dict[str, Any]:
    return await similarity.find_similar_groups(mode=mode, include_screenshots=include_screenshots)


@app.post("/api/similar/ignore")
async def api_similar_ignore(payload: BatchIdsPayload) -> Dict[str, Any]:
    ignored = db.ignore_similar_items(payload.ids)
    if ignored:
        bot_manager.schedule_auto_backup(delay_sec=20.0)
    return {"ok": True, "ignored": ignored}


@app.post("/api/backup")
async def api_backup_db() -> Dict[str, Any]:
    try:
        return await bot_manager.backup_db_to_telegram(force=True)
    except Exception as e:
        raise HTTPException(status_code=500, detail=redact_token(str(e)))


MAX_BACKUP_UPLOAD_BYTES = 256 * 1024 * 1024
MAX_BACKUP_UNCOMPRESSED_BYTES = 512 * 1024 * 1024
_BACKUP_NAME_TS_RE = re.compile(r"(\d{4}-\d{2}-\d{2})_(\d{2}-\d{2})")


@app.post("/api/backup/restore")
async def api_restore_backup(
    request: Request,
    file: Optional[UploadFile] = File(default=None),
    files: Optional[List[UploadFile]] = File(default=None),
) -> Dict[str, Any]:
    _require_local_request(request, "action_restore")
    if (
        bot_manager.upload_state.get("running")
        or bot_manager.heavy_state.get("running")
        or cloud_sync.cloud_sync_manager.get_status().get("running")
    ):
        raise HTTPException(
            status_code=409,
            detail=bt("err_restore_busy"),
        )

    incoming_uploads: List[UploadFile] = []
    if file is not None:
        incoming_uploads.append(file)
    if files:
        for uf in files:
            if uf is not None and uf not in incoming_uploads:
                incoming_uploads.append(uf)
    if not incoming_uploads:
        raise HTTPException(status_code=400, detail=bt("err_empty_upload"))

    bot_manager.cancel_auto_backup()
    ensure_directories()
    req_tmp_dir = Path(tempfile.mkdtemp(prefix="restore_", dir=str(TMP_UPLOADS_DIR)))
    try:
        sqlite_candidates: List[Tuple[str, Path]] = []
        phone_json_payloads: List[Tuple[str, Dict[str, Any]]] = []

        for idx, up in enumerate(incoming_uploads):
            safe_name = sanitize_filename(up.filename, fallback=f"backup_{idx}.db.gz")
            raw_path = req_tmp_dir / f"{idx}_{safe_name}"
            total_written = 0
            try:
                with raw_path.open("wb") as out:
                    while True:
                        chunk = await up.read(1024 * 1024)
                        if not chunk:
                            break
                        total_written += len(chunk)
                        if total_written > MAX_BACKUP_UPLOAD_BYTES:
                            raise HTTPException(status_code=413, detail=bt("err_backup_too_big"))
                        out.write(chunk)
            finally:
                await up.close()

            if total_written == 0:
                raise HTTPException(status_code=400, detail=bt("err_empty_upload"))

            with raw_path.open("rb") as f:
                magic = f.read(2)

            unpacked_path = raw_path
            if magic == b"\x1f\x8b":
                unpacked_path = req_tmp_dir / f"unpacked_{idx}.bin"

                def _decompress(src_p: Path = raw_path, dst_p: Path = unpacked_path) -> None:
                    written = 0
                    with gzip.open(src_p, "rb") as src, dst_p.open("wb") as dst:
                        while True:
                            buf = src.read(1024 * 1024)
                            if not buf:
                                break
                            written += len(buf)
                            if written > MAX_BACKUP_UNCOMPRESSED_BYTES:
                                raise ValueError(bt("err_backup_unpacked_big"))
                            dst.write(buf)

                try:
                    await asyncio.to_thread(_decompress)
                except ValueError as e:
                    raise HTTPException(status_code=413, detail=str(e))
                except (gzip.BadGzipFile, EOFError, zlib.error):
                    raise HTTPException(status_code=400, detail=bt("err_backup_bad_gzip"))
                except OSError as e:
                    raise HTTPException(status_code=400, detail=bt("err_backup_unpack", err=e))

            with unpacked_path.open("rb") as f:
                head = f.read(64).lstrip()

            if head.startswith(b"{") or safe_name.lower().endswith((".json", ".json.gz")):
                try:
                    parsed_json = json.loads(unpacked_path.read_text(encoding="utf-8"))
                except Exception:
                    raise HTTPException(status_code=400, detail=bt("err_invalid_phone_backup"))
                if not isinstance(parsed_json, dict) or parsed_json.get("format") != "tg_smartcloud_phone_backup":
                    raise HTTPException(status_code=400, detail=bt("err_invalid_phone_backup"))
                phone_json_payloads.append((safe_name, parsed_json))
            else:
                sqlite_candidates.append((safe_name, unpacked_path))

        res: Optional[Dict[str, Any]] = None
        primary_safe_name = ""
        if sqlite_candidates:
            primary_safe_name, candidate_db = sqlite_candidates[0]
            try:
                res = await asyncio.to_thread(db.restore_database_safely, candidate_db, OLD_DB_DIR)
            except ValueError as e:
                raise HTTPException(status_code=400, detail=str(e))

            # Clear cached video files so old msg_ids never collide with restored DB
            for vp in VIDEO_CACHE_DIR.glob("*"):
                try:
                    if vp.is_file():
                        vp.unlink(missing_ok=True)
                except OSError:
                    pass

        phone_applied_total = 0
        for p_name, p_payload in phone_json_payloads:
            if not primary_safe_name:
                primary_safe_name = p_name
            applied = await asyncio.to_thread(db.apply_cloud_changes_payload, p_payload)
            phone_applied_total += int(applied.get("total_applied") or 0)
            max_seq = int(p_payload.get("max_seq") or 0)
            if max_seq > 0:
                cur_seq = int(db.get_db_meta("cloud_sync_last_pulled_seq") or 0)
                if max_seq > cur_seq:
                    db.set_db_meta("cloud_sync_last_pulled_seq", str(max_seq))
        if phone_json_payloads:
            await asyncio.to_thread(db.pair_live_photos)

        cfg = load_config()
        cur_bot_id = cfg.get("bot_id")
        cur_chat_id = cfg.get("bot_chat_id")
        bkp_bot_id = res.get("backup_bot_id") if res else None
        sqlite_chat_id = res.get("backup_chat_id") if res else None
        phone_chat_ids = [
            str(p_payload.get("chat_id")).strip()
            for _, p_payload in phone_json_payloads
            if str(p_payload.get("chat_id") or "").strip()
        ]
        bot_mismatch = bool(cur_bot_id and bkp_bot_id and str(cur_bot_id) != str(bkp_bot_id))
        chat_mismatch = bool(
            (cur_chat_id and sqlite_chat_id and str(cur_chat_id) != str(sqlite_chat_id))
            or (cur_chat_id and any(str(cur_chat_id) != pid for pid in phone_chat_ids))
            or (sqlite_chat_id and any(str(sqlite_chat_id) != pid for pid in phone_chat_ids))
        )
        warning: Optional[str] = None
        if chat_mismatch:
            warning = bt("warn_backup_diff_chat")
        elif bot_mismatch:
            warning = bt("warn_backup_diff_bot")

        restored_bkp_topic = None if chat_mismatch else db.find_topic_by_kind("backup")
        restored_bkp_tid = int(restored_bkp_topic["topic_id"]) if (restored_bkp_topic and restored_bkp_topic.get("topic_id")) else None
        restored_bkp_url = (
            format_telegram_topic_link(int(cur_chat_id), restored_bkp_tid)
            if (cur_chat_id and restored_bkp_tid and not chat_mismatch)
            else None
        )
        cfg_updates: Dict[str, Any] = {
            "last_backup_sig": db.get_db_change_signature(),
            "backup_topic_id": restored_bkp_tid,
            "backup_telegram_url": restored_bkp_url or "",
        }
        if res is not None:
            cfg_updates["backup_msg_ids"] = []
        m_ts = _BACKUP_NAME_TS_RE.search(primary_safe_name)
        if m_ts:
            try:
                parsed_dt = datetime.strptime(f"{m_ts.group(1)} {m_ts.group(2)}", "%Y-%m-%d %H-%M")
                cfg_updates["last_backup_ts"] = int(parsed_dt.timestamp())
            except ValueError:
                pass
        updated_cfg = update_config(cfg_updates)
        bot_manager.heavy_state["topic_title"] = bot_manager.get_active_heavy_topic_title()
        backup_url = restored_bkp_url
        _invalidate_cache_stats()
        if phone_applied_total > 0:
            bot_manager.schedule_auto_backup(delay_sec=5.0)

        stats_now = await asyncio.to_thread(db.get_stats)
        return {
            "ok": True,
            "restored_items": res["restored_items"] if res else int(stats_now.get("total_items") or 0),
            "restored_all_items": res["restored_all_items"] if res else db.get_total_items_including_trash(),
            "restored_topics": res["restored_topics"] if res else len(db.get_topics_with_counts()),
            "archived_db": res["archived"] if res else None,
            "phone_changes_applied": phone_applied_total,
            "last_backup_ts": updated_cfg.get("last_backup_ts"),
            "backup_telegram_url": backup_url,
            "bot_mismatch": bot_mismatch,
            "chat_mismatch": chat_mismatch,
            "warning": warning,
        }
    finally:
        shutil.rmtree(req_tmp_dir, ignore_errors=True)


# --- Heavy (>47 MiB) endpoints ---
def _copy_files_to_clipboard_native(paths: List[Path]) -> None:
    """Places real file paths into the OS clipboard (Finder/Explorer File Drop format) for Cmd+V / Ctrl+V in Telegram."""
    str_paths = [str(Path(p).resolve()) for p in paths]
    if not str_paths:
        raise RuntimeError(bt("heavy_empty"))
    payload_json = json.dumps(str_paths, ensure_ascii=False)

    if sys.platform == "darwin":
        # Use pure NSURL file objects (no legacy NSFilenamesPboardType override) so Telegram for macOS
        # reads the exact same file-URL pasteboard item as Finder Cmd+C and preserves video previews.
        jxa = (
            'ObjC.import("AppKit");\n'
            'ObjC.import("Foundation");\n'
            'var data = $.NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile;\n'
            'var raw = ObjC.unwrap($.NSString.alloc.initWithDataEncoding(data, $.NSUTF8StringEncoding));\n'
            'var paths = JSON.parse(raw);\n'
            'var pb = $.NSPasteboard.generalPasteboard;\n'
            'pb.clearContents;\n'
            'var urls = $.NSMutableArray.alloc.init;\n'
            'for (var i = 0; i < paths.length; i++) {\n'
            '  urls.addObject($.NSURL.fileURLWithPathIsDirectory(paths[i], false));\n'
            '}\n'
            'var ok = pb.writeObjects(urls);\n'
            'if (!ok) { throw new Error("NSPasteboard write failed"); }\n'
            '"OK:" + paths.length;\n'
        )
        proc = subprocess.run(
            ["osascript", "-l", "JavaScript", "-e", jxa],
            input=payload_json,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(bt("err_copy_clipboard", err=err or "osascript"))
        return

    if sys.platform == "win32":
        ps_script = (
            "[Console]::InputEncoding = [System.Text.Encoding]::UTF8; "
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$raw = [Console]::In.ReadToEnd(); "
            "$items = @($raw | ConvertFrom-Json); "
            "$col = New-Object System.Collections.Specialized.StringCollection; "
            "foreach ($p in $items) { if ($p) { [void]$col.Add([string]$p) } }; "
            "if ($col.Count -gt 0) { [System.Windows.Forms.Clipboard]::SetFileDropList($col) }"
        )
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-Command", ps_script],
            input=payload_json,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_SUBPROC_FLAGS,
            timeout=30,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(bt("err_copy_clipboard", err=err or "powershell"))
        return

    uri_list = "\r\n".join(Path(p).as_uri() for p in str_paths) + "\r\n"
    for cmd in (
        ["wl-copy", "--type", "text/uri-list"],
        ["xclip", "-selection", "clipboard", "-t", "text/uri-list"],
    ):
        if shutil.which(cmd[0]):
            proc = subprocess.run(cmd, input=uri_list, capture_output=True, text=True, encoding="utf-8", timeout=15)
            if proc.returncode == 0:
                return
    raise RuntimeError(bt("err_copy_clipboard_unsupported"))


class HeavyPreparePayload(BaseModel):
    switch_from_webhook: bool = False


@app.post("/api/heavy/prepare")
async def api_heavy_prepare(
    request: Request,
    payload: Optional[HeavyPreparePayload] = None,
) -> Dict[str, Any]:
    _require_local_request(request, "action_default")
    switch_from_webhook = bool(payload.switch_from_webhook) if payload else False
    try:
        res = await bot_manager.prepare_heavy_inbox(switch_from_webhook=switch_from_webhook)
        summary = await asyncio.to_thread(bot_manager.get_heavy_queue_summary)
        if isinstance(res.get("heavy"), dict):
            res["heavy"] = {**res["heavy"], **summary}
        res["summary"] = summary
        return res
    except Exception as e:
        raise HTTPException(status_code=400, detail=redact_token(str(e)))


@app.post("/api/heavy/copy-batch")
async def api_heavy_copy_batch(
    request: Request,
    payload: Optional[HeavyCopyBatchPayload] = None,
) -> Dict[str, Any]:
    _require_local_request(request, "action_copy_heavy")
    reset = bool(payload.reset) if payload else False
    existing, missing, batch_start, batch_end, total = await asyncio.to_thread(
        bot_manager.get_next_heavy_copy_batch,
        reset,
        HEAVY_COPY_BATCH_SIZE,
    )
    if total == 0:
        raise HTTPException(status_code=400, detail=bt("heavy_empty"))
    if not existing:
        raise HTTPException(status_code=400, detail=bt("err_heavy_drive_offline"))

    try:
        await asyncio.to_thread(_copy_files_to_clipboard_native, existing)
    except Exception as e:
        raise HTTPException(status_code=500, detail=redact_token(str(e)))

    bot_manager.mark_heavy_paths_copied(existing)
    summary = await asyncio.to_thread(bot_manager.get_heavy_queue_summary)
    heavy_info = {**bot_manager.heavy_state, "topic_title": bot_manager.get_active_heavy_topic_title(), **summary}
    return {
        "ok": True,
        "copied_count": len(existing),
        "missing_count": len(missing),
        "batch_start": batch_start,
        "batch_end": batch_start + len(existing) - 1,
        "total_count": total,
        "heavy": heavy_info,
    }


@app.post("/api/heavy/clear-external")
async def api_heavy_clear_external(request: Request) -> Dict[str, Any]:
    _require_local_request(request, "action_clear_heavy")
    return await bot_manager.clear_external_heavy_queue()


def _reveal_files_native(paths: List[Path]) -> int:
    """Opens Finder / Explorer highlighting queued large files, grouped per parent folder so multi-folder sets are not dropped."""
    existing = [Path(p).resolve() for p in paths if Path(p).exists()]
    if not existing:
        raise RuntimeError(bt("err_heavy_drive_offline"))

    by_folder: Dict[str, List[str]] = {}
    for p in existing:
        parent = str(p.parent)
        by_folder.setdefault(parent, []).append(str(p))

    folder_groups = list(by_folder.items())[:6]
    if sys.platform == "darwin":
        for _parent, group_paths in folder_groups:
            subprocess.Popen(["open", "-R", *group_paths[:20]])
        return len(folder_groups)
    if sys.platform == "win32":
        for _parent, group_paths in folder_groups:
            subprocess.Popen(["explorer", f"/select,{group_paths[0]}"], creationflags=_SUBPROC_FLAGS)
        return len(folder_groups)
    if shutil.which("xdg-open"):
        for parent, _group_paths in folder_groups:
            subprocess.Popen(["xdg-open", parent])
        return len(folder_groups)
    raise RuntimeError(bt("err_pick_unsupported"))


class HeavyRevealPayload(BaseModel):
    index: Optional[int] = None
    pending_id: Optional[int] = None


@app.post("/api/heavy/reveal")
async def api_heavy_reveal(
    request: Request,
    payload: Optional[HeavyRevealPayload] = None,
) -> Dict[str, Any]:
    _require_local_request(request, "action_open_folder")
    entries = await asyncio.to_thread(bot_manager._collect_unified_heavy_entries)
    if not entries:
        raise HTTPException(status_code=400, detail=bt("heavy_empty"))

    if payload and payload.pending_id is not None:
        selected = [e for e in entries if e.get("pending_id") == payload.pending_id]
    elif payload and payload.index is not None:
        if 0 <= payload.index < len(entries):
            selected = [entries[payload.index]]
        else:
            raise HTTPException(status_code=404, detail=bt("heavy_empty"))
    else:
        selected = entries

    paths = [Path(e["path"]) for e in selected if e.get("exists")]
    if not paths:
        raise HTTPException(status_code=400, detail=bt("err_heavy_drive_offline"))
    try:
        folders_opened = await asyncio.to_thread(_reveal_files_native, paths)
    except Exception as e:
        raise HTTPException(status_code=500, detail=bt("err_open_folder", err=redact_token(str(e))))
    return {"ok": True, "count": len(paths), "folders_opened": folders_opened}


@app.post("/api/heavy/stop")
async def api_heavy_stop(request: Request) -> Dict[str, Any]:
    _require_local_request(request, "action_default")
    return await bot_manager.stop_heavy_poller()


# --- Trash (24h "Недавно удалённые") endpoints ---
@app.get("/api/trash")
async def api_list_trash() -> Dict[str, Any]:
    items = db.list_trash_items()
    return {"items": items, "count": len(items), "retention_hours": int(db.TRASH_RETENTION_HOURS)}


@app.post("/api/trash/restore")
async def api_restore_trash(payload: OptionalIdsPayload) -> Dict[str, Any]:
    restored = await bot_manager.restore_trash_items(payload.ids)
    if restored:
        bot_manager.schedule_auto_backup(delay_sec=20.0)
    return {"ok": True, "restored": restored}


@app.post("/api/trash/purge")
async def api_purge_trash(payload: OptionalIdsPayload, request: Request) -> Dict[str, Any]:
    _require_local_request(request, "action_purge_trash")
    res = await bot_manager.purge_trash_items(item_ids=payload.ids)
    _invalidate_cache_stats()
    if res.get("purged"):
        bot_manager.schedule_auto_backup(delay_sec=3.0)
    return res


@app.get("/api/items")
async def api_items(
    topic_id: Optional[int] = Query(default=None),
    album_id: Optional[int] = Query(default=None),
    year: Optional[int] = Query(default=None),
    view: str = Query(default="all"),
    search: Optional[str] = Query(default=None),
    sort: str = Query(default="desc"),
    limit: int = Query(default=240, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> Dict[str, Any]:
    only_screenshots: Optional[bool] = None
    only_favorites: Optional[bool] = None
    media_type: Optional[str] = None
    if view == "screenshots":
        only_screenshots = True
    elif view == "favorites":
        only_favorites = True
    elif view == "photos":
        media_type = "photo"
        only_screenshots = False
    elif view == "videos":
        media_type = "video"

    sort_order = "asc" if str(sort).lower() == "asc" else "desc"
    items, total = db.list_items(
        topic_id=topic_id,
        album_id=album_id,
        year=year,
        only_screenshots=only_screenshots,
        only_favorites=only_favorites,
        media_type=media_type,
        search=search,
        sort=sort_order,
        limit=limit,
        offset=offset,
    )
    return {
        "items": items,
        "count": len(items),
        "total": total,
        "has_more": (offset + len(items)) < total,
    }


@app.get("/api/thumbs/{filename}")
async def api_thumb(filename: str) -> FileResponse:
    if (
        not filename
        or filename in (".", "..")
        or "/" in filename
        or "\\" in filename
        or ".." in filename
        or "\x00" in filename
        or Path(filename).name != filename
    ):
        raise HTTPException(status_code=400, detail=bt("err_bad_thumb_name"))
    safe_name = Path(filename).name
    path = (THUMBS_DIR / safe_name).resolve()
    if path.parent != THUMBS_DIR.resolve():
        raise HTTPException(status_code=400, detail=bt("err_bad_thumb_path"))
    if not path.is_file() or path.stat().st_size == 0:
        recovered = await bot_manager.ensure_thumbnail_on_disk(safe_name)
        if not recovered or not recovered.is_file():
            raise HTTPException(status_code=404, detail=bt("err_thumb_not_found"))
        path = recovered
        _invalidate_cache_stats()
    return FileResponse(
        path,
        media_type="image/jpeg",
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


def _trim_video_cache(max_bytes: int = 500 * 1024 * 1024) -> None:
    entries: List[Tuple[float, int, Path]] = []
    for p in VIDEO_CACHE_DIR.glob("*"):
        if not p.is_file() or p.name.startswith(".tmp_"):
            continue
        try:
            st = p.stat()
            entries.append((st.st_mtime, st.st_size, p))
        except OSError:
            continue
    entries.sort(key=lambda item: item[0])
    total = sum(sz for _, sz, _ in entries)
    for _, sz, p in entries:
        if total <= max_bytes:
            break
        try:
            p.unlink(missing_ok=True)
            total -= sz
        except OSError:
            pass


@app.get("/api/items/{item_id}/stream")
async def api_stream_video(item_id: int) -> Response:
    item = db.get_item_by_id(item_id)
    if not item:
        raise HTTPException(status_code=404, detail=bt("err_file_not_found"))
    raw_ext = Path(str(item["filename"])).suffix.lower()
    ext = raw_ext if re.fullmatch(r"\.[a-z0-9]{1,8}", raw_ext) else ".mp4"
    msg_id = int(item["msg_id"])
    cache_path = VIDEO_CACHE_DIR / f"{msg_id}{ext}"

    if not cache_path.exists() or cache_path.stat().st_size == 0:
        lock = _video_stream_locks.get(msg_id)
        if lock is None:
            lock = asyncio.Lock()
            _video_stream_locks[msg_id] = lock
        async with lock:
            if not cache_path.exists() or cache_path.stat().st_size == 0:
                ensure_directories()
                try:
                    download_url, _ = await bot_manager.resolve_download_url(item)
                except TelegramTooLargeError as e:
                    return JSONResponse(
                        status_code=413,
                        content={"detail": redact_token(str(e)), "telegram_url": e.telegram_url},
                    )
                except Exception as e:
                    raise HTTPException(status_code=500, detail=redact_token(str(e)))

                tmp_path = VIDEO_CACHE_DIR / f".tmp_{msg_id}_{os.getpid()}_{uuid.uuid4().hex[:8]}{ext}"
                try:
                    written_bytes = 0
                    with tmp_path.open("wb") as out:
                        async for chunk in bot_manager.stream_from_url(download_url):
                            out.write(chunk)
                            written_bytes += len(chunk)
                    if written_bytes == 0:
                        raise RuntimeError(bt("err_tg_download", err="empty stream"))
                    os.replace(tmp_path, cache_path)
                    _trim_video_cache()
                    _invalidate_cache_stats()
                except asyncio.CancelledError:
                    tmp_path.unlink(missing_ok=True)
                    raise
                except Exception as e:
                    tmp_path.unlink(missing_ok=True)
                    raise HTTPException(status_code=500, detail=redact_token(str(e)))
                except BaseException:
                    tmp_path.unlink(missing_ok=True)
                    raise
    return FileResponse(cache_path, media_type=item.get("mime_type") or "video/mp4")


def _parse_item_taken_dt(raw_taken: Any) -> tuple[datetime, float]:
    """Parses an item's taken_at string into (local datetime, unix timestamp) with safe fallback."""
    s = str(raw_taken or "").strip()
    dt: Optional[datetime] = None
    if s:
        try:
            parsed = datetime.fromisoformat(s[:19].replace(" ", "T"))
            dt = parsed.replace(tzinfo=None, microsecond=0)
        except ValueError:
            dt = None
    if dt is None:
        dt = datetime.now().replace(microsecond=0)
    try:
        ts = float(dt.timestamp())
    except (OverflowError, OSError, ValueError):
        dt = datetime.now().replace(microsecond=0)
        ts = float(time.time())
    return dt, ts


@app.get("/api/items/{item_id}/download")
async def api_download_original(item_id: int) -> Response:
    item = db.get_item_by_id(item_id)
    if not item:
        raise HTTPException(status_code=404, detail=bt("err_file_not_found"))

    try:
        download_url, tg_size = await bot_manager.resolve_download_url(item)
    except TelegramTooLargeError as e:
        return JSONResponse(
            status_code=413,
            content={"detail": redact_token(str(e)), "telegram_url": e.telegram_url},
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=redact_token(str(e)))

    filename = item["filename"]
    encoded_name = quote(filename)
    _, taken_ts = _parse_item_taken_dt(item.get("taken_at"))
    headers = {
        "Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}",
        "Last-Modified": formatdate(taken_ts, usegmt=True),
    }
    content_len = tg_size or item.get("file_size")
    if content_len:
        headers["Content-Length"] = str(content_len)

    return StreamingResponse(
        bot_manager.stream_from_url(download_url),
        media_type=item.get("mime_type") or "application/octet-stream",
        headers=headers,
    )


@app.post("/api/items/{item_id}/favorite")
async def api_toggle_favorite(item_id: int) -> Dict[str, Any]:
    val = db.toggle_favorite(item_id)
    if val is None:
        raise HTTPException(status_code=404, detail=bt("err_file_not_found"))
    bot_manager.schedule_auto_backup(delay_sec=20.0)
    return {"ok": True, "is_favorite": val}


@app.patch("/api/items/{item_id}/tags")
async def api_update_tags(item_id: int, payload: TagsPayload) -> Dict[str, Any]:
    cleaned = db.update_item_tags(item_id, payload.tags)
    if cleaned is None:
        raise HTTPException(status_code=404, detail=bt("err_file_not_found"))
    bot_manager.schedule_auto_backup(delay_sec=20.0)
    return {"ok": True, "tags": cleaned}


@app.delete("/api/items/{item_id}")
async def api_delete_item(item_id: int) -> Dict[str, Any]:
    """Moves item (+ paired Live Photo .MOV) to 24h Trash instantly."""
    moved = db.soft_delete_items([item_id])
    if moved:
        bot_manager.schedule_auto_backup(delay_sec=20.0)
    return {"ok": True, "trashed": len(moved)}


@app.post("/api/items/batch-delete")
async def api_batch_delete(payload: BatchIdsPayload) -> Dict[str, Any]:
    """Moves selected items (+ paired Live Photo .MOV) to 24h Trash instantly."""
    moved = db.soft_delete_items(payload.ids)
    if moved:
        bot_manager.schedule_auto_backup(delay_sec=20.0)
    return {"ok": True, "deleted": len(moved), "trashed": len(moved)}


@app.post("/api/items/batch-tag")
async def api_batch_tag(payload: BatchTagPayload) -> Dict[str, Any]:
    updated = db.add_tag_to_items(payload.ids, payload.tag)
    if updated:
        bot_manager.schedule_auto_backup(delay_sec=20.0)
    return {"ok": True, "updated": updated}


def _cleanup_file_silent(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _cleanup_zip_job(job_id: str) -> None:
    job = _zip_jobs.pop(job_id, None)
    if not job:
        return
    task = job.get("task")
    if task is not None and not task.done():
        task.cancel()
    zp = job.get("zip_path")
    if isinstance(zp, Path):
        _cleanup_file_silent(zp)


def _prune_expired_zip_jobs() -> None:
    now = time.monotonic()
    for jid, job in list(_zip_jobs.items()):
        if job.get("status") != "running" and (now - float(job.get("created_mono") or 0.0)) > ZIP_JOB_TTL_SEC:
            _cleanup_zip_job(jid)


def _prepare_zip_candidates(ids: List[int]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[str]]:
    items = db.get_items_by_ids(ids, include_deleted=False)
    if not items:
        raise HTTPException(status_code=400, detail=bt("err_no_files_selected"))
    eligible: List[Dict[str, Any]] = []
    skipped_large: List[str] = []
    for item in items:
        if int(item.get("file_size") or 0) > MAX_BOT_DOWNLOAD_BYTES:
            skipped_large.append(item["filename"])
        else:
            eligible.append(item)
    return items, eligible, skipped_large


async def _build_zip_archive_parallel(
    eligible: List[Dict[str, Any]],
    skipped_large: List[str],
    progress_cb: Optional[Callable[[int, int], None]] = None,
) -> Tuple[Path, int]:
    """Downloads eligible files in parallel (5 workers) with real taken_at timestamps into a temp ZIP."""
    ensure_directories()
    needed_zip_bytes = sum(max(0, int(it.get("file_size") or 0)) for it in eligible)
    if not has_enough_disk_space(TMP_UPLOADS_DIR, needed_zip_bytes):
        raise HTTPException(status_code=507, detail=bt("err_disk_full"))

    fd, tmp_zip_str = tempfile.mkstemp(prefix="telegram_gallery_", suffix=".zip", dir=str(TMP_UPLOADS_DIR))
    os.close(fd)
    tmp_zip = Path(tmp_zip_str)

    used_names_lower: set[str] = set()
    plan: List[Tuple[Dict[str, Any], str]] = []
    for item in eligible:
        name = sanitize_filename(item.get("filename"), fallback=f"item_{item['id']}.bin")
        stem = Path(name).stem
        suffix = Path(name).suffix
        cand = name
        if cand.casefold() in used_names_lower:
            cand = f"{stem}_{item['id']}{suffix}"
        seq = 2
        while cand.casefold() in used_names_lower:
            cand = f"{stem}_{item['id']}_{seq}{suffix}"
            seq += 1
        used_names_lower.add(cand.casefold())
        plan.append((item, cand))

    sem = asyncio.Semaphore(ZIP_DOWNLOAD_CONCURRENCY)
    zip_write_lock = asyncio.Lock()
    done_count = 0
    added_count = 0
    bytes_done = 0

    try:
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_STORED, strict_timestamps=False) as zf:
            async def _fetch_and_pack(item: Dict[str, Any], arcname: str) -> None:
                nonlocal done_count, added_count, bytes_done
                entry_tmp = TMP_UPLOADS_DIR / f".zip_entry_{os.getpid()}_{uuid.uuid4().hex[:8]}.tmp"
                try:
                    async with sem:
                        dl_url: Optional[str] = None
                        for attempt in range(3):
                            try:
                                dl_url, _ = await bot_manager.resolve_download_url(item)
                                break
                            except TelegramTooLargeError:
                                raise
                            except RetryableNetworkError:
                                if attempt >= 2:
                                    raise
                                await asyncio.sleep(1.0 * (attempt + 1))
                            except RuntimeError as e:
                                if str(e).startswith("RETRY_AFTER:") and attempt < 2:
                                    try:
                                        sec = min(10, max(1, int(str(e).split(":")[1])))
                                    except Exception:
                                        sec = 2
                                    await asyncio.sleep(sec)
                                    continue
                                raise
                        if not dl_url:
                            raise RuntimeError("missing download url")

                        written_entry = 0
                        with entry_tmp.open("wb") as entry_out:
                            async for ch in bot_manager.stream_from_url(dl_url):
                                entry_out.write(ch)
                                written_entry += len(ch)
                                bytes_done += len(ch)
                                if progress_cb is not None:
                                    progress_cb(done_count, bytes_done)
                        if written_entry == 0:
                            raise RuntimeError("empty download stream")

                        _, taken_ts = _parse_item_taken_dt(item.get("taken_at"))
                        try:
                            os.utime(entry_tmp, (taken_ts, taken_ts))
                        except OSError:
                            pass
                        zi = zipfile.ZipInfo.from_file(entry_tmp, arcname=arcname, strict_timestamps=False)
                        zi.compress_type = zipfile.ZIP_STORED
                        zi.flag_bits |= 0x800  # UTF-8 filename flag
                        zi.create_system = 3   # Unix attrs
                        zi.external_attr = 0o100644 << 16  # Regular file rw-r--r--
                        if 0 <= int(taken_ts) <= 0x7FFFFFFF:
                            # Extended Timestamp ('UT', 0x5455) so macOS Finder & unzip restore exact mtime + birthtime
                            zi.extra += struct.pack("<HHBI", 0x5455, 5, 1, int(taken_ts))
                        async with zip_write_lock:
                            with entry_tmp.open("rb") as src_f, zf.open(zi, "w") as dst_f:
                                shutil.copyfileobj(src_f, dst_f, length=256 * 1024)
                            added_count += 1
                except TelegramTooLargeError:
                    skipped_large.append(item["filename"])
                except asyncio.CancelledError:
                    raise
                except Exception as dl_err:
                    _log_event(f"batch-zip failed on {item['filename']} (id={item['id']}): {dl_err}")
                    raise HTTPException(
                        status_code=502,
                        detail=bt("err_zip_partial_fail", name=item["filename"], failed=1, total=len(eligible)),
                    )
                finally:
                    _cleanup_file_silent(entry_tmp)
                done_count += 1
                if progress_cb is not None:
                    progress_cb(done_count, bytes_done)

            tasks = [asyncio.create_task(_fetch_and_pack(it, nm)) for it, nm in plan]
            try:
                await asyncio.gather(*tasks)
            except BaseException:
                for t in tasks:
                    if not t.done():
                        t.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                raise
    except HTTPException:
        _cleanup_file_silent(tmp_zip)
        raise
    except asyncio.CancelledError:
        _cleanup_file_silent(tmp_zip)
        raise
    except Exception as e:
        _cleanup_file_silent(tmp_zip)
        raise HTTPException(status_code=500, detail=bt("err_zip_build", err=redact_token(str(e))))
    except BaseException:
        _cleanup_file_silent(tmp_zip)
        raise

    if added_count == 0:
        _cleanup_file_silent(tmp_zip)
        raise HTTPException(status_code=413, detail=bt("err_zip_empty"))

    return tmp_zip, added_count


@app.post("/api/items/batch-zip")
async def api_batch_zip(payload: BatchIdsPayload, background_tasks: BackgroundTasks) -> Response:
    items, eligible, skipped_large = _prepare_zip_candidates(payload.ids)
    cfg = load_config()
    chat_id = cfg.get("bot_chat_id")

    if not eligible:
        first_url = format_telegram_link(chat_id, items[0].get("msg_id"), items[0].get("topic_id"))
        return JSONResponse(
            status_code=413,
            content={
                "detail": bt("err_all_over_20mb"),
                "skipped_large": skipped_large,
                "telegram_url": first_url,
            },
        )

    tmp_zip, _ = await _build_zip_archive_parallel(eligible, skipped_large)
    headers = {
        "Content-Disposition": "attachment; filename=telegram_gallery.zip",
        "X-Skipped-Large-Count": str(len(skipped_large)),
    }
    if skipped_large:
        headers["X-Skipped-Large"] = quote(", ".join(skipped_large[:10]))

    background_tasks.add_task(_cleanup_file_silent, tmp_zip)
    return FileResponse(tmp_zip, media_type="application/zip", headers=headers)


@app.post("/api/items/batch-zip/start")
async def api_batch_zip_start(payload: BatchIdsPayload) -> Response:
    _prune_expired_zip_jobs()
    items, eligible, skipped_large = _prepare_zip_candidates(payload.ids)
    cfg = load_config()
    chat_id = cfg.get("bot_chat_id")

    if not eligible:
        first_url = format_telegram_link(chat_id, items[0].get("msg_id"), items[0].get("topic_id"))
        return JSONResponse(
            status_code=413,
            content={
                "detail": bt("err_all_over_20mb"),
                "skipped_large": skipped_large,
                "telegram_url": first_url,
            },
        )

    ensure_directories()
    needed_zip_bytes = sum(max(0, int(it.get("file_size") or 0)) for it in eligible)
    if not has_enough_disk_space(TMP_UPLOADS_DIR, needed_zip_bytes):
        raise HTTPException(status_code=507, detail=bt("err_disk_full"))

    job_id = uuid.uuid4().hex
    job: Dict[str, Any] = {
        "job_id": job_id,
        "status": "running",
        "total": len(eligible),
        "done": 0,
        "bytes_done": 0,
        "added_count": 0,
        "skipped_large": list(skipped_large),
        "error": "",
        "zip_path": None,
        "filename": f"telegram_gallery_{len(eligible)}.zip",
        "created_mono": time.monotonic(),
        "cleanup_scheduled": False,
        "task": None,
    }
    _zip_jobs[job_id] = job

    def _on_progress(done_cnt: int, b_done: int) -> None:
        job["done"] = done_cnt
        job["bytes_done"] = b_done

    async def _runner() -> None:
        try:
            tmp_zip, added_count = await _build_zip_archive_parallel(
                eligible,
                job["skipped_large"],
                progress_cb=_on_progress,
            )
            if job.get("status") == "cancelled" or job_id not in _zip_jobs:
                _cleanup_file_silent(tmp_zip)
                return
            job["zip_path"] = tmp_zip
            job["added_count"] = added_count
            job["done"] = job["total"]
            job["filename"] = f"telegram_gallery_{added_count}.zip"
            job["status"] = "ready"
            job["created_mono"] = time.monotonic()
        except asyncio.CancelledError:
            job["status"] = "cancelled"
            raise
        except HTTPException as e:
            job["status"] = "error"
            job["error"] = str(e.detail)
        except Exception as e:
            job["status"] = "error"
            job["error"] = redact_token(str(e))

    job["task"] = asyncio.create_task(_runner())
    return JSONResponse(
        status_code=200,
        content={
            "ok": True,
            "job_id": job_id,
            "total": len(eligible),
            "skipped_large": list(skipped_large),
        },
    )


@app.get("/api/items/batch-zip/jobs/{job_id}")
async def api_batch_zip_job_status(job_id: str) -> Dict[str, Any]:
    job = _zip_jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=bt("err_zip_job_not_found"))
    return {
        "ok": True,
        "job_id": job_id,
        "status": job["status"],
        "total": int(job["total"]),
        "done": int(job["done"]),
        "bytes_done": int(job["bytes_done"]),
        "added_count": int(job["added_count"]),
        "skipped_large": list(job["skipped_large"]),
        "error": str(job["error"] or ""),
    }


@app.post("/api/items/batch-zip/jobs/{job_id}/cancel")
async def api_batch_zip_job_cancel(job_id: str) -> Dict[str, Any]:
    job = _zip_jobs.get(job_id)
    if job:
        job["status"] = "cancelled"
        task = job.get("task")
        if task is not None and not task.done():
            task.cancel()
            try:
                await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), timeout=2.0)
            except asyncio.TimeoutError:
                pass
        _cleanup_zip_job(job_id)
    return {"ok": True, "cancelled": True}


@app.get("/api/items/batch-zip/jobs/{job_id}/download")
async def api_batch_zip_job_download(job_id: str) -> FileResponse:
    job = _zip_jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=bt("err_zip_job_not_found"))
    zp = job.get("zip_path")
    if job.get("status") != "ready" or not isinstance(zp, Path) or not zp.is_file():
        raise HTTPException(status_code=409, detail=bt("err_zip_not_ready"))

    if not job.get("cleanup_scheduled"):
        job["cleanup_scheduled"] = True

        async def _delayed_cleanup() -> None:
            try:
                await asyncio.sleep(180.0)
            except asyncio.CancelledError:
                return
            _cleanup_zip_job(job_id)

        asyncio.create_task(_delayed_cleanup())

    dl_name = str(job.get("filename") or "telegram_gallery.zip")
    headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(dl_name)}"}
    return FileResponse(zp, media_type="application/zip", headers=headers)


@app.post("/api/files/upload")
async def api_upload_files(
    payload: FilesUploadPayload,
    background_tasks: BackgroundTasks,
    request: Request,
) -> Dict[str, Any]:
    _require_local_request(request, "action_files_upload")
    if bot_manager.upload_state["running"]:
        return {"ok": True, "already_running": True, "upload": bot_manager.upload_state}
    valid_files: List[Path] = []
    seen: set[str] = set()
    for raw in payload.paths or []:
        if not raw or not str(raw).strip():
            continue
        try:
            p = Path(str(raw).strip()).expanduser().resolve()
        except Exception:
            continue
        key = str(p)
        if key in seen or not p.exists() or not p.is_file():
            continue
        if p.suffix.lower() not in SUPPORTED_EXTS:
            continue
        seen.add(key)
        valid_files.append(p)
    if not valid_files:
        raise HTTPException(status_code=400, detail=bt("err_folder_empty"))
    root_dir = valid_files[0].parent
    background_tasks.add_task(
        bot_manager.process_folder_background,
        root_dir,
        "",
        False,
        valid_files,
    )
    return {
        "ok": True,
        "started": True,
        "count": len(valid_files),
        "mode": "files",
    }


@app.post("/api/folder/upload")
async def api_upload_folder(
    payload: FolderUploadPayload,
    background_tasks: BackgroundTasks,
    request: Request,
) -> Dict[str, Any]:
    _require_local_request(request, "action_folder_upload")
    raw_path = (payload.folder_path or "").strip()
    if not raw_path:
        raise HTTPException(status_code=400, detail=bt("err_pick_folder_first"))
    folder = Path(raw_path).expanduser().resolve()
    if not folder.exists() or not folder.is_dir():
        raise HTTPException(status_code=400, detail=bt("err_folder_not_found"))
    if bot_manager.upload_state["running"]:
        return {"ok": True, "already_running": True, "upload": bot_manager.upload_state}
    files = await asyncio.to_thread(bot_manager.scan_folder_files, folder)
    if not files:
        raise HTTPException(status_code=400, detail=bt("err_folder_empty"))
    background_tasks.add_task(
        bot_manager.process_folder_background,
        folder,
        "",
        bool(payload.preserve_folders),
        files,
    )
    return {
        "ok": True,
        "started": True,
        "count": len(files),
        "name": folder.name or str(folder),
        "preserve_folders": bool(payload.preserve_folders),
    }


@app.post("/api/upload/toggle-pause")
async def api_toggle_pause() -> Dict[str, Any]:
    bot_manager.paused = not bot_manager.paused
    bot_manager.upload_state["paused"] = bot_manager.paused
    if bot_manager.paused:
        bot_manager.upload_state["status_text"] = bt("upload_paused")
    elif bot_manager.upload_state.get("running") and not bot_manager.stop_requested:
        if bot_manager._last_active_status_text:
            bot_manager.upload_state["status_text"] = bot_manager._last_active_status_text
        else:
            bot_manager.upload_state["status_text"] = ""
    return {"ok": True, "paused": bot_manager.paused}


@app.post("/api/upload/stop")
async def api_stop_upload() -> Dict[str, Any]:
    return bot_manager.request_stop_upload()


@app.post("/api/upload/files")
async def api_upload_files(
    files: List[UploadFile] = File(...),
    tags: str = Form(default=""),
    force_screenshot: Optional[str] = Form(default=None),
) -> Dict[str, Any]:
    scr_override: Optional[bool] = None
    if force_screenshot == "true":
        scr_override = True
    elif force_screenshot == "false":
        scr_override = False

    ensure_directories()
    results = []
    req_tmp_dir = Path(tempfile.mkdtemp(prefix="up_", dir=str(TMP_UPLOADS_DIR)))
    try:
        for uf in files:
            safe_name = sanitize_filename(uf.filename, fallback="upload.bin")
            ext = Path(safe_name).suffix.lower()
            if ext not in SUPPORTED_EXTS:
                await uf.close()
                results.append(
                    {
                        "status": "skipped",
                        "reason": "unsupported",
                        "filename": safe_name,
                        "message": bt("err_unsupported_file"),
                    }
                )
                continue

            if not has_enough_disk_space(TMP_UPLOADS_DIR, 0):
                await uf.close()
                results.append(
                    {
                        "status": "error",
                        "filename": safe_name,
                        "error": bt("err_disk_full"),
                    }
                )
                continue

            tmp_path = _unique_dest_path(req_tmp_dir, safe_name)
            total_written = 0
            stream_err: Optional[str] = None
            next_disk_check = 16 * 1024 * 1024
            try:
                with tmp_path.open("wb") as out:
                    while True:
                        chunk = await uf.read(1024 * 1024)  # 1 MB chunks, non-blocking event loop
                        if not chunk:
                            break
                        if total_written + len(chunk) > TELEGRAM_PREMIUM_MAX_BYTES:
                            stream_err = bt("err_web_file_over_4gb")
                            break
                        out.write(chunk)
                        total_written += len(chunk)
                        if total_written >= next_disk_check:
                            next_disk_check += 16 * 1024 * 1024
                            if not has_enough_disk_space(TMP_UPLOADS_DIR, 0):
                                stream_err = bt("err_disk_full")
                                break
            finally:
                await uf.close()

            if stream_err:
                tmp_path.unlink(missing_ok=True)
                results.append(
                    {
                        "status": "error",
                        "filename": safe_name,
                        "error": stream_err,
                    }
                )
                continue

            if total_written == 0:
                tmp_path.unlink(missing_ok=True)
                results.append(
                    {
                        "status": "error",
                        "filename": safe_name,
                        "error": bt("err_empty_file_short"),
                    }
                )
                continue

            if total_written > MAX_BOT_UPLOAD_BYTES:
                needed_move_bytes = total_written
                try:
                    if tmp_path.stat().st_dev == HEAVY_DIR.stat().st_dev:
                        needed_move_bytes = 0
                except OSError:
                    pass
                if not has_enough_disk_space(HEAVY_DIR, needed_move_bytes):
                    tmp_path.unlink(missing_ok=True)
                    results.append(
                        {
                            "status": "error",
                            "filename": safe_name,
                            "error": bt("err_disk_full"),
                        }
                    )
                    continue
                dst = _unique_dest_path(HEAVY_DIR, safe_name)
                shutil.move(str(tmp_path), str(dst))
                mb = round(total_written / (1024 * 1024), 1)
                results.append(
                    {
                        "status": "heavy_file",
                        "filename": safe_name,
                        "file_size": total_written,
                        "message": bt("err_too_large_web", mb=mb, topic=bot_manager.get_active_heavy_topic_title()),
                    }
                )
                continue

            try:
                res = await bot_manager.upload_single_file(
                    tmp_path,
                    force_screenshot=scr_override,
                    custom_tags=tags,
                    move_after=False,
                    delete_after=False,
                )
                results.append(res)
            except Exception as e:
                results.append({"status": "error", "filename": safe_name, "error": redact_token(str(e))})
            finally:
                tmp_path.unlink(missing_ok=True)
    finally:
        shutil.rmtree(req_tmp_dir, ignore_errors=True)

    await asyncio.to_thread(db.pair_live_photos)
    _invalidate_cache_stats()
    if any(r.get("status") == "uploaded" for r in results):
        bot_manager.schedule_auto_backup(delay_sec=12.0)
        cloud_sync.cloud_sync_manager.maybe_start_auto_sync()
    return {"ok": True, "results": results}


@app.post("/api/sync")
async def api_sync() -> Dict[str, Any]:
    paired = await asyncio.to_thread(db.pair_live_photos)
    removed_topics = await bot_manager.cleanup_empty_month_topics()
    if paired > 0 or removed_topics > 0:
        bot_manager.schedule_auto_backup(delay_sec=15.0)
    if paired > 0 and removed_topics > 0:
        msg = bt("sync_done_live_topics", live=paired, topics=removed_topics)
    elif paired > 0:
        msg = bt("sync_done_live", live=paired)
    elif removed_topics > 0:
        msg = bt("sync_done_topics", topics=removed_topics)
    else:
        msg = bt("sync_done_clean")
    return {
        "ok": True,
        "paired_live": paired,
        "removed_topics": removed_topics,
        "message": msg,
    }


# Public GitHub URL of the Telegram Gallery repository (cloud/ subdirectory is used by the Deploy to Cloudflare button).
# Update this constant after publishing public_release/ to a public GitHub repository.
PUBLIC_GITHUB_CLOUD_URL = "https://github.com/andrejcredo-byte/Telegram-Gallery/tree/main/cloud"


class CloudConfigRequest(BaseModel):
    cloud_url: str = ""
    cloud_sync_token: str = ""
    keep_token: bool = True
    cloud_owner_phone: Optional[str] = None
    cloud_owner_tg_id: Optional[str] = None
    cloud_auto_sync: bool = True


@app.get("/api/cloud/config")
async def api_cloud_get_config(request: Request) -> Dict[str, Any]:
    _require_local_request(request)
    cfg = load_config()
    deploy_url = (
        f"https://deploy.workers.cloudflare.com/?url={quote(PUBLIC_GITHUB_CLOUD_URL, safe=':/')}"
        if PUBLIC_GITHUB_CLOUD_URL
        else ""
    )
    stats = db.get_stats()
    return {
        "ok": True,
        "bot_token": cfg.get("bot_token") or "",
        "bot_username": str(cfg.get("bot_username") or "").strip().lstrip("@"),
        "chat_id": str(cfg.get("bot_chat_id") or ""),
        "owner_phone": cfg.get("cloud_owner_phone") or "",
        "owner_tg_id": cfg.get("cloud_owner_tg_id") or "",
        "cloud_url": cfg.get("cloud_url") or "",
        "has_sync_token": bool((cfg.get("cloud_sync_token") or "").strip()),
        "cloud_auto_sync": bool(cfg.get("cloud_auto_sync", True)),
        "deploy_url": deploy_url,
        "total_items": int(stats.get("total_items") or 0),
        "sync": cloud_sync.cloud_sync_manager.get_status(),
    }


@app.post("/api/cloud/config")
async def api_cloud_save_config(request: Request, body: CloudConfigRequest) -> Dict[str, Any]:
    _require_local_request(request)
    try:
        clean_url = cloud_sync.validate_cloud_url(body.cloud_url)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    patch: Dict[str, Any] = {
        "cloud_url": clean_url,
        "cloud_auto_sync": bool(body.cloud_auto_sync),
    }
    if body.cloud_owner_phone is not None:
        patch["cloud_owner_phone"] = (body.cloud_owner_phone or "").strip()[:40]
    if body.cloud_owner_tg_id is not None:
        patch["cloud_owner_tg_id"] = (body.cloud_owner_tg_id or "").strip()[:40]
    raw_token = (body.cloud_sync_token or "").strip()
    if raw_token or not body.keep_token:
        patch["cloud_sync_token"] = raw_token
    update_config(patch)
    cfg = load_config()
    return {
        "ok": True,
        "cloud_url": cfg.get("cloud_url") or "",
        "has_sync_token": bool((cfg.get("cloud_sync_token") or "").strip()),
        "cloud_auto_sync": bool(cfg.get("cloud_auto_sync", True)),
    }


@app.get("/api/cloud/sync/status")
async def api_cloud_sync_status(request: Request) -> Dict[str, Any]:
    _require_local_request(request)
    return {"ok": True, "sync": cloud_sync.cloud_sync_manager.get_status()}


@app.post("/api/cloud/sync/start")
async def api_cloud_sync_start(request: Request) -> Dict[str, Any]:
    _require_local_request(request)
    ok, msg = cloud_sync.cloud_sync_manager.start_sync(auto=False)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"ok": True, "message": msg, "sync": cloud_sync.cloud_sync_manager.get_status()}


@app.post("/api/cloud/sync/stop")
async def api_cloud_sync_stop(request: Request) -> Dict[str, Any]:
    _require_local_request(request)
    was_running = cloud_sync.cloud_sync_manager.stop_sync()
    return {"ok": True, "was_running": was_running, "sync": cloud_sync.cloud_sync_manager.get_status()}


@app.post("/api/cloud/sync/reset")
async def api_cloud_sync_reset(request: Request) -> Dict[str, Any]:
    _require_local_request(request)
    if cloud_sync.cloud_sync_manager.get_status().get("running"):
        raise HTTPException(status_code=409, detail=bt("cloud_sync_already_running"))
    cloud_sync.cloud_sync_manager.reset_cursor()
    return {"ok": True, "sync": cloud_sync.cloud_sync_manager.get_status()}


app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")
if (WEB_DIR / "vendor").is_dir():
    app.mount("/vendor", StaticFiles(directory=str(WEB_DIR / "vendor")), name="vendor")


@app.get("/styles.css")
async def serve_styles() -> FileResponse:
    return FileResponse(WEB_DIR / "styles.css", media_type="text/css")


@app.get("/i18n.js")
async def serve_i18n_js() -> FileResponse:
    return FileResponse(WEB_DIR / "i18n.js", media_type="application/javascript")


@app.get("/app.js")
async def serve_app_js() -> FileResponse:
    return FileResponse(WEB_DIR / "app.js", media_type="application/javascript")


@app.get("/cloud-auth.js")
async def serve_cloud_auth_js() -> FileResponse:
    return FileResponse(WEB_DIR / "cloud-auth.js", media_type="application/javascript")


@app.get("/client-zip.js")
async def serve_client_zip_js() -> FileResponse:
    return FileResponse(WEB_DIR / "client-zip.js", media_type="application/javascript")


@app.get("/icon-192.png")
async def serve_icon_192() -> FileResponse:
    return FileResponse(WEB_DIR / "icon-192.png", media_type="image/png")


@app.get("/icon-512.png")
async def serve_icon_512() -> FileResponse:
    return FileResponse(WEB_DIR / "icon-512.png", media_type="image/png")


@app.get("/icon-maskable-512.png")
async def serve_icon_maskable_512() -> FileResponse:
    return FileResponse(WEB_DIR / "icon-maskable-512.png", media_type="image/png")


@app.get("/favicon-32.png")
async def serve_favicon_32() -> FileResponse:
    return FileResponse(WEB_DIR / "favicon-32.png", media_type="image/png")


@app.get("/manifest.json")
async def serve_manifest() -> FileResponse:
    return FileResponse(WEB_DIR / "manifest.json", media_type="application/manifest+json")


@app.get("/apple-touch-icon.png")
@app.get("/apple-touch-icon-precomposed.png")
async def serve_apple_touch_icon() -> FileResponse:
    return FileResponse(WEB_DIR / "apple-touch-icon.png", media_type="image/png")


@app.get("/favicon.ico")
async def serve_favicon() -> FileResponse:
    return FileResponse(WEB_DIR / "favicon-32.png", media_type="image/png")


@app.get("/")
async def serve_index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})
