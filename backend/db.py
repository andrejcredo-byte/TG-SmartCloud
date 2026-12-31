from __future__ import annotations

import calendar
import json
import os
import re
import sqlite3
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

from .config import DB_PATH, ensure_directories

TRASH_RETENTION_HOURS = 24.0
MAX_ARCHIVED_DBS = 5
_SQLITE_ID_CHUNK = 500
_DB_ADMIN_LOCK = threading.RLock()


def _unique_archive_db_path(archive_dir: Path, base_stem: str) -> Path:
    cand = archive_dir / f"{base_stem}.db"
    if not cand.exists():
        return cand
    for seq in range(1, 1000):
        cand = archive_dir / f"{base_stem}_{seq}.db"
        if not cand.exists():
            return cand
    return archive_dir / f"{base_stem}_{os.getpid()}.db"


def _prune_old_databases(archive_dir: Path, keep: int = MAX_ARCHIVED_DBS) -> int:
    """Keeps only the newest `keep` archived .db snapshots in old_databases/ so disk usage stays bounded."""
    if keep <= 0 or not archive_dir.exists():
        return 0
    files: List[Tuple[float, str, Path]] = []
    for p in archive_dir.glob("*.db"):
        if not p.is_file():
            continue
        try:
            files.append((p.stat().st_mtime, p.name, p))
        except OSError:
            continue
    if len(files) <= keep:
        return 0
    files.sort(key=lambda t: (t[0], t[1]))
    removed = 0
    for _, _, old_p in files[: len(files) - keep]:
        try:
            old_p.unlink(missing_ok=True)
            removed += 1
        except OSError:
            pass
    return removed


def _iter_id_chunks(ids: List[int], chunk_size: int = _SQLITE_ID_CHUNK) -> Iterator[List[int]]:
    for i in range(0, len(ids), chunk_size):
        yield ids[i : i + chunk_size]


