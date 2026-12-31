// Compact state-collapsed mutation journal & autonomous Telegram phone backup for Cloudflare D1.
// - Collapses repeated taps on the same msg_id / album into a single row with monotonic `seq`
// - Coalesces rapid user mutations over a 4s window inside ctx.waitUntil() (0 ms CPU sleep)
// - Compresses cumulative phone delta via native CompressionStream("gzip") (< 2 ms CPU)
// - Saves & rotates the latest 2 `tg_cloud_phone_backup_*.json.gz` files in the Telegram `Backup` topic
//   without touching the PC's 3 `tg_cloud_backup_*.db.gz` snapshots.

export const CLOUD_JOURNAL_SCHEMA_SQL = [
  `CREATE TABLE IF NOT EXISTS cloud_item_changes (
    msg_id INTEGER PRIMARY KEY,
    seq INTEGER NOT NULL,
    op TEXT NOT NULL,
    is_favorite INTEGER,
    tags TEXT,
    deleted_at TEXT,
    item_json TEXT,
    updated_at INTEGER NOT NULL
  )`,
  "CREATE INDEX IF NOT EXISTS idx_cloud_item_changes_seq ON cloud_item_changes(seq ASC)",
  `CREATE TABLE IF NOT EXISTS cloud_album_changes (
    change_key TEXT PRIMARY KEY,
    seq INTEGER NOT NULL,
    op TEXT NOT NULL,
    album_name TEXT NOT NULL,
    msg_id INTEGER,
    created_at TEXT,
    updated_at INTEGER NOT NULL
  )`,
  "CREATE INDEX IF NOT EXISTS idx_cloud_album_changes_seq ON cloud_album_changes(seq ASC)",
  `CREATE TABLE IF NOT EXISTS cloud_similar_changes (
    msg_id INTEGER PRIMARY KEY,
    seq INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
  )`,
  "CREATE INDEX IF NOT EXISTS idx_cloud_similar_changes_seq ON cloud_similar_changes(seq ASC)",
];

const BACKUP_COALESCE_MS = 4000;
const AUTO_BACKUP_MIN_INTERVAL_SEC = 45;
const MAX_PHONE_BACKUP_COPIES = 2;

export function formatTelegramTopicLink(chatId, topicId) {
  if (!chatId || !topicId) return "";
  const tid = Number(topicId);
  if (!Number.isFinite(tid) || tid <= 0) return "";
  let clean = String(chatId).trim();
  if (clean.startsWith("-100")) clean = clean.slice(4);
  else if (clean.startsWith("-")) clean = clean.slice(1);
  if (!/^\d+$/.test(clean)) return "";
  return `https://t.me/c/${clean}/${tid}`;
}

async function tgRawCall(env, method, params = null, formData = null) {
  const token = String(env.BOT_TOKEN || "").trim();
  if (!token) throw new Error("BOT_TOKEN is not configured");
  const resp = await fetch(`https://api.telegram.org/bot${token}/${method}`, formData
    ? { method: "POST", body: formData }
    : {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(params || {}),
      });
  const data = await resp.json().catch(() => ({}));
  if (!data || !data.ok) {
    throw new Error(data?.description || `Telegram ${method} failed`);
  }
  return data.result;
}

async function allocateCloudSeq(db, count = 1) {
  const step = Math.max(1, Math.trunc(Number(count) || 1));
  const nowSec = Math.floor(Date.now() / 1000);
  await db.batch([
    db.prepare(
      `INSERT INTO app_config (k, v, updated_at) VALUES ('cloud_change_seq', ?, ?)
       ON CONFLICT(k) DO UPDATE SET v = CAST(CAST(app_config.v AS INTEGER) + ? AS TEXT), updated_at = excluded.updated_at`
    ).bind(String(step), nowSec, step),
    db.prepare(
      `INSERT INTO app_config (k, v, updated_at) VALUES ('cloud_bkp_gen', '1', ?)
       ON CONFLICT(k) DO UPDATE SET v = CAST(CAST(app_config.v AS INTEGER) + 1 AS TEXT), updated_at = excluded.updated_at`
    ).bind(nowSec),
    db.prepare(
      `INSERT INTO app_config (k, v, updated_at) VALUES ('cloud_backup_dirty', '1', ?)
       ON CONFLICT(k) DO UPDATE SET v = '1', updated_at = excluded.updated_at`
    ).bind(nowSec),
  ]);
  const rows = await db.prepare(
    "SELECT k, v FROM app_config WHERE k IN ('cloud_change_seq', 'cloud_bkp_gen')"
  ).all();
  const map = new Map();
  for (const r of rows?.results || []) map.set(String(r.k), Number(r.v || 0));
  const endSeq = Number(map.get("cloud_change_seq") || step);
  const startSeq = Math.max(1, endSeq - step + 1);
  const gen = Number(map.get("cloud_bkp_gen") || 1);
  return { startSeq, endSeq, gen, nowSec };
}

