from __future__ import annotations

import base64
import io
import json
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    import certifi
except Exception:
    certifi = None  # type: ignore[assignment]

from PIL import Image, ImageOps

from . import db
from .config import THUMBS_DIR, load_config
from .i18n import bt

MAX_BLOB_BYTES = 42_000  # Keep D1 SQL statements safely under 100 KB limit
ITEMS_BATCH_SIZE = 100
THUMBS_BATCH_SIZE = 15
TOPICS_BATCH_SIZE = 100
ALBUMS_BATCH_SIZE = 200

META_LAST_ITEM_ID = "cloud_sync_last_item_id"
META_LAST_THUMB_ID = "cloud_sync_last_thumb_id"
META_LAST_SYNC_TS = "cloud_sync_last_ts"
META_DIRTY_MSG_IDS = "cloud_sync_dirty_msg_ids"
META_DELETED_MSG_IDS = "cloud_sync_deleted_msg_ids"


def validate_cloud_url(raw: str) -> str:
    s = (raw or "").strip().rstrip("/")
    if not s:
        return ""
    parsed = urllib.parse.urlparse(s)
    if parsed.scheme not in ("https", "http"):
        raise ValueError(bt("cloud_err_url"))
    if not parsed.netloc or parsed.username or parsed.password:
        raise ValueError(bt("cloud_err_url"))
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "http" and host not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError(bt("cloud_err_https"))
    clean_path = parsed.path.rstrip("/")
    if clean_path and clean_path != "":
        # Keep only origin for safety
        return f"{parsed.scheme}://{parsed.netloc}"
    return f"{parsed.scheme}://{parsed.netloc}"


def compress_thumb_bytes(
    src_path: Path,
    max_dim: int = 400,
    quality: int = 75,
) -> bytes:
    with Image.open(src_path) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode != "RGB":
            im = im.convert("RGB")
        cur_dim = max_dim
        cur_q = quality
        while True:
            copy_im = im.copy()
            copy_im.thumbnail((cur_dim, cur_dim), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            copy_im.save(buf, format="JPEG", quality=cur_q, optimize=True)
            data = buf.getvalue()
            if len(data) <= MAX_BLOB_BYTES or (cur_q <= 40 and cur_dim <= 240):
                return data
            if cur_q > 50:
                cur_q -= 15
            else:
                cur_dim = max(240, int(cur_dim * 0.8))
                cur_q = max(40, cur_q - 5)


class CloudSyncError(Exception):
    def __init__(self, message: str, status: int = 0, quota_exceeded: bool = False, storage_full: bool = False):
        super().__init__(message)
        self.status = status
        self.quota_exceeded = quota_exceeded
        self.storage_full = storage_full


def _build_ssl_context() -> Optional[ssl.SSLContext]:
    if certifi is not None:
        try:
            return ssl.create_default_context(cafile=certifi.where())
        except Exception:
            pass
    return None


def _http_json(
    url: str,
    token: str,
    method: str = "GET",
    payload: Optional[Dict[str, Any]] = None,
    timeout: float = 45.0,
) -> Dict[str, Any]:
    headers = {
        "X-Sync-Token": token,
        "User-Agent": "TG-SmartCloud-Desktop/1.0",
        "Accept": "application/json",
    }
    data_bytes = None
    if payload is not None:
        data_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"

    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
    ssl_ctx = _build_ssl_context() if url.lower().startswith("https://") else None
    last_err: Optional[Exception] = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ssl_ctx) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", errors="replace")
            try:
                body = json.loads(raw) if raw else {}
            except Exception:
                body = {}
            code = int(e.code)
            detail = str(body.get("detail") or f"HTTP {code}")
            if code in (500, 502, 503, 504) and attempt < 2 and not body.get("storage_full") and not body.get("quota_exceeded"):
                last_err = CloudSyncError(detail, status=code)
                time.sleep(0.8 * (attempt + 1))
                continue
            raise CloudSyncError(
                detail,
                status=code,
                quota_exceeded=bool(body.get("quota_exceeded") or code == 429),
                storage_full=bool(body.get("storage_full") or code == 507),
            ) from e
        except urllib.error.URLError as e:
            last_err = CloudSyncError(bt("cloud_err_network", err=str(e.reason)))
            if attempt < 2:
                time.sleep(0.8 * (attempt + 1))
                continue
            raise last_err from e
        except TimeoutError as e:
            last_err = CloudSyncError(bt("cloud_err_network", err="timeout"))
            if attempt < 2:
                time.sleep(0.8 * (attempt + 1))
                continue
            raise last_err from e
    assert last_err is not None
    raise last_err


