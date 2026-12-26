from __future__ import annotations

import hashlib
import io
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from PIL import ExifTags, Image, ImageOps

# Allow high-resolution panoramas (~200-300 MP) without DecompressionBombError
Image.MAX_IMAGE_PIXELS = 300_000_000

from .config import SUPPORTED_VIDEO_EXTS, THUMBS_DIR, ensure_directories

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
    HEIF_AVAILABLE = True
except Exception:
    HEIF_AVAILABLE = False

try:
    import imageio_ffmpeg
except Exception:
    imageio_ffmpeg = None  # type: ignore[assignment]

MONTH_NAMES_RU = {
    1: "Январь",
    2: "Февраль",
    3: "Март",
    4: "Апрель",
    5: "Май",
    6: "Июнь",
    7: "Июль",
    8: "Август",
    9: "Сентябрь",
    10: "Октябрь",
    11: "Ноябрь",
    12: "Декабрь",
}

MONTH_NAMES_EN = {
    1: "January",
    2: "February",
    3: "March",
    4: "April",
    5: "May",
    6: "June",
    7: "July",
    8: "August",
    9: "September",
    10: "October",
    11: "November",
    12: "December",
}

RAW_IMAGE_EXTS = {".dng", ".raw", ".arw", ".cr2", ".cr3", ".nef", ".orf", ".rw2", ".pef", ".srw", ".raf"}
LOCAL_THUMB_MAX_DIM = 1024
LOCAL_THUMB_QUALITY = 82
TG_THUMB_MAX_DIM = 320
TG_THUMB_MAX_BYTES = 190 * 1024  # 190 KB (< Telegram 200 KB limit)

_EXIF_SUBIFD = 0x8769
_GPS_SUBIFD = 0x8825


def _subprocess_no_window_kwargs() -> Dict[str, Any]:
    if sys.platform == "win32" and hasattr(subprocess, "CREATE_NO_WINDOW"):
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def get_ffmpeg_exe() -> Optional[str]:
    if imageio_ffmpeg is not None:
        try:
            exe = imageio_ffmpeg.get_ffmpeg_exe()
            if exe and Path(exe).exists():
                return exe
        except Exception:
            pass
    return shutil.which("ffmpeg")


def compute_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def format_month_topic_title(dt: datetime, lang: Optional[str] = None) -> str:
    from .i18n import get_lang

    names = MONTH_NAMES_EN if get_lang(lang) == "en" else MONTH_NAMES_RU
    return f"{dt.year} — {names[dt.month]}"


def _is_valid_taken_dt(dt: Optional[datetime]) -> bool:
    if dt is None:
        return False
    max_year = datetime.now().year + 1
    return 1970 <= dt.year <= max_year


def _clean_gps(lat: Optional[float], lon: Optional[float]) -> Tuple[Optional[float], Optional[float]]:
    if lat is None or lon is None:
        return None, None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None, None
    if abs(lat) < 1e-6 and abs(lon) < 1e-6:
        return None, None
    return round(lat, 6), round(lon, 6)


def _unique_tmp_jpg(dst_path: Path) -> Path:
    return dst_path.with_name(f".{dst_path.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp.jpg")