export async function getCloudLatestSeq(db) {
  const row = await db.prepare("SELECT v FROM app_config WHERE k = 'cloud_change_seq' LIMIT 1").first();
  return Number(row?.v || 0);
}

export async function recordCloudItemsState(db, itemIds, { asUpload = false } = {}) {
  const ids = [...new Set((itemIds || []).map(Number).filter((n) => Number.isFinite(n) && n > 0))];
  if (!ids.length) return null;

  const fetched = [];
  for (let i = 0; i < ids.length; i += 80) {
    const chunk = ids.slice(i, i + 80);
    const ph = chunk.map(() => "?").join(",");
    const res = await db.prepare(
      `SELECT i.*,
              t.title AS topic_title, t.kind AS topic_kind, t.year AS topic_year, t.month AS topic_month,
              lv.msg_id AS live_video_msg_id
       FROM items i
       LEFT JOIN topics t ON t.topic_id = i.topic_id
       LEFT JOIN items lv ON lv.id = i.live_video_id
       WHERE i.id IN (${ph})`
    ).bind(...chunk).all();
    fetched.push(...(res?.results || []));
  }

  const valid = fetched.filter((r) => Number.isFinite(Number(r.msg_id)) && Number(r.msg_id) > 0);
  if (!valid.length) return null;

  const { startSeq, gen, nowSec } = await allocateCloudSeq(db, valid.length);
  const stmts = [];
  let seq = startSeq;
  for (const r of valid) {
    const msgId = Number(r.msg_id);
    const itemPayload = JSON.stringify({
      msg_id: msgId,
      topic_id: Number(r.topic_id),
      topic: {
        topic_id: Number(r.topic_id),
        title: String(r.topic_title || ""),
        kind: String(r.topic_kind || "month"),
        year: r.topic_year != null ? Number(r.topic_year) : null,
        month: r.topic_month != null ? Number(r.topic_month) : null,
      },
      filename: String(r.filename || ""),
      media_type: String(r.media_type || "photo"),
      mime_type: r.mime_type || null,
      file_size: Number(r.file_size || 0),
      sha256: r.sha256 || null,
      width: r.width != null ? Number(r.width) : null,
      height: r.height != null ? Number(r.height) : null,
      taken_at: String(r.taken_at || ""),
      is_screenshot: r.is_screenshot ? 1 : 0,
      is_favorite: r.is_favorite ? 1 : 0,
      is_live_video: r.is_live_video ? 1 : 0,
      tags: String(r.tags || ""),
      duration: r.duration != null ? Number(r.duration) : null,
      camera: r.camera || null,
      gps_lat: r.gps_lat != null ? Number(r.gps_lat) : null,
      gps_lon: r.gps_lon != null ? Number(r.gps_lon) : null,
      bot_file_id: r.bot_file_id || null,
      thumb_file_id: r.thumb_file_id || null,
      dhash: r.dhash || null,
      live_video_msg_id: r.live_video_msg_id ? Number(r.live_video_msg_id) : null,
      uploaded_at: r.uploaded_at || null,
      deleted_at: r.deleted_at || null,
    });

    if (asUpload) {
      stmts.push(
        db.prepare(
          `INSERT INTO cloud_item_changes (msg_id, seq, op, is_favorite, tags, deleted_at, item_json, updated_at)
           VALUES (?, ?, 'upload', ?, ?, ?, ?, ?)
           ON CONFLICT(msg_id) DO UPDATE SET
             seq = excluded.seq,
             op = 'upload',
             is_favorite = excluded.is_favorite,
             tags = excluded.tags,
             deleted_at = excluded.deleted_at,
             item_json = excluded.item_json,
             updated_at = excluded.updated_at`
        ).bind(msgId, seq++, r.is_favorite ? 1 : 0, String(r.tags || ""), r.deleted_at || null, itemPayload, nowSec)
      );
    } else {
      stmts.push(
        db.prepare(
          `INSERT INTO cloud_item_changes (msg_id, seq, op, is_favorite, tags, deleted_at, item_json, updated_at)
           VALUES (?, ?, 'patch', ?, ?, ?, NULL, ?)
           ON CONFLICT(msg_id) DO UPDATE SET
             seq = excluded.seq,
             op = CASE WHEN cloud_item_changes.op = 'upload' THEN 'upload' ELSE 'patch' END,
             is_favorite = excluded.is_favorite,
             tags = excluded.tags,
             deleted_at = excluded.deleted_at,
             item_json = CASE WHEN cloud_item_changes.op = 'upload' THEN ? ELSE NULL END,
             updated_at = excluded.updated_at`
        ).bind(msgId, seq++, r.is_favorite ? 1 : 0, String(r.tags || ""), r.deleted_at || null, nowSec, itemPayload)
      );
    }
  }

  for (let i = 0; i < stmts.length; i += 80) {
    await db.batch(stmts.slice(i, i + 80));
  }
  return gen;
}