def _parse_deleted_at_utc(val: Any) -> Optional[datetime]:
    """Parses deleted_at as aware UTC datetime, safely converting legacy naive local timestamps."""
    if not val:
        return None
    s = str(val).strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            return dt.astimezone(timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _is_safe_thumb_name(val: Any) -> bool:
    if val is None or val == "":
        return True
    s = str(val)
    if "\x00" in s or "/" in s or "\\" in s or ".." in s:
        return False
    if s in (".", ".."):
        return False
    return Path(s).name == s


def _escape_like(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _bump_db_revision(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        INSERT INTO db_meta (key, value) VALUES ('db_revision', '1')
        ON CONFLICT(key) DO UPDATE SET value = CAST(CAST(value AS INTEGER) + 1 AS TEXT)
        """
    )


def _row_to_item_dict(row: sqlite3.Row) -> Dict[str, Any]:
    d = dict(row)
    d.pop("thumb_blob", None)
    return d


def init_db() -> None:
    ensure_directories()
    with get_conn() as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS db_meta (
                key TEXT PRIMARY KEY,
                value TEXT
            );

            CREATE TABLE IF NOT EXISTS topics (
                topic_id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'month',
                year INTEGER,
                month INTEGER,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                msg_id INTEGER UNIQUE NOT NULL,
                topic_id INTEGER NOT NULL,
                filename TEXT NOT NULL,
                media_type TEXT NOT NULL,
                mime_type TEXT,
                file_size INTEGER NOT NULL DEFAULT 0,
                sha256 TEXT,
                width INTEGER,
                height INTEGER,
                taken_at TEXT NOT NULL,
                is_screenshot INTEGER NOT NULL DEFAULT 0,
                is_favorite INTEGER NOT NULL DEFAULT 0,
                tags TEXT DEFAULT '',
                thumb_path TEXT,
                hd_thumb_path TEXT,
                duration REAL,
                camera TEXT,
                gps_lat REAL,
                gps_lon REAL,
                bot_file_id TEXT,
                thumb_file_id TEXT,
                thumb_blob BLOB,
                ocr_text TEXT,
                dhash TEXT,
                live_video_id INTEGER,
                deleted_at TEXT,
                uploaded_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS albums (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS album_items (
                album_id INTEGER NOT NULL,
                item_id INTEGER NOT NULL,
                added_at TEXT DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (album_id, item_id)
            );

            CREATE TABLE IF NOT EXISTS similar_ignored (
                item_id INTEGER PRIMARY KEY,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS heavy_pending (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                local_path TEXT UNIQUE NOT NULL,
                filename TEXT NOT NULL,
                norm_name TEXT NOT NULL,
                file_size INTEGER NOT NULL,
                sha256 TEXT,
                media_type TEXT NOT NULL,
                mime_type TEXT,
                width INTEGER,
                height INTEGER,
                taken_at TEXT NOT NULL,
                is_screenshot INTEGER NOT NULL DEFAULT 0,
                duration REAL,
                camera TEXT,
                gps_lat REAL,
                gps_lon REAL,
                thumb_path TEXT,
                tags TEXT DEFAULT '',
                source_mode TEXT NOT NULL DEFAULT 'heavy_dir',
                prepared INTEGER NOT NULL DEFAULT 1,
                folder_album TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE INDEX IF NOT EXISTS idx_items_taken_at ON items(taken_at DESC);
            CREATE INDEX IF NOT EXISTS idx_items_topic_id ON items(topic_id);
            CREATE INDEX IF NOT EXISTS idx_items_sha256 ON items(sha256);
            CREATE INDEX IF NOT EXISTS idx_items_screenshot ON items(is_screenshot);
            """
        )
        migrations = [
            "ALTER TABLE items ADD COLUMN is_favorite INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE items ADD COLUMN hd_thumb_path TEXT",
            "ALTER TABLE items ADD COLUMN duration REAL",
            "ALTER TABLE items ADD COLUMN camera TEXT",
            "ALTER TABLE items ADD COLUMN gps_lat REAL",
            "ALTER TABLE items ADD COLUMN gps_lon REAL",
            "ALTER TABLE items ADD COLUMN bot_file_id TEXT",
            "ALTER TABLE items ADD COLUMN thumb_file_id TEXT",
            "ALTER TABLE items ADD COLUMN thumb_blob BLOB",
            "ALTER TABLE items ADD COLUMN ocr_text TEXT",
            "ALTER TABLE items ADD COLUMN dhash TEXT",
            "ALTER TABLE items ADD COLUMN live_video_id INTEGER",
            "ALTER TABLE items ADD COLUMN deleted_at TEXT",
            "ALTER TABLE items ADD COLUMN local_updated_at INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE heavy_pending ADD COLUMN source_mode TEXT NOT NULL DEFAULT 'heavy_dir'",
            "ALTER TABLE heavy_pending ADD COLUMN prepared INTEGER NOT NULL DEFAULT 1",
            "ALTER TABLE heavy_pending ADD COLUMN folder_album TEXT",
        ]
        for sql in migrations:
            try:
                conn.execute(sql)
            except sqlite3.OperationalError:
                pass
        conn.execute("CREATE INDEX IF NOT EXISTS idx_items_favorite ON items(is_favorite)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_items_live_video ON items(live_video_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_items_taken_msg ON items(taken_at DESC, msg_id DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_items_thumb_path ON items(thumb_path)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_items_deleted_at ON items(deleted_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_heavy_norm_size ON heavy_pending(norm_name, file_size)")


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(str(DB_PATH), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.create_function("ULOWER", 1, lambda s: s.casefold() if isinstance(s, str) else s)
    conn.execute("PRAGMA busy_timeout=30000;")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


@contextmanager
def write_conn() -> Iterator[sqlite3.Connection]:
    """Acquires an immediate SQLite write lock so concurrent read->write upgrades never hit instant SQLITE_BUSY."""
    conn = sqlite3.connect(str(DB_PATH), timeout=30.0, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.create_function("ULOWER", 1, lambda s: s.casefold() if isinstance(s, str) else s)
    conn.execute("PRAGMA busy_timeout=30000;")
    conn.execute("BEGIN IMMEDIATE;")
    try:
        yield conn
        conn.execute("COMMIT;")
    except BaseException:
        try:
            conn.execute("ROLLBACK;")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def set_db_meta(key: str, value: Optional[str]) -> None:
    with get_conn() as conn:
        if value is None:
            conn.execute("DELETE FROM db_meta WHERE key = ?", (key,))
        else:
            conn.execute(
                "INSERT INTO db_meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value)),
            )


def get_db_meta(key: str) -> Optional[str]:
    with get_conn() as conn:
        row = conn.execute("SELECT value FROM db_meta WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row and row["value"] is not None else None


def set_item_ocr_text(item_id: int, text: str) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE items SET ocr_text = ? WHERE id = ?", (text, int(item_id)))
        _bump_db_revision(conn)


def backup_sqlite_to_file(dst_path: Path) -> Path:
    """Creates a consistent WAL-safe SQLite snapshot without blocking writers."""
    with _DB_ADMIN_LOCK:
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        if dst_path.exists():
            dst_path.unlink(missing_ok=True)
        src = sqlite3.connect(str(DB_PATH), timeout=30.0)
        dst = sqlite3.connect(str(dst_path), timeout=30.0)
        try:
            src.backup(dst, pages=100, sleep=0.05)
        finally:
            dst.close()
            src.close()
        return dst_path


def reset_database_safely(archive_dir: Path) -> Optional[Path]:
    """Archives current DB into old_databases/ and atomically resets live DB via SQLite backup API."""
    with _DB_ADMIN_LOCK:
        archive_dir.mkdir(parents=True, exist_ok=True)
        archived_path: Optional[Path] = None
        if DB_PATH.exists():
            stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            archived_path = _unique_archive_db_path(archive_dir, f"tg_cloud_{stamp}")
            backup_sqlite_to_file(archived_path)
            _prune_old_databases(archive_dir, keep=MAX_ARCHIVED_DBS)

            # Atomically replace contents with an empty SQLite database (WAL- & Windows-safe)
            with tempfile.TemporaryDirectory() as tmpdir:
                empty_db = Path(tmpdir) / "empty.db"
                src = sqlite3.connect(str(empty_db), timeout=30.0)
                dst = sqlite3.connect(str(DB_PATH), timeout=30.0)
                try:
                    src.execute("CREATE TABLE _init_placeholder (id INTEGER)")
                    src.execute("DROP TABLE _init_placeholder")
                    src.commit()
                    src.backup(dst)
                    try:
                        dst.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                    except Exception:
                        pass
                finally:
                    dst.close()
                    src.close()

        init_db()
        return archived_path


def validate_backup_sqlite(src_path: Path) -> Dict[str, Any]:
    """Validates that src_path is an intact, safe Telegram Gallery SQLite database."""
    from .i18n import bt

    if not src_path.is_file():
        raise ValueError(bt("err_backup_not_found"))
    size = src_path.stat().st_size
    if size < 100:
        raise ValueError(bt("err_backup_too_small"))
    with src_path.open("rb") as f:
        header = f.read(16)
    if header != b"SQLite format 3\x00":
        raise ValueError(bt("err_invalid_backup"))

    ro_uri = f"file:{src_path.resolve()}?mode=ro"
    try:
        conn = sqlite3.connect(ro_uri, uri=True, timeout=10.0)
    except sqlite3.Error:
        conn = sqlite3.connect(str(src_path), timeout=10.0)
    try:
        chk = conn.execute("PRAGMA quick_check;").fetchone()
        if not chk or str(chk[0]).lower() != "ok":
            raise ValueError(bt("err_backup_corrupt"))

        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        if "items" not in tables or "topics" not in tables:
            raise ValueError(bt("err_backup_not_tg"))

        item_cols = {row[1] for row in conn.execute("PRAGMA table_info(items)").fetchall()}
        required_item_cols = {"id", "msg_id", "topic_id", "filename", "media_type", "taken_at"}
        missing_item_cols = required_item_cols - item_cols
        if missing_item_cols:
            raise ValueError(bt("err_backup_items_cols", cols=", ".join(sorted(missing_item_cols))))

        topic_cols = {row[1] for row in conn.execute("PRAGMA table_info(topics)").fetchall()}
        required_topic_cols = {"topic_id", "title"}
        missing_topic_cols = required_topic_cols - topic_cols
        if missing_topic_cols:
            raise ValueError(bt("err_backup_topics_cols", cols=", ".join(sorted(missing_topic_cols))))

        # Security check: reject any path-traversal thumb_path / hd_thumb_path inside backup DB
        if "thumb_path" in item_cols:
            for row in conn.execute("SELECT thumb_path FROM items WHERE thumb_path IS NOT NULL"):
                if not _is_safe_thumb_name(row[0]):
                    raise ValueError(bt("err_backup_unsafe_thumb"))
        if "hd_thumb_path" in item_cols:
            for row in conn.execute("SELECT hd_thumb_path FROM items WHERE hd_thumb_path IS NOT NULL"):
                if not _is_safe_thumb_name(row[0]):
                    raise ValueError(bt("err_backup_unsafe_hd"))
        if "heavy_pending" in tables:
            hp_cols = {row[1] for row in conn.execute("PRAGMA table_info(heavy_pending)").fetchall()}
            if "thumb_path" in hp_cols:
                for row in conn.execute("SELECT thumb_path FROM heavy_pending WHERE thumb_path IS NOT NULL"):
                    if not _is_safe_thumb_name(row[0]):
                        raise ValueError(bt("err_backup_unsafe_heavy"))

        total_all = int(conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] or 0)
        if "deleted_at" in item_cols:
            total_active = int(
                conn.execute("SELECT COUNT(*) FROM items WHERE deleted_at IS NULL").fetchone()[0] or 0
            )
        else:
            total_active = total_all
        total_topics = int(conn.execute("SELECT COUNT(*) FROM topics").fetchone()[0] or 0)

        backup_bot_id: Optional[str] = None
        backup_chat_id: Optional[str] = None
        if "db_meta" in tables:
            try:
                meta_rows = conn.execute("SELECT key, value FROM db_meta").fetchall()
                meta_map = {str(r[0]): (str(r[1]) if r[1] is not None else None) for r in meta_rows}
                backup_bot_id = meta_map.get("bot_id")
                backup_chat_id = meta_map.get("bot_chat_id")
            except sqlite3.DatabaseError:
                pass

        return {
            "total_items": total_active,
            "total_all_items": total_all,
            "total_topics": total_topics,
            "backup_bot_id": backup_bot_id,
            "backup_chat_id": backup_chat_id,
        }
    except sqlite3.DatabaseError:
        raise ValueError(bt("err_backup_corrupt")) from None
    finally:
        conn.close()


def restore_database_safely(src_sqlite_path: Path, archive_dir: Path) -> Dict[str, Any]:
    """Validates a backup SQLite file, archives current non-empty DB, and restores atomically via SQLite backup API."""
    info = validate_backup_sqlite(src_sqlite_path)
    ensure_directories()
    archive_dir.mkdir(parents=True, exist_ok=True)

    with _DB_ADMIN_LOCK:
        archived_path: Optional[Path] = None
        if DB_PATH.exists():
            try:
                existing_count = get_total_items_including_trash()
            except Exception:
                existing_count = 0
            if existing_count > 0:
                stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
                archived_path = _unique_archive_db_path(archive_dir, f"tg_cloud_before_restore_{stamp}")
                backup_sqlite_to_file(archived_path)
                _prune_old_databases(archive_dir, keep=MAX_ARCHIVED_DBS)

        # Atomic WAL-safe restore via sqlite3.Connection.backup() — safe under concurrent readers and on Windows
        src_conn = sqlite3.connect(str(src_sqlite_path), timeout=30.0)
        dst_conn = sqlite3.connect(str(DB_PATH), timeout=30.0)
        try:
            dst_conn.execute("PRAGMA busy_timeout=30000;")
            src_conn.backup(dst_conn, pages=100, sleep=0.02)
            try:
                dst_conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            except Exception:
                pass
        finally:
            dst_conn.close()
            src_conn.close()

        # Apply any newer schema migrations / columns / indexes on top of restored DB
        init_db()
        # Security: never carry over local_path entries or stale cloud sync cursors from a restored backup
        with get_conn() as conn:
            conn.execute("DELETE FROM heavy_pending")
            conn.execute("DELETE FROM db_meta WHERE key LIKE 'cloud_sync_%'")
        return {
            "archived": archived_path.name if archived_path else None,
            "restored_items": info["total_items"],
            "restored_all_items": info["total_all_items"],
            "restored_topics": info["total_topics"],
            "backup_bot_id": info.get("backup_bot_id"),
            "backup_chat_id": info.get("backup_chat_id"),
        }


def get_total_items_including_trash() -> int:
    with get_conn() as conn:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM items").fetchone()
        return int(row["cnt"]) if row else 0


def get_db_change_signature() -> str:
    """Computes an aggregate signature over db_revision, items, favorites, trash, tags, albums, and topics."""
    with get_conn() as conn:
        rev_row = conn.execute("SELECT value FROM db_meta WHERE key = 'db_revision'").fetchone()
        db_rev = str(rev_row["value"]) if rev_row and rev_row["value"] is not None else "0"
        r_items = conn.execute(
            """
            SELECT
                COUNT(*) AS cnt,
                COALESCE(MAX(id), 0) AS max_id,
                COALESCE(SUM(is_favorite), 0) AS fav_sum,
                SUM(CASE WHEN deleted_at IS NOT NULL THEN 1 ELSE 0 END) AS del_cnt,
                COALESCE(SUM(LENGTH(COALESCE(tags, ''))), 0) AS tags_len,
                COALESCE(SUM(CASE WHEN ocr_text IS NOT NULL AND ocr_text != '' THEN 1 ELSE 0 END), 0) AS ocr_cnt,
                COALESCE(MAX(deleted_at), '') AS max_del
            FROM items
            """
        ).fetchone()
        r_alb = conn.execute(
            "SELECT COUNT(*) AS cnt, COALESCE(MAX(id), 0) AS max_id FROM albums"
        ).fetchone()
        r_ai = conn.execute("SELECT COUNT(*) AS cnt FROM album_items").fetchone()
        r_top = conn.execute("SELECT COUNT(*) AS cnt FROM topics").fetchone()
        r_ign = conn.execute("SELECT COUNT(*) AS cnt FROM similar_ignored").fetchone()
    return "|".join(
        str(x)
        for x in (
            db_rev,
            r_items["cnt"],
            r_items["max_id"],
            r_items["fav_sum"],
            r_items["del_cnt"],
            r_items["tags_len"],
            r_items["ocr_cnt"],
            r_items["max_del"],
            r_alb["cnt"],
            r_alb["max_id"],
            r_ai["cnt"],
            r_top["cnt"],
            r_ign["cnt"],
        )
    )


def upsert_topic(
    topic_id: int,
    title: str,
    kind: str = "month",
    year: Optional[int] = None,
    month: Optional[int] = None,
) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO topics (topic_id, title, kind, year, month)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(topic_id) DO UPDATE SET
                title = excluded.title,
                kind = excluded.kind,
                year = COALESCE(excluded.year, topics.year),
                month = COALESCE(excluded.month, topics.month)
            """,
            (topic_id, title, kind, year, month),
        )
        _bump_db_revision(conn)


def get_topics_with_counts() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT
                t.topic_id,
                t.title,
                t.kind,
                t.year,
                t.month,
                COUNT(i.id) AS item_count,
                COALESCE(SUM(i.file_size), 0) AS total_size,
                (
                    SELECT i2.thumb_path
                    FROM items i2
                    WHERE i2.topic_id = t.topic_id
                      AND i2.deleted_at IS NULL
                      AND i2.thumb_path IS NOT NULL
                    ORDER BY i2.taken_at DESC, i2.msg_id DESC
                    LIMIT 1
                ) AS cover_thumb
            FROM topics t
            LEFT JOIN items i ON i.topic_id = t.topic_id AND i.deleted_at IS NULL
            WHERE t.kind NOT IN ('backup', 'thumbs', 'heavy_inbox')
            GROUP BY t.topic_id
            ORDER BY
                CASE
                    WHEN t.kind = 'screenshots' THEN 0
                    WHEN t.kind = 'folder' THEN 1
                    ELSE 2
                END,
                t.year DESC,
                t.month DESC,
                t.title ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]


def get_empty_month_topics() -> List[Dict[str, Any]]:
    """
    Returns month/folder topics that have 0 items TOTAL (counting both active AND trashed items!),
    so a topic is NEVER deleted in Telegram while trashed photos still reside in it.
    Never touches screenshots, backup, or heavy_inbox topics.
    """
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT t.topic_id, t.title
            FROM topics t
            LEFT JOIN items i ON i.topic_id = t.topic_id
            WHERE t.kind IN ('month', 'folder')
            GROUP BY t.topic_id
            HAVING COUNT(i.id) = 0
            """
        ).fetchall()
        return [dict(r) for r in rows]


def delete_topic_record(topic_id: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM topics WHERE topic_id = ?", (topic_id,))
        _bump_db_revision(conn)


def find_topic_by_title(title: str) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM topics WHERE ULOWER(title) = ULOWER(?) LIMIT 1",
            (title,),
        ).fetchone()
        return dict(row) if row else None


def find_topic_by_title_and_kind(title: str, kind: str) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM topics WHERE kind = ? AND ULOWER(title) = ULOWER(?) LIMIT 1",
            (kind, title),
        ).fetchone()
        return dict(row) if row else None


def find_topic_by_kind(kind: str) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM topics WHERE kind = ? LIMIT 1",
            (kind,),
        ).fetchone()
        return dict(row) if row else None


def find_topic_by_year_month(year: int, month: int) -> Optional[Dict[str, Any]]:
    """Finds an existing monthly topic by (year, month) regardless of its language title (prevents RU/EN duplicates)."""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM topics WHERE kind = 'month' AND year = ? AND month = ? LIMIT 1",
            (int(year), int(month)),
        ).fetchone()
        return dict(row) if row else None