def _safe_float(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    try:
        f = float(val)
        return f if f == f else None
    except (ValueError, TypeError):
        return None


def _clean_exif_str(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, bytes):
        try:
            val = val.decode("utf-8", errors="ignore")
        except Exception:
            return ""
    return str(val).replace("\x00", "").strip()


def _dms_to_decimal(dms: Any, ref: Any) -> Optional[float]:
    try:
        if not dms or len(dms) < 3:
            return None
        d = float(dms[0])
        m = float(dms[1])
        s = float(dms[2])
        val = d + (m / 60.0) + (s / 3600.0)
        ref_str = _clean_exif_str(ref).upper()
        if ref_str in ("S", "W"):
            val = -abs(val)
        if not (-180.0 <= val <= 180.0):
            return None
        return round(val, 6)
    except Exception:
        return None


def _parse_pil_exif(
    file_path: Path,
) -> Tuple[
    Optional[datetime],
    Optional[str],
    Optional[int],
    Optional[int],
    Optional[float],
    Optional[float],
]:
    """Cross-platform photo metadata via Pillow (+ pillow-heif), including EXIF & GPS SubIFDs."""
    taken_dt: Optional[datetime] = None
    camera_str: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    gps_lat: Optional[float] = None
    gps_lon: Optional[float] = None

    try:
        with Image.open(file_path) as img:
            width, height = img.size
            exif = img.getexif()
            if exif:
                orientation = exif.get(274)  # EXIF Orientation tag 0x0112
                if orientation in (5, 6, 7, 8) and width and height:
                    width, height = height, width

                make = _clean_exif_str(exif.get(271))   # Make
                model = _clean_exif_str(exif.get(272))  # Model
                if make and model and not model.lower().startswith(make.lower()):
                    camera_str = f"{make} {model}"
                else:
                    camera_str = model or make or None

                # EXIF SubIFD 0x8769 holds DateTimeOriginal (0x9003) & DateTimeDigitized (0x9004)
                exif_ifd: Dict[int, Any] = {}
                try:
                    raw_sub = exif.get_ifd(_EXIF_SUBIFD)
                    if isinstance(raw_sub, dict):
                        exif_ifd = raw_sub
                except Exception:
                    pass

                raw_date = (
                    exif_ifd.get(0x9003)       # DateTimeOriginal
                    or exif_ifd.get(0x9004)    # DateTimeDigitized
                    or exif.get(36867)
                    or exif.get(36868)
                    or exif.get(306)           # DateTime
                )
                date_str = _clean_exif_str(raw_date)
                if date_str:
                    m = re.match(r"(\d{4}):(\d{2}):(\d{2})\s+(\d{2}):(\d{2}):(\d{2})", date_str)
                    if m:
                        try:
                            cand_dt = datetime(
                                int(m.group(1)),
                                int(m.group(2)),
                                int(m.group(3)),
                                int(m.group(4)),
                                int(m.group(5)),
                                int(m.group(6)),
                            )
                            if _is_valid_taken_dt(cand_dt):
                                taken_dt = cand_dt
                        except ValueError:
                            pass

                # GPS SubIFD 0x8825
                try:
                    gps_ifd = exif.get_ifd(_GPS_SUBIFD)
                    if isinstance(gps_ifd, dict) and gps_ifd:
                        lat = _dms_to_decimal(gps_ifd.get(2), gps_ifd.get(1))
                        lon = _dms_to_decimal(gps_ifd.get(4), gps_ifd.get(3))
                        if lat is not None and lon is not None and (abs(lat) > 1e-6 or abs(lon) > 1e-6):
                            gps_lat, gps_lon = lat, lon
                except Exception:
                    pass
    except Exception:
        pass

    return taken_dt, camera_str, width, height, gps_lat, gps_lon


def _parse_iso6709(val: str) -> Tuple[Optional[float], Optional[float]]:
    m = re.match(r"^\s*([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)", val or "")
    if not m:
        return None, None
    lat = _safe_float(m.group(1))
    lon = _safe_float(m.group(2))
    if lat is None or lon is None:
        return None, None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None, None
    if abs(lat) < 1e-6 and abs(lon) < 1e-6:
        return None, None
    return round(lat, 6), round(lon, 6)


def _parse_video_datetime(raw: str, is_apple_local: bool = False) -> Optional[datetime]:
    s = (raw or "").strip()
    if not s:
        return None
    # Normalize trailing Z or +HHMM offset
    norm = s.replace("Z", "+00:00")
    m_tz = re.match(r"^(\d{4}-\d{2}-\d{2}[T\s]\d{2}:\d{2}:\d{2})(?:\.\d+)?([+-]\d{2}:?\d{2})?$", norm)
    if not m_tz:
        m_simple = re.match(r"^(\d{4}-\d{2}-\d{2})[T\s](\d{2}:\d{2}:\d{2})", norm)
        if m_simple:
            try:
                dt = datetime.strptime(f"{m_simple.group(1)} {m_simple.group(2)}", "%Y-%m-%d %H:%M:%S")
                return dt if _is_valid_taken_dt(dt) else None
            except ValueError:
                return None
        return None

    base_part = m_tz.group(1).replace("T", " ")
    tz_part = m_tz.group(2)

    if is_apple_local:
        # com.apple.quicktime.creationdate already carries the camera's local wall-clock time
        try:
            dt = datetime.strptime(base_part, "%Y-%m-%d %H:%M:%S")
            return dt if _is_valid_taken_dt(dt) else None
        except ValueError:
            return None

    try:
        dt = datetime.strptime(base_part, "%Y-%m-%d %H:%M:%S")
        if tz_part:
            if ":" not in tz_part and len(tz_part) == 5:
                tz_part = tz_part[:3] + ":" + tz_part[3:]
            aware = datetime.fromisoformat(f"{base_part.replace(' ', 'T')}{tz_part}")
            dt = aware.astimezone().replace(tzinfo=None)
        return dt if _is_valid_taken_dt(dt) else None
    except Exception:
        return None


def _parse_ffmpeg_video_meta(file_path: Path) -> Dict[str, Any]:
    """Cross-platform video metadata parser via `ffmpeg -i` (reads stderr, UTF-8 safe)."""
    res: Dict[str, Any] = {
        "taken_at": None,
        "width": None,
        "height": None,
        "duration": None,
        "camera": None,
        "gps_lat": None,
        "gps_lon": None,
    }
    ffmpeg = get_ffmpeg_exe()
    if not ffmpeg:
        return res

    try:
        proc = subprocess.run(
            [ffmpeg, "-hide_banner", "-i", str(file_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            **_subprocess_no_window_kwargs(),
        )
        # Note: `ffmpeg -i <file>` intentionally exits with returncode=1 (no output specified)
        stderr = proc.stderr or ""
    except Exception:
        return res

    # Duration: HH:MM:SS.xx
    m_dur = re.search(r"Duration:\s*(\d{2,}):(\d{2}):(\d{2}(?:\.\d+)?)", stderr)
    if m_dur:
        try:
            res["duration"] = round(
                int(m_dur.group(1)) * 3600 + int(m_dur.group(2)) * 60 + float(m_dur.group(3)),
                2,
            )
        except ValueError:
            pass

    # Video stream dimensions
    m_dim = re.search(r"Stream\s+#\d+:\d+.*?Video:.*?,\s*(\d{2,5})x(\d{2,5})(?:[\s,\[]|$)", stderr)
    if m_dim:
        w = int(m_dim.group(1))
        h = int(m_dim.group(2))
        rot: Optional[float] = None
        m_rot = re.search(r"displaymatrix:\s*rotation\s+of\s+(-?\d+(?:\.\d+)?)\s*degrees", stderr, re.IGNORECASE)
        if m_rot:
            rot = _safe_float(m_rot.group(1))
        else:
            m_rot2 = re.search(r"^\s*rotate\s*:\s*(-?\d+(?:\.\d+)?)\s*$", stderr, re.MULTILINE)
            if m_rot2:
                rot = _safe_float(m_rot2.group(1))
        if rot is not None and abs(round(rot)) % 180 == 90:
            w, h = h, w
        res["width"] = w
        res["height"] = h

    # Creation date: prefer Apple QuickTime local creationdate, then creation_time (UTC -> local)
    m_apple_dt = re.search(r"com\.apple\.quicktime\.creationdate\s*:\s*([^\r\n]+)", stderr, re.IGNORECASE)
    if m_apple_dt:
        res["taken_at"] = _parse_video_datetime(m_apple_dt.group(1), is_apple_local=True)
    if res["taken_at"] is None:
        m_ct = re.search(r"creation_time\s*:\s*([^\r\n]+)", stderr, re.IGNORECASE)
        if m_ct:
            res["taken_at"] = _parse_video_datetime(m_ct.group(1), is_apple_local=False)

    # Apple GPS (ISO 6709)
    m_gps = re.search(r"com\.apple\.quicktime\.location\.ISO6709\s*:\s*([^\r\n]+)", stderr, re.IGNORECASE)
    if not m_gps:
        m_gps = re.search(r"^\s*location\s*:\s*([+-]\d[^\r\n]+)", stderr, re.MULTILINE | re.IGNORECASE)
    if m_gps:
        lat, lon = _parse_iso6709(m_gps.group(1))
        res["gps_lat"] = lat
        res["gps_lon"] = lon

    # Camera make/model
    m_make = re.search(r"com\.apple\.quicktime\.make\s*:\s*([^\r\n]+)", stderr, re.IGNORECASE)
    m_model = re.search(r"com\.apple\.quicktime\.model\s*:\s*([^\r\n]+)", stderr, re.IGNORECASE)
    make = m_make.group(1).strip() if m_make else ""
    model = m_model.group(1).strip() if m_model else ""
    if make and model and not model.lower().startswith(make.lower()):
        res["camera"] = f"{make} {model}"
    elif model or make:
        res["camera"] = model or make

    return res


def _run_mdls(file_path: Path) -> Dict[str, str]:
    """macOS-only Spotlight fallback (primarily for kMDItemIsScreenCapture & camera RAW)."""
    if sys.platform != "darwin":
        return {}
    fields = [
        "kMDItemContentCreationDate",
        "kMDItemAcquisitionMake",
        "kMDItemAcquisitionModel",
        "kMDItemPixelWidth",
        "kMDItemPixelHeight",
        "kMDItemIsScreenCapture",
        "kMDItemDurationSeconds",
        "kMDItemLatitude",
        "kMDItemLongitude",
    ]
    cmd = ["mdls"]
    for field in fields:
        cmd.extend(["-name", field])
    cmd.append(str(file_path))
    result: Dict[str, str] = {}
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5)
        if proc.returncode != 0:
            return result
        for line in proc.stdout.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                val = v.strip().strip('"')
                if val and val != "(null)":
                    result[k.strip()] = val
    except Exception:
        pass
    return result


def _parse_date_from_filename(name: str) -> Optional[datetime]:
    # 1. YYYY-MM-DD / YYYYMMDD (with optional HHMMSS)
    m = re.search(
        r"(?<!\d)(19[7-9]\d|20\d{2})[-_.]?(0[1-9]|1[0-2])[-_.]?(0[1-9]|[12]\d|3[01])"
        r"(?:[-_ .T]?([01]\d|2[0-3])[-_.:]?([0-5]\d)[-_.:]?([0-5]\d))?(?!\d)",
        name,
    )
    if m:
        try:
            hh = int(m.group(4)) if m.group(4) is not None else 12
            mm = int(m.group(5)) if m.group(5) is not None else 0
            ss = int(m.group(6)) if m.group(6) is not None else 0
            dt = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), hh, mm, ss)
            return dt if _is_valid_taken_dt(dt) else None
        except ValueError:
            pass

    # 2. DD.MM.YYYY / DD-MM-YYYY / DD_MM_YYYY (common in Russian / old archives)
    m2 = re.search(
        r"(?<!\d)(0[1-9]|[12]\d|3[01])[.\-_](0[1-9]|1[0-2])[.\-_](19[7-9]\d|20\d{2})(?!\d)",
        name,
    )
    if m2:
        try:
            dt = datetime(int(m2.group(3)), int(m2.group(2)), int(m2.group(1)), 12, 0, 0)
            return dt if _is_valid_taken_dt(dt) else None
        except ValueError:
            pass

    # 3. Unix timestamp in milliseconds (13 digits) or seconds (10 digits), e.g. Android/VK/WhatsApp
    now_ts = datetime.now().timestamp() + 86400
    min_ts = datetime(2005, 1, 1).timestamp()
    for m3 in re.finditer(r"(?<!\d)(\d{13}|\d{10})(?!\d)", name):
        raw_num = int(m3.group(1))
        ts = raw_num / 1000.0 if len(m3.group(1)) == 13 else float(raw_num)
        if min_ts <= ts <= now_ts:
            try:
                dt = datetime.fromtimestamp(ts)
                if _is_valid_taken_dt(dt):
                    return dt.replace(microsecond=0)
            except (OverflowError, OSError, ValueError):
                pass
    return None


