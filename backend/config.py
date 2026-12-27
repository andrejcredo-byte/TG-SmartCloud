from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

BASE_DIR = Path(__file__).resolve().parent.parent
INBOX_DIR = BASE_DIR / "inbox"
UPLOADED_DIR = BASE_DIR / "uploaded"
HEAVY_DIR = BASE_DIR / "heavy_files"
DATA_DIR = BASE_DIR / "data"
THUMBS_DIR = DATA_DIR / "thumbs"
VIDEO_CACHE_DIR = DATA_DIR / "video_cache"
OLD_DB_DIR = DATA_DIR / "old_databases"
TMP_UPLOADS_DIR = DATA_DIR / ".tmp_uploads"
WEB_DIR = BASE_DIR / "web"

DB_PATH = DATA_DIR / "tg_cloud.db"
CONFIG_PATH = DATA_DIR / "config.json"

SUPPORTED_IMAGE_EXTS = {
    ".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp",
    ".gif", ".bmp", ".tiff", ".tif",
    ".dng", ".raw", ".arw", ".cr2", ".cr3", ".nef", ".orf", ".rw2", ".pef", ".srw", ".raf",
}
SUPPORTED_VIDEO_EXTS = {
    ".mov", ".mp4", ".m4v", ".avi", ".mkv", ".webm", ".3gp",
    ".wmv", ".mpg", ".mpeg", ".mts", ".m2ts", ".flv", ".vob", ".asf", ".ogv",
}
SUPPORTED_EXTS = SUPPORTED_IMAGE_EXTS | SUPPORTED_VIDEO_EXTS

DEFAULT_CONFIG: Dict[str, Any] = {
    "bot_token": "",
    "bot_chat_id": None,
    "bot_id": None,
    "bot_username": "",
    "last_bot_chat_id": None,
    "last_bot_id": None,
    "forum_title": "TG SmartCloud",
    "move_after_upload": True,
    "delete_after_upload": False,
    "auto_detect_screenshots": True,
    "upload_concurrency": 3,
    "port": 8765,
    "last_backup_ts": None,
    "last_backup_sig": "",
    "backup_msg_ids": [],
    "backup_topic_id": None,
    "backup_telegram_url": "",
    "last_update_id": 0,
    "language": "",
    "cloud_url": "",
    "cloud_sync_token": "",
    "cloud_owner_phone": "",
    "cloud_owner_tg_id": "",
    "cloud_auto_sync": True,
    "lan_access_token": "",
}

_VIRTUAL_ADAPTER_KEYWORDS = (
    "vethernet",
    "wsl",
    "docker",
    "hyper-v",
    "vmware",
    "virtualbox",
    "vbox",
    "tap-",
    "tun",
    "wintun",
    "tailscale",
    "wireguard",
    "zerotier",
    "radmin",
    "hamachi",
    "clash",
    "sing-box",
    "mihomo",
    "outline",
    "openvpn",
    "nordlynx",
    "proton",
    "vpn",
    "loopback",
    "bluetooth",
    "teredo",
    "isatap",
    "npcap",
)


def ensure_directories() -> None:
    for d in (
        INBOX_DIR,
        UPLOADED_DIR,
        HEAVY_DIR,
        DATA_DIR,
        THUMBS_DIR,
        VIDEO_CACHE_DIR,
        OLD_DB_DIR,
        TMP_UPLOADS_DIR,
    ):
        d.mkdir(parents=True, exist_ok=True)


_CONFIG_LOCK = threading.RLock()
_LAST_GOOD_CONFIG: Optional[Dict[str, Any]] = None
_CONFIG_CORRUPT_LOCKED: bool = False
_NET_CACHE_LOCK = threading.Lock()
_NET_CACHE_TTL_SEC = 30.0
_LOCAL_IPS_CACHE: Dict[str, Any] = {"ts": 0.0, "ips": None}
_MDNS_CACHE: Dict[str, Any] = {"ts": 0.0, "host": None, "loaded": False}


def clear_network_cache() -> None:
    with _NET_CACHE_LOCK:
        _LOCAL_IPS_CACHE["ts"] = 0.0
        _LOCAL_IPS_CACHE["ips"] = None
        _MDNS_CACHE["ts"] = 0.0
        _MDNS_CACHE["loaded"] = False