def find_item_id_by_sha_or_meta(sha256: str, filename: str, file_size: int) -> Optional[int]:
    """Returns active (non-trashed) item ID matching sha256, or (filename, file_size) when sha256 is absent."""
    with get_conn() as conn:
        if sha256:
            row = conn.execute(
                "SELECT id FROM items WHERE sha256 = ? AND deleted_at IS NULL LIMIT 1",
                (sha256,),
            ).fetchone()
            if row:
                return int(row["id"])
            # Only fall back to (filename, file_size) against legacy rows that lack a sha256 hash
            row = conn.execute(
                "SELECT id FROM items WHERE filename = ? AND file_size = ? AND (sha256 IS NULL OR sha256 = '') AND deleted_at IS NULL LIMIT 1",
                (filename, file_size),
            ).fetchone()
            return int(row["id"]) if row else None
        row = conn.execute(
            "SELECT id FROM items WHERE filename = ? AND file_size = ? AND deleted_at IS NULL LIMIT 1",
            (filename, file_size),
        ).fetchone()
        return int(row["id"]) if row else None


def item_exists_by_sha_or_meta(sha256: str, filename: str, file_size: int) -> bool:
    """Checks only active (non-trashed) items so re-uploading a trashed photo isn't treated as duplicate."""
    return find_item_id_by_sha_or_meta(sha256, filename, file_size) is not None


def upsert_item(item: Dict[str, Any]) -> int:
    with write_conn() as conn:
        prev_row = conn.execute(
            "SELECT deleted_at FROM items WHERE msg_id = ?",
            (item["msg_id"],),
        ).fetchone()
        prev_deleted = bool(prev_row and prev_row["deleted_at"] is not None)
        conn.execute(
            """
            INSERT INTO items (
                msg_id, topic_id, filename, media_type, mime_type,
                file_size, sha256, width, height, taken_at,
                is_screenshot, is_favorite, tags, thumb_path, hd_thumb_path,
                duration, camera, gps_lat, gps_lon, bot_file_id, thumb_file_id, thumb_blob
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(msg_id) DO UPDATE SET
                topic_id = excluded.topic_id,
                filename = excluded.filename,
                media_type = excluded.media_type,
                mime_type = excluded.mime_type,
                file_size = excluded.file_size,
                sha256 = COALESCE(excluded.sha256, items.sha256),
                width = COALESCE(excluded.width, items.width),
                height = COALESCE(excluded.height, items.height),
                taken_at = excluded.taken_at,
                is_screenshot = excluded.is_screenshot,
                tags = excluded.tags,
                thumb_path = COALESCE(excluded.thumb_path, items.thumb_path),
                hd_thumb_path = COALESCE(excluded.hd_thumb_path, items.hd_thumb_path),
                duration = COALESCE(excluded.duration, items.duration),
                camera = COALESCE(excluded.camera, items.camera),
                gps_lat = COALESCE(excluded.gps_lat, items.gps_lat),
                gps_lon = COALESCE(excluded.gps_lon, items.gps_lon),
                bot_file_id = COALESCE(excluded.bot_file_id, items.bot_file_id),
                thumb_file_id = COALESCE(excluded.thumb_file_id, items.thumb_file_id),
                thumb_blob = COALESCE(excluded.thumb_blob, items.thumb_blob),
                deleted_at = NULL,
                dhash = CASE
                    WHEN excluded.sha256 IS NOT NULL AND items.sha256 IS NOT NULL AND excluded.sha256 != items.sha256
                    THEN NULL
                    ELSE items.dhash
                END
            """,
            (
                item["msg_id"],
                item["topic_id"],
                item["filename"],
                item["media_type"],
                item.get("mime_type"),
                item.get("file_size", 0),
                item.get("sha256"),
                item.get("width"),
                item.get("height"),
                item["taken_at"],
                1 if item.get("is_screenshot") else 0,
                1 if item.get("is_favorite") else 0,
                item.get("tags", ""),
                item.get("thumb_path"),
                item.get("hd_thumb_path"),
                item.get("duration"),
                item.get("camera"),
                item.get("gps_lat"),
                item.get("gps_lon"),
                item.get("bot_file_id"),
                item.get("thumb_file_id"),
                item.get("thumb_blob"),
            ),
        )
        row = conn.execute("SELECT id, msg_id FROM items WHERE msg_id = ?", (item["msg_id"],)).fetchone()
        if prev_deleted and row and row["msg_id"]:
            _append_meta_msg_ids(conn, "cloud_sync_dirty_msg_ids", [int(row["msg_id"])])
        _bump_db_revision(conn)
        return int(row["id"])


def _parse_iso_dt_opt(val: Any) -> Optional[datetime]:
    if not val:
        return None
    try:
        return datetime.fromisoformat(str(val)[:19])
    except Exception:
        return None


def pair_live_photos() -> int:
    """Strictly 1-to-1 pairs iPhone Live Photos (.HEIC/.JPG + short .MOV with same stem & close timestamp)."""
    paired = 0
    with get_conn() as conn:
        photos = conn.execute(
            """
            SELECT id, filename, taken_at, substr(taken_at, 1, 10) AS day
            FROM items
            WHERE deleted_at IS NULL AND media_type = 'photo' AND live_video_id IS NULL
            ORDER BY taken_at ASC, id ASC
            """
        ).fetchall()
        videos = conn.execute(
            """
            SELECT id, filename, taken_at, substr(taken_at, 1, 10) AS day, duration, file_size
            FROM items
            WHERE deleted_at IS NULL
              AND media_type = 'video'
              AND ULOWER(filename) LIKE '%.mov'
              AND (duration IS NULL OR duration <= 4.8)
              AND file_size < 12000000
              AND id NOT IN (
                  SELECT live_video_id FROM items WHERE live_video_id IS NOT NULL AND deleted_at IS NULL
              )
            ORDER BY taken_at ASC, id ASC
            """
        ).fetchall()

        vid_buckets: Dict[Tuple[str, str], List[Tuple[int, Optional[datetime]]]] = {}
        for v in videos:
            stem = Path(v["filename"]).stem.casefold()
            vid_buckets.setdefault((stem, v["day"]), []).append((int(v["id"]), _parse_iso_dt_opt(v["taken_at"])))

        used_vid_ids: set[int] = set()
        paired_photo_ids: List[int] = []
        for p in photos:
            stem = Path(p["filename"]).stem.casefold()
            cands = vid_buckets.get((stem, p["day"]))
            if not cands:
                continue
            p_dt = _parse_iso_dt_opt(p["taken_at"])
            best_vid: Optional[int] = None
            best_delta: Optional[float] = None
            for vid_id, v_dt in cands:
                if vid_id in used_vid_ids:
                    continue
                if p_dt is not None and v_dt is not None:
                    delta = abs((p_dt - v_dt).total_seconds())
                    # Require close timestamp (<= 60s) unless either looks like a filename-only noon fallback
                    p_is_noon = p_dt.hour == 12 and p_dt.minute == 0 and p_dt.second == 0
                    v_is_noon = v_dt.hour == 12 and v_dt.minute == 0 and v_dt.second == 0
                    if delta > 60.0 and not (p_is_noon or v_is_noon):
                        continue
                    if best_delta is None or delta < best_delta:
                        best_delta = delta
                        best_vid = vid_id
                elif best_vid is None:
                    best_vid = vid_id

            if best_vid is not None:
                used_vid_ids.add(best_vid)
                conn.execute("UPDATE items SET live_video_id = ? WHERE id = ?", (best_vid, int(p["id"])))
                paired_photo_ids.append(int(p["id"]))
                paired += 1
        if paired:
            _mark_ids_dirty(conn, paired_photo_ids)
            _bump_db_revision(conn)
    return paired