def _parse_date_from_folder_name(folder_name: str) -> Optional[datetime]:
    """Extracts a fallback year/month hint from an archive folder name like '2014 Турция' or '2012-07 Отпуск'."""
    if not folder_name:
        return None
    # YYYY-MM or YYYY.MM
    m_ym = re.search(r"(?<!\d)(19[7-9]\d|20\d{2})[.\-_ ](0[1-9]|1[0-2])(?!\d)", folder_name)
    if m_ym:
        try:
            dt = datetime(int(m_ym.group(1)), int(m_ym.group(2)), 1, 12, 0, 0)
            return dt if _is_valid_taken_dt(dt) else None
        except ValueError:
            pass
    # MM.YYYY or MM-YYYY
    m_my = re.search(r"(?<!\d)(0[1-9]|1[0-2])[.\-_](19[7-9]\d|20\d{2})(?!\d)", folder_name)
    if m_my:
        try:
            dt = datetime(int(m_my.group(2)), int(m_my.group(1)), 1, 12, 0, 0)
            return dt if _is_valid_taken_dt(dt) else None
        except ValueError:
            pass
    # Standalone YYYY (1970..current year + 1, matching _is_valid_taken_dt for New Year timezone offsets)
    max_yr = datetime.now().year + 1
    for m_y in re.finditer(r"(?<!\d)(19[7-9]\d|20\d{2})(?!\d)", folder_name):
        yr = int(m_y.group(1))
        if 1970 <= yr <= max_yr:
            return datetime(yr, 1, 1, 12, 0, 0)
    return None