def _salvage_corrupt_config(raw_text: str) -> Tuple[Dict[str, Any], bool]:
    """Best-effort regex recovery of critical settings from a malformed config.json."""
    merged = dict(DEFAULT_CONFIG)
    int_patterns = (
        ("port", r'"port"\s*:\s*(\d+)'),
        ("bot_chat_id", r'"bot_chat_id"\s*:\s*(-?\d+)'),
        ("bot_id", r'"bot_id"\s*:\s*(\d+)'),
        ("last_bot_chat_id", r'"last_bot_chat_id"\s*:\s*(-?\d+)'),
        ("last_bot_id", r'"last_bot_id"\s*:\s*(\d+)'),
        ("backup_topic_id", r'"backup_topic_id"\s*:\s*(\d+)'),
        ("last_backup_ts", r'"last_backup_ts"\s*:\s*(\d+)'),
        ("last_update_id", r'"last_update_id"\s*:\s*(\d+)'),
    )
    for key, pat in int_patterns:
        m = re.search(pat, raw_text)
        if m:
            try:
                merged[key] = int(m.group(1))
            except ValueError:
                pass
    str_patterns = (
        ("language", r'"language"\s*:\s*"(ru|en)"'),
        ("bot_token", r'"bot_token"\s*:\s*"(\d+:[A-Za-z0-9_-]{16,})"'),
        ("bot_username", r'"bot_username"\s*:\s*"([^"\r\n]*)"'),
        ("forum_title", r'"forum_title"\s*:\s*"([^"\r\n]*)"'),
        ("backup_telegram_url", r'"backup_telegram_url"\s*:\s*"([^"\r\n]*)"'),
        ("last_backup_sig", r'"last_backup_sig"\s*:\s*"([^"\r\n]*)"'),
        ("cloud_url", r'"cloud_url"\s*:\s*"([^"\r\n]*)"'),
        ("cloud_sync_token", r'"cloud_sync_token"\s*:\s*"([^"\r\n]*)"'),
        ("cloud_owner_phone", r'"cloud_owner_phone"\s*:\s*"([^"\r\n]*)"'),
        ("cloud_owner_tg_id", r'"cloud_owner_tg_id"\s*:\s*"([^"\r\n]*)"'),
        ("lan_access_token", r'"lan_access_token"\s*:\s*"([A-Za-z0-9_-]{12,64})"'),
    )
    for key, pat in str_patterns:
        m = re.search(pat, raw_text)
        if m:
            merged[key] = m.group(1)
    bool_patterns = (
        ("move_after_upload", r'"move_after_upload"\s*:\s*(true|false)'),
        ("delete_after_upload", r'"delete_after_upload"\s*:\s*(true|false)'),
        ("auto_detect_screenshots", r'"auto_detect_screenshots"\s*:\s*(true|false)'),
        ("cloud_auto_sync", r'"cloud_auto_sync"\s*:\s*(true|false)'),
    )
    for key, pat in bool_patterns:
        m = re.search(pat, raw_text)
        if m:
            merged[key] = m.group(1) == "true"
    had_raw_token = bool(re.search(r'"bot_token"\s*:\s*"[^"\s]', raw_text))
    lost_token = had_raw_token and not bool(merged.get("bot_token"))
    return merged, lost_token


def _backup_corrupt_config_once() -> None:
    try:
        raw_bytes = CONFIG_PATH.read_bytes()
    except OSError:
        return
    try:
        for existing in CONFIG_PATH.parent.glob("config.corrupt.*.json"):
            try:
                if existing.read_bytes() == raw_bytes:
                    return
            except OSError:
                continue
        backup_path = CONFIG_PATH.with_name(f"config.corrupt.{int(time.time())}.json")
        shutil.copy2(CONFIG_PATH, backup_path)
    except OSError:
        pass


def load_config() -> Dict[str, Any]:
    global _LAST_GOOD_CONFIG, _CONFIG_CORRUPT_LOCKED
    with _CONFIG_LOCK:
        ensure_directories()
        if not CONFIG_PATH.exists():
            _CONFIG_CORRUPT_LOCKED = False
            saved = save_config(DEFAULT_CONFIG)
            return dict(saved)
        last_err: Optional[Exception] = None
        parse_failed = False
        for attempt in range(5):
            try:
                with CONFIG_PATH.open("r", encoding="utf-8") as f:
                    data = json.load(f)
                if not isinstance(data, dict):
                    raise ValueError("config.json is not an object")
                merged = dict(DEFAULT_CONFIG)
                merged.update(data)
                _LAST_GOOD_CONFIG = dict(merged)
                _CONFIG_CORRUPT_LOCKED = False
                return merged
            except (PermissionError, OSError) as e:
                last_err = e
                time.sleep(0.03 * (attempt + 1))
            except Exception as e:
                last_err = e
                parse_failed = True
                break
        if _LAST_GOOD_CONFIG is not None:
            return dict(_LAST_GOOD_CONFIG)
        _ = last_err
        if parse_failed:
            _backup_corrupt_config_once()
            try:
                raw_text = CONFIG_PATH.read_text(encoding="utf-8", errors="replace")
            except OSError:
                raw_text = ""
            salvaged, _ = _salvage_corrupt_config(raw_text)
            _CONFIG_CORRUPT_LOCKED = True
            _LAST_GOOD_CONFIG = dict(salvaged)
            return dict(salvaged)
        # Transient OSError while config.json exists: lock writes so we never clobber a valid config
        _CONFIG_CORRUPT_LOCKED = True
        return dict(DEFAULT_CONFIG)


