from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import bot_client, cloud_sync, config as cfg_mod, db, server


class TestWave1Wave2Contracts(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="tg_wave_test_")
        self._tmp_path = Path(self._tmp.name)
        self._orig_db = db.DB_PATH
        self._orig_cfg_db = cfg_mod.DB_PATH
        self._orig_thumbs = cloud_sync.THUMBS_DIR
        self._orig_cfg_path = cfg_mod.CONFIG_PATH
        self._orig_last_good = cfg_mod._LAST_GOOD_CONFIG
        self._orig_corrupt = cfg_mod._CONFIG_CORRUPT_LOCKED

        data_dir = self._tmp_path / "data"
        thumbs_dir = data_dir / "thumbs"
        thumbs_dir.mkdir(parents=True, exist_ok=True)
        db.DB_PATH = data_dir / "tg_cloud.db"
        cfg_mod.DB_PATH = db.DB_PATH
        cfg_mod.CONFIG_PATH = data_dir / "config.json"
        cloud_sync.THUMBS_DIR = thumbs_dir
        cfg_mod._LAST_GOOD_CONFIG = None
        cfg_mod._CONFIG_CORRUPT_LOCKED = False
        db.init_db()
        cfg_mod.save_config({
            "bot_token": "123456:TEST_TOKEN_ABCDEFGHIJKLMNOP",
            "bot_chat_id": -1001234567890,
            "last_update_id": 42,
        })

    def tearDown(self) -> None:
        db.DB_PATH = self._orig_db
        cfg_mod.DB_PATH = self._orig_cfg_db
        cfg_mod.CONFIG_PATH = self._orig_cfg_path
        cloud_sync.THUMBS_DIR = self._orig_thumbs
        cfg_mod._LAST_GOOD_CONFIG = self._orig_last_good
        cfg_mod._CONFIG_CORRUPT_LOCKED = self._orig_corrupt
        self._tmp.cleanup()

    def test_web_and_cloud_public_are_synced_and_clean(self) -> None:
        web_dir = ROOT / "web"
        cloud_pub = ROOT / "cloud" / "public"
        keep_only_cloud = {"_headers", "robots.txt"}
        self.assertTrue((cloud_pub / "_headers").is_file())
        self.assertTrue((cloud_pub / "robots.txt").is_file())

        web_files = {
            p.relative_to(web_dir).as_posix()
            for p in web_dir.rglob("*")
            if p.is_file() and p.name not in {".DS_Store", "Thumbs.db"}
        }
        cloud_files = {
            p.relative_to(cloud_pub).as_posix()
            for p in cloud_pub.rglob("*")
            if p.is_file() and p.name not in {".DS_Store", "Thumbs.db"}
        }
        self.assertEqual(web_files, cloud_files - keep_only_cloud)
        for rel in sorted(web_files):
            wb = (web_dir / rel).read_bytes()
            cb = (cloud_pub / rel).read_bytes()
            if rel.endswith(".css"):
                wb = wb.replace(b"\r\n", b"\n")
            self.assertEqual(wb, cb, f"Drift detected in {rel} between web/ and cloud/public/")

        idx = (web_dir / "index.html").read_text(encoding="utf-8")
        manifest = (web_dir / "manifest.json").read_text(encoding="utf-8")
        css = (web_dir / "styles.css").read_text(encoding="utf-8")
        app_js = (web_dir / "app.js").read_text(encoding="utf-8")
        cloud_auth_js = (web_dir / "cloud-auth.js").read_text(encoding="utf-8")

        self.assertNotIn("/static/", idx)
        self.assertNotIn("/static/", manifest)
        self.assertNotIn("macOcrBox", idx)
        self.assertNotIn("/api/ocr/", app_js)
        self.assertIn("maximum-scale=1.0, user-scalable=no", idx)
        self.assertIn("gesturestart", app_js)
        self.assertIn("bindGridPinchZoom", app_js)
        self.assertIn("batchMoreMenu", idx)
        self.assertIn("menuGalleryOptions", idx)
        self.assertIn("cloudUploadNotice", idx)
        self.assertIn("heavyRestoreCloudNote", idx)
        self.assertIn("switch_from_webhook", app_js)
        self.assertIn("if (!res.ok)", app_js)
        self.assertRegex(css, r"\.input\s*\{")
        self.assertIn("Content-Type", app_js)
        self.assertIn("formatApiErrorDetail", app_js)
        self.assertIn('() => openInfoSheet()', app_js)
        self.assertIn("state.infoItem || state.items[state.lightboxIndex]", app_js)
        self.assertNotIn('t("cloud.webhookOk")', app_js)
        self.assertIn('t("cloud.tokenRegened")', cloud_auth_js)
        self.assertNotIn("renderCollectionsMobile", app_js)

    def test_cloud_backend_static_and_runtime_contracts(self) -> None:
        worker_js = (ROOT / "cloud" / "src" / "worker.js").read_text(encoding="utf-8")
        api_js = (ROOT / "cloud" / "src" / "api.js").read_text(encoding="utf-8")
        server_py = (ROOT / "backend" / "server.py").read_text(encoding="utf-8")
        bot_py = (ROOT / "backend" / "bot_client.py").read_text(encoding="utf-8")

        self.assertIn("maximum db size", worker_js)
        self.assertIn("k != 'ui_lang'", worker_js)
        self.assertNotIn('pathname.startsWith("/static/")', worker_js)
        self.assertNotIn("Number(ai.album_id)", worker_js)
        self.assertNotIn("Number(ai.item_id)", worker_js)
        self.assertIn("thumbMsgIds", worker_js)
        self.assertIn("MAX_CLOUD_THUMB_BYTES", worker_js)
        self.assertIn("secretToken", worker_js.split("async function ensureTelegramWebhook")[0].split("shortTokenKey")[1])
        save_lang_fn = api_js.split("async function saveStoredLang")[1].split("const CLOUD_I18N")[0]
        self.assertNotIn("expires_at", save_lang_fn)
        self.assertIn("updated_at", save_lang_fn)
        self.assertNotIn("api.qrserver.com", api_js)
        self.assertNotIn("handleHeavyInboxMessage", api_js)
        self.assertNotIn("$dlg.UseDescriptionForTitle", server_py)
        self.assertNotIn("log.warning(", bot_py)

    def test_recover_bot_file_id_error_does_not_raise_name_error(self) -> None:
        mgr = bot_client.TGBotManager()
        with patch.object(mgr, "_call", new=AsyncMock(side_effect=RuntimeError("boom"))):
            res = asyncio.run(mgr._recover_bot_file_id("tok", -1001, 1, 10))
        self.assertIsNone(res)

    def test_sha_mismatch_not_false_duplicate_and_shared_thumb_safe(self) -> None:
        db.upsert_topic(100, "2025 — January", "month", 2025, 1)
        tid = 100
        id1 = db.upsert_item({
            "msg_id": 1001,
            "topic_id": tid,
            "filename": "IMG_0001.JPG",
            "media_type": "photo",
            "file_size": 12345,
            "sha256": "aaa111",
            "taken_at": "2025-01-01T10:00:00",
            "thumb_path": "shared_hash.jpg",
        })
        self.assertIsNone(db.find_item_id_by_sha_or_meta("bbb222", "IMG_0001.JPG", 12345))
        self.assertEqual(db.find_item_id_by_sha_or_meta("aaa111", "OTHER.JPG", 999), id1)

        id2 = db.upsert_item({
            "msg_id": 1002,
            "topic_id": tid,
            "filename": "IMG_0001.JPG",
            "media_type": "photo",
            "file_size": 12345,
            "sha256": "aaa111",
            "taken_at": "2025-01-01T10:00:00",
            "thumb_path": "shared_hash.jpg",
        })
        self.assertTrue(db.has_other_item_with_thumb("shared_hash.jpg", [id1]))
        self.assertFalse(db.has_other_item_with_thumb("shared_hash.jpg", [id1, id2]))

    def test_atomic_remove_meta_msg_ids_and_remote_admin_guards(self) -> None:
        db.set_db_meta("cloud_sync_dirty_msg_ids", "10,20,30")
        db.remove_meta_msg_ids("cloud_sync_dirty_msg_ids", [20])
        self.assertEqual(db.get_db_meta("cloud_sync_dirty_msg_ids"), "10,30")

        remote = TestClient(server.app, client=("192.168.1.99", 55555))
        hdr = {"Host": "192.168.1.10:8765", "X-Requested-With": "TGSmartCloud"}
        for ep in ("/api/inbox/upload", "/api/heavy/prepare", "/api/heavy/stop"):
            self.assertEqual(remote.post(ep, headers=hdr).status_code, 403, f"{ep} must reject LAN clients")

        local = TestClient(server.app)
        self.assertEqual(local.get("/styles.css").status_code, 200)
        self.assertEqual(local.get("/cloud-auth.js").status_code, 200)
        self.assertEqual(local.get("/client-zip.js").status_code, 200)
        self.assertEqual(local.patch("/api/items/999999/tags", json={"tags": "#x"}).status_code, 404)
        self.assertEqual(local.post("/api/cloud/config", json={"cloud_url": "https://example.workers.dev", "cloud_auto_sync": True}).status_code, 200)

    def test_cloud_sync_sends_msg_id_for_thumbs_and_resets_empty_thumbs_db(self) -> None:
        db.upsert_topic(200, "2025 — Feb", "month", 2025, 2)
        tid = 200
        iid = db.upsert_item({
            "msg_id": 5005,
            "topic_id": tid,
            "filename": "p.jpg",
            "media_type": "photo",
            "file_size": 1000,
            "taken_at": "2025-02-01T12:00:00",
            "thumb_path": "t1.jpg",
        })
        from PIL import Image
        Image.new("RGB", (64, 64), (20, 90, 200)).save(cloud_sync.THUMBS_DIR / "t1.jpg", format="JPEG")
        db.set_db_meta(cloud_sync.META_LAST_ITEM_ID, str(iid))
        db.set_db_meta(cloud_sync.META_LAST_THUMB_ID, str(iid))
        cfg_mod.update_config({"cloud_url": "https://demo.workers.dev", "cloud_sync_token": "tok123"})

        thumb_payloads = []
        def fake_http(url, token, method="GET", payload=None, timeout=45.0):
            if url.endswith("/api/sync/state"):
                return {"max_item_id": 10, "item_count": 1, "max_thumb_id": 0, "thumb_count": 0}
            if url.endswith("/api/sync/thumbs"):
                thumb_payloads.append(payload)
                return {"ok": True}
            return {"ok": True}

        mgr = cloud_sync.CloudSyncManager()
        ok, _ = mgr.start_sync(http_fn=fake_http)
        self.assertTrue(ok)
        assert mgr._thread is not None
        mgr._thread.join(timeout=5.0)
        self.assertEqual(len(thumb_payloads), 1)
        self.assertEqual(thumb_payloads[0]["thumbs"][0]["msg_id"], 5005)

    def test_heavy_prepare_detects_active_webhook_even_with_last_update_id(self) -> None:
        mgr = bot_client.TGBotManager()
        fp = self._tmp_path / "big.mp4"
        fp.write_bytes(b"\x00" * 1024)
        db.upsert_heavy_pending({
            "local_path": str(fp.resolve()),
            "filename": "big.mp4",
            "norm_name": "big.mp4",
            "file_size": 60 * 1024 * 1024,
            "media_type": "video",
            "taken_at": "2025-02-01T12:00:00",
            "source_mode": "external",
            "prepared": True,
            "sha256": "deadbeef" * 8,
            "thumb_path": "x.jpg",
        })
        with patch.object(mgr, "get_or_create_topic", new=AsyncMock(return_value=777)), \
             patch.object(mgr, "_call", new=AsyncMock(return_value={"url": "https://my.workers.dev/api/tg-webhook"})):
            res = asyncio.run(mgr.prepare_heavy_inbox())
        self.assertFalse(res.get("ok"))
        self.assertTrue(res.get("webhook_conflict"))
        self.assertTrue(mgr.heavy_state.get("webhook_conflict"))
        self.assertIn("cloudflare", str(res.get("detail") or "").lower())
        self.assertNotIn("webhook", str(res.get("detail") or "").lower())

    def test_heavy_prepare_switch_from_webhook_detaches_and_reminds_on_stop_or_done(self) -> None:
        mgr = bot_client.TGBotManager()
        fp = self._tmp_path / "big2.mp4"
        fp.write_bytes(b"\x00" * 1024)
        db.upsert_heavy_pending({
            "local_path": str(fp.resolve()),
            "filename": "big2.mp4",
            "norm_name": "big2.mp4",
            "file_size": 60 * 1024 * 1024,
            "media_type": "video",
            "taken_at": "2025-02-01T12:00:00",
            "source_mode": "external",
            "prepared": True,
            "sha256": "cafebabe" * 8,
            "thumb_path": "y.jpg",
        })
        calls = []
        async def fake_call(token, method, params=None, **kwargs):
            calls.append(method)
            if method == "getWebhookInfo":
                return {"url": "https://my.workers.dev/api/tg-webhook"}
            if method == "deleteWebhook":
                return True
            if method == "sendMessage":
                return {"message_id": 99}
            return []

        async def run_flow():
            with patch.object(mgr, "get_or_create_topic", new=AsyncMock(return_value=777)), \
                 patch.object(mgr, "_call", side_effect=fake_call):
                res = await mgr.prepare_heavy_inbox(switch_from_webhook=True)
                self.assertTrue(res.get("ok"))
                self.assertIn("deleteWebhook", calls)
                self.assertFalse(mgr.heavy_state.get("webhook_conflict"))
                self.assertTrue(mgr.heavy_state.get("webhook_detached"))
                stop_res = await mgr.stop_heavy_poller()
                self.assertTrue(stop_res["heavy"].get("restore_cloud_hint"))
                self.assertFalse(stop_res["heavy"].get("webhook_detached"))
                self.assertIn("cloudflare", str(stop_res["heavy"].get("status_text") or "").lower())

        asyncio.run(run_flow())

        # Also verify the REST endpoint accepts optional switch_from_webhook JSON payload
        local = TestClient(server.app)
        with patch.object(server.bot_manager, "prepare_heavy_inbox", new=AsyncMock(return_value={"ok": False, "webhook_conflict": True, "heavy": {}})) as mock_prep:
            r = local.post("/api/heavy/prepare", json={"switch_from_webhook": True})
            self.assertEqual(r.status_code, 200)
            mock_prep.assert_awaited_once_with(switch_from_webhook=True)

    def test_wifi_qr_key_cookie_pwa_manifest_and_restore_cursor_cleanup(self) -> None:
        db.upsert_topic(10, "2025 — Январь", "month", 2025, 1)
        item_id = db.upsert_item({
            "msg_id": 501,
            "topic_id": 10,
            "filename": "wifi_guard.jpg",
            "media_type": "photo",
            "file_size": 2048,
            "taken_at": "2025-01-15T12:00:00",
        })

        local = TestClient(server.app, client=("127.0.0.1", 50000))
        stranger = TestClient(server.app, client=("192.168.1.88", 50001))
        phone = TestClient(server.app, client=("192.168.1.42", 50002))
        lan_hdr = {"Host": "192.168.1.10:8765", "X-Requested-With": "TGSmartCloud"}

        # 1) Localhost gets QR URL with ?k= token without needing any cookie
        st_local = local.get("/api/status").json()
        self.assertFalse(st_local.get("lan_locked"))
        self.assertIn("/?k=", st_local["lan_url"])
        lan_key = st_local["lan_url"].split("/?k=", 1)[1]
        self.assertGreaterEqual(len(lan_key), 12)

        # 2) Unauthenticated Wi-Fi stranger sees lan_locked=True on /api/status, no token in /manifest.json, and 401 on gallery/delete/qr
        st_stranger = stranger.get("/api/status", headers=lan_hdr).json()
        self.assertTrue(st_stranger.get("lan_locked"))
        self.assertEqual(st_stranger.get("lan_url"), "")
        self.assertIsNone(st_stranger.get("stats"))
        mf_stranger = stranger.get("/manifest.json", headers=lan_hdr).json()
        self.assertEqual(mf_stranger.get("start_url"), "/")

        for method, ep, kw in (
            ("GET", "/api/items", {}),
            ("GET", "/api/qr", {}),
            ("DELETE", f"/api/items/{item_id}", {}),
            ("POST", "/api/items/batch-delete", {"json": {"ids": [item_id]}}),
        ):
            r_block = stranger.request(method, ep, headers=lan_hdr, **kw)
            self.assertEqual(r_block.status_code, 401, f"{method} {ep} must block unauthenticated Wi-Fi client")
            self.assertTrue(r_block.json().get("lan_locked"))

        # Localhost-only endpoints still return 403 even to unauthenticated/authenticated LAN phones
        self.assertEqual(stranger.post("/api/lan/regenerate-key", headers=lan_hdr, json={}).status_code, 403)

        # 3) Owner scans QR (/?k=<lan_key>) -> gets HttpOnly tgsc_lan cookie + 302 redirect to clean /
        r_scan = phone.get(f"/?k={lan_key}", headers={"Host": "192.168.1.10:8765"}, follow_redirects=False)
        self.assertEqual(r_scan.status_code, 302)
        self.assertEqual(r_scan.headers.get("location"), "/")
        self.assertIn(cfg_mod.LAN_COOKIE_NAME, r_scan.cookies)

        # Authorized phone now accesses gallery & gets dynamic start_url in /manifest.json for iOS Add to Home Screen
        st_phone = phone.get("/api/status", headers=lan_hdr).json()
        self.assertFalse(st_phone.get("lan_locked"))
        self.assertEqual(phone.get("/api/items", headers=lan_hdr).status_code, 200)
        mf_phone = phone.get("/manifest.json", headers=lan_hdr).json()
        self.assertEqual(mf_phone.get("start_url"), f"/?k={lan_key}")
        # Still 403 on PC-only key regeneration
        self.assertEqual(phone.post("/api/lan/regenerate-key", headers=lan_hdr, json={}).status_code, 403)

        # 4) Regenerating QR key on PC immediately revokes old phone cookie
        regen = local.post("/api/lan/regenerate-key", headers={"X-Requested-With": "TGSmartCloud"}, json={}).json()
        self.assertTrue(regen["ok"])
        new_key = regen["lan_url"].split("/?k=", 1)[1]
        self.assertNotEqual(new_key, lan_key)
        self.assertEqual(phone.get("/api/items", headers=lan_hdr).status_code, 401)

        # 5) Restoring a database backup clears stale cloud_sync_* cursors alongside heavy_pending
        db.set_db_meta("cloud_sync_last_item_id", "999")
        db.set_db_meta("cloud_sync_dirty_msg_ids", "1,2,3")
        bkp_file = self._tmp_path / "bkp.db"
        db.backup_sqlite_to_file(bkp_file)
        db.restore_database_safely(bkp_file, self._tmp_path / "old_dbs")
        self.assertIsNone(db.get_db_meta("cloud_sync_last_item_id"))
        self.assertIsNone(db.get_db_meta("cloud_sync_dirty_msg_ids"))

    def test_autonomous_cloud_journal_phone_backup_cron_and_twoway_pc_sync(self) -> None:
        # 1) Seed PC DB with non-contiguous IDs (10, 20, 30) to verify cursor never resets when local_id > cloud_max_id
        db.upsert_topic(10, "2025 — Июль", "month", 2025, 7)
        db.upsert_topic(99, "2025 — Август", "month", 2025, 8)  # Empty in D1 to test topic-delete protection!
        db.upsert_topic(77, "Backup", "backup", None, None)
        with db.write_conn() as conn:
            conn.execute("INSERT INTO albums (id, name) VALUES (1, 'OldTrip')")
            for lid, mid, fname in ((10, 1010, "A.JPG"), (20, 1020, "B.JPG"), (30, 1030, "C.JPG")):
                conn.execute(
                    """INSERT INTO items (id, msg_id, topic_id, filename, media_type, file_size, taken_at, is_favorite, tags)
                       VALUES (?, ?, 10, ?, 'photo', 1000, '2025-07-10T12:00:00', 0, '')""",
                    (lid, mid, fname),
                )
            conn.execute("INSERT INTO album_items (album_id, item_id) VALUES (1, 10)")

        base_bkp_path = self._tmp_path / "tg_cloud_backup_2026-12-27_12-00.db"
        db.backup_sqlite_to_file(base_bkp_path)

        # 2) Run real cloud/src/worker.js + api.js + cloud_journal.js on node:sqlite to simulate months of autonomous phone usage
        node_driver = r"""
import { DatabaseSync } from "node:sqlite";
import worker from "./cloud/src/worker.js";
import { createHmac } from "node:crypto";

class FakeD1Stmt {
  constructor(sqlite, sql, args = []) { this.sqlite = sqlite; this.sql = sql; this.args = args; }
  bind(...args) {
    const norm = args.map((v) => (v === undefined ? null : (typeof v === "boolean" ? (v ? 1 : 0) : v)));
    return new FakeD1Stmt(this.sqlite, this.sql, norm);
  }
  async first() {
    const st = this.sqlite.prepare(this.sql);
    const row = st.get(...this.args);
    return row === undefined ? null : row;
  }
  async all() {
    const st = this.sqlite.prepare(this.sql);
    if (/^\s*(SELECT|PRAGMA|WITH)/i.test(this.sql)) {
      return { results: st.all(...this.args), meta: { rows_written: 0 } };
    }
    const r = st.run(...this.args);
    return { results: [], meta: { changes: Number(r.changes || 0), rows_written: Number(r.changes || 0) } };
  }
  async run() {
    const st = this.sqlite.prepare(this.sql);
    const r = st.run(...this.args);
    return { success: true, meta: { changes: Number(r.changes || 0), rows_written: Number(r.changes || 0) } };
  }
}
class FakeD1 {
  constructor() { this.sqlite = new DatabaseSync(":memory:"); }
  prepare(sql) { return new FakeD1Stmt(this.sqlite, sql); }
  async batch(stmts) {
    const out = [];
    this.sqlite.exec("BEGIN");
    try {
      for (const s of stmts) {
        if (/^\s*(SELECT|PRAGMA|WITH)/i.test(s.sql)) out.push(await s.all());
        else out.push(await s.run());
      }
      this.sqlite.exec("COMMIT");
    } catch (e) {
      this.sqlite.exec("ROLLBACK");
      throw e;
    }
    return out;
  }
}

const env = {
  DB: new FakeD1(),
  THUMBS_DB: new FakeD1(),
  BOT_TOKEN: "123456:TEST_TOKEN",
  CHAT_ID: "-1001234567890",
  OWNER_PHONE: "+15550001111",
  OWNER_TG_ID: "999888777",
  AUTH_SECRET: "a".repeat(64),
  TG_WEBHOOK_SECRET: "b".repeat(48),
  SYNC_TOKEN: "sync_tok_123",
  ASSETS: { fetch: async () => new Response("ok") },
};

const tgCalls = [];
const sentPhoneBackups = [];
let nextMsgId = 2050;
globalThis.fetch = async (url, init = {}) => {
  const u = String(url);
  const method = u.split("/").pop();
  tgCalls.push(method);
  if (method === "getWebhookInfo") return Response.json({ ok: true, result: { url: "" } });
  if (method === "setWebhook" || method === "deleteMessages" || method === "deleteMessage") {
    return Response.json({ ok: true, result: true });
  }
  if (method === "getMe") return Response.json({ ok: true, result: { id: 123456, username: "test_bot" } });
  if (method === "createForumTopic") return Response.json({ ok: true, result: { message_thread_id: 333 } });
  if (method === "sendDocument") {
    const fd = init.body;
    const doc = fd.get("document");
    const bytes = Buffer.from(await doc.arrayBuffer());
    if (doc.name && doc.name.startsWith("tg_cloud_phone_backup_")) {
      sentPhoneBackups.push({ name: doc.name, b64: bytes.toString("base64"), msg_id: ++nextMsgId });
      return Response.json({ ok: true, result: { message_id: nextMsgId, document: { file_id: "bkp_fid" } } });
    }
    const mid = ++nextMsgId;
    return Response.json({
      ok: true,
      result: { message_id: mid, document: { file_id: "fid_" + mid, thumbnail: { file_id: "th_" + mid } } },
    });
  }
  return Response.json({ ok: true, result: true });
};

// Build valid owner session cookie (iat.exp.hmacHex)
const iat = Math.floor(Date.now() / 1000);
const exp = iat + 3600;
const payloadStr = `${iat}.${exp}`;
const sig = createHmac("sha256", env.AUTH_SECRET).update(payloadStr).digest("hex");
const cookie = `tg_cloud_session=${payloadStr}.${sig}`;

const callWorker = async (path, method = "GET", body = null, extraHeaders = {}) => {
  const pending = [];
  const ctx = { waitUntil: (p) => pending.push(p) };
  const headers = { Cookie: cookie, Origin: "https://my.workers.dev", "X-Requested-With": "TGSmartCloud", ...extraHeaders };
  let reqBody = body;
  if (body && !(body instanceof FormData) && typeof body === "object") {
    headers["Content-Type"] = "application/json";
    reqBody = JSON.stringify(body);
  }
  const resp = await worker.fetch(new Request("https://my.workers.dev" + path, { method, headers, body: reqBody }), env, ctx);
  const data = await resp.json();
  return { status: resp.status, data };
};

// Initial sync from PC (IDs 10, 20, 30 -> D1 gets IDs 1, 2, 3)
await callWorker("/api/sync/topics", "POST", { topics: [
  { topic_id: 10, title: "2025 — Июль", kind: "month", year: 2025, month: 7 },
  { topic_id: 99, title: "2025 — Август", kind: "month", year: 2025, month: 8 },
  { topic_id: 77, title: "Backup", kind: "backup" },
]}, { "X-Sync-Token": "sync_tok_123" });
await callWorker("/api/sync/items", "POST", { items: [
  { id: 10, msg_id: 1010, topic_id: 10, filename: "A.JPG", media_type: "photo", file_size: 1000, taken_at: "2025-07-10T12:00:00" },
  { id: 20, msg_id: 1020, topic_id: 10, filename: "B.JPG", media_type: "photo", file_size: 1000, taken_at: "2025-07-10T12:00:00" },
  { id: 30, msg_id: 1030, topic_id: 10, filename: "C.JPG", media_type: "photo", file_size: 1000, taken_at: "2025-07-10T12:00:00" },
]}, { "X-Sync-Token": "sync_tok_123" });
await callWorker("/api/sync/albums", "POST", {
  albums: [{ id: 1, name: "OldTrip" }],
  album_items: [{ album_name: "OldTrip", item_msg_id: 1010 }],
}, { "X-Sync-Token": "sync_tok_123" });

// Phone user actions on Cloudflare:
// a) Tap favorite 3x (1 -> 0 -> 1) and add tag on cloud item 1 (msg_id=1010)
await callWorker("/api/items/1/favorite", "POST");
await callWorker("/api/items/1/favorite", "POST");
await callWorker("/api/items/1/favorite", "POST");
await callWorker("/api/items/1/tags", "PATCH", { tags: "#море #отпуск" });

// b) Delete OldTrip album, create Summer album, add item 1
await callWorker("/api/albums/1", "DELETE");
const newAlb = (await callWorker("/api/albums", "POST", { name: "Summer" })).data;
await callWorker(`/api/albums/${newAlb.id}/items`, "POST", { ids: [1] });

// c) Soft-delete item 2 (msg_id=1020) and purge Trash -> MUST NOT call deleteForumTopic even though topic 99 is empty!
await callWorker("/api/items/2", "DELETE");
await callWorker("/api/trash/purge", "POST", { ids: [2] });

// d) Upload fresh photo from smartphone browser
const upFd = new FormData();
upFd.append("files", new Blob(["jpegbytes"], { type: "image/jpeg" }), "PHONE_NEW.JPG");
upFd.append("last_modified", String(Date.parse("2026-05-05T10:00:00Z")));
await callWorker("/api/upload/files", "POST", upFd);

// e) Trigger scheduled Cron (flushes phone backup .json.gz to Telegram Backup topic)
await worker.scheduled({}, env, {});

// f) Test heavy-mode webhook lock & automatic restore
await callWorker("/api/sync/heavy-mode", "POST", { active: true, ttl_sec: 3600 }, { "X-Sync-Token": "sync_tok_123" });
const loginDuringHeavy = await callWorker("/api/auth/login", "POST", { phone: "+15550001111" });
const heavyOff = await callWorker("/api/sync/heavy-mode", "POST", { active: false }, { "X-Sync-Token": "sync_tok_123" });

const stateOut = (await callWorker("/api/sync/state", "GET", null, { "X-Sync-Token": "sync_tok_123" })).data;
const changesOut = (await callWorker("/api/sync/changes?since_seq=0", "GET", null, { "X-Sync-Token": "sync_tok_123" })).data;
const statusOut = (await callWorker("/api/status", "GET")).data;

console.log(JSON.stringify({
  tgCalls,
  sentPhoneBackups,
  stateOut,
  changesOut,
  statusOut,
  loginDuringHeavyStatus: loginDuringHeavy.status,
  heavyOff,
}));
"""
        proc = subprocess.run(
            ["node", "--input-type=module", "-e", node_driver],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, f"Node worker driver failed:\n{proc.stderr}\n{proc.stdout}")
        out = json.loads(proc.stdout.strip().splitlines()[-1])

        # Verify Bug #1 fix: Cloudflare NEVER called deleteForumTopic despite empty month topic 99
        self.assertNotIn("deleteForumTopic", out["tgCalls"])
        # Verify heavy-mode blocked login with 409 while active and auto-restored webhook on finish
        self.assertEqual(out["loginDuringHeavyStatus"], 409)
        self.assertTrue(out["heavyOff"]["data"]["webhook_restored"])
        # Verify state-collapsed journal: msg_id=1010 has exactly 1 collapsed row despite 4 mutations
        m1010_rows = [r for r in out["changesOut"]["item_changes"] if r["msg_id"] == 1010]
        self.assertEqual(len(m1010_rows), 1)
        self.assertTrue(m1010_rows[0]["is_favorite"])
        self.assertEqual(m1010_rows[0]["tags"], "#море #отпуск")
        # Verify autonomous phone backup .json.gz was uploaded to Telegram & status reports last_backup_ts
        self.assertEqual(len(out["sentPhoneBackups"]), 1)
        self.assertTrue(bool(out["statusOut"].get("last_backup_ts")))
        self.assertIn("t.me/c/", out["statusOut"].get("backup_telegram_url") or "")

        # 3) Scenario A: Old PC turns back on -> runs two-way CloudSyncManager (Pull -> Merge -> Push)
        # Pre-set cursor to 30 (higher than D1's max_item_id=4!) to verify Bug #4 cursor non-reset!
        db.set_db_meta(cloud_sync.META_LAST_ITEM_ID, "30")
        pushed_batches: list = []

        def fake_sync_http(url: str, token: str, method: str = "GET", payload=None, timeout: float = 45.0):
            if url.endswith("/api/sync/state"):
                return out["stateOut"]
            if "/api/sync/changes" in url:
                return out["changesOut"]
            if url.endswith("/api/sync/items"):
                pushed_batches.extend(payload.get("items", []))
                return {"ok": True, "synced": len(payload.get("items", [])), "id_map": {}}
            return {"ok": True}

        cfg_mod.update_config({"cloud_url": "https://my.workers.dev", "cloud_sync_token": "sync_tok_123"})
        mgr = cloud_sync.CloudSyncManager()
        ok, _ = mgr.start_sync(http_fn=fake_sync_http)
        self.assertTrue(ok)
        deadline = time.time() + 5.0
        while time.time() < deadline and mgr.get_status()["running"]:
            time.sleep(0.02)
        self.assertEqual(mgr.get_status()["phase"], "done")
        # Cursor 30 was NOT reset to 0 (items 10 and 30 were NOT re-pushed; only phone-uploaded item got local id 31)
        pushed_mids = [int(it["msg_id"]) for it in pushed_batches]
        self.assertNotIn(1010, pushed_mids)
        self.assertNotIn(1030, pushed_mids)

        # Verify PC SQLite absorbed all 6 months of phone activity:
        with db.get_conn() as conn:
            rows_by_mid = {int(r["msg_id"]): dict(r) for r in conn.execute("SELECT * FROM items").fetchall()}
            alb_names = {str(r["name"]) for r in conn.execute("SELECT name FROM albums").fetchall()}
        self.assertNotIn(1020, rows_by_mid, "Purged phone photo must be deleted from PC DB, not resurrected")
        self.assertEqual(rows_by_mid[1010]["is_favorite"], 1)
        self.assertEqual(rows_by_mid[1010]["tags"], "#море #отпуск")
        self.assertTrue(any(r["filename"] == "PHONE_NEW.JPG" for r in rows_by_mid.values()))
        self.assertIn("Summer", alb_names)
        self.assertNotIn("OldTrip", alb_names)

        # 4) Scenario B: Total disaster recovery on a brand-new PC using base .db + phone .json.gz together!
        import base64 as b64mod
        phone_gz_bytes = b64mod.b64decode(out["sentPhoneBackups"][0]["b64"])
        phone_gz_name = out["sentPhoneBackups"][0]["name"]
        local_client = TestClient(server.app, client=("127.0.0.1", 50000))
        r_restore = local_client.post(
            "/api/backup/restore",
            headers={"X-Requested-With": "TGSmartCloud"},
            files=[
                ("files", ("tg_cloud_backup_2026-12-27_12-00.db", base_bkp_path.read_bytes(), "application/octet-stream")),
                ("files", (phone_gz_name, phone_gz_bytes, "application/gzip")),
            ],
        )
        self.assertEqual(r_restore.status_code, 200, r_restore.text)
        self.assertGreater(r_restore.json().get("phone_changes_applied", 0), 0)

        with db.get_conn() as conn:
            restored_by_mid = {int(r["msg_id"]): dict(r) for r in conn.execute("SELECT * FROM items").fetchall()}
            restored_albs = {str(r["name"]) for r in conn.execute("SELECT name FROM albums").fetchall()}
        self.assertNotIn(1020, restored_by_mid)
        self.assertEqual(restored_by_mid[1010]["is_favorite"], 1)
        self.assertEqual(restored_by_mid[1010]["tags"], "#море #отпуск")
        self.assertTrue(any(r["filename"] == "PHONE_NEW.JPG" for r in restored_by_mid.values()))
        self.assertIn("Summer", restored_albs)
        self.assertNotIn("OldTrip", restored_albs)

    def test_worker_waituntil_and_v106_edge_case_fixes(self) -> None:
        """Regression tests for v1.0.6 audit fixes: Worker waitUntil wiring, backup res.ok check, heavy-mode rollback, mixed-chat restore."""
        worker_src = (ROOT / "cloud" / "src" / "worker.js").read_text(encoding="utf-8")
        journal_src = (ROOT / "cloud" / "src" / "cloud_journal.js").read_text(encoding="utf-8")
        app_src = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
        bot_src = (ROOT / "backend" / "bot_client.py").read_text(encoding="utf-8")
        sync_src = (ROOT / "backend" / "cloud_sync.py").read_text(encoding="utf-8")
        server_src = (ROOT / "backend" / "server.py").read_text(encoding="utf-8")

        self.assertIn("waitUntil: bgCtx ? (promise) => bgCtx.waitUntil(promise) : undefined", worker_src)
        self.assertIn("await writer.write(bytes);", journal_src)
        self.assertIn("await writer.close();", journal_src)
        self.assertIn("typeof ctx?.ctx?.waitUntil === \"function\"", journal_src)
        self.assertIn("if (!res || res.ok === false)", app_src)
        self.assertIn('notify_cloud_heavy_mode, False', bot_src)
        self.assertIn("if cloud_latest_seq == 0 and pull_seq > 0:", sync_src)
        self.assertIn("phone_chat_ids", server_src)

        # Live Node+SQLite check that worker.fetch actually schedules ctx.waitUntil on favorite & expired /api/trash
        worker_js_url = (ROOT / "cloud" / "src" / "worker.js").resolve().as_uri()
        node_script = f"""
import assert from "node:assert/strict";
import {{ DatabaseSync }} from "node:sqlite";
import worker from {json.dumps(worker_js_url)};

function makeD1() {{
  const sqlite = new DatabaseSync(":memory:");
  class Stmt {{
    constructor(sql, args = []) {{ this.sql = sql; this.args = args; }}
    bind(...args) {{ return new Stmt(this.sql, args); }}
    async first() {{ return sqlite.prepare(this.sql).get(...this.args) ?? null; }}
    async all() {{ return {{ results: sqlite.prepare(this.sql).all(...this.args), meta: {{ changes: 0 }} }}; }}
    async run() {{
      const i = sqlite.prepare(this.sql).run(...this.args);
      return {{ success: true, meta: {{ changes: Number(i.changes || 0), last_row_id: Number(i.lastInsertRowid || 0) }} }};
    }}
  }}
  return {{
    _sqlite: sqlite,
    prepare: (s) => new Stmt(s),
    batch: async (ss) => {{ const o = []; for (const s of ss) o.push(await s.run()); return o; }},
  }};
}}
const env = {{
  DB: makeD1(), THUMBS_DB: makeD1(),
  BOT_TOKEN: "12345:TEST", CHAT_ID: "-100999888",
  OWNER_PHONE: "+15550001122", AUTH_SECRET: "a".repeat(32),
  SYNC_TOKEN: "s", TG_WEBHOOK_SECRET: "w",
  ASSETS: {{ fetch: async () => new Response("ok") }},
}};
let wu = 0;
const ctx = {{ waitUntil() {{ wu++; }} }};
const hdr = {{ Origin: "https://t.workers.dev", "Content-Type": "application/json" }};
const req = (p, o = {{}}) => worker.fetch(new Request("https://t.workers.dev" + p, {{ method: o.method || "GET", headers: {{ ...hdr, ...(o.headers || {{}}) }}, body: o.body ? JSON.stringify(o.body) : undefined }}), env, ctx);
const iat = Math.floor(Date.now() / 1000);
const payload = `${{iat}}.${{iat + 3600}}`;
const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(env.AUTH_SECRET), {{ name: "HMAC", hash: "SHA-256" }}, false, ["sign"]);
const sig = [...new Uint8Array(await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(payload)))].map((b) => b.toString(16).padStart(2, "0")).join("");
const cookie = `tg_cloud_session=${{payload}}.${{sig}}`;
await req("/api/sync/topics", {{ method: "POST", headers: {{ "X-Sync-Token": "s" }}, body: {{ topics: [{{ topic_id: 10, title: "2026 Dec", kind: "month", year: 2026, month: 12 }}] }} }});
await req("/api/sync/items", {{ method: "POST", headers: {{ "X-Sync-Token": "s" }}, body: {{ items: [{{ id: 1, msg_id: 501, topic_id: 10, filename: "a.jpg", media_type: "photo", file_size: 100, taken_at: "2026-12-01T10:00:00" }}] }} }});
wu = 0;
const rFav = await req("/api/items/1/favorite", {{ method: "POST", headers: {{ Cookie: cookie }} }});
assert.equal(rFav.status, 200);
assert.equal(wu, 1, "expected auto-backup waitUntil to fire on favorite");
env.DB._sqlite.prepare("UPDATE items SET deleted_at = ? WHERE id = 1").run(new Date(Date.now() - 30 * 3600 * 1000).toISOString().slice(0, 19));
wu = 0;
const rTrash = await req("/api/trash", {{ headers: {{ Cookie: cookie }} }});
assert.equal(rTrash.status, 200);
assert.equal(wu, 1, "expected lazy trash purge waitUntil to fire on /api/trash");
"""
        proc = subprocess.run(["node", "--input-type=module", "-e", node_script], capture_output=True, text=True, timeout=15)
        self.assertEqual(proc.returncode, 0, f"node waitUntil check failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}")

    def test_cloud_auth_login_poll_contract_and_no_missing_initapp(self) -> None:
        auth_js = (ROOT / "web" / "cloud-auth.js").read_text("utf-8")
        api_js = (ROOT / "cloud" / "src" / "api.js").read_text("utf-8")
        pub_auth_js = (ROOT / "cloud" / "public" / "cloud-auth.js").read_text("utf-8")
        pub_index = (ROOT / "cloud" / "public" / "index.html").read_text("utf-8")
        # Both API response shapes must remain supported on server & client.
        self.assertIn('status: "pending",', api_js)
        self.assertIn("token: reqToken,", api_js)
        self.assertIn("pending_tg: true,", api_js)
        self.assertIn("request_token: reqToken,", api_js)
        self.assertIn("res.token || res.request_token", auth_js)
        self.assertIn("res.pending_tg", auth_js)
        # Never call non-existent initApp() after approval; reload cleanly instead.
        self.assertNotIn("initApp(", auth_js)
        self.assertIn("window.location.reload()", auth_js)
        # cloud/public must be synced with web/.
        self.assertEqual(auth_js, pub_auth_js)
        self.assertIn("/cloud-auth.js?v=3", pub_index)

    def test_ux_packages_abc_dom_ids_heavy_url_and_qr_matrix_parity(self) -> None:
        import urllib.parse
        import qrcode
        import qrcode.util

        html = (ROOT / "web" / "index.html").read_text("utf-8")
        app_js = (ROOT / "web" / "app.js").read_text("utf-8")
        auth_js = (ROOT / "web" / "cloud-auth.js").read_text("utf-8")

        # 1) Zero missing $("...") DOM ID lookups across app.js & cloud-auth.js
        defined_ids: set[str] = set()
        for src in (html, app_js, auth_js):
            defined_ids.update(re.findall(r'\bid\s*=\s*["\'`]([a-zA-Z0-9_-]+)["\'`]', src))
            defined_ids.update(re.findall(r'\.id\s*=\s*["\'`]([a-zA-Z0-9_-]+)["\'`]', src))

        missing_ids: list[str] = []
        for fname, src in (("app.js", app_js), ("cloud-auth.js", auth_js)):
            for m in re.finditer(r'\$\(\s*["\']([a-zA-Z0-9_-]+)["\']\s*\)', src):
                if m.group(1) not in defined_ids:
                    missing_ids.append(f"{fname}:#{m.group(1)}")
        self.assertEqual(missing_ids, [], f"Found orphan DOM ID lookups: {missing_ids}")

        for expected_id in (
            "emptyMainDesc",
            "trashInfoText",
            "similarSearchDesc",
            "emptyCloudConnectBtn",
            "openHeavyTgBtn",
            "qrModalTitle",
            "cfLocalQrImg",
            "cloudSiteQrImg",
            "authTgStartHint",
        ):
            self.assertIn(expected_id, defined_ids, f"Missing expected id={expected_id}")
        for removed_id in ("wifiNoticeBanner", "cfOwnerPhoneVal", "cfOwnerTgIdVal"):
            self.assertNotIn(removed_id, defined_ids, f"Removed id={removed_id} should not exist")
        self.assertIn('<details id="pcInboxBox"', html)

        # 2) Bit-exact QR matrix parity against Python qrcode across multiple URLs & masks
        urls = [
            "https://tg-smartcloud.workers.dev",
            "https://tg-smartcloud-family-archive-2026.workers.dev",
            "https://example.com/a?b=1&c=2",
            "https://tg-smartcloud-very-long-subdomain-example-2026.workers.dev/path/with/many/segments?alpha=1234567890&beta=abcdefghij&gamma=0987654321",
        ]
        node_code = (
            "const fs = require('fs'), vm = require('vm');\n"
            "const code = fs.readFileSync(process.argv[1], 'utf8');\n"
            "const ctx = { window: {}, TextEncoder, encodeURIComponent, Math, Uint8Array, Array, String, Number, Error };\n"
            "vm.runInNewContext(code, ctx);\n"
            "const urls = JSON.parse(process.argv[2]);\n"
            "const out = {};\n"
            "for (const u of urls) {\n"
            "  out[u] = {\n"
            "    auto: ctx.window._computeQrMatrixForTest(u, null),\n"
            "    m0: ctx.window._computeQrMatrixForTest(u, 0),\n"
            "    m5: ctx.window._computeQrMatrixForTest(u, 5),\n"
            "    svg: ctx.window.buildCloudQrSvgDataUrl(u),\n"
            "  };\n"
            "}\n"
            "process.stdout.write(JSON.stringify(out));\n"
        )
        proc = subprocess.run(
            ["node", "-e", node_code, str(ROOT / "web" / "cloud-auth.js"), json.dumps(urls)],
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        qr_res = json.loads(proc.stdout)
        for u in urls:
            for key, mask in (("m0", 0), ("m5", 5)):
                qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L, box_size=1, border=0, mask_pattern=mask)
                qr.add_data(qrcode.util.QRData(u.encode("utf-8"), mode=qrcode.util.MODE_8BIT_BYTE))
                qr.make(fit=True)
                self.assertEqual(qr_res[u][key], qr.get_matrix(), f"QR mismatch for {u} mask={mask}")
            # Auto-selected mask must match one of the 8 exact ISO masks
            matched = False
            for mask in range(8):
                qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L, box_size=1, border=0, mask_pattern=mask)
                qr.add_data(qrcode.util.QRData(u.encode("utf-8"), mode=qrcode.util.MODE_8BIT_BYTE))
                qr.make(fit=True)
                if qr_res[u]["auto"] == qr.get_matrix():
                    matched = True
                    break
            self.assertTrue(matched, f"Auto QR matrix did not match any valid mask for {u}")
            svg_url = qr_res[u]["svg"]
            self.assertTrue(svg_url.startswith("data:image/svg+xml;charset=utf-8,"))
            decoded_svg = urllib.parse.unquote(svg_url.split(",", 1)[1])
            self.assertIn("<svg", decoded_svg)
            self.assertIn("<path", decoded_svg)

        # 3) heavy.topic_telegram_url returns exact t.me/c link and guards against group mismatch
        chat_id = -100777888999
        cfg_mod.save_config(
            {
                **cfg_mod.DEFAULT_CONFIG,
                "bot_token": "123:TEST",
                "bot_id": 123,
                "bot_username": "demo_bot",
                "bot_chat_id": chat_id,
                "bot_chat_title": "Demo Archive",
            }
        )
        db.set_db_meta("bot_chat_id", str(chat_id))
        db.upsert_topic(42, "📥 Файлы более 50 МБ", kind="heavy_inbox")
        client = TestClient(server.app)
        st = client.get("/api/status").json()
        self.assertEqual(st["heavy"]["topic_telegram_url"], "https://t.me/c/777888999/42")

        # Mismatched db_meta chat_id must never leak another group's topic link
        db.set_db_meta("bot_chat_id", "-100111222333")
        st_mismatch = client.get("/api/status").json()
        self.assertIsNone(st_mismatch["heavy"]["topic_telegram_url"])


if __name__ == "__main__":
    unittest.main()