export async function recordCloudItemsPurged(db, msgIds) {
  const mids = [...new Set((msgIds || []).map(Number).filter((n) => Number.isFinite(n) && n > 0))];
  if (!mids.length) return null;

  const { startSeq, gen, nowSec } = await allocateCloudSeq(db, mids.length);
  const stmts = [];
  let seq = startSeq;
  for (const mid of mids) {
    stmts.push(
      db.prepare(
        `INSERT INTO cloud_item_changes (msg_id, seq, op, is_favorite, tags, deleted_at, item_json, updated_at)
         VALUES (?, ?, 'purge', 0, '', NULL, NULL, ?)
         ON CONFLICT(msg_id) DO UPDATE SET
           seq = excluded.seq,
           op = 'purge',
           is_favorite = 0,
           tags = '',
           deleted_at = NULL,
           item_json = NULL,
           updated_at = excluded.updated_at`
      ).bind(mid, seq++, nowSec)
    );
  }
  for (let i = 0; i < stmts.length; i += 80) {
    await db.batch(stmts.slice(i, i + 80));
  }
  for (let i = 0; i < mids.length; i += 80) {
    const chunk = mids.slice(i, i + 80);
    const ph = chunk.map(() => "?").join(",");
    await db.batch([
      db.prepare(`DELETE FROM cloud_similar_changes WHERE msg_id IN (${ph})`).bind(...chunk),
      db.prepare(`DELETE FROM cloud_album_changes WHERE msg_id IN (${ph})`).bind(...chunk),
    ]);
  }
  return gen;
}

export async function recordCloudAlbumUpsert(db, albumName, createdAt = null) {
  const name = String(albumName || "").trim();
  if (!name) return null;
  const { startSeq, gen, nowSec } = await allocateCloudSeq(db, 1);
  const key = `album:${name}`;
  await db.prepare(
    `INSERT INTO cloud_album_changes (change_key, seq, op, album_name, msg_id, created_at, updated_at)
     VALUES (?, ?, 'album_upsert', ?, NULL, COALESCE(?, CURRENT_TIMESTAMP), ?)
     ON CONFLICT(change_key) DO UPDATE SET
       seq = excluded.seq,
       op = 'album_upsert',
       created_at = COALESCE(excluded.created_at, cloud_album_changes.created_at),
       updated_at = excluded.updated_at`
  ).bind(key, startSeq, name, createdAt, nowSec).run();
  return gen;
}

export async function recordCloudAlbumDelete(db, albumName) {
  const name = String(albumName || "").trim();
  if (!name) return null;
  const { startSeq, gen, nowSec } = await allocateCloudSeq(db, 1);
  const key = `album:${name}`;
  await db.batch([
    db.prepare("DELETE FROM cloud_album_changes WHERE album_name = ? AND change_key != ?").bind(name, key),
    db.prepare(
      `INSERT INTO cloud_album_changes (change_key, seq, op, album_name, msg_id, created_at, updated_at)
       VALUES (?, ?, 'album_delete', ?, NULL, NULL, ?)
       ON CONFLICT(change_key) DO UPDATE SET
         seq = excluded.seq,
         op = 'album_delete',
         updated_at = excluded.updated_at`
    ).bind(key, startSeq, name, nowSec),
  ]);
  return gen;
}