def _best_fs_timestamp(file_path: Path) -> datetime:
    """Picks the oldest valid filesystem timestamp (mtime vs birthtime) to resist copy-reset dates."""
    st = file_path.stat()
    candidates: list[datetime] = []
    for ts in (getattr(st, "st_mtime", None), getattr(st, "st_birthtime", None)):
        if ts is None:
            continue
        try:
            dt = datetime.fromtimestamp(float(ts)).replace(microsecond=0)
            if _is_valid_taken_dt(dt):
                candidates.append(dt)
        except (OverflowError, OSError, ValueError):
            pass
    if candidates:
        return min(candidates)
    return datetime.fromtimestamp(st.st_mtime).replace(microsecond=0)


def inspect_media_file(
    file_path: Path,
    auto_detect_screenshots: bool = True,
    folder_hint: Optional[str] = None,
) -> Dict[str, Any]:
    ext = file_path.suffix.lower()
    media_type = "video" if ext in SUPPORTED_VIDEO_EXTS else "photo"
    mime_type = mimetypes.guess_type(str(file_path))[0]
    if not mime_type:
        if ext in (".heic", ".heif"):
            mime_type = "image/heic"
        elif ext == ".mov":
            mime_type = "video/quicktime"
        elif ext == ".webp":
            mime_type = "image/webp"
        elif media_type == "video":
            mime_type = "video/mp4"
        else:
            mime_type = "application/octet-stream"

    taken_dt: Optional[datetime] = None
    camera: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    duration: Optional[float] = None
    gps_lat: Optional[float] = None
    gps_lon: Optional[float] = None

    if media_type == "photo":
        taken_dt, camera, width, height, gps_lat, gps_lon = _parse_pil_exif(file_path)
    else:
        vmeta = _parse_ffmpeg_video_meta(file_path)
        taken_dt = vmeta["taken_at"]
        camera = vmeta["camera"]
        width = vmeta["width"]
        height = vmeta["height"]
        duration = vmeta["duration"]
        gps_lat = vmeta["gps_lat"]
        gps_lon = vmeta["gps_lon"]

    # macOS Spotlight fallback (only on macOS; useful for kMDItemIsScreenCapture & RAW)
    mdls: Dict[str, str] = {}
    if sys.platform == "darwin":
        need_mdls = (
            (auto_detect_screenshots and media_type == "photo")
            or taken_dt is None
            or width is None
            or height is None
            or ext in RAW_IMAGE_EXTS
        )
        if need_mdls:
            mdls = _run_mdls(file_path)

    if taken_dt is None:
        taken_dt = _parse_date_from_filename(file_path.name)
    if taken_dt is None:
        mdls_dt: Optional[datetime] = None
        if "kMDItemContentCreationDate" in mdls:
            raw = mdls["kMDItemContentCreationDate"]
            m = re.match(r"(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})\s*([+-]\d{4})?", raw)
            if m:
                try:
                    if m.group(2):
                        tz_s = m.group(2)
                        aware = datetime.fromisoformat(f"{m.group(1).replace(' ', 'T')}{tz_s[:3]}:{tz_s[3:]}")
                        cand_dt = aware.astimezone().replace(tzinfo=None)
                    else:
                        cand_dt = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
                    if _is_valid_taken_dt(cand_dt):
                        mdls_dt = cand_dt
                except ValueError:
                    pass
        fs_dt = _best_fs_timestamp(file_path)
        fallback_dt = min(mdls_dt, fs_dt) if mdls_dt is not None else fs_dt
        hint_dt = _parse_date_from_folder_name(folder_hint or file_path.parent.name)
        if hint_dt is not None and fallback_dt.year > hint_dt.year:
            taken_dt = hint_dt
        else:
            taken_dt = fallback_dt

    if width is None and mdls.get("kMDItemPixelWidth", "").isdigit():
        width = int(mdls["kMDItemPixelWidth"])
    if height is None and mdls.get("kMDItemPixelHeight", "").isdigit():
        height = int(mdls["kMDItemPixelHeight"])

    if not camera and mdls:
        make = mdls.get("kMDItemAcquisitionMake", "").strip()
        model = mdls.get("kMDItemAcquisitionModel", "").strip()
        camera = (
            f"{make} {model}".strip()
            if (make and model and not model.lower().startswith(make.lower()))
            else (model or make or None)
        )

    if duration is None:
        duration = _safe_float(mdls.get("kMDItemDurationSeconds"))
    if gps_lat is None:
        gps_lat = _safe_float(mdls.get("kMDItemLatitude"))
    if gps_lon is None:
        gps_lon = _safe_float(mdls.get("kMDItemLongitude"))
    gps_lat, gps_lon = _clean_gps(gps_lat, gps_lon)

    has_camera = bool(camera)
    is_screenshot = False
    if auto_detect_screenshots and media_type == "photo":
        lower_name = file_path.name.lower()
        if mdls.get("kMDItemIsScreenCapture") == "1":
            is_screenshot = True
        elif any(k in lower_name for k in ("screenshot", "снимок экрана", "скриншот", "screen shot", "снимки экрана")):
            is_screenshot = True
        elif ext == ".png" and not has_camera:
            is_screenshot = True

    return {
        "filename": file_path.name,
        "media_type": media_type,
        "mime_type": mime_type,
        "file_size": file_path.stat().st_size,
        "width": width,
        "height": height,
        "taken_at": taken_dt,
        "is_screenshot": is_screenshot,
        "has_camera": has_camera,
        "camera": camera,
        "duration": duration,
        "gps_lat": gps_lat,
        "gps_lon": gps_lon,
    }