def _get_meta_int(key: str) -> int:
    try:
        raw = db.get_db_meta(key)
        return max(0, int(raw)) if raw is not None else 0
    except Exception:
        return 0


def _get_meta_msg_id_list(key: str) -> List[int]:
    try:
        raw = db.get_db_meta(key) or ""
        out: List[int] = []
        for part in str(raw).split(","):
            part = part.strip()
            if part.isdigit():
                val = int(part)
                if val > 0:
                    out.append(val)
        return sorted(set(out))
    except Exception:
        return []


def _remove_meta_msg_ids(key: str, handled: List[int]) -> None:
    db.remove_meta_msg_ids(key, handled)


class CloudSyncManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._state: Dict[str, Any] = {
            "running": False,
            "auto": False,
            "phase": "idle",
            "done": 0,
            "total": 0,
            "percent": 0,
            "items_done": 0,
            "items_total": 0,
            "thumbs_done": 0,
            "thumbs_total": 0,
            "paused_quota": False,
            "storage_full": False,
            "error": "",
            "message": "",
            "last_item_id": 0,
            "last_thumb_id": 0,
            "last_sync_ts": 0,
        }

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            snap = dict(self._state)
        snap["last_item_id"] = _get_meta_int(META_LAST_ITEM_ID)
        snap["last_thumb_id"] = _get_meta_int(META_LAST_THUMB_ID)
        snap["last_sync_ts"] = _get_meta_int(META_LAST_SYNC_TS)
        return snap

    def reset_cursor(self) -> None:
        db.set_db_meta(META_LAST_ITEM_ID, "0")
        db.set_db_meta(META_LAST_THUMB_ID, "0")
        with self._lock:
            self._state["paused_quota"] = False
            self._state["storage_full"] = False
            self._state["error"] = ""
            self._state["message"] = ""
            self._state["done"] = 0
            self._state["percent"] = 0

    def stop_sync(self) -> bool:
        self._stop_event.set()
        with self._lock:
            return bool(self._state["running"])

    def _update(self, **kwargs: Any) -> None:
        with self._lock:
            self._state.update(kwargs)
            total = int(self._state.get("total") or 0)
            done = int(self._state.get("done") or 0)
            if total > 0:
                self._state["percent"] = min(100, int(round((done / total) * 100)))
            else:
                self._state["percent"] = 0

    def start_sync(
        self,
        *,
        auto: bool = False,
        http_fn: Optional[Callable[..., Dict[str, Any]]] = None,
    ) -> Tuple[bool, str]:
        cfg = load_config()
        raw_url = (cfg.get("cloud_url") or "").strip()
        token = (cfg.get("cloud_sync_token") or "").strip()
        if not raw_url or not token:
            return False, bt("cloud_err_not_configured")
        try:
            base_url = validate_cloud_url(raw_url)
        except ValueError as e:
            return False, str(e)

        with self._lock:
            if self._state["running"]:
                return False, bt("cloud_sync_already_running")
            self._stop_event.clear()
            self._state.update(
                running=True,
                auto=auto,
                phase="checking",
                done=0,
                total=0,
                percent=0,
                items_done=0,
                items_total=0,
                thumbs_done=0,
                thumbs_total=0,
                paused_quota=False,
                storage_full=False,
                error="",
                message=bt("cloud_sync_checking"),
            )

        t = threading.Thread(
            target=self._run_worker,
            args=(base_url, token, http_fn or _http_json),
            name="cloud-sync",
            daemon=True,
        )
        self._thread = t
        t.start()
        return True, bt("cloud_sync_started")

    def maybe_start_auto_sync(self) -> None:
        cfg = load_config()
        if not cfg.get("cloud_auto_sync"):
            return
        if not (cfg.get("cloud_url") or "").strip() or not (cfg.get("cloud_sync_token") or "").strip():
            return
        self.start_sync(auto=True)

    def _run_worker(
        self,
        base_url: str,
        token: str,
        http_fn: Callable[..., Dict[str, Any]],
    ) -> None:
        items_done = 0
        thumbs_done = 0
        items_total = 0
        thumbs_total = 0
        try:
            cloud_state = http_fn(f"{base_url}/api/sync/state", token, "GET", None)
            cloud_max_item = int(cloud_state.get("max_item_id") or 0)
            cloud_max_thumb = int(cloud_state.get("max_thumb_id") or 0)
            cloud_item_count = int(cloud_state.get("item_count") or 0)
            has_thumb_count = "thumb_count" in cloud_state
            cloud_thumb_count = int(cloud_state.get("thumb_count") or 0)

            last_item_id = _get_meta_int(META_LAST_ITEM_ID)
            last_thumb_id = _get_meta_int(META_LAST_THUMB_ID)

            # If cloud DB or THUMBS_DB is empty or behind local cursor, reset cursor safely
            # (server upserts strictly by msg_id, so phone uploads in D1 are never overwritten).
            if cloud_item_count == 0:
                last_item_id = 0
                last_thumb_id = 0
                db.set_db_meta(META_LAST_ITEM_ID, "0")
                db.set_db_meta(META_LAST_THUMB_ID, "0")
            else:
                if last_item_id > cloud_max_item:
                    last_item_id = 0
                    db.set_db_meta(META_LAST_ITEM_ID, "0")
                if (has_thumb_count and cloud_thumb_count == 0 and last_thumb_id > 0) or (
                    last_item_id == 0 and last_thumb_id > cloud_max_thumb
                ):
                    last_thumb_id = 0
                    db.set_db_meta(META_LAST_THUMB_ID, "0")

            dirty_msg_ids = _get_meta_msg_id_list(META_DIRTY_MSG_IDS)
            deleted_msg_ids = _get_meta_msg_id_list(META_DELETED_MSG_IDS)

            with db.get_conn() as conn:
                msg_by_id = {
                    int(r[0]): int(r[1])
                    for r in conn.execute("SELECT id, msg_id FROM items").fetchall()
                    if r[1]
                }
                live_ids = {
                    int(r[0])
                    for r in conn.execute(
                        "SELECT DISTINCT live_video_id FROM items WHERE live_video_id IS NOT NULL"
                    ).fetchall()
                }
                topics = [
                    dict(r)
                    for r in conn.execute(
                        "SELECT topic_id, title, kind, year, month, created_at FROM topics ORDER BY topic_id ASC"
                    ).fetchall()
                ]
                pending_items_rows = conn.execute(
                    """SELECT id, msg_id, topic_id, filename, media_type, mime_type, file_size,
                              sha256, width, height, taken_at, is_screenshot, is_favorite,
                              tags, thumb_path, duration, camera, gps_lat, gps_lon,
                              bot_file_id, thumb_file_id, ocr_text, dhash, live_video_id,
                              uploaded_at, deleted_at
                       FROM items
                       WHERE id > ?
                       ORDER BY id ASC""",
                    (last_item_id,),
                ).fetchall()
                seen_new_msgs = {int(r["msg_id"]) for r in pending_items_rows if r["msg_id"]}
                extra_dirty_msgs = [m for m in dirty_msg_ids if m not in seen_new_msgs]
                dirty_items_rows: List[Any] = []
                for idx in range(0, len(extra_dirty_msgs), 500):
                    chunk_m = extra_dirty_msgs[idx : idx + 500]
                    ph = ",".join("?" for _ in chunk_m)
                    dirty_items_rows.extend(
                        conn.execute(
                            f"""SELECT id, msg_id, topic_id, filename, media_type, mime_type, file_size,
                                       sha256, width, height, taken_at, is_screenshot, is_favorite,
                                       tags, thumb_path, duration, camera, gps_lat, gps_lon,
                                       bot_file_id, thumb_file_id, ocr_text, dhash, live_video_id,
                                       uploaded_at, deleted_at
                                FROM items
                                WHERE msg_id IN ({ph})
                                ORDER BY id ASC""",
                            chunk_m,
                        ).fetchall()
                    )
                pending_thumbs_rows = conn.execute(
                    """SELECT id, msg_id, thumb_path
                       FROM items
                       WHERE id > ? AND thumb_path IS NOT NULL AND thumb_path != ''
                       ORDER BY id ASC""",
                    (last_thumb_id,),
                ).fetchall()
                albums = [
                    dict(r)
                    for r in conn.execute("SELECT id, name, created_at FROM albums ORDER BY id ASC").fetchall()
                ]
                album_name_by_id = {int(a["id"]): str(a["name"]) for a in albums}
                album_items = [
                    {
                        "album_id": int(r[0]),
                        "album_name": album_name_by_id.get(int(r[0]), ""),
                        "item_id": int(r[1]),
                        "item_msg_id": msg_by_id.get(int(r[1]), 0),
                        "added_at": r[2],
                    }
                    for r in conn.execute(
                        "SELECT album_id, item_id, added_at FROM album_items ORDER BY album_id ASC, item_id ASC"
                    ).fetchall()
                ]

            items_total = len(pending_items_rows)
            thumbs_total = len(pending_thumbs_rows)
            total_work = items_total + thumbs_total

            self._update(
                total=total_work,
                items_total=items_total,
                thumbs_total=thumbs_total,
                done=0,
            )

            # 0) Propagate permanently deleted items (by msg_id)
            if deleted_msg_ids and not self._stop_event.is_set():
                for i in range(0, len(deleted_msg_ids), ITEMS_BATCH_SIZE):
                    if self._stop_event.is_set():
                        break
                    del_chunk = deleted_msg_ids[i : i + ITEMS_BATCH_SIZE]
                    http_fn(
                        f"{base_url}/api/sync/delete-items",
                        token,
                        "POST",
                        {"msg_ids": del_chunk},
                    )
                    _remove_meta_msg_ids(META_DELETED_MSG_IDS, del_chunk)

            # 1) Topics
            if topics and not self._stop_event.is_set():
                self._update(phase="topics", message=bt("cloud_sync_topics"))
                for i in range(0, len(topics), TOPICS_BATCH_SIZE):
                    if self._stop_event.is_set():
                        break
                    http_fn(
                        f"{base_url}/api/sync/topics",
                        token,
                        "POST",
                        {"topics": topics[i : i + TOPICS_BATCH_SIZE]},
                    )

            # Maps desktop item.id -> authoritative cloud item.id (returned by msg_id upsert)
            cloud_id_map: Dict[int, int] = {}

            def _serialize_item(r: Any) -> Dict[str, Any]:
                d = dict(r)
                iid = int(d["id"])
                d["is_live_video"] = 1 if iid in live_ids else 0
                d["has_thumb"] = bool(d.get("thumb_path"))
                live_vid = d.get("live_video_id")
                d["live_video_msg_id"] = msg_by_id.get(int(live_vid), 0) if live_vid is not None else 0
                return d

            # 2) New items
            if pending_items_rows and not self._stop_event.is_set():
                self._update(phase="items", message=bt("cloud_sync_items", done=0, total=items_total))
                for i in range(0, items_total, ITEMS_BATCH_SIZE):
                    if self._stop_event.is_set():
                        break
                    chunk = pending_items_rows[i : i + ITEMS_BATCH_SIZE]
                    payload_items: List[Dict[str, Any]] = []
                    chunk_max_id = last_item_id
                    chunk_msg_ids: List[int] = []
                    for r in chunk:
                        d = _serialize_item(r)
                        iid = int(d["id"])
                        if iid > chunk_max_id:
                            chunk_max_id = iid
                        if d.get("msg_id"):
                            chunk_msg_ids.append(int(d["msg_id"]))
                        payload_items.append(d)
                    resp = http_fn(
                        f"{base_url}/api/sync/items",
                        token,
                        "POST",
                        {"items": payload_items},
                    )
                    if isinstance(resp, dict) and isinstance(resp.get("id_map"), dict):
                        for k, v in resp["id_map"].items():
                            try:
                                cloud_id_map[int(k)] = int(v)
                            except Exception:
                                pass
                    last_item_id = chunk_max_id
                    db.set_db_meta(META_LAST_ITEM_ID, str(last_item_id))
                    if chunk_msg_ids:
                        _remove_meta_msg_ids(META_DIRTY_MSG_IDS, chunk_msg_ids)
                    items_done += len(chunk)
                    self._update(
                        items_done=items_done,
                        done=items_done + thumbs_done,
                        message=bt("cloud_sync_items", done=items_done, total=items_total),
                    )

            # 2b) Dirty modified items (favorite, tags, trash/restore)
            if dirty_items_rows and not self._stop_event.is_set():
                for i in range(0, len(dirty_items_rows), ITEMS_BATCH_SIZE):
                    if self._stop_event.is_set():
                        break
                    chunk = dirty_items_rows[i : i + ITEMS_BATCH_SIZE]
                    payload_dirty = [_serialize_item(r) for r in chunk]
                    dirty_msgs_chunk = [int(d["msg_id"]) for d in payload_dirty if d.get("msg_id")]
                    http_fn(
                        f"{base_url}/api/sync/items",
                        token,
                        "POST",
                        {"items": payload_dirty},
                    )
                    _remove_meta_msg_ids(META_DIRTY_MSG_IDS, dirty_msgs_chunk)

            # 3) Albums (only when not stopped and items finished)
            if (albums or album_items) and not self._stop_event.is_set():
                self._update(phase="albums", message=bt("cloud_sync_albums"))
                http_fn(
                    f"{base_url}/api/sync/albums",
                    token,
                    "POST",
                    {"albums": albums, "album_items": album_items[:ALBUMS_BATCH_SIZE]},
                )
                for i in range(ALBUMS_BATCH_SIZE, len(album_items), ALBUMS_BATCH_SIZE):
                    if self._stop_event.is_set():
                        break
                    http_fn(
                        f"{base_url}/api/sync/albums",
                        token,
                        "POST",
                        {"albums": [], "album_items": album_items[i : i + ALBUMS_BATCH_SIZE]},
                    )

            # 4) Compressed 400px thumbnails
            storage_full = False
            if pending_thumbs_rows and not self._stop_event.is_set():
                self._update(phase="thumbs", message=bt("cloud_sync_thumbs", done=0, total=thumbs_total))
                batch: List[Dict[str, Any]] = []
                batch_max_id = last_thumb_id

                def flush_thumbs(b_list: List[Dict[str, Any]], max_id_val: int) -> None:
                    nonlocal thumbs_done, last_thumb_id
                    if not b_list:
                        return
                    http_fn(
                        f"{base_url}/api/sync/thumbs",
                        token,
                        "POST",
                        {"thumbs": b_list},
                    )
                    last_thumb_id = max_id_val
                    db.set_db_meta(META_LAST_THUMB_ID, str(last_thumb_id))
                    thumbs_done += len(b_list)
                    self._update(
                        thumbs_done=thumbs_done,
                        done=items_done + thumbs_done,
                        message=bt("cloud_sync_thumbs", done=thumbs_done, total=thumbs_total),
                    )

                for r in pending_thumbs_rows:
                    if self._stop_event.is_set():
                        break
                    iid = int(r[0])
                    msg_id_val = int(r[1] or 0)
                    cloud_iid = cloud_id_map.get(iid, iid)
                    t_name = Path(str(r[2])).name
                    t_path = THUMBS_DIR / t_name
                    if not t_path.is_file():
                        batch_max_id = max(batch_max_id, iid)
                        thumbs_done += 1
                        self._update(
                            thumbs_done=thumbs_done,
                            done=items_done + thumbs_done,
                            message=bt("cloud_sync_thumbs", done=thumbs_done, total=thumbs_total),
                        )
                        continue
                    try:
                        raw_jpg = compress_thumb_bytes(t_path)
                    except Exception:
                        batch_max_id = max(batch_max_id, iid)
                        thumbs_done += 1
                        self._update(
                            thumbs_done=thumbs_done,
                            done=items_done + thumbs_done,
                            message=bt("cloud_sync_thumbs", done=thumbs_done, total=thumbs_total),
                        )
                        continue
                    entry: Dict[str, Any] = {
                        "id": cloud_iid,
                        "data_b64": base64.b64encode(raw_jpg).decode("ascii"),
                    }
                    if msg_id_val > 0:
                        entry["msg_id"] = msg_id_val
                    batch.append(entry)
                    batch_max_id = max(batch_max_id, iid)
                    if len(batch) >= THUMBS_BATCH_SIZE:
                        try:
                            flush_thumbs(batch, batch_max_id)
                        except CloudSyncError as e:
                            if e.storage_full:
                                storage_full = True
                                self._update(storage_full=True)
                                batch = []
                                break
                            raise
                        batch = []

                if batch and not self._stop_event.is_set() and not storage_full:
                    try:
                        flush_thumbs(batch, batch_max_id)
                    except CloudSyncError as e:
                        if e.storage_full:
                            storage_full = True
                            self._update(storage_full=True)
                        else:
                            raise
                elif not self._stop_event.is_set() and not storage_full and batch_max_id > last_thumb_id:
                    # Advance cursor past missing/corrupt local thumbs so we don't re-scan them forever
                    last_thumb_id = batch_max_id
                    db.set_db_meta(META_LAST_THUMB_ID, str(last_thumb_id))

            # 5) Finalize on cloud (live video flags + cache clear)
            if not self._stop_event.is_set():
                self._update(phase="finalize", message=bt("cloud_sync_finalize"))
                http_fn(f"{base_url}/api/sync/finalize", token, "POST", {})
                now_ts = int(time.time())
                db.set_db_meta(META_LAST_SYNC_TS, str(now_ts))
                if storage_full:
                    msg = bt("cloud_sync_done_storage_full", done=items_done + thumbs_done, total=total_work)
                elif total_work == 0:
                    msg = bt("cloud_sync_up_to_date")
                else:
                    msg = bt("cloud_sync_done", items=items_done, thumbs=thumbs_done)
                self._update(
                    phase="done",
                    percent=100,
                    done=total_work if total_work > 0 else 0,
                    storage_full=storage_full,
                    message=msg,
                )
            else:
                self._update(
                    phase="stopped",
                    message=bt("cloud_sync_stopped", done=items_done + thumbs_done, total=total_work),
                )
        except CloudSyncError as e:
            if e.quota_exceeded:
                total_w = items_total + thumbs_total
                self._update(
                    phase="paused_quota",
                    paused_quota=True,
                    error="",
                    message=bt("cloud_sync_quota", done=items_done + thumbs_done, total=total_w),
                )
            else:
                self._update(
                    phase="error",
                    error=str(e),
                    message=str(e),
                )
        except Exception as e:
            self._update(
                phase="error",
                error=str(e),
                message=str(e),
            )
        finally:
            self._update(running=False)


cloud_sync_manager = CloudSyncManager()