_MONTH_SEARCH_ALIASES = (
    ("01", ("январь", "января", "январе", "january", "jan")),
    ("02", ("февраль", "февраля", "феврале", "february", "feb")),
    ("03", ("март", "марта", "марте", "march", "mar")),
    ("04", ("апрель", "апреля", "апреле", "april", "apr")),
    ("05", ("май", "мая", "мае", "may")),
    ("06", ("июнь", "июня", "июне", "june", "jun")),
    ("07", ("июль", "июля", "июле", "july", "jul")),
    ("08", ("август", "августа", "августе", "august", "aug")),
    ("09", ("сентябрь", "сентября", "сентябре", "september", "sept", "sep")),
    ("10", ("октябрь", "октября", "октябре", "october", "oct")),
    ("11", ("ноябрь", "ноября", "ноябре", "november", "nov")),
    ("12", ("декабрь", "декабря", "декабре", "december", "dec")),
)

_SCREENSHOT_SEARCH_TOKENS = (
    "screenshot",
    "screenshots",
    "#screenshot",
    "скриншот",
    "скриншоты",
    "#скриншот",
    "скрин",
    "снимок экрана",
    "снимки экрана",
)


def _match_month_filters(search_text: str) -> Tuple[List[str], Optional[str]]:
    """
    Matches bilingual month queries like 'December', 'Декабрь', 'января', 'December 2025', '2025 — Декабрь'.
    Returns (list of 'MM' strings, optional 'YYYY' string).
    """
    raw = search_text.strip().casefold()
    if len(raw) < 3:
        return [], None
    tokens = [tok for tok in re.split(r"[\s,—–\-/]+", raw) if tok]
    if not tokens or len(tokens) > 3:
        return [], None

    year_val: Optional[str] = None
    word_tokens: List[str] = []
    for tok in tokens:
        if re.fullmatch(r"(19|20)\d{2}", tok) and year_val is None:
            year_val = tok
        else:
            word_tokens.append(tok)

    if len(word_tokens) != 1 or len(word_tokens[0]) < 3:
        return [], None
    wt = word_tokens[0]
    matched: List[str] = []
    for mm, aliases in _MONTH_SEARCH_ALIASES:
        if any(wt == a or a.startswith(wt) for a in aliases):
            matched.append(mm)
    return matched, year_val


def _is_screenshot_search(search_text: str) -> bool:
    q = search_text.strip().casefold()
    if len(q) < 4:
        return False
    return any(
        q == tok or (len(q) >= 5 and (tok.startswith(q) or q.startswith(tok)))
        for tok in _SCREENSHOT_SEARCH_TOKENS
    )


def list_items(
    topic_id: Optional[int] = None,
    only_screenshots: Optional[bool] = None,
    only_favorites: Optional[bool] = None,
    media_type: Optional[str] = None,
    year: Optional[int] = None,
    album_id: Optional[int] = None,
    search: Optional[str] = None,
    hide_live_companions: bool = True,
    sort: str = "desc",
    limit: int = 240,
    offset: int = 0,
) -> Tuple[List[Dict[str, Any]], int]:
    clauses: List[str] = ["i.deleted_at IS NULL"]
    params: List[Any] = []
    joins = "LEFT JOIN topics t ON t.topic_id = i.topic_id"

    if album_id is not None:
        joins += " INNER JOIN album_items ai ON ai.item_id = i.id"
        clauses.append("ai.album_id = ?")
        params.append(album_id)
    if topic_id is not None:
        clauses.append("i.topic_id = ?")
        params.append(topic_id)
    if only_screenshots is True:
        clauses.append("i.is_screenshot = 1")
    elif only_screenshots is False:
        clauses.append("i.is_screenshot = 0")
    if only_favorites is True:
        clauses.append("i.is_favorite = 1")
    if media_type in ("photo", "video"):
        clauses.append("i.media_type = ?")
        params.append(media_type)
    if year is not None:
        clauses.append("substr(i.taken_at, 1, 4) = ?")
        params.append(str(year))
    if hide_live_companions:
        clauses.append(
            "i.id NOT IN (SELECT live_video_id FROM items WHERE live_video_id IS NOT NULL AND deleted_at IS NULL)"
        )
    if search and search.strip():
        q_raw = search.strip()
        like = f"%{_escape_like(q_raw.casefold())}%"
        search_or = [
            "ULOWER(i.filename) LIKE ? ESCAPE '\\'",
            "ULOWER(COALESCE(i.tags, '')) LIKE ? ESCAPE '\\'",
            "ULOWER(COALESCE(t.title, '')) LIKE ? ESCAPE '\\'",
            "ULOWER(COALESCE(i.camera, '')) LIKE ? ESCAPE '\\'",
            "ULOWER(COALESCE(i.ocr_text, '')) LIKE ? ESCAPE '\\'",
        ]
        params.extend([like, like, like, like, like])
        matched_months, matched_year = _match_month_filters(q_raw)
        if matched_months:
            if matched_year:
                ym_vals = [f"{matched_year}-{mm}" for mm in matched_months]
                ph = ",".join("?" for _ in ym_vals)
                search_or.append(f"substr(i.taken_at, 1, 7) IN ({ph})")
                params.extend(ym_vals)
            else:
                ph = ",".join("?" for _ in matched_months)
                search_or.append(f"substr(i.taken_at, 6, 2) IN ({ph})")
                params.extend(matched_months)
        if _is_screenshot_search(q_raw):
            search_or.append("i.is_screenshot = 1")
        clauses.append("(" + " OR ".join(search_or) + ")")

    order_sql = "ORDER BY i.taken_at ASC, i.msg_id ASC" if str(sort).lower() == "asc" else "ORDER BY i.taken_at DESC, i.msg_id DESC"
    where_sql = f"WHERE {' AND '.join(clauses)}"
    count_q = f"SELECT COUNT(*) AS cnt FROM items i {joins} {where_sql}"
    query = f"""
        SELECT i.*, t.title AS topic_title
        FROM items i
        {joins}
        {where_sql}
        {order_sql}
        LIMIT ? OFFSET ?
    """

    with get_conn() as conn:
        total = int(conn.execute(count_q, params).fetchone()["cnt"])
        rows = conn.execute(query, params + [limit, offset]).fetchall()
        return [_row_to_item_dict(r) for r in rows], total


def get_years() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT substr(taken_at, 1, 4) AS year, COUNT(*) AS count
            FROM items
            WHERE deleted_at IS NULL
              AND id NOT IN (SELECT live_video_id FROM items WHERE live_video_id IS NOT NULL AND deleted_at IS NULL)
            GROUP BY year
            ORDER BY year DESC
            """
        ).fetchall()
        return [{"year": int(r["year"]), "count": int(r["count"])} for r in rows if (r["year"] or "").isdigit()]


def get_memories(now_dt: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """On This Day memories from previous years (includes Feb 29 photos on Feb 28 in non-leap years)."""
    now = now_dt or datetime.now()
    cur_year = now.year
    if now.month == 2 and now.day == 28 and not calendar.isleap(cur_year):
        md_vals = ["02-28", "02-29"]
        md_clause = "substr(i.taken_at, 6, 5) IN (?, ?)"
    else:
        md_vals = [now.strftime("%m-%d")]
        md_clause = "substr(i.taken_at, 6, 5) = ?"
    with get_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT i.*, t.title AS topic_title, (? - CAST(substr(i.taken_at, 1, 4) AS INTEGER)) AS years_ago
            FROM items i
            LEFT JOIN topics t ON t.topic_id = i.topic_id
            WHERE i.deleted_at IS NULL
              AND {md_clause}
              AND CAST(substr(i.taken_at, 1, 4) AS INTEGER) < ?
              AND i.media_type = 'photo'
              AND i.is_screenshot = 0
              AND i.id NOT IN (SELECT live_video_id FROM items WHERE live_video_id IS NOT NULL AND deleted_at IS NULL)
            ORDER BY i.taken_at DESC
            LIMIT 200
            """,
            [cur_year, *md_vals, cur_year],
        ).fetchall()
        return [_row_to_item_dict(r) for r in rows]


def get_places(limit: int = 1000) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT i.*, t.title AS topic_title
            FROM items i
            LEFT JOIN topics t ON t.topic_id = i.topic_id
            WHERE i.deleted_at IS NULL
              AND i.gps_lat IS NOT NULL AND i.gps_lon IS NOT NULL
              AND i.id NOT IN (SELECT live_video_id FROM items WHERE live_video_id IS NOT NULL AND deleted_at IS NULL)
            ORDER BY i.taken_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [_row_to_item_dict(r) for r in rows]


# Albums CRUD
def list_albums() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT
                a.id,
                a.name,
                COUNT(i.id) AS item_count,
                COALESCE(SUM(i.file_size), 0) AS total_size,
                SUM(CASE WHEN i.media_type = 'photo' THEN 1 ELSE 0 END) AS photo_count,
                SUM(CASE WHEN i.media_type = 'video' THEN 1 ELSE 0 END) AS video_count,
                SUM(CASE WHEN i.file_size > 20971520 THEN 1 ELSE 0 END) AS large_count,
                MIN(i.taken_at) AS min_date,
                MAX(i.taken_at) AS max_date,
                (
                    SELECT i2.thumb_path
                    FROM album_items ai2
                    JOIN items i2 ON i2.id = ai2.item_id
                    WHERE ai2.album_id = a.id
                      AND i2.deleted_at IS NULL
                      AND i2.thumb_path IS NOT NULL
                    ORDER BY i2.taken_at DESC
                    LIMIT 1
                ) AS cover_thumb
            FROM albums a
            LEFT JOIN album_items ai ON ai.album_id = a.id
            LEFT JOIN items i ON i.id = ai.item_id AND i.deleted_at IS NULL
            GROUP BY a.id
            ORDER BY a.name ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]


def _get_json_meta_list(conn: sqlite3.Connection, key: str) -> List[Any]:
    row = conn.execute("SELECT value FROM db_meta WHERE key = ?", (key,)).fetchone()
    if not row or not row["value"]:
        return []
    try:
        val = json.loads(str(row["value"]))
        return val if isinstance(val, list) else []
    except Exception:
        return []