def save_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    global _LAST_GOOD_CONFIG
    with _CONFIG_LOCK:
        ensure_directories()
        merged = dict(DEFAULT_CONFIG)
        merged.update(cfg)
        tmp_path = CONFIG_PATH.with_name(f"config.{os.getpid()}.{threading.get_ident()}.tmp")
        try:
            with tmp_path.open("w", encoding="utf-8") as f:
                json.dump(merged, f, ensure_ascii=False, indent=2)
                f.flush()
                try:
                    os.fsync(f.fileno())
                except OSError:
                    pass
            try:
                if os.name != "nt":
                    os.chmod(tmp_path, 0o600)
            except OSError:
                pass
            last_err: Optional[Exception] = None
            for attempt in range(5):
                try:
                    os.replace(tmp_path, CONFIG_PATH)
                    last_err = None
                    break
                except PermissionError as e:
                    last_err = e
                    time.sleep(0.03 * (attempt + 1))
            if last_err is not None:
                raise last_err
        finally:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
        _LAST_GOOD_CONFIG = dict(merged)
        return merged


def update_config(updates: Dict[str, Any]) -> Dict[str, Any]:
    """Atomically loads, merges updates, and saves config.json under _CONFIG_LOCK."""
    global _LAST_GOOD_CONFIG, _CONFIG_CORRUPT_LOCKED
    with _CONFIG_LOCK:
        cfg = load_config()
        cfg.update(updates)
        if _CONFIG_CORRUPT_LOCKED and "bot_token" not in updates:
            # Never clobber a user's malformed config.json on disk via automatic background updates
            _LAST_GOOD_CONFIG = dict(cfg)
            return dict(cfg)
        if "bot_token" in updates:
            _CONFIG_CORRUPT_LOCKED = False
        return save_config(cfg)


LAN_COOKIE_NAME = "tgsc_lan"
_EPHEMERAL_LAN_TOKEN: str = secrets.token_urlsafe(12)


def get_lan_access_token(persist: bool = False) -> str:
    """Returns the LAN Wi-Fi QR access token (read-only by default unless persist=True and config.json exists)."""
    global _EPHEMERAL_LAN_TOKEN
    with _CONFIG_LOCK:
        if CONFIG_PATH.exists() or _LAST_GOOD_CONFIG is not None:
            cfg = load_config()
            tok = str(cfg.get("lan_access_token") or "").strip()
            if len(tok) >= 12:
                return tok
            if persist and CONFIG_PATH.exists() and not _CONFIG_CORRUPT_LOCKED:
                if len(_EPHEMERAL_LAN_TOKEN) < 12:
                    _EPHEMERAL_LAN_TOKEN = secrets.token_urlsafe(12)
                update_config({"lan_access_token": _EPHEMERAL_LAN_TOKEN})
                return _EPHEMERAL_LAN_TOKEN
        if len(_EPHEMERAL_LAN_TOKEN) < 12:
            _EPHEMERAL_LAN_TOKEN = secrets.token_urlsafe(12)
        return _EPHEMERAL_LAN_TOKEN


def regenerate_lan_access_token() -> str:
    """Generates and persists a fresh LAN Wi-Fi QR access token, revoking existing phone cookies."""
    global _EPHEMERAL_LAN_TOKEN
    with _CONFIG_LOCK:
        new_tok = secrets.token_urlsafe(12)
        _EPHEMERAL_LAN_TOKEN = new_tok
        if CONFIG_PATH.exists() or _LAST_GOOD_CONFIG is not None:
            update_config({"lan_access_token": new_tok})
        return new_tok


def compute_lan_cookie_value(lan_token: Optional[str] = None) -> str:
    tok = (lan_token or get_lan_access_token(persist=False)).strip()
    return hmac.new(tok.encode("utf-8"), b"tgsc-lan-cookie-v1", hashlib.sha256).hexdigest()