export async function recordCloudAlbumItems(db, op, albumId, itemIds) {
  const ids = [...new Set((itemIds || []).map(Number).filter((n) => Number.isFinite(n) && n > 0))];
  if (!ids.length) return null;
  const alb = await db.prepare("SELECT name FROM albums WHERE id = ? LIMIT 1").bind(Number(albumId)).first();
  const albumName = String(alb?.name || "").trim();
  if (!albumName) return null;

  const mids = [];
  for (let i = 0; i < ids.length; i += 80) {
    const chunk = ids.slice(i, i + 80);
    const ph = chunk.map(() => "?").join(",");
    const res = await db.prepare(`SELECT msg_id FROM items WHERE id IN (${ph})`).bind(...chunk).all();
    for (const r of res?.results || []) {
      const mid = Number(r.msg_id);
      if (Number.isFinite(mid) && mid > 0) mids.push(mid);
    }
  }
  const uniqMids = [...new Set(mids)];
  if (!uniqMids.length) return null;

  const { startSeq, gen, nowSec } = await allocateCloudSeq(db, uniqMids.length);
  const safeOp = op === "item_remove" ? "item_remove" : "item_add";
  const stmts = [];
  let seq = startSeq;
  for (const mid of uniqMids) {
    const key = `item:${albumName}:${mid}`;
    stmts.push(
      db.prepare(
        `INSERT INTO cloud_album_changes (change_key, seq, op, album_name, msg_id, created_at, updated_at)
         VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP, ?)
         ON CONFLICT(change_key) DO UPDATE SET
           seq = excluded.seq,
           op = excluded.op,
           updated_at = excluded.updated_at`
      ).bind(key, seq++, safeOp, albumName, mid, nowSec)
    );
  }
  for (let i = 0; i < stmts.length; i += 80) {
    await db.batch(stmts.slice(i, i + 80));
  }
  return gen;
}

export async function recordCloudSimilarIgnored(db, itemIds) {
  const ids = [...new Set((itemIds || []).map(Number).filter((n) => Number.isFinite(n) && n > 0))];
  if (!ids.length) return null;
  const mids = [];
  for (let i = 0; i < ids.length; i += 80) {
    const chunk = ids.slice(i, i + 80);
    const ph = chunk.map(() => "?").join(",");
    const res = await db.prepare(`SELECT msg_id FROM items WHERE id IN (${ph})`).bind(...chunk).all();
    for (const r of res?.results || []) {
      const mid = Number(r.msg_id);
      if (Number.isFinite(mid) && mid > 0) mids.push(mid);
    }
  }
  const uniqMids = [...new Set(mids)];
  if (!uniqMids.length) return null;

  const { startSeq, gen, nowSec } = await allocateCloudSeq(db, uniqMids.length);
  const stmts = [];
  let seq = startSeq;
  for (const mid of uniqMids) {
    stmts.push(
      db.prepare(
        `INSERT INTO cloud_similar_changes (msg_id, seq, updated_at)
         VALUES (?, ?, ?)
         ON CONFLICT(msg_id) DO UPDATE SET seq = excluded.seq, updated_at = excluded.updated_at`
      ).bind(mid, seq++, nowSec)
    );
  }
  for (let i = 0; i < stmts.length; i += 80) {
    await db.batch(stmts.slice(i, i + 80));
  }
  return gen;
}

