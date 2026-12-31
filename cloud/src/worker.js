// Standalone Cloudflare Worker entrypoint for Telegram Gallery
// - Serves static assets via env.ASSETS (unlimited free requests on Workers Static Assets)
// - Auto-initializes D1 schema (DB + THUMBS_DB) with write-efficient composite indexes
// - Auto-generates AUTH_SECRET, TG_WEBHOOK_SECRET, and SYNC_TOKEN in DB.app_config on first run
// - Auto-registers Telegram webhook on first HTTPS visit (no manual curl setWebhook needed)
// - Provides resumable HTTPS sync API (/api/sync/*) for the local desktop app

import { onRequest as handleApi, isAuthorized, isSameOriginMutation, purgeTrashItemsCloud } from "./api.js";
import {
  CLOUD_JOURNAL_SCHEMA_SQL,
  getCloudChangesSince,
  getCloudLatestSeq,
  runCloudPhoneBackup,
} from "./cloud_journal.js";

const SCHEMA_VERSION = "4";
const CORS_HEADERS_NONE = {};
const SECRETS_CACHE_TTL_MS = 30_000;
const MAX_CLOUD_THUMB_BYTES = 64 * 1024;

const _schemaReady = new WeakMap(); // best-effort per-isolate cache keyed by DB object (never blocks re-check across tests)
let _cachedSecrets = null;
let _cachedSecretsDb = null;
let _cachedSecretsTs = 0;
let _cachedWebhookKey = "";

function json(data, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
      "X-Robots-Tag": "noindex, nofollow, noarchive, nosnippet",
      ...CORS_HEADERS_NONE,
      ...extraHeaders,
    },
  });
}

function errorJson(detail, status = 400, extra = {}) {
  return json({ detail, ...extra }, status);
}

function randomHex(bytesLen = 32) {
  const bytes = new Uint8Array(bytesLen);
  crypto.getRandomValues(bytes);
  return [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function constantTimeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string") return false;
  const enc = new TextEncoder();
  const ab = enc.encode(a);
  const bb = enc.encode(b);
  const len = Math.max(ab.length, bb.length);
  let diff = ab.length ^ bb.length;
  for (let i = 0; i < len; i++) {
    diff |= (ab[i] || 0) ^ (bb[i] || 0);
  }
  return diff === 0;
}

function isQuotaError(err) {
  const s = String(err?.message || err || "").toLowerCase();
  return (
    s.includes("daily row write limit") ||
    s.includes("daily row read limit") ||
    s.includes("rows written") ||
    (s.includes("d1_error") && s.includes("limit")) ||
    s.includes("quota") ||
    s.includes("7500") ||
    s.includes("too many requests")
  );
}

function isStorageFullError(err) {
  const s = String(err?.message || err || "").toLowerCase();
  return (
    s.includes("database or disk is full") ||
    s.includes("sqlite_full") ||
    s.includes("storage limit") ||
    s.includes("maximum database size") ||
    s.includes("maximum db size") ||
    s.includes("exceeded maximum") ||
    s.includes("size limit")
  );
}

function base64ToBytes(b64) {
  const bin = atob(String(b64 || ""));
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) {
    out[i] = bin.charCodeAt(i);
  }
  return out;
}