def _save_pil_image_jpeg(im: Image.Image, dst_path: Path, max_dim: int, quality: int) -> Optional[Path]:
    tmp_path = _unique_tmp_jpg(dst_path)
    try:
        try:
            im = ImageOps.exif_transpose(im)
        except Exception:
            pass
        if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
            bg = Image.new("RGB", im.size, (16, 16, 18))
            rgba = im.convert("RGBA")
            bg.paste(rgba, mask=rgba.split()[-1])
            rgb = bg
        elif im.mode.startswith("I;16") or im.mode == "I":
            # Normalize 16-bit/32-bit grayscale PNG/TIFF down to 8-bit before RGB conversion
            rgb = im.point(lambda p: p * (1.0 / 256.0)).convert("L").convert("RGB")
        elif im.mode == "F":
            rgb = im.convert("L").convert("RGB")
        else:
            rgb = im.convert("RGB")
        rgb.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        rgb.save(tmp_path, format="JPEG", quality=quality, optimize=True)
        os.replace(tmp_path, dst_path)
        if dst_path.exists() and dst_path.stat().st_size > 0:
            return dst_path
    except Exception:
        pass
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
    return None


def _find_jpeg_end(data: bytes, start: int) -> int:
    """Walks JPEG marker segments from SOI (FF D8) to real EOI (FF D9), skipping embedded EXIF thumbnails."""
    n = len(data)
    i = start + 2
    while i + 1 < n:
        if data[i] != 0xFF:
            i += 1
            continue
        while i < n and data[i] == 0xFF:
            i += 1
        if i >= n:
            return -1
        marker = data[i]
        i += 1
        if marker == 0xD9:  # EOI
            return i
        if marker == 0xDA:  # SOS: scan entropy-coded data until real EOI (FF D9)
            while True:
                eoi = data.find(b"\xff\xd9", i)
                if eoi < 0:
                    return -1
                return eoi + 2
        if marker in (0x01, 0xD0, 0xD1, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8):
            continue
        if i + 2 > n:
            return -1
        seg_len = (data[i] << 8) | data[i + 1]
        if seg_len < 2 or i + seg_len > n:
            return -1
        i += seg_len
    return -1