def verify_lan_token(candidate: str) -> bool:
    cand = (candidate or "").strip()
    if len(cand) < 12:
        return False
    expected = get_lan_access_token(persist=False)
    return hmac.compare_digest(cand, expected)


def verify_lan_cookie(cookie_val: str) -> bool:
    cand = (cookie_val or "").strip()
    if len(cand) != 64:
        return False
    expected = compute_lan_cookie_value()
    return hmac.compare_digest(cand, expected)


def build_lan_qr_url(base_url: str, lan_token: Optional[str] = None) -> str:
    base = (base_url or "").rstrip("/")
    if not base:
        return ""
    tok = (lan_token or get_lan_access_token(persist=False)).strip()
    return f"{base}/?k={tok}"


def format_telegram_link(chat_id: Optional[int], msg_id: Optional[int], topic_id: Optional[int] = None) -> Optional[str]:
    if not chat_id or not msg_id:
        return None
    raw = str(chat_id).strip()
    if raw.startswith("-100"):
        clean_id = raw[4:]
    elif raw.startswith("-"):
        clean_id = raw[1:]
    else:
        clean_id = raw
    if not clean_id.isdigit():
        return None
    if topic_id is not None and int(topic_id) > 1:
        return f"https://t.me/c/{clean_id}/{int(topic_id)}/{int(msg_id)}"
    return f"https://t.me/c/{clean_id}/{int(msg_id)}"


def format_telegram_topic_link(chat_id: Optional[int], topic_id: Optional[int]) -> Optional[str]:
    """Builds a direct deep link to a specific Forum Topic in a private Telegram supergroup."""
    if not chat_id or topic_id is None or int(topic_id) <= 1:
        return None
    raw = str(chat_id).strip()
    if raw.startswith("-100"):
        clean_id = raw[4:]
    elif raw.startswith("-"):
        clean_id = raw[1:]
    else:
        clean_id = raw
    if not clean_id.isdigit():
        return None
    return f"https://t.me/c/{clean_id}/{int(topic_id)}"


def _is_usable_lan_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.IPv4Address(ip_str)
    except ValueError:
        return False
    if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified:
        return False
    # Exclude CGNAT / Tailscale (100.64.0.0/10)
    if ip in ipaddress.IPv4Network("100.64.0.0/10"):
        return False
    # Exclude Clash / sing-box / Mihomo fake-IP benchmark range (198.18.0.0/15)
    if ip in ipaddress.IPv4Network("198.18.0.0/15"):
        return False
    return ip.is_private


def _ip_priority_key(ip_str: str) -> tuple:
    # Prefer typical home Wi-Fi subnets 192.168.x.x -> 10.x.x.x -> 172.16-31.x.x
    if ip_str.startswith("192.168."):
        return (0, ip_str)
    if ip_str.startswith("10."):
        return (1, ip_str)
    if ip_str.startswith("172."):
        return (2, ip_str)
    return (3, ip_str)


def _macos_lan_ips() -> List[str]:
    found: List[str] = []
    for idx in range(7):
        iface = f"en{idx}"
        try:
            proc = subprocess.run(
                ["ipconfig", "getifaddr", iface],
                capture_output=True,
                text=True,
                timeout=1.5,
            )
            ip = proc.stdout.strip()
            if ip and _is_usable_lan_ip(ip) and ip not in found:
                found.append(ip)
        except Exception:
            continue
    return found


def _windows_lan_ips() -> List[str]:
    wifi_ips: List[str] = []
    other_ips: List[str] = []
    try:
        kwargs: Dict[str, Any] = {"capture_output": True, "timeout": 3.0}
        if hasattr(subprocess, "CREATE_NO_WINDOW"):
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        proc = subprocess.run(["ipconfig"], **kwargs)
        raw_bytes = proc.stdout or b""
        # Decode OEM codepage (cp866 on Russian Windows, cp437 on English) with utf-8 fallback
        text = ""
        for enc in ("oem", "cp866", "utf-8"):
            try:
                text = raw_bytes.decode(enc, errors="replace")
                break
            except Exception:
                continue

        current_header = ""
        skip_adapter = False
        is_wifi = False
        ipv4_re = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b")
        for line in text.splitlines():
            if line and not line[0].isspace() and line.rstrip().endswith(":"):
                current_header = line.lower()
                skip_adapter = any(k in current_header for k in _VIRTUAL_ADAPTER_KEYWORDS)
                is_wifi = any(k in current_header for k in ("wi-fi", "wifi", "wireless", "беспроводн"))
                continue
            if skip_adapter:
                continue
            low = line.lower()
            if "ipv4" in low or "ip-адрес" in low or "ip address" in low:
                m = ipv4_re.search(line)
                if m:
                    ip = m.group(1)
                    if _is_usable_lan_ip(ip):
                        if is_wifi:
                            if ip not in wifi_ips:
                                wifi_ips.append(ip)
                        else:
                            if ip not in other_ips:
                                other_ips.append(ip)
    except Exception:
        pass
    combined = wifi_ips + [ip for ip in other_ips if ip not in wifi_ips]
    return combined