export async function ensureCloudSchema(env) {
  if (!env.DB) throw new Error("D1 binding DB is not configured");
  if (_schemaReady.get(env.DB) === SCHEMA_VERSION) return;

  try {
    const row = await env.DB.prepare("SELECT v FROM cache_kv WHERE k = 'schema_version' LIMIT 1").first();
    if (row && String(row.v) === SCHEMA_VERSION) {
      _schemaReady.set(env.DB, SCHEMA_VERSION);
      return;
    }
  } catch (_) {
    // Table does not exist yet — run full initialization below
  }

  const stmts = [
    `CREATE TABLE IF NOT EXISTS app_config (
      k TEXT PRIMARY KEY,
      v TEXT NOT NULL,
      updated_at INTEGER NOT NULL
    )`,
    `CREATE TABLE IF NOT EXISTS topics (
      topic_id INTEGER PRIMARY KEY,
      title TEXT NOT NULL,
      kind TEXT NOT NULL DEFAULT 'month',
      year INTEGER,
      month INTEGER,
      created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )`,
    `CREATE TABLE IF NOT EXISTS items (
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
      month_day TEXT,
      is_screenshot INTEGER NOT NULL DEFAULT 0,
      is_favorite INTEGER NOT NULL DEFAULT 0,
      is_live_video INTEGER NOT NULL DEFAULT 0,
      tags TEXT DEFAULT '',
      thumb_path TEXT,
      hd_thumb_path TEXT,
      duration REAL,
      camera TEXT,
      gps_lat REAL,
      gps_lon REAL,
      bot_file_id TEXT,
      thumb_file_id TEXT,
      ocr_text TEXT,
      dhash TEXT,
      live_video_id INTEGER,
      uploaded_at TEXT DEFAULT CURRENT_TIMESTAMP,
      deleted_at TEXT
    )`,
    `CREATE TABLE IF NOT EXISTS albums (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      name TEXT NOT NULL UNIQUE,
      created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )`,
    `CREATE TABLE IF NOT EXISTS album_items (
      album_id INTEGER NOT NULL,
      item_id INTEGER NOT NULL,
      added_at TEXT DEFAULT CURRENT_TIMESTAMP,
      PRIMARY KEY (album_id, item_id)
    )`,
    `CREATE TABLE IF NOT EXISTS similar_ignored (
      item_id INTEGER PRIMARY KEY,
      created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )`,
    `CREATE TABLE IF NOT EXISTS login_attempts (
      ip TEXT PRIMARY KEY,
      fails INTEGER NOT NULL DEFAULT 0,
      locked_until INTEGER NOT NULL DEFAULT 0
    )`,
    `CREATE TABLE IF NOT EXISTS auth_requests (
      token TEXT PRIMARY KEY,
      ip TEXT,
      ua TEXT,
      status TEXT NOT NULL DEFAULT 'pending',
      tg_msg_id INTEGER,
      expires_at INTEGER NOT NULL,
      created_at INTEGER NOT NULL
    )`,
    `CREATE TABLE IF NOT EXISTS cache_kv (
      k TEXT PRIMARY KEY,
      v TEXT NOT NULL,
      updated_at INTEGER NOT NULL
    )`,
    // Trim redundant single-column indexes to cut initial sync D1 writes by ~2.5x
    // while keeping daily D1 reads minimal across all views.
    "CREATE INDEX IF NOT EXISTS idx_items_del_live_taken ON items(deleted_at, is_live_video, taken_at DESC, msg_id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_items_topic_del_taken ON items(topic_id, deleted_at, taken_at DESC, msg_id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_items_del_fav_taken ON items(deleted_at, is_favorite, taken_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_items_memories ON items(deleted_at, is_live_video, is_screenshot, month_day, taken_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_items_gps ON items(deleted_at, is_live_video, taken_at DESC) WHERE gps_lat IS NOT NULL AND gps_lon IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS idx_items_sha256 ON items(sha256)",
    "CREATE INDEX IF NOT EXISTS idx_items_file_size ON items(filename, file_size)",
    "CREATE INDEX IF NOT EXISTS idx_items_live_video ON items(live_video_id)",
    "CREATE INDEX IF NOT EXISTS idx_items_thumb_path ON items(thumb_path)",
    "CREATE INDEX IF NOT EXISTS idx_album_items_album ON album_items(album_id, item_id)",
    ...CLOUD_JOURNAL_SCHEMA_SQL,
    `INSERT INTO cache_kv (k, v, updated_at) VALUES ('schema_version', '${SCHEMA_VERSION}', ${Math.floor(Date.now() / 1000)})
     ON CONFLICT(k) DO UPDATE SET v = excluded.v, updated_at = excluded.updated_at`,
  ];

  await env.DB.batch(stmts.map((sql) => env.DB.prepare(sql)));

  if (env.THUMBS_DB) {
    await env.THUMBS_DB.prepare(
      "CREATE TABLE IF NOT EXISTS thumbs (id INTEGER PRIMARY KEY, data BLOB NOT NULL)"
    ).run();
  }

  _schemaReady.set(env.DB, SCHEMA_VERSION);
}

async function getOrCreateSecret(db, key, bytesLen = 32) {
  const nowSec = Math.floor(Date.now() / 1000);
  await db.prepare(
    "INSERT OR IGNORE INTO app_config (k, v, updated_at) VALUES (?, ?, ?)"
  ).bind(key, randomHex(bytesLen), nowSec).run();
  const row = await db.prepare("SELECT v FROM app_config WHERE k = ? LIMIT 1").bind(key).first();
  return String(row?.v || "").trim();
}

export async function getRuntimeEnv(env) {
  const needAuth = !String(env.AUTH_SECRET || "").trim();
  const needWebhook = !String(env.TG_WEBHOOK_SECRET || "").trim();
  const needSync = !String(env.SYNC_TOKEN || "").trim();

  if (!needAuth && !needWebhook && !needSync) return env;

  const nowMs = Date.now();
  if (_cachedSecrets && _cachedSecretsDb === env.DB && nowMs - _cachedSecretsTs < SECRETS_CACHE_TTL_MS) {
    return {
      ...env,
      AUTH_SECRET: String(env.AUTH_SECRET || "").trim() || _cachedSecrets.authSecret,
      TG_WEBHOOK_SECRET: String(env.TG_WEBHOOK_SECRET || "").trim() || _cachedSecrets.webhookSecret,
      SYNC_TOKEN: String(env.SYNC_TOKEN || "").trim() || _cachedSecrets.syncToken,
    };
  }

  const rowsRes = await env.DB.prepare(
    "SELECT k, v FROM app_config WHERE k IN ('auth_secret', 'webhook_secret', 'sync_token')"
  ).all();
  const map = new Map();
  for (const r of rowsRes?.results || []) map.set(r.k, String(r.v || "").trim());

  const authSecret = String(env.AUTH_SECRET || "").trim() || map.get("auth_secret") || await getOrCreateSecret(env.DB, "auth_secret", 32);
  const webhookSecret = String(env.TG_WEBHOOK_SECRET || "").trim() || map.get("webhook_secret") || await getOrCreateSecret(env.DB, "webhook_secret", 24);
  const syncToken = String(env.SYNC_TOKEN || "").trim() || map.get("sync_token") || await getOrCreateSecret(env.DB, "sync_token", 18);

  _cachedSecretsDb = env.DB;
  _cachedSecrets = { authSecret, webhookSecret, syncToken };
  _cachedSecretsTs = nowMs;

  return {
    ...env,
    AUTH_SECRET: authSecret,
    TG_WEBHOOK_SECRET: webhookSecret,
    SYNC_TOKEN: syncToken,
  };
}

async function shortTokenKey(origin, botToken, secretToken = "") {
  const data = new TextEncoder().encode(`${origin}|${botToken}|${secretToken}`);
  const buf = await crypto.subtle.digest("SHA-256", data);
  const hex = [...new Uint8Array(buf)].slice(0, 6).map((b) => b.toString(16).padStart(2, "0")).join("");
  return `${origin}#${hex}`;
}