def _extract_embedded_raw_jpeg(src_path: Path, dst_path: Path, max_dim: int, quality: int) -> Optional[Path]:
    """Extracts the largest embedded JPEG preview inside camera RAW files (DNG/ARW/CR2/NEF)."""
    try:
        # Read up to 48 MB to find embedded JPEG preview without blowing RAM
        with src_path.open("rb") as f:
            data = f.read(48 * 1024 * 1024)
        best_im: Optional[Image.Image] = None
        best_pixels = 0
        pos = 0
        while True:
            start = data.find(b"\xff\xd8\xff", pos)
            if start < 0:
                break
            end_pos = _find_jpeg_end(data, start)
            if end_pos < 0:
                pos = start + 3
                continue
            chunk = data[start:end_pos]
            pos = end_pos
            if len(chunk) < 8 * 1024:
                continue
            try:
                with Image.open(io.BytesIO(chunk)) as candidate:
                    w, h = candidate.size
                    if w * h > best_pixels:
                        best_pixels = w * h
                        best_im = candidate.copy()
            except Exception:
                continue
        if best_im is not None:
            try:
                return _save_pil_image_jpeg(best_im, dst_path, max_dim=max_dim, quality=quality)
            finally:
                best_im.close()
    except Exception:
        pass
    return None