def get_local_ips(use_cache: bool = True) -> List[str]:
    """Returns candidate LAN IPv4 addresses sorted by likelihood of being the real Wi-Fi/LAN adapter."""
    now = time.monotonic()
    if use_cache:
        with _NET_CACHE_LOCK:
            cached = _LOCAL_IPS_CACHE["ips"]
            if cached is not None and (now - float(_LOCAL_IPS_CACHE["ts"])) < _NET_CACHE_TTL_SEC:
                return list(cached)

    ips: List[str] = []

    if sys.platform == "darwin":
        ips.extend(_macos_lan_ips())
    elif sys.platform == "win32":
        ips.extend(_windows_lan_ips())

    # Fallback: default route socket probe (filtered against VPN ranges)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(0.5)
            s.connect(("8.8.8.8", 80))
            route_ip = s.getsockname()[0]
        if _is_usable_lan_ip(route_ip) and route_ip not in ips:
            ips.append(route_ip)
    except Exception:
        pass

    # Fallback: hostname address info
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = str(info[4][0])
            if _is_usable_lan_ip(ip) and ip not in ips:
                ips.append(ip)
    except Exception:
        pass

    if not ips:
        ips = ["127.0.0.1"]
    elif len(ips) > 1 and sys.platform not in ("darwin", "win32"):
        # Preserve OS-detected primary interface if macOS/Windows found a clear Wi-Fi match;
        # otherwise sort by RFC1918 preference.
        ips.sort(key=_ip_priority_key)

    with _NET_CACHE_LOCK:
        _LOCAL_IPS_CACHE["ts"] = time.monotonic()
        _LOCAL_IPS_CACHE["ips"] = list(ips)
    return list(ips)


def get_local_ip() -> str:
    """Returns the primary LAN IP so a phone can connect over Wi-Fi."""
    return get_local_ips()[0]


def get_mdns_hostname(use_cache: bool = True) -> Optional[str]:
    """Returns `<LocalHostName>.local` without duplicating `.local.local`."""
    now = time.monotonic()
    if use_cache:
        with _NET_CACHE_LOCK:
            if _MDNS_CACHE["loaded"] and (now - float(_MDNS_CACHE["ts"])) < _NET_CACHE_TTL_SEC:
                return _MDNS_CACHE["host"]

    raw = ""
    if sys.platform == "darwin":
        try:
            proc = subprocess.run(
                ["scutil", "--get", "LocalHostName"],
                capture_output=True,
                text=True,
                timeout=1.5,
            )
            if proc.returncode == 0:
                raw = proc.stdout.strip()
        except Exception:
            pass
    if not raw:
        try:
            raw = socket.gethostname().strip()
        except Exception:
            with _NET_CACHE_LOCK:
                _MDNS_CACHE.update({"ts": time.monotonic(), "host": None, "loaded": True})
            return None

    # Strip any existing trailing .local (case-insensitive)
    clean = re.sub(r"(\.local)+$", "", raw, flags=re.IGNORECASE).strip(".")
    result = f"{clean}.local" if (clean and re.fullmatch(r"[A-Za-z0-9-]+", clean)) else None
    with _NET_CACHE_LOCK:
        _MDNS_CACHE.update({"ts": time.monotonic(), "host": result, "loaded": True})
    return result


def get_install_location_warning(base_path: Optional[Path] = None) -> Optional[str]:
    """Warns if TG SmartCloud is running from Downloads or a cloud-synced folder."""
    p = str((base_path or BASE_DIR).resolve()).replace("\\", "/")
    parts = [part.casefold() for part in p.split("/") if part]
    low = p.casefold()

    if any(part in ("downloads", "загрузки") for part in parts):
        from .i18n import bt

        return bt("warn_downloads")

    cloud_markers = (
        "mobile documents",
        "icloud",
        "onedrive",
        "yandexdisk",
        "yandex.disk",
        "яндекс.диск",
        "dropbox",
        "google drive",
        "googledrive",
    )
    if any(m in low for m in cloud_markers):
        from .i18n import bt

        return bt("warn_cloud")
    return None
