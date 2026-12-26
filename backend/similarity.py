from __future__ import annotations

import asyncio
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image

from . import db
from .config import THUMBS_DIR

_RGB_MEM_CACHE: Dict[Tuple[str, int], Optional[List[int]]] = {}
_RGB_MEM_CACHE_LOCK = threading.Lock()
_RGB_MEM_CACHE_MAX = 40000


def _image_flat_data(im: Image.Image) -> List[Any]:
    if hasattr(im, "get_flattened_data"):
        return list(im.get_flattened_data())
    return list(im.getdata())


def compute_dhash(img_path: Path, hash_size: int = 8) -> Optional[str]:
    """Computes a fast 64-bit difference hash (dHash) on a thumbnail."""
    try:
        with Image.open(img_path) as im:
            gray = im.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.BILINEAR)
            pixels = _image_flat_data(gray)
        bits = 0
        for row in range(hash_size):
            offset = row * (hash_size + 1)
            for col in range(hash_size):
                bits = (bits << 1) | (1 if pixels[offset + col] > pixels[offset + col + 1] else 0)
        return f"{bits:016x}"
    except Exception:
        return None


def _hamming(hex1: str, hex2: str) -> int:
    try:
        return bin(int(hex1, 16) ^ int(hex2, 16)).count("1")
    except Exception:
        return 64


def ensure_dhashes_sync(limit_missing: int = 4000) -> int:
    computed = 0
    with db.get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, thumb_path FROM items
            WHERE deleted_at IS NULL AND media_type = 'photo' AND thumb_path IS NOT NULL AND dhash IS NULL
            ORDER BY taken_at DESC
            """
        ).fetchall()
    updates = []
    for r in rows:
        if computed >= limit_missing:
            break
        safe_name = Path(str(r["thumb_path"])).name
        if not safe_name or safe_name != str(r["thumb_path"]):
            continue
        tp = THUMBS_DIR / safe_name
        if tp.exists():
            dh = compute_dhash(tp)
            if dh:
                updates.append((dh, int(r["id"])))
                computed += 1
    if updates:
        with db.get_conn() as conn:
            conn.executemany("UPDATE items SET dhash = ? WHERE id = ?", updates)
    return computed


def _parse_ts(iso_str: str) -> Optional[float]:
    if not iso_str:
        return None
    try:
        return datetime.fromisoformat(iso_str[:19]).timestamp()
    except Exception:
        return None


def _get_rgb_vec(img_path: Path) -> Optional[List[int]]:
    try:
        st = img_path.stat()
    except OSError:
        return None
    key = (img_path.name, int(st.st_mtime))
    with _RGB_MEM_CACHE_LOCK:
        if key in _RGB_MEM_CACHE:
            return _RGB_MEM_CACHE[key]
    try:
        with Image.open(img_path) as im:
            # 2x2 coarse RGB palette: tolerant to handheld shifts, strict on color mismatches
            small = im.convert("RGB").resize((2, 2), Image.Resampling.BILINEAR)
            vec = [c for px in _image_flat_data(small) for c in px]
    except Exception:
        vec = None
    with _RGB_MEM_CACHE_LOCK:
        if len(_RGB_MEM_CACHE) >= _RGB_MEM_CACHE_MAX:
            _RGB_MEM_CACHE.clear()
        _RGB_MEM_CACHE[key] = vec
    return vec


def _rgb_mad(v1: Optional[List[int]], v2: Optional[List[int]]) -> Optional[float]:
    if not v1 or not v2 or len(v1) != len(v2):
        return None
    return sum(abs(a - b) for a, b in zip(v1, v2)) / len(v1)


SIMILAR_PRESETS = {
    "strict": {"max_hamming": 5, "max_rgb_mad": 26.0, "window_sec": 900},
    "normal": {"max_hamming": 9, "max_rgb_mad": 42.0, "window_sec": 900},
    "wide": {"max_hamming": 12, "max_rgb_mad": 52.0, "window_sec": 1800},
}


def find_similar_groups_sync(
    mode: str = "normal",
    include_screenshots: bool = False,
    max_groups: int = 80,
) -> Dict[str, Any]:
    """Groups visually similar bursts/duplicates using dHash + time proximity + coarse 2x2 RGB check."""
    preset = SIMILAR_PRESETS.get(mode, SIMILAR_PRESETS["normal"])
    max_hamming = int(preset["max_hamming"])
    max_rgb_mad = float(preset["max_rgb_mad"])
    window_sec = int(preset["window_sec"])

    ensure_dhashes_sync(limit_missing=6000)
    scr_clause = "" if include_screenshots else "AND i.is_screenshot = 0"
    with db.get_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT
                i.id, i.msg_id, i.topic_id, i.filename, i.media_type, i.mime_type,
                i.file_size, i.sha256, i.width, i.height, i.taken_at,
                i.is_screenshot, i.is_favorite, i.tags, i.thumb_path, i.hd_thumb_path,
                i.duration, i.camera, i.gps_lat, i.gps_lon, i.bot_file_id,
                i.thumb_file_id, i.dhash, i.live_video_id, i.uploaded_at,
                t.title AS topic_title
            FROM items i
            LEFT JOIN topics t ON t.topic_id = i.topic_id
            WHERE i.deleted_at IS NULL
              AND i.media_type = 'photo'
              AND i.dhash IS NOT NULL
              {scr_clause}
              AND i.id NOT IN (SELECT live_video_id FROM items WHERE live_video_id IS NOT NULL AND deleted_at IS NULL)
              AND i.id NOT IN (SELECT item_id FROM similar_ignored)
            ORDER BY i.taken_at DESC
            """
        ).fetchall()

    items: List[Dict[str, Any]] = [dict(r) for r in rows]

    ts_list = [_parse_ts(it["taken_at"]) for it in items]
    visited = set()
    groups: List[Dict[str, Any]] = []
    has_more = False

    for i, base in enumerate(items):
        if base["id"] in visited:
            continue
        group = [base]
        base_ts = ts_list[i]
        base_rgb: Optional[List[int]] = None

        for j in range(i + 1, min(len(items), i + 21)):
            cand = items[j]
            if cand["id"] in visited:
                continue
            dist = _hamming(base["dhash"], cand["dhash"])
            if dist > max_hamming:
                continue

            cand_ts = ts_list[j]
            if dist > 1 and base_ts is not None and cand_ts is not None:
                if abs(base_ts - cand_ts) > window_sec:
                    continue

            def _safe_thumb(tp: Optional[str]) -> Optional[Path]:
                if not tp:
                    return None
                s = str(tp)
                safe = Path(s).name
                return (THUMBS_DIR / safe) if safe and safe == s else None

            if base_rgb is None:
                bp = _safe_thumb(base.get("thumb_path"))
                if bp is not None:
                    base_rgb = _get_rgb_vec(bp)
            cp = _safe_thumb(cand.get("thumb_path"))
            cand_rgb = _get_rgb_vec(cp) if cp is not None else None
            rgb_diff = _rgb_mad(base_rgb, cand_rgb)
            if rgb_diff is not None and rgb_diff > max_rgb_mad:
                continue

            group.append(cand)

        if len(group) >= 2:
            if len(groups) >= max_groups:
                has_more = True
                break
            for g in group:
                visited.add(g["id"])
            groups.append({
                "date": base["taken_at"],
                "count": len(group),
                "items": group,
            })

    return {"groups": groups, "count": len(groups), "has_more": has_more}


async def find_similar_groups(mode: str = "normal", include_screenshots: bool = False) -> Dict[str, Any]:
    return await asyncio.to_thread(find_similar_groups_sync, mode, include_screenshots)