def _set_json_meta_list(conn: sqlite3.Connection, key: str, items: List[Any]) -> None:
    if not items:
        conn.execute("DELETE FROM db_meta WHERE key = ?", (key,))
    else:
        conn.execute(
            "INSERT OR REPLACE INTO db_meta (key, value) VALUES (?, ?)",
            (key, json.dumps(items, ensure_ascii=False)),
        )


def get_cloud_album_deltas() -> Tuple[List[str], List[Dict[str, Any]]]:
    with get_conn() as conn:
        del_albs = [str(x) for x in _get_json_meta_list(conn, "cloud_sync_deleted_albums") if str(x).strip()]
        rem_items = [
            x for x in _get_json_meta_list(conn, "cloud_sync_removed_album_items")
            if isinstance(x, dict) and x.get("album_name") and int(x.get("item_msg_id") or 0) > 0
        ]
        return del_albs, rem_items


def clear_cloud_album_deltas() -> None:
    with write_conn() as conn:
        conn.execute("DELETE FROM db_meta WHERE key IN ('cloud_sync_deleted_albums', 'cloud_sync_removed_album_items')")


def create_album(name: str) -> Dict[str, Any]:
    clean = name.strip()
    if not clean:
        from .i18n import bt

        raise ValueError(bt("err_album_empty"))
    with write_conn() as conn:
        conn.execute("INSERT OR IGNORE INTO albums (name) VALUES (?)", (clean,))
        del_albs = [x for x in _get_json_meta_list(conn, "cloud_sync_deleted_albums") if x != clean]
        _set_json_meta_list(conn, "cloud_sync_deleted_albums", del_albs)
        _bump_db_revision(conn)
        row = conn.execute("SELECT id, name FROM albums WHERE name = ?", (clean,)).fetchone()
        return dict(row)


def delete_album(album_id: int) -> None:
    with write_conn() as conn:
        row = conn.execute("SELECT name FROM albums WHERE id = ?", (album_id,)).fetchone()
        conn.execute("DELETE FROM album_items WHERE album_id = ?", (album_id,))
        conn.execute("DELETE FROM albums WHERE id = ?", (album_id,))
        if row and row["name"]:
            alb_name = str(row["name"])
            del_albs = [x for x in _get_json_meta_list(conn, "cloud_sync_deleted_albums") if x != alb_name]
            del_albs.append(alb_name)
            _set_json_meta_list(conn, "cloud_sync_deleted_albums", del_albs)
            rem_items = [
                x for x in _get_json_meta_list(conn, "cloud_sync_removed_album_items")
                if isinstance(x, dict) and x.get("album_name") != alb_name
            ]
            _set_json_meta_list(conn, "cloud_sync_removed_album_items", rem_items)
        _bump_db_revision(conn)


def add_items_to_album(album_id: int, item_ids: List[int]) -> int:
    added = 0
    with write_conn() as conn:
        alb = conn.execute("SELECT name FROM albums WHERE id = ?", (album_id,)).fetchone()
        alb_name = str(alb["name"]) if (alb and alb["name"]) else ""
        added_mids: set[int] = set()
        for iid in item_ids:
            cur = conn.execute(
                "INSERT OR IGNORE INTO album_items (album_id, item_id) VALUES (?, ?)",
                (album_id, iid),
            )
            if cur.rowcount:
                added += cur.rowcount
                if alb_name:
                    mr = conn.execute("SELECT msg_id FROM items WHERE id = ?", (iid,)).fetchone()
                    if mr and mr["msg_id"]:
                        added_mids.add(int(mr["msg_id"]))
        if added:
            if alb_name and added_mids:
                rem_items = [
                    x for x in _get_json_meta_list(conn, "cloud_sync_removed_album_items")
                    if not (isinstance(x, dict) and x.get("album_name") == alb_name and int(x.get("item_msg_id") or 0) in added_mids)
                ]
                _set_json_meta_list(conn, "cloud_sync_removed_album_items", rem_items)
            _bump_db_revision(conn)
    return added


def remove_items_from_album(album_id: int, item_ids: List[int]) -> int:
    if not item_ids:
        return 0
    removed = 0
    with write_conn() as conn:
        alb = conn.execute("SELECT name FROM albums WHERE id = ?", (album_id,)).fetchone()
        alb_name = str(alb["name"]) if (alb and alb["name"]) else ""
        removed_mids: List[int] = []
        for iid in item_ids:
            cur = conn.execute(
                "DELETE FROM album_items WHERE album_id = ? AND item_id = ?",
                (album_id, iid),
            )
            if cur.rowcount:
                removed += cur.rowcount
                if alb_name:
                    mr = conn.execute("SELECT msg_id FROM items WHERE id = ?", (iid,)).fetchone()
                    if mr and mr["msg_id"]:
                        removed_mids.append(int(mr["msg_id"]))
        if removed:
            if alb_name and removed_mids:
                rem_items = [x for x in _get_json_meta_list(conn, "cloud_sync_removed_album_items") if isinstance(x, dict)]
                existing_pairs = {(str(x.get("album_name")), int(x.get("item_msg_id") or 0)) for x in rem_items}
                for mid in removed_mids:
                    if (alb_name, mid) not in existing_pairs:
                        rem_items.append({"album_name": alb_name, "item_msg_id": mid})
                        existing_pairs.add((alb_name, mid))
                _set_json_meta_list(conn, "cloud_sync_removed_album_items", rem_items)
            _bump_db_revision(conn)
    return removed


def get_item_by_id(item_id: int) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT i.*, t.title AS topic_title
            FROM items i
            LEFT JOIN topics t ON t.topic_id = i.topic_id
            WHERE i.id = ?
            """,
            (item_id,),
        ).fetchone()
        return _row_to_item_dict(row) if row else None


def get_items_by_ids(item_ids: List[int], include_deleted: bool = True) -> List[Dict[str, Any]]:
    if not item_ids:
        return []
    clean_ids = [int(i) for i in item_ids]
    extra = "" if include_deleted else " AND deleted_at IS NULL"
    out: List[Dict[str, Any]] = []
    with get_conn() as conn:
        for chunk in _iter_id_chunks(clean_ids):
            placeholders = ",".join("?" for _ in chunk)
            rows = conn.execute(
                f"SELECT * FROM items WHERE id IN ({placeholders}){extra}",
                chunk,
            ).fetchall()
            out.extend(_row_to_item_dict(r) for r in rows)
    return out


def get_item_thumb_info(thumb_path: str) -> Optional[Dict[str, Any]]:
    """Looks up item metadata + optional thumb_blob for lazy thumbnail recovery."""
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT id, msg_id, media_type, file_size, bot_file_id, thumb_file_id, thumb_blob
            FROM items
            WHERE thumb_path = ?
            LIMIT 1
            """,
            (thumb_path,),
        ).fetchone()
        return dict(row) if row else None


def _append_meta_msg_ids(conn: sqlite3.Connection, meta_key: str, msg_ids: List[int]) -> None:
    clean = [int(m) for m in msg_ids if m and int(m) > 0]
    if not clean:
        return
    row = conn.execute("SELECT value FROM db_meta WHERE key = ?", (meta_key,)).fetchone()
    existing: set[int] = set()
    if row and row["value"]:
        for part in str(row["value"]).split(","):
            part = part.strip()
            if part.isdigit():
                existing.add(int(part))
    existing.update(clean)
    val = ",".join(str(x) for x in sorted(existing))
    conn.execute(
        "INSERT OR REPLACE INTO db_meta (key, value) VALUES (?, ?)",
        (meta_key, val),
    )


def remove_meta_msg_ids(meta_key: str, handled: List[int]) -> None:
    """Atomically removes handled msg_ids from a comma-separated db_meta list (prevents lost-update races)."""
    if not handled:
        return
    handled_set = {int(x) for x in handled}
    with write_conn() as conn:
        row = conn.execute("SELECT value FROM db_meta WHERE key = ?", (meta_key,)).fetchone()
        remaining: List[int] = []
        if row and row["value"]:
            for part in str(row["value"]).split(","):
                part = part.strip()
                if part.isdigit():
                    val = int(part)
                    if val > 0 and val not in handled_set:
                        remaining.append(val)
        val = ",".join(str(x) for x in sorted(set(remaining)))
        conn.execute(
            "INSERT OR REPLACE INTO db_meta (key, value) VALUES (?, ?)",
            (meta_key, val),
        )


def has_other_item_with_thumb(thumb_path: str, exclude_ids: List[int]) -> bool:
    """Returns True if any remaining DB item still references the same thumbnail file."""
    if not thumb_path:
        return False
    clean_excl = sorted({int(i) for i in exclude_ids})
    with get_conn() as conn:
        if not clean_excl:
            row = conn.execute("SELECT 1 FROM items WHERE thumb_path = ? LIMIT 1", (thumb_path,)).fetchone()
            return row is not None
        excl_set = set(clean_excl)
        rows = conn.execute("SELECT id FROM items WHERE thumb_path = ?", (thumb_path,)).fetchall()
        return any(int(r["id"]) not in excl_set for r in rows)


def _mark_ids_dirty(conn: sqlite3.Connection, item_ids: List[int]) -> None:
    if not item_ids:
        return
    now_sec = int(time.time())
    msg_ids: List[int] = []
    for chunk in _iter_id_chunks([int(i) for i in item_ids]):
        ph = ",".join("?" for _ in chunk)
        conn.execute(f"UPDATE items SET local_updated_at = ? WHERE id IN ({ph})", [now_sec, *chunk])
        rows = conn.execute(f"SELECT msg_id FROM items WHERE id IN ({ph})", chunk).fetchall()
        msg_ids.extend(int(r["msg_id"]) for r in rows if r["msg_id"])
    _append_meta_msg_ids(conn, "cloud_sync_dirty_msg_ids", msg_ids)


