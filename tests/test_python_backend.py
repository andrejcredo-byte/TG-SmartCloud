import io
import tempfile
import typing
import unicodedata
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image

from backend import config, db, media, similarity
import backend.server as server


class TestConfigAndNetwork(unittest.TestCase):
    def test_format_telegram_link(self):
        self.assertEqual(
            config.format_telegram_link(-1001234567890, 42, 7),
            "https://t.me/c/1234567890/7/42",
        )
        # topic_id <= 1 omits topic segment
        self.assertEqual(
            config.format_telegram_link(-1001234567890, 42, 1),
            "https://t.me/c/1234567890/42",
        )
        self.assertEqual(
            config.format_telegram_link(-1001234567890, 42, 0),
            "https://t.me/c/1234567890/42",
        )
        self.assertIsNone(config.format_telegram_link(None, 42, 7))

    def test_usable_lan_ip_filters_vpn_and_virtual(self):
        self.assertTrue(config._is_usable_lan_ip("192.168.1.42"))
        self.assertTrue(config._is_usable_lan_ip("10.0.0.15"))
        self.assertTrue(config._is_usable_lan_ip("172.16.5.2"))
        # VPN / Fake-IP / CGNAT / Loopback / Link-local must be rejected
        self.assertFalse(config._is_usable_lan_ip("198.18.0.1"))     # Clash / sing-box
        self.assertFalse(config._is_usable_lan_ip("100.64.12.34"))   # Tailscale / CGNAT
        self.assertFalse(config._is_usable_lan_ip("169.254.10.20"))  # APIPA
        self.assertFalse(config._is_usable_lan_ip("127.0.0.1"))      # Loopback
        self.assertFalse(config._is_usable_lan_ip("8.8.8.8"))        # Public

    def test_mdns_hostname_no_double_local(self):
        host = config.get_mdns_hostname()
        if host is not None:
            self.assertTrue(host.endswith(".local"))
            self.assertFalse(host.endswith(".local.local"))