export async function getCloudChangesSince(db, sinceSeq = 0, limit = 500) {
  const since = Math.max(0, Math.trunc(Number(sinceSeq) || 0));
  const cap = Math.max(50, Math.min(1000, Math.trunc(Number(limit) || 500)));
  const [latestSeq, itemRes, albumRes, simRes] = await Promise.all([
    getCloudLatestSeq(db),
    db.prepare(
      `SELECT msg_id, seq, op, is_favorite, tags, deleted_at, item_json, updated_at
       FROM cloud_item_changes WHERE seq > ? ORDER BY seq ASC LIMIT ?`
    ).bind(since, cap + 1).all(),
    db.prepare(
      `SELECT change_key, seq, op, album_name, msg_id, created_at, updated_at
       FROM cloud_album_changes WHERE seq > ? ORDER BY seq ASC LIMIT ?`
    ).bind(since, cap + 1).all(),
    db.prepare(
      `SELECT msg_id, seq, updated_at
       FROM cloud_similar_changes WHERE seq > ? ORDER BY seq ASC LIMIT ?`
    ).bind(since, cap + 1).all(),
  ]);

  const rawItems = itemRes?.results || [];
  const rawAlbums = albumRes?.results || [];
  const rawSims = simRes?.results || [];
  const hasMore = rawItems.length > cap || rawAlbums.length > cap || rawSims.length > cap;

  // When paginating across 3 tables, advance safely up to the minimum cutoff seq among truncated streams
  let cutoffSeq = latestSeq;
  if (hasMore) {
    const cutoffs = [];
    if (rawItems.length > cap) cutoffs.push(Number(rawItems[cap - 1].seq));
    if (rawAlbums.length > cap) cutoffs.push(Number(rawAlbums[cap - 1].seq));
    if (rawSims.length > cap) cutoffs.push(Number(rawSims[cap - 1].seq));
    cutoffSeq = Math.min(...cutoffs);
  }

  const itemChanges = [];
  for (const r of rawItems) {
    if (Number(r.seq) > cutoffSeq) break;
    let parsedItem = null;
    if (r.item_json) {
      try { parsedItem = JSON.parse(r.item_json); } catch (_) {}
    }
    itemChanges.push({
      msg_id: Number(r.msg_id),
      seq: Number(r.seq),
      op: String(r.op),
      is_favorite: Boolean(r.is_favorite),
      tags: String(r.tags || ""),
      deleted_at: r.deleted_at || null,
      item: parsedItem,
      updated_at: Number(r.updated_at || 0),
    });
  }

  const albumChanges = [];
  for (const r of rawAlbums) {
    if (Number(r.seq) > cutoffSeq) break;
    albumChanges.push({
      seq: Number(r.seq),
      op: String(r.op),
      album_name: String(r.album_name || ""),
      msg_id: r.msg_id != null ? Number(r.msg_id) : null,
      created_at: r.created_at || null,
      updated_at: Number(r.updated_at || 0),
    });
  }

  const similarChanges = [];
  for (const r of rawSims) {
    if (Number(r.seq) > cutoffSeq) break;
    similarChanges.push({
      msg_id: Number(r.msg_id),
      seq: Number(r.seq),
      updated_at: Number(r.updated_at || 0),
    });
  }

  return {
    ok: true,
    server_now: Math.floor(Date.now() / 1000),
    since_seq: since,
    max_seq: cutoffSeq,
    latest_seq: latestSeq,
    has_more: hasMore && cutoffSeq < latestSeq,
    item_changes: itemChanges,
    album_changes: albumChanges,
    similar_changes: similarChanges,
  };
}

async function gzipString(text) {
  const bytes = new TextEncoder().encode(text);
  const cs = new CompressionStream("gzip");
  const writer = cs.writable.getWriter();
  const writePromise = (async () => {
    await writer.write(bytes);
    await writer.close();
  })();
  const ab = await new Response(cs.readable).arrayBuffer();
  await writePromise;
  return new Uint8Array(ab);
}

async function ensureBackupTopicId(env) {
  const existing = await env.DB.prepare(
    "SELECT topic_id FROM topics WHERE kind = 'backup' OR LOWER(title) = 'backup' ORDER BY (kind = 'backup') DESC LIMIT 1"
  ).first();
  if (existing && Number(existing.topic_id) > 0) {
    return Number(existing.topic_id);
  }
  const cfgRow = await env.DB.prepare("SELECT v FROM app_config WHERE k = 'phone_backup_topic_id' LIMIT 1").first();
  if (cfgRow && Number(cfgRow.v) > 0) {
    return Number(cfgRow.v);
  }
  const chatId = Number(env.CHAT_ID || 0);
  if (!chatId) throw new Error("CHAT_ID is not configured");
  const created = await tgRawCall(env, "createForumTopic", { chat_id: chatId, name: "Backup" });
  const tid = Number(created?.message_thread_id || 0);
  if (!Number.isFinite(tid) || tid <= 0) throw new Error("Failed to create Backup topic");
  const nowSec = Math.floor(Date.now() / 1000);
  await env.DB.batch([
    env.DB.prepare(
      `INSERT INTO topics (topic_id, title, kind, year, month)
       VALUES (?, 'Backup', 'backup', NULL, NULL)
       ON CONFLICT(topic_id) DO UPDATE SET title = 'Backup', kind = 'backup'`
    ).bind(tid),
    env.DB.prepare(
      `INSERT INTO app_config (k, v, updated_at) VALUES ('phone_backup_topic_id', ?, ?)
       ON CONFLICT(k) DO UPDATE SET v = excluded.v, updated_at = excluded.updated_at`
    ).bind(String(tid), nowSec),
  ]);
  return tid;
}