def toggle_favorite(item_id: int) -> Optional[bool]:
    with write_conn() as conn:
        row = conn.execute(
            "SELECT is_favorite, msg_id FROM items WHERE id = ? AND deleted_at IS NULL",
            (item_id,),
        ).fetchone()
        if not row:
            return None
        new_val = 0 if row["is_favorite"] else 1
        conn.execute(
            "UPDATE items SET is_favorite = ?, local_updated_at = ? WHERE id = ?",
            (new_val, int(time.time()), item_id),
        )
        if row["msg_id"]:
            _append_meta_msg_ids(conn, "cloud_sync_dirty_msg_ids", [int(row["msg_id"])])
        _bump_db_revision(conn)
        return bool(new_val)


def update_item_tags(item_id: int, tags: str) -> Optional[str]:
    cleaned = " ".join(t if t.startswith("#") else f"#{t}" for t in tags.replace(",", " ").split() if t.strip())
    with write_conn() as conn:
        cur = conn.execute("UPDATE items SET tags = ? WHERE id = ? AND deleted_at IS NULL", (cleaned, item_id))
        if cur.rowcount == 0:
            return None
        _mark_ids_dirty(conn, [int(item_id)])
        _bump_db_revision(conn)
        return cleaned


def add_tag_to_items(item_ids: List[int], raw_tag: str) -> int:
    new_tags = [t if t.startswith("#") else f"#{t}" for t in raw_tag.replace(",", " ").split() if t.strip()]
    if not new_tags or not item_ids:
        return 0
    updated = 0
    updated_ids: List[int] = []
    with get_conn() as conn:
        for iid in item_ids:
            row = conn.execute("SELECT tags FROM items WHERE id = ? AND deleted_at IS NULL", (iid,)).fetchone()
            if not row:
                continue
            existing = [t for t in (row["tags"] or "").split() if t.strip()]
            for nt in new_tags:
                if nt not in existing:
                    existing.append(nt)
            conn.execute("UPDATE items SET tags = ? WHERE id = ?", (" ".join(existing), iid))
            updated += 1
            updated_ids.append(int(iid))
        if updated:
            _mark_ids_dirty(conn, updated_ids)
            _bump_db_revision(conn)
    return updated


# --- Trash (24-hour "Недавно удалённые") ---
def _expand_with_live_companions(conn: sqlite3.Connection, item_ids: List[int]) -> List[int]:
    if not item_ids:
        return []
    clean_ids = sorted({int(i) for i in item_ids})
    expanded = set(clean_ids)
    for chunk in _iter_id_chunks(clean_ids):
        placeholders = ",".join("?" for _ in chunk)
        rows = conn.execute(
            f"SELECT id, live_video_id FROM items WHERE id IN ({placeholders})",
            chunk,
        ).fetchall()
        for r in rows:
            if r["live_video_id"] is not None:
                expanded.add(int(r["live_video_id"]))
    return sorted(expanded)


def soft_delete_items(item_ids: List[int]) -> List[int]:
    """Moves items (and any paired Live Photo .MOV companions) to Trash instantly using UTC timestamp."""
    if not item_ids:
        return []
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with write_conn() as conn:
        expanded = _expand_with_live_companions(conn, item_ids)
        if not expanded:
            return []
        changed = 0
        for chunk in _iter_id_chunks(expanded):
            placeholders = ",".join("?" for _ in chunk)
            cur = conn.execute(
                f"UPDATE items SET deleted_at = ? WHERE id IN ({placeholders}) AND deleted_at IS NULL",
                [now_iso, *chunk],
            )
            changed += cur.rowcount or 0
        if changed:
            _mark_ids_dirty(conn, expanded)
            _bump_db_revision(conn)
        return expanded