def _render_video_frame_ffmpeg(src_path: Path, dst_path: Path, max_dim: int, quality: int) -> Optional[Path]:
    ffmpeg = get_ffmpeg_exe()
    if not ffmpeg:
        return None
    # Try 0.5s offset first (avoids black intro frames), then fallback to 0.0s for very short clips
    for seek in ("0.5", "0"):
        tmp_path = _unique_tmp_jpg(dst_path)
        try:
            cmd = [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-ss",
                seek,
                "-i",
                str(src_path),
                "-frames:v",
                "1",
                "-vf",
                f"scale='min({max_dim},iw)':'min({max_dim},ih)':force_original_aspect_ratio=decrease",
                "-q:v",
                "3",
                str(tmp_path),
            ]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                timeout=30,
                **_subprocess_no_window_kwargs(),
            )
            if proc.returncode == 0 and tmp_path.exists() and tmp_path.stat().st_size > 0:
                # Validate & re-encode cleanly via Pillow (never save a corrupt frame as valid thumbnail)
                with Image.open(tmp_path) as im:
                    im.load()
                    out = _save_pil_image_jpeg(im, dst_path, max_dim=max_dim, quality=quality)
                if out:
                    return out
        except Exception:
            pass
        finally:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
    return None


def _render_jpeg(src_path: Path, dst_path: Path, max_dim: int, quality: int) -> Optional[Path]:
    if dst_path.exists() and dst_path.stat().st_size > 0:
        return dst_path

    ext = src_path.suffix.lower()

    if ext in SUPPORTED_VIDEO_EXTS:
        return _render_video_frame_ffmpeg(src_path, dst_path, max_dim=max_dim, quality=quality)

    # 1) Primary cross-platform engine: Pillow (+ pillow-heif for HEIC/HEIF)
    if ext not in RAW_IMAGE_EXTS:
        try:
            with Image.open(src_path) as im:
                if getattr(im, "is_animated", False):
                    im.seek(0)
                out = _save_pil_image_jpeg(im, dst_path, max_dim=max_dim, quality=quality)
                if out:
                    return out
        except Exception:
            pass
    else:
        # Camera RAW: try embedded JPEG preview first (fast & accurate on Windows and macOS)
        out = _extract_embedded_raw_jpeg(src_path, dst_path, max_dim=max_dim, quality=quality)
        if out:
            return out
        try:
            with Image.open(src_path) as im:
                out = _save_pil_image_jpeg(im, dst_path, max_dim=max_dim, quality=quality)
                if out:
                    return out
        except Exception:
            pass

    # 2) macOS fallback for camera RAW, or HEIC/HEIF when pillow-heif is unavailable (e.g. system Python 3.9)
    allow_sips = ext in RAW_IMAGE_EXTS or (ext in (".heic", ".heif") and not HEIF_AVAILABLE)
    if sys.platform == "darwin" and allow_sips:
        tmp_path = _unique_tmp_jpg(dst_path)
        try:
            proc = subprocess.run(
                [
                    "sips",
                    "-Z",
                    str(max_dim),
                    "-s",
                    "format",
                    "jpeg",
                    "-s",
                    "formatOptions",
                    str(quality),
                    str(src_path),
                    "--out",
                    str(tmp_path),
                ],
                capture_output=True,
                timeout=25,
            )
            if proc.returncode == 0 and tmp_path.exists() and tmp_path.stat().st_size > 0:
                os.replace(tmp_path, dst_path)
                return dst_path
        except Exception:
            pass
        finally:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass

    return None