async function recreateBackupTopicId(env, deadTid) {
  const chatId = Number(env.CHAT_ID || 0);
  const nowSec = Math.floor(Date.now() / 1000);
  if (deadTid > 0) {
    await env.DB.prepare("DELETE FROM topics WHERE topic_id = ?").bind(Number(deadTid)).run().catch(() => {});
  }
  const created = await tgRawCall(env, "createForumTopic", { chat_id: chatId, name: "Backup" });
  const tid = Number(created?.message_thread_id || 0);
  if (!Number.isFinite(tid) || tid <= 0) throw new Error("Failed to recreate Backup topic");
  await env.DB.batch([
    env.DB.prepare(
      `INSERT INTO topics (topic_id, title, kind, year, month)
       VALUES (?, 'Backup', 'backup', NULL, NULL)
       ON CONFLICT(topic_id) DO UPDATE SET title = 'Backup', kind = 'backup'`
    ).bind(tid),
    env.DB.prepare(
      `INSERT INTO app_config (k, v, updated_at) VALUES ('phone_backup_topic_id', ?, ?)
       ON CONFLICT(k) DO UPDATE SET v = excluded.v, updated_at = excluded.updated_at`
    ).bind(String(tid), nowSec),
  ]);
  return tid;
}

export async function getCloudBackupStatus(env) {
  const [cfgRes, bkpTopic] = await Promise.all([
    env.DB.prepare(
      "SELECT k, v FROM app_config WHERE k IN ('phone_last_backup_ts', 'pc_last_backup_ts', 'phone_backup_topic_id')"
    ).all(),
    env.DB.prepare(
      "SELECT topic_id FROM topics WHERE kind = 'backup' OR LOWER(title) = 'backup' ORDER BY (kind = 'backup') DESC LIMIT 1"
    ).first(),
  ]);
  const map = new Map();
  for (const r of cfgRes?.results || []) map.set(String(r.k), String(r.v || ""));
  const phoneTs = Number(map.get("phone_last_backup_ts") || 0);
  const pcTs = Number(map.get("pc_last_backup_ts") || 0);
  const lastTs = Math.max(phoneTs, pcTs) || null;
  const tid = Number(bkpTopic?.topic_id || map.get("phone_backup_topic_id") || 0);
  const tgUrl = tid > 0 ? formatTelegramTopicLink(env.CHAT_ID, tid) : "";
  return {
    last_backup_ts: lastTs,
    backup_telegram_url: tgUrl,
  };
}