class TestMediaExifAndThumbs(unittest.TestCase):
    def test_parse_iso6709(self):
        lat, lon = media._parse_iso6709("+50.4501+030.5234+179.00/")
        self.assertAlmostEqual(lat, 50.4501)
        self.assertAlmostEqual(lon, 30.5234)
        self.assertEqual(media._parse_iso6709("invalid"), (None, None))

    def test_parse_video_datetime(self):
        dt_apple = media._parse_video_datetime("2024-06-19T23:44:08+0300", is_apple_local=True)
        self.assertIsNotNone(dt_apple)
        self.assertEqual((dt_apple.year, dt_apple.month, dt_apple.day, dt_apple.hour), (2024, 6, 19, 23))

        dt_utc = media._parse_video_datetime("2024-06-19T16:44:08.000000Z", is_apple_local=False)
        self.assertIsNotNone(dt_utc)
        self.assertEqual(dt_utc.year, 2024)
        self.assertIsNone(media._parse_video_datetime(""))

    def test_exif_subifd_gps_and_orientation_swap(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "portrait_exif.jpg"
            # Raw 400x200 landscape buffer with EXIF Orientation=6 (90° CW -> portrait 200x400)
            im = Image.new("RGB", (400, 200), (40, 120, 220))
            exif = im.getexif()
            exif[271] = "Apple"
            exif[272] = "iPhone 15 Pro"
            exif[274] = 6  # Rotate 90 CW
            exif[0x8769] = {0x9003: "2024:08:15 18:30:45"}
            exif[0x8825] = {
                1: "N",
                2: (55.0, 45.0, 0.0),
                3: "E",
                4: (37.0, 37.0, 0.0),
            }
            im.save(p, format="JPEG", exif=exif.tobytes())

            meta = media.inspect_media_file(p, auto_detect_screenshots=True)
            self.assertEqual(meta["width"], 200)
            self.assertEqual(meta["height"], 400)
            self.assertEqual(meta["camera"], "Apple iPhone 15 Pro")
            self.assertEqual(meta["taken_at"], datetime(2024, 8, 15, 18, 30, 45))
            self.assertAlmostEqual(meta["gps_lat"], 55.75, places=3)
            self.assertAlmostEqual(meta["gps_lon"], 37.616667, places=3)

            # Check thumbnail orientation transpose & Telegram <=320px / <=190KB strip
            dst_thumb = Path(tmp) / "thumb.jpg"
            out = media._render_jpeg(p, dst_thumb, max_dim=1024, quality=82)
            self.assertIsNotNone(out)
            with Image.open(out) as th:
                self.assertEqual(th.size, (200, 400))

            tg_bytes = media.make_telegram_thumb_bytes(out)
            self.assertIsNotNone(tg_bytes)
            self.assertLessEqual(len(tg_bytes), media.TG_THUMB_MAX_BYTES)
            with Image.open(io.BytesIO(tg_bytes)) as tg_im:
                self.assertLessEqual(max(tg_im.size), 320)
                self.assertEqual(len(tg_im.getexif()), 0)


class TestBackendDbAndTrash(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.orig_db_path = db.DB_PATH
        self.orig_ensure_dirs = db.ensure_directories
        self.orig_thumbs_dir = similarity.THUMBS_DIR
        db.DB_PATH = Path(self.tmp_dir.name) / "test_tg_cloud.db"
        db.ensure_directories = lambda: None
        similarity.THUMBS_DIR = Path(self.tmp_dir.name) / "thumbs"
        similarity.THUMBS_DIR.mkdir(parents=True, exist_ok=True)
        db.init_db()

    def tearDown(self):
        db.DB_PATH = self.orig_db_path
        db.ensure_directories = self.orig_ensure_dirs
        similarity.THUMBS_DIR = self.orig_thumbs_dir
        self.tmp_dir.cleanup()

    def test_trash_24h_live_photo_and_topic_protection(self):
        db.upsert_topic(100, "2025 — Июнь", kind="month", year=2025, month=6)
        db.upsert_topic(999, "📥 Файлы более 50 МБ", kind="heavy_inbox")

        # Topics list must hide heavy_inbox
        topics = db.get_topics_with_counts()
        self.assertEqual([t["topic_id"] for t in topics], [100])

        photo_id = db.upsert_item({
            "msg_id": 1001,
            "topic_id": 100,
            "filename": "IMG_1234.HEIC",
            "media_type": "photo",
            "mime_type": "image/heic",
            "file_size": 2_500_000,
            "sha256": "aaa111",
            "taken_at": "2025-06-15T14:20:00",
            "gps_lat": 55.75,
            "gps_lon": 37.62,
            "bot_file_id": "file_photo_1",
            "thumb_blob": b"fakejpeg",
        })
        video_id = db.upsert_item({
            "msg_id": 1002,
            "topic_id": 100,
            "filename": "IMG_1234.MOV",
            "media_type": "video",
            "mime_type": "video/quicktime",
            "file_size": 3_200_000,
            "sha256": "bbb222",
            "duration": 2.1,
            "taken_at": "2025-06-15T14:20:01",
            "bot_file_id": "file_video_1",
        })
        alb = db.create_album("Отпуск")
        db.add_items_to_album(alb["id"], [photo_id])

        self.assertEqual(db.pair_live_photos(), 1)

        # Places returns full fields (including bot_file_id, msg_id, topic_id, file_size) and strips thumb_blob
        places = db.get_places()
        self.assertEqual(len(places), 1)
        self.assertEqual(places[0]["bot_file_id"], "file_photo_1")
        self.assertEqual(places[0]["msg_id"], 1001)
        self.assertNotIn("thumb_blob", places[0])

        # Soft-deleting photo moves BOTH photo and paired live_video_id to Trash
        trashed_ids = db.soft_delete_items([photo_id])
        self.assertEqual(set(trashed_ids), {photo_id, video_id})

        # Active gallery, places, years, albums, stats, duplicate check must all exclude trashed items
        active_items, total = db.list_items()
        self.assertEqual(total, 0)
        self.assertEqual(db.get_places(), [])
        self.assertEqual(db.get_years(), [])
        self.assertEqual(db.list_albums()[0]["item_count"], 0)
        self.assertFalse(db.item_exists_by_sha_or_meta("aaa111", "IMG_1234.HEIC", 2_500_000))
        stats = db.get_stats()
        self.assertEqual(stats["total_items"], 0)
        self.assertEqual(stats["total_trash"], 1)

        # CRITICAL: month topic must NOT be considered empty while trashed items still sit in it!
        self.assertEqual(db.get_empty_month_topics(), [])

        # Trash list hides live_video_id companion and exposes hours_left
        trash = db.list_trash_items()
        self.assertEqual(len(trash), 1)
        self.assertEqual(trash[0]["id"], photo_id)
        self.assertGreater(trash[0]["hours_left"], 23.0)

        # Restoring photo restores BOTH photo and paired live_video_id
        restored = db.restore_trash_items([photo_id])
        self.assertEqual(restored, 2)
        self.assertEqual(db.get_stats()["total_items"], 1)
        self.assertEqual(db.list_albums()[0]["item_count"], 1)

        # Re-trash and simulate >24h expiration
        db.soft_delete_items([photo_id])
        old_ts = (datetime.now() - timedelta(hours=25)).isoformat(timespec="seconds")
        with db.get_conn() as conn:
            conn.execute("UPDATE items SET deleted_at = ?", (old_ts,))
        expired = db.get_trash_items_for_purge(older_than_hours=24.0)
        self.assertEqual({it["id"] for it in expired}, {photo_id, video_id})

        # Permanent delete makes month topic empty
        db.delete_items_by_ids([photo_id, video_id])
        empty = db.get_empty_month_topics()
        self.assertEqual([t["topic_id"] for t in empty], [100])

    def test_similarity_returns_full_fields_and_ignores_trash(self):
        db.upsert_topic(200, "2025 — Июль", kind="month", year=2025, month=7)
        for idx in (1, 2, 3):
            tp = similarity.THUMBS_DIR / f"t{idx}.jpg"
            Image.new("RGB", (64, 64), (100, 150, 200)).save(tp, format="JPEG")
            db.upsert_item({
                "msg_id": 2000 + idx,
                "topic_id": 200,
                "filename": f"SIM_{idx}.JPG",
                "media_type": "photo",
                "file_size": 1_000_000,
                "taken_at": f"2025-07-01T12:00:0{idx}",
                "thumb_path": tp.name,
                "bot_file_id": f"bf_{idx}",
            })
        # Soft-delete 3rd item
        db.soft_delete_items([3])
        res = similarity.find_similar_groups_sync(mode="normal")
        self.assertEqual(res["count"], 1)
        grp_items = res["groups"][0]["items"]
        self.assertEqual(len(grp_items), 2)
        self.assertEqual(grp_items[0]["bot_file_id"], "bf_2")
        self.assertEqual(grp_items[0]["topic_id"], 200)
        self.assertNotIn("thumb_blob", grp_items[0])

    def test_safe_reset_database_and_change_signature(self):
        sig0 = db.get_db_change_signature()
        db.upsert_topic(10, "2025 — Май", kind="month", year=2025, month=5)
        item_id = db.upsert_item({
            "msg_id": 5001,
            "topic_id": 10,
            "filename": "A.JPG",
            "media_type": "photo",
            "file_size": 1000,
            "taken_at": "2025-05-01T10:00:00",
        })
        sig1 = db.get_db_change_signature()
        self.assertNotEqual(sig0, sig1)

        db.toggle_favorite(item_id)
        sig2 = db.get_db_change_signature()
        self.assertNotEqual(sig1, sig2)

        archive_dir = Path(self.tmp_dir.name) / "old_databases"
        archived = db.reset_database_safely(archive_dir)
        self.assertIsNotNone(archived)
        self.assertTrue(archived.exists())
        self.assertEqual(db.get_total_items_including_trash(), 0)

    def test_heavy_pending_unicode_matching(self):
        nfd_name = unicodedata.normalize("NFD", "Видео_Ёлка.MOV")
        nfc_norm = unicodedata.normalize("NFC", "видео_ёлка.mov").casefold()
        db.upsert_heavy_pending({
            "local_path": "/tmp/heavy1.mov",
            "filename": nfd_name,
            "norm_name": nfc_norm,
            "file_size": 75_000_000,
            "media_type": "video",
            "taken_at": "2025-01-01T12:00:00",
        })
        matched = db.match_heavy_pending(nfc_norm, 75_000_000)
        self.assertIsNotNone(matched)
        self.assertEqual(matched["file_size"], 75_000_000)

    def test_server_module_imported_without_cors_wildcard(self):
        self.assertTrue(hasattr(server, "app"))
        self.assertEqual(server.app.title, "TG SmartCloud")
        # Ensure CORSMiddleware is not installed
        mw_names = [m.cls.__name__ for m in server.app.user_middleware]
        self.assertNotIn("CORSMiddleware", mw_names)

    def test_install_location_warning(self):
        self.assertIsNotNone(config.get_install_location_warning(Path("/Users/test/Downloads/TG-SmartCloud")))
        self.assertIsNotNone(config.get_install_location_warning(Path("/Users/test/Library/Mobile Documents/com~apple~CloudDocs/TG-SmartCloud")))
        self.assertIsNotNone(config.get_install_location_warning(Path("/Users/test/OneDrive/TG-SmartCloud")))
        self.assertIsNone(config.get_install_location_warning(Path("/Users/test/Documents/TG-SmartCloud")))

    def test_backup_validation_and_safe_restore(self):
        # Populate source DB and snapshot it
        db.upsert_topic(20, "2026 — Декабрь", kind="month", year=2026, month=12)
        db.upsert_item({
            "msg_id": 7001,
            "topic_id": 20,
            "filename": "RESTORE_TEST.JPG",
            "media_type": "photo",
            "file_size": 12345,
            "taken_at": "2026-12-10T15:30:00",
        })
        snap = Path(self.tmp_dir.name) / "snap.db"
        db.backup_sqlite_to_file(snap)

        # Invalid file must fail validation
        bad_file = Path(self.tmp_dir.name) / "not_a_db.db"
        bad_file.write_bytes(b"definitely not sqlite" * 20)
        with self.assertRaises(ValueError):
            db.validate_backup_sqlite(bad_file)

        # Reset current DB to empty, then restore from snapshot
        archive_dir = Path(self.tmp_dir.name) / "old_databases"
        db.reset_database_safely(archive_dir)
        self.assertEqual(db.get_total_items_including_trash(), 0)

        res = db.restore_database_safely(snap, archive_dir)
        self.assertEqual(res["restored_items"], 1)
        self.assertEqual(res["restored_topics"], 1)
        self.assertIsNone(res["archived"])  # current DB was empty, no redundant archive
        self.assertEqual(db.get_total_items_including_trash(), 1)

        # Restoring over a non-empty DB must archive the existing DB first
        res2 = db.restore_database_safely(snap, archive_dir)
        self.assertIsNotNone(res2["archived"])
        self.assertTrue((archive_dir / res2["archived"]).exists())

    def test_missing_thread_error_detection(self):
        from backend.bot_client import _is_missing_thread_error
        self.assertTrue(_is_missing_thread_error(RuntimeError("Bad Request: message thread not found")))
        self.assertTrue(_is_missing_thread_error(RuntimeError("Bad Request: TOPIC_DELETED")))
        self.assertFalse(_is_missing_thread_error(RuntimeError("Bad Request: TOPIC_CLOSED")))
        self.assertFalse(_is_missing_thread_error(RuntimeError("Unauthorized")))


if __name__ == "__main__":
    unittest.main()