def generate_thumbnail(
    src_path: Path,
    thumb_name: str,
    max_dim: int = LOCAL_THUMB_MAX_DIM,
    quality: int = LOCAL_THUMB_QUALITY,
) -> Optional[Path]:
    ensure_directories()
    return _render_jpeg(src_path, THUMBS_DIR / f"{thumb_name}.jpg", max_dim=max_dim, quality=quality)


def generate_thumb_from_bytes(
    raw_bytes: bytes,
    dst_path: Path,
    max_dim: int = LOCAL_THUMB_MAX_DIM,
    quality: int = LOCAL_THUMB_QUALITY,
) -> Optional[Path]:
    """Generates a crisp 1024px local JPEG thumbnail from raw photo bytes (e.g. downloaded from Telegram)."""
    try:
        with Image.open(io.BytesIO(raw_bytes)) as im:
            if getattr(im, "is_animated", False):
                im.seek(0)
            return _save_pil_image_jpeg(im, dst_path, max_dim=max_dim, quality=quality)
    except Exception:
        return None


def make_telegram_thumb_bytes(img_path: Path) -> Optional[bytes]:
    """Creates a compact <=320px, <=190KB JPEG without EXIF/ICC for Telegram sendDocument thumbnail."""
    if not img_path or not img_path.exists():
        return None
    try:
        with Image.open(img_path) as im:
            try:
                im = ImageOps.exif_transpose(im)
            except Exception:
                pass
            rgb = im.convert("RGB")
            rgb.thumbnail((TG_THUMB_MAX_DIM, TG_THUMB_MAX_DIM), Image.Resampling.LANCZOS)
            for q in (80, 70, 58, 45, 32):
                buf = io.BytesIO()
                rgb.save(buf, format="JPEG", quality=q, optimize=True)
                data = buf.getvalue()
                if len(data) <= TG_THUMB_MAX_BYTES:
                    return data
            # If still slightly over, downscale once more
            rgb.thumbnail((240, 240), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=50, optimize=True)
            data = buf.getvalue()
            return data if len(data) <= TG_THUMB_MAX_BYTES else None
    except Exception:
        return None