def list_trash_items() -> List[Dict[str, Any]]:
    """Lists trashed items (hiding paired live_video_id companions) with remaining hours out of 24h."""
    now_utc = datetime.now(timezone.utc)
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT i.*, t.title AS topic_title
            FROM items i
            LEFT JOIN topics t ON t.topic_id = i.topic_id
            WHERE i.deleted_at IS NOT NULL
              AND i.id NOT IN (
                  SELECT live_video_id FROM items
                  WHERE live_video_id IS NOT NULL AND deleted_at IS NOT NULL
              )
            ORDER BY i.deleted_at DESC, i.id DESC
            """
        ).fetchall()

    items: List[Dict[str, Any]] = []
    for r in rows:
        d = _row_to_item_dict(r)
        hours_left = TRASH_RETENTION_HOURS
        del_dt = _parse_deleted_at_utc(d["deleted_at"])
        if del_dt is not None:
            elapsed_h = (now_utc - del_dt).total_seconds() / 3600.0
            hours_left = min(TRASH_RETENTION_HOURS, max(0.0, round(TRASH_RETENTION_HOURS - elapsed_h, 1)))
        d["hours_left"] = hours_left
        items.append(d)
    return items


def restore_trash_items(item_ids: Optional[List[int]] = None) -> int:
    """Restores specified items (+ paired live_video_id) or all trashed items back to gallery."""
    now_sec = int(time.time())
    with write_conn() as conn:
        if item_ids is None:
            msg_rows = conn.execute("SELECT msg_id FROM items WHERE deleted_at IS NOT NULL").fetchall()
            cur = conn.execute(
                "UPDATE items SET deleted_at = NULL, local_updated_at = ? WHERE deleted_at IS NOT NULL",
                (now_sec,),
            )
            if cur.rowcount:
                _append_meta_msg_ids(conn, "cloud_sync_dirty_msg_ids", [int(r["msg_id"]) for r in msg_rows if r["msg_id"]])
                _bump_db_revision(conn)
            return cur.rowcount
        expanded = _expand_with_live_companions(conn, item_ids)
        if not expanded:
            return 0
        total_restored = 0
        for chunk in _iter_id_chunks(expanded):
            placeholders = ",".join("?" for _ in chunk)
            cur = conn.execute(
                f"UPDATE items SET deleted_at = NULL, local_updated_at = ? WHERE id IN ({placeholders}) AND deleted_at IS NOT NULL",
                [now_sec, *chunk],
            )
            total_restored += int(cur.rowcount or 0)
        if total_restored:
            _mark_ids_dirty(conn, expanded)
            _bump_db_revision(conn)
        return total_restored


def apply_cloud_changes_payload(payload: Dict[str, Any], clock_offset_sec: int = 0) -> Dict[str, int]:
    """Applies compacted phone mutations (from /api/sync/changes or tg_cloud_phone_backup_*.json.gz) onto local SQLite."""
    from .config import THUMBS_DIR

    item_changes = payload.get("item_changes") if isinstance(payload.get("item_changes"), list) else []
    album_changes = payload.get("album_changes") if isinstance(payload.get("album_changes"), list) else []
    similar_changes = payload.get("similar_changes") if isinstance(payload.get("similar_changes"), list) else []
    albums_snapshot = payload.get("albums_snapshot") if isinstance(payload.get("albums_snapshot"), list) else []

    applied_items = 0
    purged_items = 0
    uploaded_items = 0
    applied_albums = 0
    applied_similar = 0
    thumbs_to_unlink: List[str] = []
    handled_dirty_mids: List[int] = []
    handled_deleted_mids: List[int] = []

    with write_conn() as conn:
        dirty_row = conn.execute("SELECT value FROM db_meta WHERE key = 'cloud_sync_dirty_msg_ids'").fetchone()
        dirty_set = {
            int(p.strip()) for p in str(dirty_row["value"] if dirty_row else "").split(",") if p.strip().isdigit()
        }
        del_row = conn.execute("SELECT value FROM db_meta WHERE key = 'cloud_sync_deleted_msg_ids'").fetchone()
        local_deleted_set = {
            int(p.strip()) for p in str(del_row["value"] if del_row else "").split(",") if p.strip().isdigit()
        }

        pending_live_links: List[Tuple[int, int]] = []
        for chg in item_changes:
            if not isinstance(chg, dict):
                continue
            mid = int(chg.get("msg_id") or 0)
            if mid <= 0:
                continue
            op = str(chg.get("op") or "patch")
            cloud_ts = int(chg.get("updated_at") or 0)

            if op == "purge":
                row = conn.execute("SELECT id, thumb_path FROM items WHERE msg_id = ?", (mid,)).fetchone()
                if row:
                    iid = int(row["id"])
                    t_path = str(row["thumb_path"] or "").strip()
                    conn.execute("DELETE FROM album_items WHERE item_id = ?", (iid,))
                    conn.execute("DELETE FROM similar_ignored WHERE item_id = ?", (iid,))
                    conn.execute("UPDATE items SET live_video_id = NULL WHERE live_video_id = ?", (iid,))
                    conn.execute("DELETE FROM items WHERE id = ?", (iid,))
                    if t_path:
                        other = conn.execute("SELECT 1 FROM items WHERE thumb_path = ? LIMIT 1", (t_path,)).fetchone()
                        if not other:
                            thumbs_to_unlink.append(t_path)
                    purged_items += 1
                handled_dirty_mids.append(mid)
                handled_deleted_mids.append(mid)

            elif op == "upload":
                if mid in local_deleted_set:
                    continue
                it = chg.get("item") if isinstance(chg.get("item"), dict) else {}
                topic_obj = it.get("topic") if isinstance(it.get("topic"), dict) else {}
                tid = int(it.get("topic_id") or topic_obj.get("topic_id") or 0)
                if tid <= 0:
                    continue
                t_title = str(topic_obj.get("title") or "").strip() or f"Topic {tid}"
                t_kind = str(topic_obj.get("kind") or "month")
                t_year = int(topic_obj["year"]) if topic_obj.get("year") is not None else None
                t_month = int(topic_obj["month"]) if topic_obj.get("month") is not None else None
                conn.execute(
                    """INSERT INTO topics (topic_id, title, kind, year, month)
                       VALUES (?, ?, ?, ?, ?)
                       ON CONFLICT(topic_id) DO UPDATE SET
                         title = COALESCE(NULLIF(excluded.title, ''), topics.title),
                         kind = COALESCE(excluded.kind, topics.kind),
                         year = COALESCE(excluded.year, topics.year),
                         month = COALESCE(excluded.month, topics.month)""",
                    (tid, t_title, t_kind, t_year, t_month),
                )
                existing_item = conn.execute(
                    "SELECT id, thumb_path, local_updated_at FROM items WHERE msg_id = ?", (mid,)
                ).fetchone()
                keep_local_edits = False
                if existing_item and mid in dirty_set:
                    local_adj = int(existing_item["local_updated_at"] or 0) + int(clock_offset_sec)
                    if local_adj > cloud_ts > 0:
                        keep_local_edits = True
                default_thumb = (
                    existing_item["thumb_path"]
                    if (existing_item and existing_item["thumb_path"])
                    else f"cloud_{mid}.jpg"
                )
                fav_val = 1 if chg.get("is_favorite", it.get("is_favorite")) else 0
                tags_val = str(chg.get("tags") if "tags" in chg else (it.get("tags") or ""))
                del_val = chg.get("deleted_at") if "deleted_at" in chg else it.get("deleted_at")
                if not (existing_item and keep_local_edits):
                    conn.execute(
                        """INSERT INTO items (
                             msg_id, topic_id, filename, media_type, mime_type, file_size,
                             sha256, width, height, taken_at, is_screenshot, is_favorite,
                             tags, thumb_path, duration, camera, gps_lat, gps_lon,
                             bot_file_id, thumb_file_id, dhash, uploaded_at, deleted_at
                           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, COALESCE(?, CURRENT_TIMESTAMP), ?)
                           ON CONFLICT(msg_id) DO UPDATE SET
                             topic_id = excluded.topic_id,
                             filename = excluded.filename,
                             media_type = excluded.media_type,
                             mime_type = COALESCE(excluded.mime_type, items.mime_type),
                             file_size = CASE WHEN excluded.file_size > 0 THEN excluded.file_size ELSE items.file_size END,
                             is_favorite = excluded.is_favorite,
                             tags = excluded.tags,
                             bot_file_id = COALESCE(excluded.bot_file_id, items.bot_file_id),
                             thumb_file_id = COALESCE(excluded.thumb_file_id, items.thumb_file_id),
                             deleted_at = excluded.deleted_at""",
                        (
                            mid,
                            tid,
                            str(it.get("filename") or f"photo_{mid}.jpg"),
                            str(it.get("media_type") or "photo"),
                            it.get("mime_type"),
                            int(it.get("file_size") or 0),
                            it.get("sha256"),
                            it.get("width"),
                            it.get("height"),
                            str(it.get("taken_at") or datetime.now(timezone.utc).isoformat(timespec="seconds")[:19]),
                            1 if it.get("is_screenshot") else 0,
                            fav_val,
                            tags_val,
                            default_thumb,
                            it.get("duration"),
                            it.get("camera"),
                            it.get("gps_lat"),
                            it.get("gps_lon"),
                            it.get("bot_file_id"),
                            it.get("thumb_file_id"),
                            it.get("dhash"),
                            it.get("uploaded_at"),
                            del_val,
                        ),
                    )
                    handled_dirty_mids.append(mid)
                    uploaded_items += 1
                lv_mid = int(it.get("live_video_msg_id") or 0)
                if lv_mid > 0:
                    pending_live_links.append((mid, lv_mid))

            else:  # op == "patch"
                row = conn.execute(
                    "SELECT id, local_updated_at FROM items WHERE msg_id = ?", (mid,)
                ).fetchone()
                if not row:
                    continue
                if mid in dirty_set and cloud_ts > 0:
                    local_adj = int(row["local_updated_at"] or 0) + int(clock_offset_sec)
                    if local_adj > cloud_ts:
                        continue
                conn.execute(
                    "UPDATE items SET is_favorite = ?, tags = ?, deleted_at = ? WHERE id = ?",
                    (
                        1 if chg.get("is_favorite") else 0,
                        str(chg.get("tags") or ""),
                        chg.get("deleted_at") or None,
                        int(row["id"]),
                    ),
                )
                handled_dirty_mids.append(mid)
                applied_items += 1

        for photo_mid, video_mid in pending_live_links:
            v_row = conn.execute("SELECT id FROM items WHERE msg_id = ?", (video_mid,)).fetchone()
            if v_row:
                conn.execute(
                    "UPDATE items SET live_video_id = ? WHERE msg_id = ?",
                    (int(v_row["id"]), photo_mid),
                )

        if album_changes:
            del_albs_meta = [str(x) for x in _get_json_meta_list(conn, "cloud_sync_deleted_albums")]
            for achg in album_changes:
                if not isinstance(achg, dict):
                    continue
                aop = str(achg.get("op") or "")
                aname = str(achg.get("album_name") or "").strip()
                if not aname:
                    continue
                if aop == "album_upsert":
                    conn.execute(
                        "INSERT OR IGNORE INTO albums (name, created_at) VALUES (?, COALESCE(?, CURRENT_TIMESTAMP))",
                        (aname, achg.get("created_at")),
                    )
                    del_albs_meta = [x for x in del_albs_meta if x != aname]
                    applied_albums += 1
                elif aop == "album_delete":
                    arow = conn.execute("SELECT id FROM albums WHERE name = ?", (aname,)).fetchone()
                    if arow:
                        conn.execute("DELETE FROM album_items WHERE album_id = ?", (int(arow["id"]),))
                        conn.execute("DELETE FROM albums WHERE id = ?", (int(arow["id"]),))
                        applied_albums += 1
                elif aop in ("item_add", "item_remove"):
                    mid = int(achg.get("msg_id") or 0)
                    if mid <= 0:
                        continue
                    irow = conn.execute("SELECT id FROM items WHERE msg_id = ?", (mid,)).fetchone()
                    if not irow:
                        continue
                    if aop == "item_add":
                        conn.execute("INSERT OR IGNORE INTO albums (name) VALUES (?)", (aname,))
                        arow = conn.execute("SELECT id FROM albums WHERE name = ?", (aname,)).fetchone()
                        if arow:
                            conn.execute(
                                "INSERT OR IGNORE INTO album_items (album_id, item_id) VALUES (?, ?)",
                                (int(arow["id"]), int(irow["id"])),
                            )
                            applied_albums += 1
                    else:
                        arow = conn.execute("SELECT id FROM albums WHERE name = ?", (aname,)).fetchone()
                        if arow:
                            conn.execute(
                                "DELETE FROM album_items WHERE album_id = ? AND item_id = ?",
                                (int(arow["id"]), int(irow["id"])),
                            )
                            applied_albums += 1
            _set_json_meta_list(conn, "cloud_sync_deleted_albums", del_albs_meta)
        elif albums_snapshot:
            for asnap in albums_snapshot:
                if not isinstance(asnap, dict):
                    continue
                aname = str(asnap.get("name") or "").strip()
                if not aname:
                    continue
                conn.execute(
                    "INSERT OR IGNORE INTO albums (name, created_at) VALUES (?, COALESCE(?, CURRENT_TIMESTAMP))",
                    (aname, asnap.get("created_at")),
                )
                arow = conn.execute("SELECT id FROM albums WHERE name = ?", (aname,)).fetchone()
                if arow and isinstance(asnap.get("items"), list):
                    for entry in asnap["items"]:
                        mid = int((entry.get("msg_id") if isinstance(entry, dict) else entry) or 0)
                        if mid > 0:
                            irow = conn.execute("SELECT id FROM items WHERE msg_id = ?", (mid,)).fetchone()
                            if irow:
                                conn.execute(
                                    "INSERT OR IGNORE INTO album_items (album_id, item_id) VALUES (?, ?)",
                                    (int(arow["id"]), int(irow["id"])),
                                )
                                applied_albums += 1

        for schg in similar_changes:
            mid = int((schg.get("msg_id") if isinstance(schg, dict) else schg) or 0)
            if mid <= 0:
                continue
            irow = conn.execute("SELECT id FROM items WHERE msg_id = ?", (mid,)).fetchone()
            if irow:
                conn.execute("INSERT OR IGNORE INTO similar_ignored (item_id) VALUES (?)", (int(irow["id"]),))
                applied_similar += 1

        if handled_dirty_mids:
            rem_dirty = sorted(dirty_set - set(handled_dirty_mids))
            if rem_dirty:
                conn.execute(
                    "INSERT OR REPLACE INTO db_meta (key, value) VALUES ('cloud_sync_dirty_msg_ids', ?)",
                    (",".join(str(x) for x in rem_dirty),),
                )
            else:
                conn.execute("DELETE FROM db_meta WHERE key = 'cloud_sync_dirty_msg_ids'")
        if handled_deleted_mids:
            rem_del = sorted(local_deleted_set - set(handled_deleted_mids))
            if rem_del:
                conn.execute(
                    "INSERT OR REPLACE INTO db_meta (key, value) VALUES ('cloud_sync_deleted_msg_ids', ?)",
                    (",".join(str(x) for x in rem_del),),
                )
            else:
                conn.execute("DELETE FROM db_meta WHERE key = 'cloud_sync_deleted_msg_ids'")

        total_changes = applied_items + purged_items + uploaded_items + applied_albums + applied_similar
        if total_changes > 0:
            _bump_db_revision(conn)

    for t_name in thumbs_to_unlink:
        safe = Path(t_name).name
        if safe:
            try:
                (THUMBS_DIR / safe).unlink(missing_ok=True)
            except OSError:
                pass

    return {
        "applied_items": applied_items,
        "purged_items": purged_items,
        "uploaded_items": uploaded_items,
        "applied_albums": applied_albums,
        "applied_similar": applied_similar,
        "total_applied": applied_items + purged_items + uploaded_items + applied_albums + applied_similar,
    }


def get_trash_items_for_purge(
    item_ids: Optional[List[int]] = None,
    older_than_hours: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """Returns trashed items (expanded with paired live_video_id) ready for permanent Telegram deletion."""
    with get_conn() as conn:
        if item_ids is not None:
            expanded = _expand_with_live_companions(conn, item_ids)
            if not expanded:
                return []
            out: List[Dict[str, Any]] = []
            for chunk in _iter_id_chunks(expanded):
                placeholders = ",".join("?" for _ in chunk)
                rows = conn.execute(
                    f"SELECT * FROM items WHERE id IN ({placeholders}) AND deleted_at IS NOT NULL",
                    chunk,
                ).fetchall()
                out.extend(_row_to_item_dict(r) for r in rows)
            return out

        if older_than_hours is not None:
            cutoff_utc = datetime.now(timezone.utc) - timedelta(hours=older_than_hours)
            rows = conn.execute(
                "SELECT id, deleted_at FROM items WHERE deleted_at IS NOT NULL"
            ).fetchall()
            base_ids: List[int] = []
            for r in rows:
                del_dt = _parse_deleted_at_utc(r["deleted_at"])
                if del_dt is not None and del_dt <= cutoff_utc:
                    base_ids.append(int(r["id"]))
            if not base_ids:
                return []
            expanded = _expand_with_live_companions(conn, base_ids)
            out = []
            for chunk in _iter_id_chunks(expanded):
                placeholders = ",".join("?" for _ in chunk)
                full_rows = conn.execute(
                    f"SELECT * FROM items WHERE id IN ({placeholders}) AND deleted_at IS NOT NULL",
                    chunk,
                ).fetchall()
                out.extend(_row_to_item_dict(r) for r in full_rows)
            return out

        rows = conn.execute("SELECT * FROM items WHERE deleted_at IS NOT NULL").fetchall()
        return [_row_to_item_dict(r) for r in rows]


def delete_item_by_id(item_id: int) -> None:
    delete_items_by_ids([item_id])


def delete_items_by_ids(item_ids: List[int]) -> None:
    if not item_ids:
        return
    clean_ids = sorted({int(i) for i in item_ids})
    with write_conn() as conn:
        deleted_msg_ids: List[int] = []
        for chunk in _iter_id_chunks(clean_ids):
            placeholders = ",".join("?" for _ in chunk)
            rows = conn.execute(f"SELECT msg_id FROM items WHERE id IN ({placeholders})", chunk).fetchall()
            deleted_msg_ids.extend(int(r["msg_id"]) for r in rows if r["msg_id"])
            conn.execute(f"DELETE FROM album_items WHERE item_id IN ({placeholders})", chunk)
            conn.execute(f"DELETE FROM similar_ignored WHERE item_id IN ({placeholders})", chunk)
            conn.execute(f"UPDATE items SET live_video_id = NULL WHERE live_video_id IN ({placeholders})", chunk)
            conn.execute(f"DELETE FROM items WHERE id IN ({placeholders})", chunk)
        _append_meta_msg_ids(conn, "cloud_sync_deleted_msg_ids", deleted_msg_ids)
        _bump_db_revision(conn)


def ignore_similar_items(item_ids: List[int]) -> int:
    if not item_ids:
        return 0
    with get_conn() as conn:
        conn.executemany(
            "INSERT OR IGNORE INTO similar_ignored (item_id) VALUES (?)",
            [(int(i),) for i in item_ids],
        )
        _bump_db_revision(conn)
    return len(item_ids)


def get_stats() -> Dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_items,
                SUM(CASE WHEN media_type = 'photo' THEN 1 ELSE 0 END) AS total_photos,
                SUM(CASE WHEN media_type = 'video' THEN 1 ELSE 0 END) AS total_videos,
                SUM(CASE WHEN is_screenshot = 1 THEN 1 ELSE 0 END) AS total_screenshots,
                SUM(CASE WHEN is_favorite = 1 THEN 1 ELSE 0 END) AS total_favorites,
                SUM(CASE WHEN gps_lat IS NOT NULL AND gps_lon IS NOT NULL THEN 1 ELSE 0 END) AS total_places,
                SUM(CASE WHEN ocr_text IS NOT NULL AND ocr_text != '' THEN 1 ELSE 0 END) AS total_ocr,
                COALESCE(SUM(file_size), 0) AS total_size
            FROM items
            WHERE deleted_at IS NULL
              AND id NOT IN (SELECT live_video_id FROM items WHERE live_video_id IS NOT NULL AND deleted_at IS NULL)
            """
        ).fetchone()
        trash_row = conn.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM items
            WHERE deleted_at IS NOT NULL
              AND id NOT IN (SELECT live_video_id FROM items WHERE live_video_id IS NOT NULL AND deleted_at IS NOT NULL)
            """
        ).fetchone()
        return {
            "total_items": row["total_items"] or 0,
            "total_photos": row["total_photos"] or 0,
            "total_videos": row["total_videos"] or 0,
            "total_screenshots": row["total_screenshots"] or 0,
            "total_favorites": row["total_favorites"] or 0,
            "total_places": row["total_places"] or 0,
            "total_ocr": row["total_ocr"] or 0,
            "total_size": row["total_size"] or 0,
            "total_trash": (trash_row["cnt"] or 0) if trash_row else 0,
        }


# --- Heavy (>49 MB) pending queue ---
def upsert_heavy_pending(entry: Dict[str, Any]) -> int:
    source_mode = "external" if entry.get("source_mode") == "external" else "heavy_dir"
    prepared_flag = 1 if entry.get("prepared", True) else 0
    folder_album = (entry.get("folder_album") or "").strip() or None
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO heavy_pending (
                local_path, filename, norm_name, file_size, sha256,
                media_type, mime_type, width, height, taken_at,
                is_screenshot, duration, camera, gps_lat, gps_lon, thumb_path, tags,
                source_mode, prepared, folder_album
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(local_path) DO UPDATE SET
                filename = excluded.filename,
                norm_name = excluded.norm_name,
                file_size = excluded.file_size,
                sha256 = COALESCE(excluded.sha256, heavy_pending.sha256),
                media_type = excluded.media_type,
                mime_type = excluded.mime_type,
                width = COALESCE(excluded.width, heavy_pending.width),
                height = COALESCE(excluded.height, heavy_pending.height),
                taken_at = excluded.taken_at,
                is_screenshot = excluded.is_screenshot,
                duration = COALESCE(excluded.duration, heavy_pending.duration),
                camera = COALESCE(excluded.camera, heavy_pending.camera),
                gps_lat = COALESCE(excluded.gps_lat, heavy_pending.gps_lat),
                gps_lon = COALESCE(excluded.gps_lon, heavy_pending.gps_lon),
                thumb_path = COALESCE(excluded.thumb_path, heavy_pending.thumb_path),
                tags = CASE WHEN excluded.tags != '' THEN excluded.tags ELSE heavy_pending.tags END,
                source_mode = excluded.source_mode,
                prepared = CASE
                    WHEN excluded.prepared = 1 THEN 1
                    WHEN heavy_pending.file_size = excluded.file_size AND heavy_pending.prepared = 1 THEN 1
                    ELSE 0
                END,
                folder_album = COALESCE(excluded.folder_album, heavy_pending.folder_album)
            """,
            (
                entry["local_path"],
                entry["filename"],
                entry["norm_name"],
                entry["file_size"],
                entry.get("sha256"),
                entry["media_type"],
                entry.get("mime_type"),
                entry.get("width"),
                entry.get("height"),
                entry["taken_at"],
                1 if entry.get("is_screenshot") else 0,
                entry.get("duration"),
                entry.get("camera"),
                entry.get("gps_lat"),
                entry.get("gps_lon"),
                entry.get("thumb_path"),
                entry.get("tags", ""),
                source_mode,
                prepared_flag,
                folder_album,
            ),
        )
        row = conn.execute(
            "SELECT id FROM heavy_pending WHERE local_path = ?",
            (entry["local_path"],),
        ).fetchone()
        return int(row["id"])