async function ensureTelegramWebhook(env, origin, force = false, verifyLive = false) {
  const botToken = String(env.BOT_TOKEN || "").trim();
  const secretToken = String(env.TG_WEBHOOK_SECRET || "").trim();
  if (!botToken || !secretToken || !origin.startsWith("https://")) {
    return { ok: false, skipped: true };
  }
  const nowSec = Math.floor(Date.now() / 1000);
  if (force !== "override_heavy") {
    const heavyRow = await env.DB.prepare("SELECT v FROM app_config WHERE k = 'heavy_mode_until' LIMIT 1").first().catch(() => null);
    const heavyUntil = Number(heavyRow?.v || 0);
    if (heavyUntil > nowSec) {
      return {
        ok: false,
        heavy_mode_active: true,
        description: "Large video sorting (>50 MB) is active on the desktop app.",
      };
    }
  }
  const cacheKey = await shortTokenKey(origin, botToken, secretToken);
  const expectedUrl = `${origin}/api/tg-webhook`;
  if (!force && !verifyLive && _cachedWebhookKey === cacheKey) {
    return { ok: true, cached: true };
  }
  if (!force && !verifyLive) {
    const row = await env.DB.prepare("SELECT v FROM app_config WHERE k = 'webhook_origin' LIMIT 1").first();
    if (row && String(row.v || "") === cacheKey) {
      _cachedWebhookKey = cacheKey;
      return { ok: true, cached: true };
    }
  }
  if (!force && verifyLive) {
    try {
      const infoResp = await fetch(`https://api.telegram.org/bot${botToken}/getWebhookInfo`);
      const infoData = await infoResp.json().catch(() => ({}));
      if (infoData?.ok && String(infoData.result?.url || "") === expectedUrl) {
        _cachedWebhookKey = cacheKey;
        return { ok: true, verified: true };
      }
    } catch (_) {
      // Fall through to setWebhook attempt
    }
  }
  try {
    const resp = await fetch(`https://api.telegram.org/bot${botToken}/setWebhook`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: expectedUrl,
        secret_token: secretToken,
        allowed_updates: ["callback_query", "message"],
      }),
    });
    const data = await resp.json().catch(() => ({}));
    if (data && data.ok) {
      _cachedWebhookKey = cacheKey;
      await env.DB.prepare(
        `INSERT INTO app_config (k, v, updated_at) VALUES ('webhook_origin', ?, ?)
         ON CONFLICT(k) DO UPDATE SET v = excluded.v, updated_at = excluded.updated_at`
      ).bind(cacheKey, Math.floor(Date.now() / 1000)).run();
      return { ok: true };
    }
    return { ok: false, description: data?.description || "setWebhook failed" };
  } catch (e) {
    return { ok: false, description: String(e?.message || e) };
  }
}

async function invalidateAllCaches(db) {
  await db.prepare(
    `DELETE FROM cache_kv WHERE k != 'schema_version' AND k != 'min_session_iat' AND k != 'tg_wrong_alert_rl' AND k != 'ui_lang'`
  ).run();
}

function isSyncAuthorized(request, env) {
  const expected = String(env.SYNC_TOKEN || "").trim();
  if (!expected) return false;
  const provided = String(request.headers.get("X-Sync-Token") || "").trim();
  return Boolean(provided) && constantTimeEqual(provided, expected);
}