export async function runCloudPhoneBackup(env, { force = false, expectedGen = null } = {}) {
  if (!env?.DB || !String(env.BOT_TOKEN || "").trim() || !String(env.CHAT_ID || "").trim()) {
    return { ok: false, skipped: true, reason: "not_configured" };
  }
  const nowSec = Math.floor(Date.now() / 1000);
  const cfgRows = await env.DB.prepare(
    `SELECT k, v FROM app_config
     WHERE k IN ('cloud_backup_dirty', 'cloud_bkp_gen', 'phone_last_backup_ts', 'phone_last_backed_seq', 'phone_backup_msg_ids', 'cloud_change_seq')`
  ).all();
  const cfg = new Map();
  for (const r of cfgRows?.results || []) cfg.set(String(r.k), String(r.v || ""));

  const curGen = Number(cfg.get("cloud_bkp_gen") || 0);
  const curSeq = Number(cfg.get("cloud_change_seq") || 0);
  const lastBackedSeq = Number(cfg.get("phone_last_backed_seq") || 0);
  const lastBackupTs = Number(cfg.get("phone_last_backup_ts") || 0);
  const dirty = cfg.get("cloud_backup_dirty") === "1";

  if (!force) {
    if (expectedGen !== null && curGen !== Number(expectedGen)) {
      return { ok: true, skipped: true, reason: "coalesced_newer_gen" };
    }
    if (!dirty && curSeq <= lastBackedSeq) {
      return { ok: true, skipped: true, reason: "unchanged", last_backup_ts: lastBackupTs || null };
    }
    if (lastBackupTs > 0 && nowSec - lastBackupTs < AUTO_BACKUP_MIN_INTERVAL_SEC) {
      return { ok: true, skipped: true, reason: "cooldown", last_backup_ts: lastBackupTs };
    }
  }

  // Fetch all compacted phone mutations + current albums snapshot
  const [itemsRes, albumsChgRes, simRes, albumsSnapRes] = await Promise.all([
    env.DB.prepare(
      "SELECT msg_id, seq, op, is_favorite, tags, deleted_at, item_json, updated_at FROM cloud_item_changes ORDER BY seq ASC"
    ).all(),
    env.DB.prepare(
      "SELECT seq, op, album_name, msg_id, created_at, updated_at FROM cloud_album_changes ORDER BY seq ASC"
    ).all(),
    env.DB.prepare(
      "SELECT msg_id, seq, updated_at FROM cloud_similar_changes ORDER BY seq ASC"
    ).all(),
    env.DB.prepare(
      `SELECT a.name AS album_name, a.created_at AS created_at, i.msg_id AS msg_id, ai.added_at AS added_at
       FROM albums a
       LEFT JOIN album_items ai ON ai.album_id = a.id
       LEFT JOIN items i ON i.id = ai.item_id
       ORDER BY a.id ASC, ai.added_at ASC`
    ).all(),
  ]);

  const itemChanges = (itemsRes?.results || []).map((r) => {
    let parsedItem = null;
    if (r.item_json) {
      try { parsedItem = JSON.parse(r.item_json); } catch (_) {}
    }
    return {
      msg_id: Number(r.msg_id),
      seq: Number(r.seq),
      op: String(r.op),
      is_favorite: Boolean(r.is_favorite),
      tags: String(r.tags || ""),
      deleted_at: r.deleted_at || null,
      item: parsedItem,
      updated_at: Number(r.updated_at || 0),
    };
  });

  const albumMap = new Map();
  for (const r of albumsSnapRes?.results || []) {
    const name = String(r.album_name || "").trim();
    if (!name) continue;
    if (!albumMap.has(name)) {
      albumMap.set(name, { name, created_at: r.created_at || null, items: [] });
    }
    const mid = Number(r.msg_id || 0);
    if (Number.isFinite(mid) && mid > 0) {
      albumMap.get(name).items.push({ msg_id: mid, added_at: r.added_at || null });
    }
  }

  const isoNow = new Date().toISOString();
  const stamp = isoNow.slice(0, 16).replace("T", "_").replace(":", "-");
  const backupName = `tg_cloud_phone_backup_${stamp}.json.gz`;

  const payloadObj = {
    format: "tg_smartcloud_phone_backup",
    version: 1,
    created_at: isoNow,
    chat_id: String(env.CHAT_ID || ""),
    max_seq: curSeq,
    item_changes: itemChanges,
    album_changes: (albumsChgRes?.results || []).map((r) => ({
      seq: Number(r.seq),
      op: String(r.op),
      album_name: String(r.album_name || ""),
      msg_id: r.msg_id != null ? Number(r.msg_id) : null,
      created_at: r.created_at || null,
      updated_at: Number(r.updated_at || 0),
    })),
    similar_changes: (simRes?.results || []).map((r) => ({
      msg_id: Number(r.msg_id),
      seq: Number(r.seq),
      updated_at: Number(r.updated_at || 0),
    })),
    albums_snapshot: [...albumMap.values()],
  };

  const gzBytes = await gzipString(JSON.stringify(payloadObj));
  let topicId = await ensureBackupTopicId(env);
  const caption = `📱 Telegram Gallery phone backup (${isoNow.slice(0, 16).replace("T", " ")} UTC)`;

  const sendToTopic = async (tid) => {
    const fd = new FormData();
    fd.append("chat_id", String(env.CHAT_ID));
    if (tid > 1) fd.append("message_thread_id", String(tid));
    fd.append("caption", caption);
    fd.append("document", new Blob([gzBytes], { type: "application/gzip" }), backupName);
    return await tgRawCall(env, "sendDocument", null, fd);
  };

  let sentMsg = null;
  try {
    sentMsg = await sendToTopic(topicId);
  } catch (err) {
    const low = String(err?.message || err).toLowerCase();
    if (low.includes("topic_closed") || low.includes("topic is closed")) {
      await tgRawCall(env, "reopenForumTopic", { chat_id: Number(env.CHAT_ID), message_thread_id: topicId }).catch(() => {});
      sentMsg = await sendToTopic(topicId);
    } else if (low.includes("message thread not found") || low.includes("topic_deleted") || low.includes("thread not found")) {
      topicId = await recreateBackupTopicId(env, topicId);
      sentMsg = await sendToTopic(topicId);
    } else {
      throw err;
    }
  }

  const newMsgId = Number(sentMsg?.message_id || 0);
  let prevIds = [];
  try {
    prevIds = JSON.parse(cfg.get("phone_backup_msg_ids") || "[]").map(Number).filter((n) => Number.isFinite(n) && n > 0);
  } catch (_) {}
  if (newMsgId > 0) prevIds.push(newMsgId);

  if (prevIds.length > MAX_PHONE_BACKUP_COPIES) {
    const toRemove = prevIds.slice(0, -MAX_PHONE_BACKUP_COPIES);
    const kept = prevIds.slice(-MAX_PHONE_BACKUP_COPIES);
    const retryLater = [];
    for (const oldMid of toRemove) {
      try {
        await tgRawCall(env, "deleteMessage", { chat_id: Number(env.CHAT_ID), message_id: oldMid });
      } catch (delErr) {
        const low = String(delErr?.message || delErr).toLowerCase();
        if (!low.includes("not found") && !low.includes("can't be deleted")) {
          retryLater.push(oldMid);
        }
      }
    }
    prevIds = [...retryLater.slice(-4), ...kept];
  }

  // Re-check current seq so concurrent mutations during upload stay marked dirty
  const afterSeq = await getCloudLatestSeq(env.DB);
  const stillDirty = afterSeq > curSeq ? "1" : "0";
  const doneSec = Math.floor(Date.now() / 1000);
  const tgUrl = formatTelegramTopicLink(env.CHAT_ID, topicId);

  await env.DB.batch([
    env.DB.prepare(
      `INSERT INTO app_config (k, v, updated_at) VALUES ('phone_last_backup_ts', ?, ?)
       ON CONFLICT(k) DO UPDATE SET v = excluded.v, updated_at = excluded.updated_at`
    ).bind(String(doneSec), doneSec),
    env.DB.prepare(
      `INSERT INTO app_config (k, v, updated_at) VALUES ('phone_last_backed_seq', ?, ?)
       ON CONFLICT(k) DO UPDATE SET v = excluded.v, updated_at = excluded.updated_at`
    ).bind(String(curSeq), doneSec),
    env.DB.prepare(
      `INSERT INTO app_config (k, v, updated_at) VALUES ('phone_backup_msg_ids', ?, ?)
       ON CONFLICT(k) DO UPDATE SET v = excluded.v, updated_at = excluded.updated_at`
    ).bind(JSON.stringify(prevIds), doneSec),
    env.DB.prepare(
      `INSERT INTO app_config (k, v, updated_at) VALUES ('phone_backup_topic_id', ?, ?)
       ON CONFLICT(k) DO UPDATE SET v = excluded.v, updated_at = excluded.updated_at`
    ).bind(String(topicId), doneSec),
    env.DB.prepare(
      `INSERT INTO app_config (k, v, updated_at) VALUES ('cloud_backup_dirty', ?, ?)
       ON CONFLICT(k) DO UPDATE SET v = excluded.v, updated_at = excluded.updated_at`
    ).bind(stillDirty, doneSec),
  ]);

  return {
    ok: true,
    skipped: false,
    filename: backupName,
    backup_name: backupName,
    msg_id: newMsgId,
    size_bytes: gzBytes.byteLength,
    last_backup_ts: doneSec,
    backup_telegram_url: tgUrl,
  };
}

export function scheduleCloudPhoneBackup(env, ctx, gen = null) {
  const target = typeof ctx?.waitUntil === "function"
    ? ctx
    : (typeof ctx?.ctx?.waitUntil === "function" ? ctx.ctx : null);
  if (!target) return;
  const task = (async () => {
    await new Promise((resolve) => setTimeout(resolve, BACKUP_COALESCE_MS));
    await runCloudPhoneBackup(env, { force: false, expectedGen: gen });
  })().catch(() => {});
  target.waitUntil(task);
}