def list_heavy_pending(source_mode: Optional[str] = None) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        if source_mode in ("external", "heavy_dir"):
            rows = conn.execute(
                "SELECT * FROM heavy_pending WHERE source_mode = ? ORDER BY id ASC",
                (source_mode,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM heavy_pending ORDER BY id ASC").fetchall()
        return [dict(r) for r in rows]


def count_heavy_pending(source_mode: Optional[str] = None) -> int:
    with get_conn() as conn:
        if source_mode in ("external", "heavy_dir"):
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM heavy_pending WHERE source_mode = ?",
                (source_mode,),
            ).fetchone()
        else:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM heavy_pending").fetchone()
        return int(row["cnt"] or 0) if row else 0


def delete_heavy_pending(pending_id: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM heavy_pending WHERE id = ?", (pending_id,))


def delete_heavy_pending_by_path(local_path: str) -> int:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM heavy_pending WHERE local_path = ?", (local_path,))
        return int(cur.rowcount or 0)


def clear_heavy_pending(source_mode: Optional[str] = None) -> int:
    with get_conn() as conn:
        if source_mode in ("external", "heavy_dir"):
            cur = conn.execute("DELETE FROM heavy_pending WHERE source_mode = ?", (source_mode,))
        else:
            cur = conn.execute("DELETE FROM heavy_pending")
        return int(cur.rowcount or 0)


def match_heavy_pending(norm_name: str, file_size: int) -> Optional[Dict[str, Any]]:
    """Matches incoming Telegram document to heavy_pending strictly validating file_size whenever present."""
    with get_conn() as conn:
        if norm_name and file_size > 0:
            row = conn.execute(
                "SELECT * FROM heavy_pending WHERE norm_name = ? AND file_size = ? LIMIT 1",
                (norm_name, file_size),
            ).fetchone()
            if row:
                return dict(row)
        if file_size > 0:
            rows = conn.execute(
                "SELECT * FROM heavy_pending WHERE file_size = ?",
                (file_size,),
            ).fetchall()
            if len(rows) == 1:
                return dict(rows[0])
            # Never match by filename alone when Telegram reported a non-matching file_size!
            return None
        if norm_name:
            rows = conn.execute(
                "SELECT * FROM heavy_pending WHERE norm_name = ?",
                (norm_name,),
            ).fetchall()
            if len(rows) == 1:
                return dict(rows[0])
    return None