async function handleSyncRoute(request, env, path, method) {
  if (!isSyncAuthorized(request, env)) {
    return errorJson("Invalid sync token", 401);
  }

  try {
    if (method === "GET" && path === "/sync/state") {
      const [itemsAgg, topicsAgg, albumsAgg, cfgRes, latestSeq] = await Promise.all([
        env.DB.prepare("SELECT COALESCE(MAX(id), 0) AS max_id, COUNT(*) AS cnt FROM items").first(),
        env.DB.prepare("SELECT COUNT(*) AS cnt FROM topics").first(),
        env.DB.prepare("SELECT COUNT(*) AS cnt FROM albums").first(),
        env.DB.prepare("SELECT k, v FROM app_config WHERE k IN ('last_pc_item_id', 'last_pc_thumb_id')").all(),
        getCloudLatestSeq(env.DB),
      ]);
      const cfgMap = new Map();
      for (const r of cfgRes?.results || []) cfgMap.set(String(r.k), Number(r.v || 0));
      let maxThumbId = 0;
      let thumbCount = 0;
      if (env.THUMBS_DB) {
        const thAgg = await env.THUMBS_DB.prepare(
          "SELECT COALESCE(MAX(id), 0) AS max_id, COUNT(*) AS cnt FROM thumbs"
        ).first();
        maxThumbId = Number(thAgg?.max_id || 0);
        thumbCount = Number(thAgg?.cnt || 0);
      }
      return json({
        ok: true,
        max_item_id: Number(itemsAgg?.max_id || 0),
        last_pc_item_id: Number(cfgMap.get("last_pc_item_id") || 0),
        last_pc_thumb_id: Number(cfgMap.get("last_pc_thumb_id") || 0),
        item_count: Number(itemsAgg?.cnt || 0),
        max_thumb_id: maxThumbId,
        thumb_count: thumbCount,
        topic_count: Number(topicsAgg?.cnt || 0),
        album_count: Number(albumsAgg?.cnt || 0),
        latest_seq: latestSeq,
        server_now: Math.floor(Date.now() / 1000),
      });
    }

    if (method === "GET" && path === "/sync/changes") {
      const u = new URL(request.url);
      const sinceSeq = Number(u.searchParams.get("since_seq") || 0);
      const limit = Number(u.searchParams.get("limit") || 500);
      const payload = await getCloudChangesSince(env.DB, sinceSeq, limit);
      return json(payload);
    }

    if (method === "POST" && path === "/sync/heavy-mode") {
      const body = await request.json().catch(() => ({}));
      const active = Boolean(body.active);
      const nowSec = Math.floor(Date.now() / 1000);
      const ttlSec = Math.max(60, Math.min(21600, Number(body.ttl_sec || 7200)));
      const u = new URL(request.url);
      if (active) {
        _cachedWebhookKey = "";
        await env.DB.batch([
          env.DB.prepare(
            `INSERT INTO app_config (k, v, updated_at) VALUES ('heavy_mode_until', ?, ?)
             ON CONFLICT(k) DO UPDATE SET v = excluded.v, updated_at = excluded.updated_at`
          ).bind(String(nowSec + ttlSec), nowSec),
          env.DB.prepare("DELETE FROM app_config WHERE k = 'webhook_origin'"),
        ]);
        return json({ ok: true, active: true, heavy_mode_until: nowSec + ttlSec });
      }
      await env.DB.prepare(
        `INSERT INTO app_config (k, v, updated_at) VALUES ('heavy_mode_until', '0', ?)
         ON CONFLICT(k) DO UPDATE SET v = '0', updated_at = excluded.updated_at`
      ).bind(nowSec).run();
      const wh = await ensureTelegramWebhook(env, u.origin, "override_heavy", false);
      return json({ ok: true, active: false, webhook_restored: Boolean(wh.ok), webhook_error: wh.description || "" });
    }

    if (method === "POST" && path === "/sync/topics") {
      const body = await request.json().catch(() => ({}));
      const topics = Array.isArray(body.topics) ? body.topics : [];
      if (!topics.length) return json({ ok: true, synced: 0 });
      const stmts = [];
      for (const t of topics) {
        const topicId = Number(t.topic_id);
        if (!Number.isFinite(topicId) || topicId <= 0) continue;
        stmts.push(
          env.DB.prepare(
            `INSERT INTO topics (topic_id, title, kind, year, month, created_at)
             VALUES (?, ?, ?, ?, ?, COALESCE(?, CURRENT_TIMESTAMP))
             ON CONFLICT(topic_id) DO UPDATE SET
               title = excluded.title,
               kind = excluded.kind,
               year = excluded.year,
               month = excluded.month`
          ).bind(
            topicId,
            String(t.title || ""),
            String(t.kind || "month"),
            t.year != null && Number.isFinite(Number(t.year)) ? Number(t.year) : null,
            t.month != null && Number.isFinite(Number(t.month)) ? Number(t.month) : null,
            t.created_at || null,
          )
        );
      }
      if (!stmts.length) return json({ ok: true, synced: 0, rows_written: 0 });
      const res = await env.DB.batch(stmts);
      const rowsWritten = res.reduce((s, r) => s + Number(r?.meta?.rows_written || 0), 0);
      return json({ ok: true, synced: stmts.length, rows_written: rowsWritten });
    }

    if (method === "POST" && path === "/sync/items") {
      const body = await request.json().catch(() => ({}));
      const items = Array.isArray(body.items) ? body.items : [];
      if (!items.length) return json({ ok: true, synced: 0, max_id: 0, rows_written: 0, id_map: {} });
      const pullSeqInt = Number.isFinite(Number(body.pull_seq))
        ? Math.max(0, Math.trunc(Number(body.pull_seq)))
        : 9007199254740991;

      // Key strictly on msg_id so phone-uploaded rows in D1 never collide with desktop SQLite autoincrement IDs.
      const candidateItems = [];
      const candidateMsgIds = [];
      let maxId = 0;
      for (const it of items) {
        const localId = Number(it.id);
        const msgId = Number(it.msg_id);
        const topicId = Number(it.topic_id);
        if (!Number.isFinite(msgId) || msgId <= 0 || !Number.isFinite(topicId)) continue;
        if (Number.isFinite(localId) && localId > maxId) maxId = localId;
        candidateItems.push(it);
        candidateMsgIds.push(msgId);
      }
      if (!candidateItems.length) return json({ ok: true, synced: 0, max_id: 0, rows_written: 0, id_map: {} });

      // Never resurrect items that were purged on the phone after pullSeqInt
      const purgedAfterPull = new Set();
      if (pullSeqInt < 9007199254740991) {
        for (let i = 0; i < candidateMsgIds.length; i += 80) {
          const slice = candidateMsgIds.slice(i, i + 80);
          const ph = slice.map(() => "?").join(",");
          const pRows = await env.DB.prepare(
            `SELECT msg_id FROM cloud_item_changes WHERE op = 'purge' AND seq > ? AND msg_id IN (${ph})`
          ).bind(pullSeqInt, ...slice).all();
          for (const pr of pRows?.results || []) purgedAfterPull.add(Number(pr.msg_id));
        }
      }
      const validItems = candidateItems.filter((it) => !purgedAfterPull.has(Number(it.msg_id)));
      const msgIds = validItems.map((it) => Number(it.msg_id));
      if (!validItems.length) return json({ ok: true, synced: 0, max_id: maxId, rows_written: 0, id_map: {} });

      const stmts = [];
      for (const it of validItems) {
        const msgId = Number(it.msg_id);
        const takenAt = String(it.taken_at || "");
        const monthDay = /^\d{4}-\d{2}-\d{2}/.test(takenAt) ? takenAt.slice(5, 10) : null;
        stmts.push(
          env.DB.prepare(
            `INSERT INTO items (
              msg_id, topic_id, filename, media_type, mime_type, file_size,
              sha256, width, height, taken_at, month_day, is_screenshot, is_favorite,
              is_live_video, tags, thumb_path, hd_thumb_path, duration, camera,
              gps_lat, gps_lon, bot_file_id, thumb_file_id, ocr_text, dhash,
              live_video_id, uploaded_at, deleted_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, COALESCE(?, CURRENT_TIMESTAMP), ?)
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
              month_day = excluded.month_day,
              is_screenshot = excluded.is_screenshot,
              is_favorite = CASE WHEN COALESCE((SELECT seq FROM cloud_item_changes WHERE msg_id = excluded.msg_id), 0) > ${pullSeqInt} THEN items.is_favorite ELSE excluded.is_favorite END,
              is_live_video = excluded.is_live_video,
              tags = CASE WHEN COALESCE((SELECT seq FROM cloud_item_changes WHERE msg_id = excluded.msg_id), 0) > ${pullSeqInt} THEN items.tags ELSE excluded.tags END,
              duration = COALESCE(excluded.duration, items.duration),
              camera = COALESCE(excluded.camera, items.camera),
              gps_lat = COALESCE(excluded.gps_lat, items.gps_lat),
              gps_lon = COALESCE(excluded.gps_lon, items.gps_lon),
              bot_file_id = COALESCE(excluded.bot_file_id, items.bot_file_id),
              thumb_file_id = COALESCE(excluded.thumb_file_id, items.thumb_file_id),
              ocr_text = COALESCE(excluded.ocr_text, items.ocr_text),
              dhash = COALESCE(excluded.dhash, items.dhash),
              deleted_at = CASE WHEN COALESCE((SELECT seq FROM cloud_item_changes WHERE msg_id = excluded.msg_id), 0) > ${pullSeqInt} THEN items.deleted_at ELSE excluded.deleted_at END`
          ).bind(
            msgId,
            Number(it.topic_id),
            String(it.filename || ""),
            String(it.media_type || "photo"),
            it.mime_type || null,
            Number(it.file_size || 0),
            it.sha256 || null,
            it.width != null ? Number(it.width) : null,
            it.height != null ? Number(it.height) : null,
            takenAt,
            monthDay,
            it.is_screenshot ? 1 : 0,
            it.is_favorite ? 1 : 0,
            it.is_live_video ? 1 : 0,
            String(it.tags || ""),
            null,
            null,
            it.duration != null ? Number(it.duration) : null,
            it.camera || null,
            it.gps_lat != null ? Number(it.gps_lat) : null,
            it.gps_lon != null ? Number(it.gps_lon) : null,
            it.bot_file_id || null,
            it.thumb_file_id || null,
            it.ocr_text || null,
            it.dhash || null,
            null,
            it.uploaded_at || null,
            it.deleted_at || null,
          )
        );
      }

      const res = await env.DB.batch(stmts);
      const rowsWritten = res.reduce((s, r) => s + Number(r?.meta?.rows_written || 0), 0);

      // Resolve authoritative cloud IDs by msg_id (chunked <=80 for D1's 100 bound-param limit).
      const msgToCloudId = new Map();
      for (let i = 0; i < msgIds.length; i += 80) {
        const slice = msgIds.slice(i, i + 80);
        const ph = slice.map(() => "?").join(",");
        const idRows = await env.DB.prepare(`SELECT id, msg_id FROM items WHERE msg_id IN (${ph})`).bind(...slice).all();
        for (const r of idRows?.results || []) {
          msgToCloudId.set(Number(r.msg_id), Number(r.id));
        }
      }

      const idMap = {};
      const followStmts = [];
      const liveMsgIds = [...new Set(validItems.map((it) => Number(it.live_video_msg_id || 0)).filter((v) => v > 0))];
      const liveMsgToCloudId = new Map();
      for (let i = 0; i < liveMsgIds.length; i += 80) {
        const slice = liveMsgIds.slice(i, i + 80);
        const lph = slice.map(() => "?").join(",");
        const lRows = await env.DB.prepare(`SELECT id, msg_id FROM items WHERE msg_id IN (${lph})`).bind(...slice).all();
        for (const r of lRows?.results || []) {
          liveMsgToCloudId.set(Number(r.msg_id), Number(r.id));
        }
      }

      for (const it of validItems) {
        const localId = Number(it.id);
        const cloudId = msgToCloudId.get(Number(it.msg_id));
        if (!cloudId) continue;
        if (Number.isFinite(localId) && localId > 0) idMap[String(localId)] = cloudId;
        if (it.has_thumb) {
          followStmts.push(
            env.DB.prepare("UPDATE items SET thumb_path = ? WHERE id = ? AND (thumb_path IS NULL OR thumb_path != ?)")
              .bind(String(cloudId), cloudId, String(cloudId))
          );
        }
        const liveMsgId = Number(it.live_video_msg_id || 0);
        if (liveMsgId > 0 && liveMsgToCloudId.has(liveMsgId)) {
          followStmts.push(
            env.DB.prepare("UPDATE items SET live_video_id = ? WHERE id = ?")
              .bind(liveMsgToCloudId.get(liveMsgId), cloudId)
          );
        }
      }
      if (followStmts.length) {
        await env.DB.batch(followStmts);
      }
      if (maxId > 0) {
        const nowSec = Math.floor(Date.now() / 1000);
        await env.DB.prepare(
          `INSERT INTO app_config (k, v, updated_at) VALUES ('last_pc_item_id', ?, ?)
           ON CONFLICT(k) DO UPDATE SET
             v = CASE WHEN CAST(excluded.v AS INTEGER) > CAST(app_config.v AS INTEGER) THEN excluded.v ELSE app_config.v END,
             updated_at = excluded.updated_at`
        ).bind(String(maxId), nowSec).run();
      }

      return json({ ok: true, synced: validItems.length, max_id: maxId, rows_written: rowsWritten, id_map: idMap });
    }

    if (method === "POST" && path === "/sync/delete-items") {
      const body = await request.json().catch(() => ({}));
      const msgIds = (Array.isArray(body.msg_ids) ? body.msg_ids : [])
        .map((v) => Number(v))
        .filter((v) => Number.isFinite(v) && v > 0);
      if (!msgIds.length) return json({ ok: true, deleted: 0 });
      const cloudIds = [];
      for (let i = 0; i < msgIds.length; i += 80) {
        const slice = msgIds.slice(i, i + 80);
        const ph = slice.map(() => "?").join(",");
        const rows = await env.DB.prepare(`SELECT id FROM items WHERE msg_id IN (${ph})`).bind(...slice).all();
        for (const r of rows?.results || []) {
          const cid = Number(r.id);
          if (Number.isFinite(cid) && cid > 0) cloudIds.push(cid);
        }
      }
      if (!cloudIds.length) return json({ ok: true, deleted: 0 });
      for (let i = 0; i < cloudIds.length; i += 80) {
        const slice = cloudIds.slice(i, i + 80);
        const cph = slice.map(() => "?").join(",");
        await env.DB.batch([
          env.DB.prepare(`DELETE FROM album_items WHERE item_id IN (${cph})`).bind(...slice),
          env.DB.prepare(`DELETE FROM similar_ignored WHERE item_id IN (${cph})`).bind(...slice),
          env.DB.prepare(`UPDATE items SET live_video_id = NULL WHERE live_video_id IN (${cph})`).bind(...slice),
          env.DB.prepare(`DELETE FROM items WHERE id IN (${cph})`).bind(...slice),
        ]);
        if (env.THUMBS_DB) {
          await env.THUMBS_DB.prepare(`DELETE FROM thumbs WHERE id IN (${cph})`).bind(...slice).run().catch(() => {});
        }
      }
      await invalidateAllCaches(env.DB);
      return json({ ok: true, deleted: cloudIds.length });
    }

    if (method === "POST" && path === "/sync/albums") {
      const body = await request.json().catch(() => ({}));
      const albums = Array.isArray(body.albums) ? body.albums : [];
      const albumItems = Array.isArray(body.album_items) ? body.album_items : [];
      const deletedAlbums = Array.isArray(body.deleted_albums)
        ? body.deleted_albums.map((s) => String(s || "").trim()).filter(Boolean)
        : [];
      const removedAlbumItems = Array.isArray(body.removed_album_items) ? body.removed_album_items : [];

      for (const delName of deletedAlbums) {
        const row = await env.DB.prepare("SELECT id FROM albums WHERE name = ? LIMIT 1").bind(delName).first();
        if (row?.id) {
          await env.DB.batch([
            env.DB.prepare("DELETE FROM album_items WHERE album_id = ?").bind(Number(row.id)),
            env.DB.prepare("DELETE FROM albums WHERE id = ?").bind(Number(row.id)),
          ]);
        }
      }

      const stmts = [];
      for (const a of albums) {
        const name = String(a.name || "").trim();
        if (!name) continue;
        stmts.push(
          env.DB.prepare(
            `INSERT INTO albums (name, created_at)
             VALUES (?, COALESCE(?, CURRENT_TIMESTAMP))
             ON CONFLICT(name) DO UPDATE SET name = excluded.name`
          ).bind(name, a.created_at || null)
        );
      }
      if (stmts.length) await env.DB.batch(stmts);

      // Build name -> cloud album id & msg_id -> cloud item id maps for collision-free linking.
      const albumNameToId = new Map();
      const allAlbumsRes = await env.DB.prepare("SELECT id, name FROM albums").all();
      for (const r of allAlbumsRes?.results || []) albumNameToId.set(String(r.name), Number(r.id));

      const allRefMsgIds = [
        ...albumItems.map((ai) => Number(ai.item_msg_id || 0)),
        ...removedAlbumItems.map((ri) => Number(ri.item_msg_id || 0)),
      ];
      const itemMsgIds = [...new Set(allRefMsgIds.filter((v) => v > 0))];
      const msgToCloudItemId = new Map();
      for (let i = 0; i < itemMsgIds.length; i += 80) {
        const slice = itemMsgIds.slice(i, i + 80);
        const ph = slice.map(() => "?").join(",");
        const r = await env.DB.prepare(`SELECT id, msg_id FROM items WHERE msg_id IN (${ph})`).bind(...slice).all();
        for (const row of r?.results || []) msgToCloudItemId.set(Number(row.msg_id), Number(row.id));
      }

      const unlinkStmts = [];
      for (const ri of removedAlbumItems) {
        const albumId = ri.album_name && albumNameToId.has(String(ri.album_name))
          ? albumNameToId.get(String(ri.album_name))
          : 0;
        const itemId = ri.item_msg_id && msgToCloudItemId.has(Number(ri.item_msg_id))
          ? msgToCloudItemId.get(Number(ri.item_msg_id))
          : 0;
        if (albumId > 0 && itemId > 0) {
          unlinkStmts.push(
            env.DB.prepare("DELETE FROM album_items WHERE album_id = ? AND item_id = ?").bind(albumId, itemId)
          );
        }
      }
      for (let i = 0; i < unlinkStmts.length; i += 80) {
        await env.DB.batch(unlinkStmts.slice(i, i + 80));
      }

      const linkStmts = [];
      for (const ai of albumItems) {
        const albumId = ai.album_name && albumNameToId.has(String(ai.album_name))
          ? albumNameToId.get(String(ai.album_name))
          : 0;
        const itemId = ai.item_msg_id && msgToCloudItemId.has(Number(ai.item_msg_id))
          ? msgToCloudItemId.get(Number(ai.item_msg_id))
          : 0;
        if (!Number.isFinite(albumId) || albumId <= 0 || !Number.isFinite(itemId) || itemId <= 0) continue;
        linkStmts.push(
          env.DB.prepare(
            `INSERT OR IGNORE INTO album_items (album_id, item_id, added_at)
             VALUES (?, ?, COALESCE(?, CURRENT_TIMESTAMP))`
          ).bind(albumId, itemId, ai.added_at || null)
        );
      }
      if (!linkStmts.length) return json({ ok: true, synced: stmts.length, rows_written: 0 });
      const res = await env.DB.batch(linkStmts);
      const rowsWritten = res.reduce((s, r) => s + Number(r?.meta?.rows_written || 0), 0);
      return json({ ok: true, synced: stmts.length + linkStmts.length, rows_written: rowsWritten });
    }

    if (method === "POST" && path === "/sync/thumbs") {
      if (!env.THUMBS_DB) {
        return json({ ok: true, skipped: true, synced: 0, max_id: 0 });
      }
      const body = await request.json().catch(() => ({}));
      const thumbs = Array.isArray(body.thumbs) ? body.thumbs : [];
      if (!thumbs.length) return json({ ok: true, synced: 0, max_id: 0 });
      // Prefer msg_id lookup so resumed syncs never write thumbnails onto colliding autoincrement IDs.
      const thumbMsgIds = [...new Set(thumbs.map((th) => Number(th.msg_id || 0)).filter((v) => Number.isFinite(v) && v > 0))];
      const msgToCloudId = new Map();
      for (let i = 0; i < thumbMsgIds.length; i += 80) {
        const slice = thumbMsgIds.slice(i, i + 80);
        const ph = slice.map(() => "?").join(",");
        const idRows = await env.DB.prepare(`SELECT id, msg_id FROM items WHERE msg_id IN (${ph})`).bind(...slice).all();
        for (const r of idRows?.results || []) msgToCloudId.set(Number(r.msg_id), Number(r.id));
      }
      const stmts = [];
      let maxId = 0;
      for (const th of thumbs) {
        if (!th.data_b64) continue;
        const msgId = Number(th.msg_id || 0);
        const id = msgId > 0
          ? Number(msgToCloudId.get(msgId) || 0)
          : Number(th.id || 0);
        if (!Number.isFinite(id) || id <= 0) continue;
        const bytes = base64ToBytes(th.data_b64);
        if (!bytes.length || bytes.length > MAX_CLOUD_THUMB_BYTES) continue;
        if (id > maxId) maxId = id;
        stmts.push(
          env.THUMBS_DB.prepare("INSERT OR REPLACE INTO thumbs (id, data) VALUES (?, ?)")
            .bind(id, bytes)
        );
      }
      if (!stmts.length) return json({ ok: true, synced: 0, max_id: 0 });
      const res = await env.THUMBS_DB.batch(stmts);
      const rowsWritten = res.reduce((s, r) => s + Number(r?.meta?.rows_written || 0), 0);
      return json({ ok: true, synced: stmts.length, max_id: maxId, rows_written: rowsWritten });
    }

    if (method === "POST" && path === "/sync/finalize") {
      const body = await request.json().catch(() => ({}));
      const pcBackupTs = Number(body.pc_last_backup_ts || 0);
      const stmts = [
        env.DB.prepare(
          `UPDATE items SET is_live_video = 1
           WHERE is_live_video = 0
             AND id IN (SELECT live_video_id FROM items WHERE live_video_id IS NOT NULL)`
        ),
        env.DB.prepare(
          `UPDATE items SET is_live_video = 0
           WHERE is_live_video = 1
             AND id NOT IN (SELECT live_video_id FROM items WHERE live_video_id IS NOT NULL)`
        ),
      ];
      if (pcBackupTs > 0) {
        const nowSec = Math.floor(Date.now() / 1000);
        stmts.push(
          env.DB.prepare(
            `INSERT INTO app_config (k, v, updated_at) VALUES ('pc_last_backup_ts', ?, ?)
             ON CONFLICT(k) DO UPDATE SET v = excluded.v, updated_at = excluded.updated_at`
          ).bind(String(pcBackupTs), nowSec)
        );
      }
      await env.DB.batch(stmts);
      await invalidateAllCaches(env.DB);
      return json({ ok: true });
    }

    return errorJson("Unknown sync route", 404);
  } catch (e) {
    if (isStorageFullError(e)) {
      return errorJson("Cloudflare D1 storage limit reached (500 MB).", 507, { storage_full: true });
    }
    if (isQuotaError(e)) {
      return errorJson("Cloudflare D1 daily limit reached. Progress is saved — continue tomorrow.", 429, { quota_exceeded: true });
    }
    return errorJson(String(e?.message || e || "Sync error"), 500);
  }
}

async function handleCloudAdminRoute(request, env, rawEnvRef, url, path, method) {
  if (["POST", "PUT", "PATCH", "DELETE"].includes(method) && !isSameOriginMutation(request, url)) {
    return errorJson("Forbidden", 403);
  }
  if (!(await isAuthorized(request, env))) {
    return errorJson("Unauthorized", 401);
  }
  if (method === "GET" && path === "/cloud/info") {
    const wh = await ensureTelegramWebhook(env, url.origin, false, true);
    const itemsAgg = await env.DB.prepare("SELECT COALESCE(MAX(id), 0) AS max_id FROM items").first();
    const stRow = await env.DB.prepare("SELECT v FROM cache_kv WHERE k = 'stats' LIMIT 1").first();
    let itemCount = 0;
    let hasStats = false;
    if (stRow?.v) {
      try {
        itemCount = Number(JSON.parse(stRow.v).total_items || 0);
        hasStats = true;
      } catch (_) {}
    }
    if (!hasStats) {
      const cntRow = await env.DB.prepare("SELECT COUNT(*) AS cnt FROM items WHERE deleted_at IS NULL").first();
      itemCount = Number(cntRow?.cnt || 0);
    }
    return json({
      ok: true,
      url: url.origin,
      sync_token: String(env.SYNC_TOKEN || ""),
      webhook_ok: Boolean(wh.ok),
      webhook_error: wh.description || "",
      item_count: itemCount,
      max_item_id: Number(itemsAgg?.max_id || 0),
    });
  }
  if (method === "POST" && path === "/cloud/regenerate-sync-token") {
    if (String(rawEnvRef?.SYNC_TOKEN || "").trim()) {
      return errorJson("SYNC_TOKEN is pinned in Cloudflare Worker Secrets — edit or delete it in Cloudflare dashboard.", 409);
    }
    const newToken = randomHex(18);
    await env.DB.prepare(
      `INSERT INTO app_config (k, v, updated_at) VALUES ('sync_token', ?, ?)
       ON CONFLICT(k) DO UPDATE SET v = excluded.v, updated_at = excluded.updated_at`
    ).bind(newToken, Math.floor(Date.now() / 1000)).run();
    if (_cachedSecrets && _cachedSecretsDb === env.DB) {
      _cachedSecrets.syncToken = newToken;
      _cachedSecretsTs = Date.now();
    }
    return json({ ok: true, sync_token: newToken });
  }
  if (method === "POST" && path === "/cloud/webhook") {
    const wh = await ensureTelegramWebhook(env, url.origin, true);
    return json({ ok: Boolean(wh.ok), error: wh.description || "" }, wh.ok ? 200 : 502);
  }
  return null;
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const pathname = url.pathname;

    if (pathname.startsWith("/api/")) {
      const path = pathname.replace(/^\/api/, "") || "/";
      const method = request.method.toUpperCase();
      if (method === "GET" && path === "/ping") {
        return json({ ok: true, app: "Telegram Gallery", cloud_mode: true });
      }
      try {
        await ensureCloudSchema(env);
        const runtimeEnv = await getRuntimeEnv(env);

        // Resumable HTTPS sync endpoints (authenticated by X-Sync-Token, not cookie)
        if (path.startsWith("/sync/")) {
          return await handleSyncRoute(request, runtimeEnv, path, method);
        }

        // Cloud owner admin endpoints (behind cookie auth + same-origin guard)
        if (path.startsWith("/cloud/")) {
          const res = await handleCloudAdminRoute(request, runtimeEnv, env, url, path, method);
          if (res) return res;
        }

        // Auto-register Telegram webhook silently on HTTPS visits (verify live on login attempts!)
        if (path === "/status" || path === "/auth/login") {
          const verifyLive = path === "/auth/login";
          const whTask = ensureTelegramWebhook(runtimeEnv, url.origin, false, verifyLive).catch(() => {});
          if (verifyLive) {
            await whTask;
          } else if (ctx && typeof ctx.waitUntil === "function") {
            ctx.waitUntil(whTask);
          } else {
            await whTask;
          }
        }

        const bgCtx = ctx && typeof ctx.waitUntil === "function" ? ctx : null;
        return await handleApi({
          request,
          env: runtimeEnv,
          ctx: bgCtx,
          waitUntil: bgCtx ? (promise) => bgCtx.waitUntil(promise) : undefined,
        });
      } catch (e) {
        if (isQuotaError(e)) {
          const isEn = String(request.headers.get("X-Lang") || "").toLowerCase() === "en";
          return errorJson(
            isEn
              ? "Cloudflare D1 free daily limit reached. Access resets automatically at 00:00 UTC."
              : "Достигнут суточный лимит бесплатной базы Cloudflare D1. Доступ автоматически восстановится в 00:00 UTC.",
            429,
            { quota_exceeded: true }
          );
        }
        return errorJson(String(e?.message || e || "Internal error"), 500);
      }
    }

    return env.ASSETS.fetch(request);
  },

  async scheduled(_event, env, ctx) {
    const task = (async () => {
      await ensureCloudSchema(env);
      const runtimeEnv = await getRuntimeEnv(env);
      // 1) Auto-purge trashed items older than 24 hours (clean batch delete before Telegram's 48h limit)
      await purgeTrashItemsCloud(runtimeEnv, null, 24).catch(() => {});
      // 2) Flush any pending smartphone edits to the Telegram Backup topic (.json.gz)
      await runCloudPhoneBackup(runtimeEnv, { force: false }).catch(() => {});
    })();
    if (ctx && typeof ctx.waitUntil === "function") {
      ctx.waitUntil(task);
    } else {
      await task;
    }
  },
};
