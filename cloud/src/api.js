// Cloudflare Pages Functions API для TG SmartCloud (0 ₽, D1 + Telegram Bot API + Cache API)

const COOKIE_NAME = "tg_cloud_session";
const SESSION_TTL_SEC = 60 * 60 * 24 * 7; // 7 дней
const MAX_BOT_UPLOAD_BYTES = 47 * 1024 * 1024;
const MAX_BOT_DOWNLOAD_BYTES = 20 * 1024 * 1024;
const TRASH_RETENTION_HOURS = 24;
const SCREENSHOTS_TOPIC_TITLE = "Скриншоты";
const MONTH_NAMES_RU = [
  "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
  "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
];

function getReqLang(request) {
  const hdr = String(request?.headers?.get("X-Lang") || "").trim().toLowerCase();
  if (hdr === "en" || hdr === "ru") return hdr;
  const al = String(request?.headers?.get("Accept-Language") || "").toLowerCase();
  if (al.startsWith("en") || (al.includes("en") && !al.includes("ru"))) return "en";
  return "ru";
}

async function getStoredLang(db, fallback = "ru") {
  if (!db) return fallback;
  try {
    const row = await db.prepare("SELECT v FROM cache_kv WHERE k = 'ui_lang' LIMIT 1").first();
    const v = String(row?.v || "").toLowerCase();
    if (v === "en" || v === "ru") return v;
  } catch (_) {}
  return fallback;
}

async function saveStoredLang(db, lang) {
  if (!db || (lang !== "ru" && lang !== "en")) return;
  try {
    await db.prepare(
      "INSERT INTO cache_kv (k, v, expires_at) VALUES ('ui_lang', ?, 253402300799) ON CONFLICT(k) DO UPDATE SET v = excluded.v, expires_at = excluded.expires_at"
    ).bind(lang).run();
  } catch (_) {}
}

const CLOUD_I18N = {
  ru: {
    authRequired: "Требуется авторизация",
    notConfigured: "Сайт ещё не настроен: заполните BOT_TOKEN, CHAT_ID, OWNER_PHONE и OWNER_TG_ID в настройках Cloudflare.",
    badOwnerTgId: "OWNER_TG_ID должен состоять только из цифр (узнайте свой ID в @userinfobot, не @username).",
    botStartRequired: "Откройте чат со своим ботом в Telegram, нажмите кнопку «Start» («Запустить») и попробуйте войти снова.",
    chatNotFound: "Бот не смог написать на OWNER_TG_ID. Проверьте, что указаны только цифры ID из @userinfobot и вы нажали «Start» в чате с ботом.",
    tooManyWait: "Слишком много неверных попыток. Повторите через {min} мин.",
    alreadySent: "Запрос уже отправлен в Telegram. Подождите {sec} сек.",
    tooManyPending: "Слишком много активных запросов. Подтвердите или отмените текущий запрос в Telegram.",
    wrongPhone: "Неверный номер телефона",
    locked15: "Слишком много неверных попыток. Вход заблокирован на 15 минут.",
    noToken: "Не передан токен",
    qrFail: "Не удалось сгенерировать QR-код",
    tgLoginTitle: "🔐 Запрос на вход в TG SmartCloud\nУстройство: {device}\nIP: {ip}{geo}\n\nПодтвердить вход?",
    tgApproveBtn: "✅ Разрешить вход",
    tgDenyBtn: "❌ Отклонить",
    tgAccessDenied: "Доступ запрещён",
    tgExpiredAlert: "Запрос уже устарел или обработан",
    tgExpiredMsg: "⌛ Запрос на вход устарел.",
    tgApprovedToast: "✅ Вход разрешён!",
    tgDeniedToast: "❌ Вход отклонён",
    tgApprovedMsg: "✅ Вход разрешён\nУстройство: {device}\nIP: {ip}",
    tgDeniedMsg: "❌ Вход отклонён\nУстройство: {device}\nIP: {ip}",
    tgCanceledMsg: "🚫 Вход отменён пользователем\nУстройство: {device}\nIP: {ip}",
    tgWrongAlert: "⚠️ Попытка входа с чужим номером\nВведён номер: {phone}{attempt}\nIP: {ip}{geo}\nУстройство: {device}{suffix}",
    tgLockedAlert: "🚫 Вход заблокирован на 15 мин (5 ошибок)\nВведён номер: {phone}\nIP: {ip}{geo}\nУстройство: {device}{suffix}",
    tgSpamSuffix: "\n\n🔕 Достигнут лимит уведомлений — алерты об ошибках приглушены на 5 мин.",
    tgBotReady: "🔐 Уведомления о входе в TG SmartCloud активны.",
    fileEmpty: "Пустой файл",
    fileTooBig: "Файл больше 49 МБ (лимит Telegram Bot API)",
    heavyDone: "✅ Все большие файлы из очереди разобраны!",
    heavyNotFound: "⚠️ Файл «{name}» ({size} Б) в теме для больших файлов не найден в очереди.",
    ipUnknown: "не определён",
  },
  en: {
    authRequired: "Sign-in required",
    notConfigured: "Site is not configured yet: fill in BOT_TOKEN, CHAT_ID, OWNER_PHONE, and OWNER_TG_ID in Cloudflare settings.",
    badOwnerTgId: "OWNER_TG_ID must contain digits only (get your numeric ID from @userinfobot, not @username).",
    botStartRequired: "Open your bot chat in Telegram, tap Start, and try signing in again.",
    chatNotFound: "Bot could not message OWNER_TG_ID. Check that it contains only digits from @userinfobot and that you tapped Start in the bot chat.",
    tooManyWait: "Too many failed attempts. Try again in {min} min.",
    alreadySent: "Login request already sent to Telegram. Please wait {sec} sec.",
    tooManyPending: "Too many pending requests. Approve or deny the current request in Telegram.",
    wrongPhone: "Wrong phone number",
    locked15: "Too many failed attempts. Sign-in is locked for 15 minutes.",
    noToken: "Token is missing",
    qrFail: "Could not generate QR code",
    tgLoginTitle: "🔐 TG SmartCloud Sign-in Request\nDevice: {device}\nIP: {ip}{geo}\n\nApprove this login?",
    tgApproveBtn: "✅ Approve",
    tgDenyBtn: "❌ Deny",
    tgAccessDenied: "Access denied",
    tgExpiredAlert: "This request has expired or was already handled",
    tgExpiredMsg: "⌛ Sign-in request expired.",
    tgApprovedToast: "✅ Login approved!",
    tgDeniedToast: "❌ Login denied",
    tgApprovedMsg: "✅ Login approved\nDevice: {device}\nIP: {ip}",
    tgDeniedMsg: "❌ Login denied\nDevice: {device}\nIP: {ip}",
    tgCanceledMsg: "🚫 Login canceled by user\nDevice: {device}\nIP: {ip}",
    tgWrongAlert: "⚠️ Sign-in attempt with wrong phone\nEntered: {phone}{attempt}\nIP: {ip}{geo}\nDevice: {device}{suffix}",
    tgLockedAlert: "🚫 Sign-in locked for 15 min (5 failed attempts)\nEntered: {phone}\nIP: {ip}{geo}\nDevice: {device}{suffix}",
    tgSpamSuffix: "\n\n🔕 Notification limit reached — wrong-phone alerts muted for 5 min.",
    tgBotReady: "🔐 TG SmartCloud sign-in alerts are active.",
    fileEmpty: "Empty file",
    fileTooBig: "File is larger than 49 MB (Telegram Bot API limit)",
    heavyDone: "✅ All pending large files have been sorted!",
    heavyNotFound: "⚠️ File “{name}” ({size} B) in the large-files topic was not found in the queue.",
    ipUnknown: "unknown",
  },
};

function ct(lang, key, vars = {}) {
  const dict = CLOUD_I18N[lang === "en" ? "en" : "ru"] || CLOUD_I18N.ru;
  let s = dict[key] || CLOUD_I18N.ru[key] || key;
  for (const [k, v] of Object.entries(vars)) {
    s = s.replaceAll(`{${k}}`, String(v ?? ""));
  }
  return s;
}

function json(data, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
      "X-Robots-Tag": "noindex, nofollow, noarchive, nosnippet",
      ...extraHeaders,
    },
  });
}

function errorJson(detail, status = 400) {
  return json({ detail }, status);
}

function parseCookies(cookieHeader) {
  const out = {};
  if (!cookieHeader) return out;
  for (const part of cookieHeader.split(";")) {
    const idx = part.indexOf("=");
    if (idx === -1) continue;
    const k = part.slice(0, idx).trim();
    const v = part.slice(idx + 1).trim();
    if (k) out[k] = decodeURIComponent(v);
  }
  return out;
}

function randomHex(bytesLen = 32) {
  const bytes = new Uint8Array(bytesLen);
  crypto.getRandomValues(bytes);
  return [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
}

export function buildTelegramMessageUrl(chatId, topicId, msgId) {
  const mid = Number(msgId);
  if (!chatId || !Number.isFinite(mid) || mid <= 0) return "";
  const raw = String(chatId).trim();
  if (!raw) return "";
  const cleanChat = raw.startsWith("-100") ? raw.slice(4) : raw.replace(/^-/, "");
  if (!/^\d+$/.test(cleanChat)) return "";
  const tid = Number(topicId);
  if (Number.isFinite(tid) && tid > 1) {
    return `https://t.me/c/${cleanChat}/${tid}/${mid}`;
  }
  return `https://t.me/c/${cleanChat}/${mid}`;
}

export function describeDevice(ua = "") {
  const s = String(ua || "");
  let os = "Браузер";
  if (/iPhone/i.test(s)) os = "iPhone";
  else if (/iPad/i.test(s)) os = "iPad";
  else if (/Android/i.test(s)) os = "Android";
  else if (/Macintosh/i.test(s)) os = "Mac";
  else if (/Windows/i.test(s)) os = "Windows";

  let browser = "";
  if (/CriOS|Chrome/i.test(s) && !/Edg/i.test(s)) browser = "Chrome";
  else if (/Safari/i.test(s) && !/Chrome|CriOS/i.test(s)) browser = "Safari";
  else if (/Firefox/i.test(s)) browser = "Firefox";
  else if (/Edg/i.test(s)) browser = "Edge";

  return [os, browser].filter(Boolean).join(" • ");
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

function isMissingTableError(err) {
  return String(err?.message || err || "").toLowerCase().includes("no such table");
}

function getClientIp(request) {
  const cfIp = request.headers.get("CF-Connecting-IP");
  if (cfIp && cfIp.trim()) return cfIp.trim();
  try {
    const h = new URL(request.url).hostname;
    if (h === "localhost" || h === "127.0.0.1") {
      const xff = request.headers.get("X-Forwarded-For");
      if (xff && xff.trim()) return xff.split(",")[0].trim();
    }
  } catch (_) {}
  return "";
}

export function isSameOriginMutation(request, url) {
  const origin = request.headers.get("Origin");
  if (origin) return origin === url.origin;
  const sfs = String(request.headers.get("Sec-Fetch-Site") || "").toLowerCase();
  if (sfs === "cross-site") return false;
  return true;
}

function getClientGeo(request) {
  const cf = request?.cf || {};
  const country = String(cf.country || "").trim();
  const city = String(cf.city || "").trim();
  return { country, city };
}

function formatGeoLabel(country, city) {
  if (!country && !city) return "";
  if (country && city) return `${country}, ${city}`;
  return country || city;
}

async function ensureAuthLogsTable(db) {
  await db.prepare(
    `CREATE TABLE IF NOT EXISTS auth_logs (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      event TEXT NOT NULL,
      phone TEXT DEFAULT '',
      ip TEXT DEFAULT '',
      country TEXT DEFAULT '',
      city TEXT DEFAULT '',
      device TEXT DEFAULT '',
      ua TEXT DEFAULT '',
      created_at INTEGER NOT NULL
    )`
  ).run();
  await db.prepare("CREATE INDEX IF NOT EXISTS idx_auth_logs_created ON auth_logs(created_at DESC)").run();
}

async function recordAuthLog(db, request, { event, phone = "" }) {
  try {
    const ip = getClientIp(request);
    const { country, city } = getClientGeo(request);
    const ua = String(request.headers.get("User-Agent") || "").slice(0, 220);
    const device = describeDevice(ua);
    const nowSec = Math.floor(Date.now() / 1000);
    const stmt = () => db.prepare(
      `INSERT INTO auth_logs (event, phone, ip, country, city, device, ua, created_at)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?)`
    ).bind(event, String(phone || "").slice(0, 40), ip, country, city, device, ua, nowSec).run();
    try {
      await stmt();
    } catch (e) {
      if (!isMissingTableError(e)) throw e;
      await ensureAuthLogsTable(db);
      await stmt();
    }
  } catch (_) {}
}

function normalizePhone(raw) {
  return String(raw || "").replace(/\D+/g, "");
}

function getSigningSecret(env) {
  return String(env.AUTH_SECRET || "").trim();
}

async function hmacHex(secret, message) {
  const enc = new TextEncoder();
  const key = await crypto.subtle.importKey(
    "raw",
    enc.encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const sig = await crypto.subtle.sign("HMAC", key, enc.encode(message));
  return [...new Uint8Array(sig)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

async function createSessionToken(env) {
  const secret = getSigningSecret(env);
  if (!secret) throw new Error("AUTH_SECRET не задан");
  const iat = Math.floor(Date.now() / 1000);
  const exp = iat + SESSION_TTL_SEC;
  const payload = `${iat}.${exp}`;
  const sig = await hmacHex(secret, payload);
  return `${payload}.${sig}`;
}

async function getMinSessionIat(db) {
  if (!db) return 0;
  try {
    const row = await db.prepare("SELECT v FROM cache_kv WHERE k = 'min_session_iat' LIMIT 1").first();
    const n = Number(row?.v || 0);
    return Number.isFinite(n) && n > 0 ? n : 0;
  } catch (_) {
    return 0;
  }
}

export async function isAuthorized(request, env) {
  const expectedPhone = normalizePhone(env.OWNER_PHONE || "");
  const secret = getSigningSecret(env);
  if (!expectedPhone || !secret) return false; // Fail-closed: без секретов доступ закрыт
  const cookies = parseCookies(request.headers.get("Cookie"));
  const token = cookies[COOKIE_NAME];
  if (!token) return false;
  const parts = token.split(".");
  let iat = 0;
  let expStr = "";
  let sig = "";
  let payload = "";
  if (parts.length === 2) {
    [expStr, sig] = parts;
    payload = expStr;
  } else if (parts.length === 3) {
    const [iatStr, eStr, s] = parts;
    iat = Number(iatStr);
    expStr = eStr;
    sig = s;
    payload = `${iatStr}.${eStr}`;
  } else {
    return false;
  }
  const nowSec = Math.floor(Date.now() / 1000);
  const exp = Number(expStr);
  if (!Number.isFinite(exp) || !Number.isFinite(iat) || exp < nowSec || iat > nowSec + 60) return false;
  const expected = await hmacHex(secret, payload);
  if (!constantTimeEqual(sig, expected)) return false;
  const minIat = await getMinSessionIat(env.DB);
  if (minIat > 0 && iat < minIat) return false;
  return true;
}

async function consumeWrongPhoneBudget(db, nowSec) {
  const fallback = { count: 1, allowLog: true, allowTg: true, isLimitNotice: false };
  if (!db) return fallback;
  const key = "tg_wrong_alert_rl";
  let state = { win: nowSec, count: 0 };
  try {
    const row = await db.prepare("SELECT v FROM cache_kv WHERE k = ? LIMIT 1").bind(key).first();
    if (row && row.v) {
      const parsed = JSON.parse(row.v);
      if (parsed && Number.isFinite(parsed.win) && nowSec - Number(parsed.win) < 300) {
        state = { win: Number(parsed.win), count: Number(parsed.count || 0) };
      }
    }
  } catch (e) {
    if (isMissingTableError(e)) {
      await ensureCacheTable(db).catch(() => {});
    } else {
      return fallback;
    }
  }
  const nextCount = state.count + 1;
  const payload = JSON.stringify({ win: state.win, count: nextCount });
  try {
    await db.prepare(
      `INSERT INTO cache_kv (k, v, updated_at) VALUES (?, ?, ?)
       ON CONFLICT(k) DO UPDATE SET v = excluded.v, updated_at = excluded.updated_at`
    ).bind(key, payload, nowSec).run();
  } catch (e) {
    if (isMissingTableError(e)) {
      await ensureCacheTable(db).catch(() => {});
      await db.prepare(
        `INSERT INTO cache_kv (k, v, updated_at) VALUES (?, ?, ?)
         ON CONFLICT(k) DO UPDATE SET v = excluded.v, updated_at = excluded.updated_at`
      ).bind(key, payload, nowSec).run().catch(() => {});
    }
  }
  return {
    count: nextCount,
    allowLog: nextCount <= 20,
    allowTg: nextCount <= 5,
    isLimitNotice: nextCount === 5,
  };
}

function buildSessionCookie(request, value, maxAge) {
  const url = new URL(request.url);
  const isHttps = url.protocol === "https:";
  return [
    `${COOKIE_NAME}=${encodeURIComponent(value)}`,
    "Path=/",
    "HttpOnly",
    "SameSite=Lax",
    `Max-Age=${maxAge}`,
    isHttps ? "Secure" : "",
  ].filter(Boolean).join("; ");
}

async function tgCall(env, method, params = null, formData = null) {
  const token = String(env.BOT_TOKEN || "").trim();
  if (!token) throw new Error("BOT_TOKEN не задан в настройках Cloudflare");
  const url = `https://api.telegram.org/bot${token}/${method}`;
  const init = formData
    ? { method: "POST", body: formData }
    : {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(params || {}),
      };
  const resp = await fetch(url, init);
  const data = await resp.json();
  if (!data.ok) {
    const retryAfter = data.parameters && data.parameters.retry_after;
    const desc = data.description || "Ошибка Telegram Bot API";
    if (retryAfter) throw new Error(`RETRY_AFTER:${retryAfter}:${desc}`);
    throw new Error(desc);
  }
  return data.result;
}

async function recoverBotFileId(env, item) {
  if (!item || !item.msg_id || !env.CHAT_ID) return null;
  let fwdMsgId = null;
  try {
    const fwd = await tgCall(env, "forwardMessage", {
      chat_id: env.CHAT_ID,
      from_chat_id: env.CHAT_ID,
      message_id: Number(item.msg_id),
      disable_notification: true,
    });
    fwdMsgId = fwd && fwd.message_id ? Number(fwd.message_id) : null;
    let fileId = null;
    for (const key of ["document", "video", "animation", "audio", "voice", "video_note"]) {
      if (fwd && fwd[key] && fwd[key].file_id) {
        fileId = String(fwd[key].file_id);
        break;
      }
    }
    if (!fileId && fwd && Array.isArray(fwd.photo) && fwd.photo.length) {
      const best = fwd.photo[fwd.photo.length - 1];
      if (best && best.file_id) fileId = String(best.file_id);
    }
    if (fileId && item.id != null) {
      await env.DB.prepare("UPDATE items SET bot_file_id = ? WHERE id = ?").bind(fileId, item.id).run();
      item.bot_file_id = fileId;
      return fileId;
    }
    return null;
  } catch (e) {
    console.warn("recoverBotFileId failed:", item.msg_id, String(e?.message || e));
    return null;
  } finally {
    if (fwdMsgId) {
      await tgCall(env, "deleteMessage", { chat_id: env.CHAT_ID, message_id: fwdMsgId }).catch(() => {});
    }
  }
}

let _botUserCache = null;
let _botUserCacheAt = 0;
async function getCloudBotUser(env) {
  const now = Date.now();
  if (_botUserCache && now - _botUserCacheAt < 600000) return _botUserCache;
  try {
    const me = await tgCall(env, "getMe", {});
    if (me && (me.username || me.first_name)) {
      _botUserCache = {
        username: me.username || "",
        first_name: me.first_name || "TG SmartCloud",
      };
      _botUserCacheAt = now;
      return _botUserCache;
    }
  } catch (_) {}
  return { username: "", first_name: "TG SmartCloud" };
}

async function ensureCacheTable(db) {
  await db.prepare(
    "CREATE TABLE IF NOT EXISTS cache_kv (k TEXT PRIMARY KEY, v TEXT NOT NULL, updated_at INTEGER NOT NULL)"
  ).run();
}

async function getCachedOrCompute(db, key, ttlSec, computeFn) {
  const nowSec = Math.floor(Date.now() / 1000);
  let cached = null;
  try {
    cached = await db.prepare("SELECT v, updated_at FROM cache_kv WHERE k = ?").bind(key).first();
  } catch (e) {
    if (!isMissingTableError(e)) throw e;
    await ensureCacheTable(db);
  }
  if (cached && nowSec - Number(cached.updated_at) < ttlSec) {
    return JSON.parse(cached.v);
  }
  const val = await computeFn();
  try {
    await db.prepare(
      `INSERT INTO cache_kv (k, v, updated_at) VALUES (?, ?, ?)
       ON CONFLICT(k) DO UPDATE SET v = excluded.v, updated_at = excluded.updated_at`
    ).bind(key, JSON.stringify(val), nowSec).run();
  } catch (e) {
    if (isMissingTableError(e)) {
      await ensureCacheTable(db);
      await db.prepare(
        `INSERT INTO cache_kv (k, v, updated_at) VALUES (?, ?, ?)
         ON CONFLICT(k) DO UPDATE SET v = excluded.v, updated_at = excluded.updated_at`
      ).bind(key, JSON.stringify(val), nowSec).run();
    } else {
      throw e;
    }
  }
  return val;
}

async function invalidateCache(db, keys = null) {
  try {
    if (Array.isArray(keys) && keys.length) {
      const ph = keys.map(() => "?").join(",");
      await db.prepare(`DELETE FROM cache_kv WHERE k IN (${ph})`).bind(...keys).run();
      return;
    }
    await db.prepare(
      "DELETE FROM cache_kv WHERE k IN ('stats', 'topics', 'albums', 'albums_v2', 'years', 'places', 'places_v2') OR k LIKE 'memories:%' OR k LIKE 'similar:%' OR k LIKE 'similar_v2:%'"
    ).run();
  } catch (_) {}
}

async function handleHeavyInboxMessage(env, msg, ownerId) {
  const chatIdNum = Number(env.CHAT_ID || 0);
  if (!msg || !chatIdNum || Number(msg.chat?.id) !== chatIdNum) return false;
  const isOwner = ownerId && String(msg.from?.id || "") === ownerId;
  const isAnonAdmin = Number(msg.sender_chat?.id) === chatIdNum;
  if (!isOwner && !isAnonAdmin) return false;
  const mediaObj = msg.document || msg.video;
  if (!mediaObj) return false;

  let tempRow = null;
  try {
    tempRow = await env.DB.prepare("SELECT v FROM cache_kv WHERE k = 'heavy_temp_topic_id' LIMIT 1").first();
  } catch (_) {
    return false;
  }
  const tempTopicId = Number(tempRow?.v || 0);
  if (!tempTopicId || Number(msg.message_thread_id || 0) !== tempTopicId) return false;

  const fileName = String(mediaObj.file_name || "").trim();
  const fileSize = Number(mediaObj.file_size || 0);
  let pending = null;
  try {
    if (fileName && fileSize > 0) {
      pending = await env.DB.prepare(
        "SELECT * FROM heavy_pending WHERE LOWER(filename) = LOWER(?) AND file_size = ? AND status = 'pending' LIMIT 1"
      ).bind(fileName, fileSize).first();
    }
    if (!pending && fileSize > 0) {
      const { results } = await env.DB.prepare(
        "SELECT * FROM heavy_pending WHERE file_size = ? AND status = 'pending' LIMIT 2"
      ).bind(fileSize).all();
      if (results && results.length === 1) pending = results[0];
    }
    if (!pending && fileName) {
      const { results } = await env.DB.prepare(
        "SELECT * FROM heavy_pending WHERE LOWER(filename) = LOWER(?) AND status = 'pending' LIMIT 2"
      ).bind(fileName).all();
      if (results && results.length === 1) pending = results[0];
    }
  } catch (e) {
    if (isMissingTableError(e)) return false;
    throw e;
  }
  if (!pending) {
    if (ownerId) {
      const lang = await getStoredLang(env.DB, "ru");
      await tgCall(env, "sendMessage", {
        chat_id: ownerId,
        text: ct(lang, "heavyNotFound", { name: fileName || "—", size: fileSize }),
      }).catch(() => {});
    }
    return true;
  }

  const claim = await env.DB.prepare(
    "UPDATE heavy_pending SET status = 'processing' WHERE id = ? AND status = 'pending'"
  ).bind(Number(pending.id)).run();
  if (!claim?.meta?.changes) return true;

  try {
    const targetTopicId = await getOrCreateTopic(
      env,
      pending.topic_title,
      "month",
      Number(pending.year),
      Number(pending.month),
    );
    const copyParams = {
      chat_id: chatIdNum,
      from_chat_id: chatIdNum,
      message_id: Number(msg.message_id),
      caption: String(pending.caption || "").slice(0, 1020),
    };
    if (targetTopicId > 1) copyParams.message_thread_id = targetTopicId;
    const copied = await tgCall(env, "copyMessage", copyParams);
    const newMsgId = Number(copied?.message_id || 0);
    if (!newMsgId) throw new Error("copyMessage не вернул message_id");

    await tgCall(env, "deleteMessage", {
      chat_id: chatIdNum,
      message_id: Number(msg.message_id),
    }).catch(() => {});

    const botFileId = mediaObj.file_id || null;
    const thumbFileId = (mediaObj.thumbnail || mediaObj.thumb || {}).file_id || null;
    const heavyMonthDay = String(pending.taken_at || "").length >= 10 ? String(pending.taken_at).slice(5, 10) : null;
    await env.DB.prepare(
      `INSERT INTO items (
        msg_id, topic_id, filename, media_type, mime_type, file_size, sha256,
        width, height, taken_at, month_day, is_live_video, is_screenshot, is_favorite, tags,
        duration, camera, gps_lat, gps_lon, bot_file_id, thumb_file_id
      ) VALUES (?, ?, ?, 'video', ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, '', ?, ?, ?, ?, ?, ?)
      ON CONFLICT(msg_id) DO UPDATE SET
        topic_id = excluded.topic_id,
        month_day = COALESCE(excluded.month_day, items.month_day),
        bot_file_id = COALESCE(excluded.bot_file_id, items.bot_file_id),
        thumb_file_id = COALESCE(excluded.thumb_file_id, items.thumb_file_id)`
    ).bind(
      newMsgId,
      targetTopicId,
      pending.filename,
      pending.mime_type || "video/quicktime",
      Number(pending.file_size || fileSize),
      pending.sha256 || null,
      pending.width != null ? Number(pending.width) : null,
      pending.height != null ? Number(pending.height) : null,
      pending.taken_at,
      heavyMonthDay,
      pending.duration != null ? Number(pending.duration) : null,
      pending.camera || null,
      pending.gps_lat != null ? Number(pending.gps_lat) : null,
      pending.gps_lon != null ? Number(pending.gps_lon) : null,
      botFileId,
      thumbFileId,
    ).run();

    const inserted = await env.DB.prepare("SELECT id FROM items WHERE msg_id = ?").bind(newMsgId).first();
    if (env.THUMBS_DB && inserted?.id && pending.thumb_b64) {
      const bin = atob(pending.thumb_b64);
      const bytes = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      await env.THUMBS_DB.prepare("INSERT OR REPLACE INTO thumbs (id, data) VALUES (?, ?)")
        .bind(Number(inserted.id), bytes)
        .run();
      await env.DB.prepare("UPDATE items SET thumb_path = ? WHERE id = ?")
        .bind(String(inserted.id), Number(inserted.id))
        .run();
    }

    await env.DB.prepare("DELETE FROM heavy_pending WHERE id = ?").bind(Number(pending.id)).run();
    await invalidateCache(env.DB);
    const remRow = await env.DB.prepare("SELECT COUNT(*) AS cnt FROM heavy_pending").first().catch(() => null);
    if (remRow && Number(remRow.cnt) === 0 && ownerId) {
      const lang = await getStoredLang(env.DB, "ru");
      await tgCall(env, "sendMessage", {
        chat_id: ownerId,
        text: ct(lang, "heavyDone"),
      }).catch(() => {});
    }
  } catch (e) {
    await env.DB.prepare("UPDATE heavy_pending SET status = 'pending' WHERE id = ?").bind(Number(pending.id)).run().catch(() => {});
    await tgCall(env, "sendMessage", {
      chat_id: ownerId,
      text: `⚠️ Не удалось перенести ${pending.filename}: ${String(e?.message || e)}`,
    }).catch(() => {});
  }
  return true;
}

async function getStats(db) {
  return getCachedOrCompute(db, "stats", 21600, async () => {
    const row = await db
      .prepare(
        `SELECT
          SUM(CASE WHEN is_live_video = 0 THEN 1 ELSE 0 END) AS total_items,
          SUM(CASE WHEN is_live_video = 0 AND media_type = 'photo' THEN 1 ELSE 0 END) AS total_photos,
          SUM(CASE WHEN is_live_video = 0 AND media_type = 'photo' AND is_screenshot = 0 THEN 1 ELSE 0 END) AS total_non_screenshot_photos,
          SUM(CASE WHEN is_live_video = 0 AND media_type = 'video' THEN 1 ELSE 0 END) AS total_videos,
          SUM(CASE WHEN media_type = 'video' THEN 1 ELSE 0 END) AS total_all_videos,
          SUM(CASE WHEN is_live_video = 0 AND is_screenshot = 1 THEN 1 ELSE 0 END) AS total_screenshots,
          SUM(CASE WHEN is_live_video = 0 AND is_favorite = 1 THEN 1 ELSE 0 END) AS total_favorites,
          SUM(CASE WHEN is_live_video = 0 AND gps_lat IS NOT NULL AND gps_lon IS NOT NULL THEN 1 ELSE 0 END) AS total_places,
          SUM(CASE WHEN is_live_video = 0 AND ocr_text IS NOT NULL AND ocr_text != '' THEN 1 ELSE 0 END) AS total_ocr,
          COALESCE(SUM(file_size), 0) AS total_size
        FROM items
        WHERE deleted_at IS NULL`
      )
      .first();
    const trashRow = await db
      .prepare(
        `SELECT COUNT(*) AS cnt
         FROM items
         WHERE deleted_at IS NOT NULL
           AND is_live_video = 0`
      )
      .first();
    return {
      total_items: Number(row?.total_items || 0),
      total_photos: Number(row?.total_photos || 0),
      total_non_screenshot_photos: Number(row?.total_non_screenshot_photos || 0),
      total_videos: Number(row?.total_videos || 0),
      total_all_videos: Number(row?.total_all_videos || 0),
      total_screenshots: Number(row?.total_screenshots || 0),
      total_favorites: Number(row?.total_favorites || 0),
      total_places: Number(row?.total_places || 0),
      total_ocr: Number(row?.total_ocr || 0),
      total_trash: Number(trashRow?.cnt || 0),
      total_size: Number(row?.total_size || 0),
    };
  });
}

async function expandWithLiveCompanions(db, itemIds) {
  const unique = [...new Set(itemIds.map(Number).filter(Number.isFinite))];
  if (!unique.length) return [];
  const expanded = new Set(unique);
  for (let i = 0; i < unique.length; i += 80) {
    const chunk = unique.slice(i, i + 80);
    const ph = chunk.map(() => "?").join(",");
    const { results } = await db
      .prepare(`SELECT live_video_id FROM items WHERE id IN (${ph}) AND live_video_id IS NOT NULL`)
      .bind(...chunk)
      .all();
    for (const r of results || []) {
      const lv = Number(r.live_video_id);
      if (Number.isFinite(lv) && lv > 0) expanded.add(lv);
    }
  }
  return [...expanded];
}

async function purgeTrashItemsCloud(env, itemIds = null, olderThanHours = null) {
  let items = [];
  if (Array.isArray(itemIds)) {
    const expanded = await expandWithLiveCompanions(env.DB, itemIds);
    if (!expanded.length) {
      return { ok: true, purged: 0, replaced_via_edit: 0, failed_telegram: [] };
    }
    for (let i = 0; i < expanded.length; i += 80) {
      const chunk = expanded.slice(i, i + 80);
      const ph = chunk.map(() => "?").join(",");
      const { results } = await env.DB
        .prepare(`SELECT id, msg_id, topic_id, filename FROM items WHERE id IN (${ph}) AND deleted_at IS NOT NULL`)
        .bind(...chunk)
        .all();
      items.push(...(results || []));
    }
  } else if (typeof olderThanHours === "number") {
    const cutoffIso = new Date(Date.now() - olderThanHours * 3600 * 1000).toISOString().slice(0, 19);
    const { results: baseRows } = await env.DB
      .prepare("SELECT id FROM items WHERE deleted_at IS NOT NULL AND deleted_at <= ?")
      .bind(cutoffIso)
      .all();
    const baseIds = (baseRows || []).map((r) => Number(r.id)).filter(Number.isFinite);
    if (!baseIds.length) {
      return { ok: true, purged: 0, replaced_via_edit: 0, failed_telegram: [] };
    }
    const expanded = await expandWithLiveCompanions(env.DB, baseIds);
    for (let i = 0; i < expanded.length; i += 80) {
      const chunk = expanded.slice(i, i + 80);
      const ph = chunk.map(() => "?").join(",");
      const { results } = await env.DB
        .prepare(`SELECT id, msg_id, topic_id, filename FROM items WHERE id IN (${ph}) AND deleted_at IS NOT NULL`)
        .bind(...chunk)
        .all();
      items.push(...(results || []));
    }
  } else {
    const { results } = await env.DB
      .prepare("SELECT id, msg_id, topic_id, filename FROM items WHERE deleted_at IS NOT NULL")
      .all();
    items = results || [];
  }

  if (!items.length) {
    return { ok: true, purged: 0, replaced_via_edit: 0, failed_telegram: [] };
  }

  let replacedViaEdit = 0;
  const failedTelegram = [];
  const chatIdNum = Number(env.CHAT_ID || 0);

  if (env.BOT_TOKEN && chatIdNum) {
    const byMsgId = new Map();
    for (const it of items) {
      const mid = Number(it.msg_id);
      if (Number.isFinite(mid) && mid > 0) byMsgId.set(mid, it);
    }
    const msgIds = [...byMsgId.keys()];
    for (let i = 0; i < msgIds.length; i += 100) {
      const chunk = msgIds.slice(i, i + 100);
      try {
        await tgCall(env, "deleteMessages", { chat_id: chatIdNum, message_ids: chunk });
      } catch (_) {
        for (const mid of chunk) {
          try {
            await tgCall(env, "deleteMessage", { chat_id: chatIdNum, message_id: mid });
          } catch (delErr) {
            const low = String(delErr?.message || delErr).toLowerCase();
            if (low.includes("message to delete not found") || low.includes("message not found")) {
              continue;
            }
            // Fallback for >48h messages rejected by Telegram deleteMessage: replace media with stub
            try {
              const fd = new FormData();
              fd.append("chat_id", String(chatIdNum));
              fd.append("message_id", String(mid));
              fd.append("media", JSON.stringify({
                type: "document",
                media: "attach://deleted_stub",
                caption: "🗑 Удалено",
              }));
              fd.append("deleted_stub", new Blob(["Deleted via TG SmartCloud\n"], { type: "text/plain" }), "deleted.txt");
              await tgCall(env, "editMessageMedia", null, fd);
              replacedViaEdit++;
            } catch (_) {
              const it = byMsgId.get(mid) || {};
              failedTelegram.push({
                id: it.id,
                msg_id: mid,
                filename: it.filename || String(mid),
                telegram_url: buildTelegramMessageUrl(env.CHAT_ID, it.topic_id, mid),
                error: String(delErr?.message || delErr),
              });
            }
          }
        }
      }
    }
  }

  const foundIds = items.map((x) => Number(x.id)).filter(Number.isFinite);
  for (let i = 0; i < foundIds.length; i += 80) {
    const chunk = foundIds.slice(i, i + 80);
    const ph = chunk.map(() => "?").join(",");
    await env.DB.batch([
      env.DB.prepare(`DELETE FROM album_items WHERE item_id IN (${ph})`).bind(...chunk),
      env.DB.prepare(`DELETE FROM similar_ignored WHERE item_id IN (${ph})`).bind(...chunk),
      env.DB.prepare(`UPDATE items SET live_video_id = NULL WHERE live_video_id IN (${ph})`).bind(...chunk),
      env.DB.prepare(`DELETE FROM items WHERE id IN (${ph})`).bind(...chunk),
    ]);
    if (env.THUMBS_DB) {
      await env.THUMBS_DB.prepare(`DELETE FROM thumbs WHERE id IN (${ph})`).bind(...chunk).run();
    }
  }

  const removedTopics = await cleanupEmptyMonthTopics(env);
  await invalidateCache(env.DB, removedTopics > 0 ? ["stats", "topics"] : ["stats"]);
  return {
    ok: true,
    purged: foundIds.length,
    replaced_via_edit: replacedViaEdit,
    failed_telegram: failedTelegram,
  };
}

function normalizeItemRow(r) {
  if (!r) return r;
  // Если у старых/облачных файлов нет thumb_path, но есть thumb_file_id,
  // подставляем id как ключ для /api/thumbs/<id>
  if (!r.thumb_path && r.thumb_file_id && r.id != null) {
    return { ...r, thumb_path: String(r.id) };
  }
  return r;
}

function formatMonthTopicTitle(date) {
  const y = date.getUTCFullYear();
  const m = date.getUTCMonth();
  return `${y} — ${MONTH_NAMES_RU[m]}`;
}

async function getOrCreateTopic(env, title, kind = "month", year = null, month = null) {
  const existing = await env.DB
    .prepare("SELECT topic_id FROM topics WHERE LOWER(title) = LOWER(?) LIMIT 1")
    .bind(title)
    .first();
  if (existing) return Number(existing.topic_id);

  const chatId = Number(env.CHAT_ID);
  if (!chatId) throw new Error("CHAT_ID не задан в настройках Cloudflare");
  let topicId = 0;
  try {
    const res = await tgCall(env, "createForumTopic", { chat_id: chatId, name: title });
    topicId = Number(res.message_thread_id);
  } catch (_) {
    topicId = 0;
  }
  await env.DB
    .prepare(
      `INSERT INTO topics (topic_id, title, kind, year, month)
       VALUES (?, ?, ?, ?, ?)
       ON CONFLICT(topic_id) DO UPDATE SET
         title = excluded.title,
         kind = excluded.kind,
         year = COALESCE(excluded.year, topics.year),
         month = COALESCE(excluded.month, topics.month)`
    )
    .bind(topicId, title, kind, year, month)
    .run();
  return topicId;
}

async function cleanupEmptyMonthTopics(env) {
  const { results } = await env.DB
    .prepare(
      `SELECT t.topic_id, t.title
       FROM topics t
       LEFT JOIN items i ON i.topic_id = t.topic_id
       WHERE t.kind = 'month'
       GROUP BY t.topic_id
       HAVING COUNT(i.id) = 0`
    )
    .all();

  const chatId = Number(env.CHAT_ID);
  let removed = 0;
  for (const t of results || []) {
    const tid = Number(t.topic_id);
    if (chatId && tid > 1 && env.BOT_TOKEN) {
      try {
        await tgCall(env, "deleteForumTopic", { chat_id: chatId, message_thread_id: tid });
      } catch (_) {}
    }
    await env.DB.prepare("DELETE FROM topics WHERE topic_id = ?").bind(tid).run();
    removed++;
  }
  return removed;
}

async function pairLivePhotos(db) {
  const { results: photos } = await db
    .prepare("SELECT id, filename, substr(taken_at, 1, 10) AS day FROM items WHERE media_type = 'photo' AND live_video_id IS NULL AND deleted_at IS NULL")
    .all();
  const { results: videos } = await db
    .prepare(
      `SELECT id, filename, substr(taken_at, 1, 10) AS day
       FROM items
       WHERE media_type = 'video'
         AND deleted_at IS NULL
         AND (duration IS NULL OR duration <= 4.8)
         AND file_size < 12000000`
    )
    .all();

  const stemOf = (name) => {
    const idx = name.lastIndexOf(".");
    return (idx > 0 ? name.slice(0, idx) : name).toLowerCase();
  };
  const vidMap = new Map();
  for (const v of videos || []) {
    vidMap.set(`${stemOf(v.filename)}|${v.day}`, Number(v.id));
  }
  const stmts = [];
  for (const p of photos || []) {
    const vidId = vidMap.get(`${stemOf(p.filename)}|${p.day}`);
    if (vidId) {
      stmts.push(db.prepare("UPDATE items SET live_video_id = ? WHERE id = ?").bind(vidId, Number(p.id)));
      stmts.push(db.prepare("UPDATE items SET is_live_video = 1 WHERE id = ?").bind(vidId));
    }
  }
  for (let i = 0; i < stmts.length; i += 80) {
    await db.batch(stmts.slice(i, i + 80));
  }
  return Math.floor(stmts.length / 2);
}

export function hammingHex64(a, b) {
  if (!a || !b || a.length !== 16 || b.length !== 16) return 64;
  const x = BigInt(`0x${a}`) ^ BigInt(`0x${b}`);
  let n = x;
  let c = 0;
  while (n > 0n) {
    c += Number(n & 1n);
    n >>= 1n;
  }
  return c;
}

// Простой CRC32 + сборщик ZIP (Store / без сжатия) для небольших пачек
const CRC_TABLE = (() => {
  const t = new Uint32Array(256);
  for (let i = 0; i < 256; i++) {
    let c = i;
    for (let k = 0; k < 8; k++) c = (c & 1) ? (0xedb88320 ^ (c >>> 1)) : (c >>> 1);
    t[i] = c >>> 0;
  }
  return t;
})();

function crc32(bytes) {
  let c = 0xffffffff;
  for (let i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

function parseTakenAtZipParts(takenAt) {
  const m = String(takenAt || "").trim().match(/^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})/);
  let year, month, day, hour, minute, second, matched = false;
  if (m) {
    year = Number(m[1]);
    month = Math.min(12, Math.max(1, Number(m[2])));
    day = Math.min(31, Math.max(1, Number(m[3])));
    hour = Math.min(23, Math.max(0, Number(m[4])));
    minute = Math.min(59, Math.max(0, Number(m[5])));
    second = Math.min(59, Math.max(0, Number(m[6])));
    matched = year >= 1900 && year <= 2199;
  }
  if (!matched) {
    const now = new Date();
    year = now.getUTCFullYear();
    month = now.getUTCMonth() + 1;
    day = now.getUTCDate();
    hour = now.getUTCHours();
    minute = now.getUTCMinutes();
    second = now.getUTCSeconds();
  }
  const dosYear = Math.min(2107, Math.max(1980, year)) - 1980;
  const dosDate = (dosYear << 9) | (month << 5) | day;
  const dosTime = (hour << 11) | (minute << 5) | (second >> 1);
  const utcMs = Date.UTC(year, month - 1, day, hour, minute, second);
  const unixSec = Math.floor(utcMs / 1000);
  let extra = new Uint8Array(0);
  if (matched && unixSec >= 0 && unixSec <= 0x7fffffff) {
    extra = new Uint8Array(9);
    const ev = new DataView(extra.buffer);
    ev.setUint16(0, 0x5455, true); // 'UT' Extended Timestamp
    ev.setUint16(2, 5, true);
    ev.setUint8(4, 1); // mtime flag
    ev.setUint32(5, unixSec >>> 0, true);
  }
  const httpDate = matched ? new Date(utcMs).toUTCString() : "";
  return { dosDate, dosTime, extra, httpDate };
}

export function buildZipStore(entries) {
  const enc = new TextEncoder();
  const localParts = [];
  const centralParts = [];
  let offset = 0;

  for (const { name, data, taken_at } of entries) {
    const nameBytes = enc.encode(name);
    const crc = crc32(data);
    const size = data.length;
    const { dosDate, dosTime, extra } = parseTakenAtZipParts(taken_at);

    const lfh = new Uint8Array(30 + nameBytes.length + extra.length);
    const lv = new DataView(lfh.buffer);
    lv.setUint32(0, 0x04034b50, true);
    lv.setUint16(4, 20, true);
    lv.setUint16(6, 0x0800, true); // UTF-8
    lv.setUint16(8, 0, true); // Store
    lv.setUint16(10, dosTime, true);
    lv.setUint16(12, dosDate, true);
    lv.setUint32(14, crc, true);
    lv.setUint32(18, size, true);
    lv.setUint32(22, size, true);
    lv.setUint16(26, nameBytes.length, true);
    lv.setUint16(28, extra.length, true);
    lfh.set(nameBytes, 30);
    if (extra.length) lfh.set(extra, 30 + nameBytes.length);

    localParts.push(lfh, data);

    const cdh = new Uint8Array(46 + nameBytes.length + extra.length);
    const cv = new DataView(cdh.buffer);
    cv.setUint32(0, 0x02014b50, true);
    cv.setUint16(4, 0x0314, true); // Unix + PKZIP 2.0
    cv.setUint16(6, 20, true);
    cv.setUint16(8, 0x0800, true);
    cv.setUint16(10, 0, true);
    cv.setUint16(12, dosTime, true);
    cv.setUint16(14, dosDate, true);
    cv.setUint32(16, crc, true);
    cv.setUint32(20, size, true);
    cv.setUint32(24, size, true);
    cv.setUint16(28, nameBytes.length, true);
    cv.setUint16(30, extra.length, true);
    cv.setUint32(38, (0o100644 << 16) >>> 0, true);
    cv.setUint32(42, offset, true);
    cdh.set(nameBytes, 46);
    if (extra.length) cdh.set(extra, 46 + nameBytes.length);

    centralParts.push(cdh);
    offset += lfh.length + size;
  }

  let centralSize = 0;
  for (const c of centralParts) centralSize += c.length;
  const eocd = new Uint8Array(22);
  const ev = new DataView(eocd.buffer);
  ev.setUint32(0, 0x06054b50, true);
  ev.setUint16(8, entries.length, true);
  ev.setUint16(10, entries.length, true);
  ev.setUint32(12, centralSize, true);
  ev.setUint32(16, offset, true);

  const totalLen = offset + centralSize + eocd.length;
  const out = new Uint8Array(totalLen);
  let pos = 0;
  for (const p of localParts) { out.set(p, pos); pos += p.length; }
  for (const c of centralParts) { out.set(c, pos); pos += c.length; }
  out.set(eocd, pos);
  return out;
}

async function fetchTelegramFile(env, fileId, rangeHeader = null) {
  const info = await tgCall(env, "getFile", { file_id: fileId });
  if (!info || !info.file_path) {
    throw new Error("Telegram не вернул ссылку на файл");
  }
  const fileUrl = `https://api.telegram.org/file/bot${String(env.BOT_TOKEN).trim()}/${info.file_path}`;
  const headers = {};
  if (rangeHeader) headers["Range"] = rangeHeader;
  const resp = await fetch(fileUrl, { headers });
  if (!resp.ok && resp.status !== 206) {
    throw new Error(`Telegram file download failed: ${resp.status}`);
  }
  return resp;
}

export function sanitizeTags(raw) {
  return String(raw || "")
    .replace(/,/g, " ")
    .split(/\s+/)
    .map((t) => t.trim())
    .filter(Boolean)
    .map((t) => (t.startsWith("#") ? t : `#${t}`))
    .join(" ");
}

export async function onRequest(context) {
  const { request, env } = context;
  const url = new URL(request.url);
  const path = url.pathname.replace(/^\/api/, "") || "/";
  const method = request.method.toUpperCase();

  try {
    if (["POST", "PUT", "PATCH", "DELETE"].includes(method) && path !== "/tg-webhook") {
      if (!isSameOriginMutation(request, url)) {
        return errorJson("Forbidden", 403);
      }
    }

    // 1) Публичные эндпоинты авторизации и статуса
    if (method === "GET" && path === "/ping") {
      return json({ ok: true, app_name: "TG SmartCloud" });
    }

    if (method === "POST" && path === "/language") {
      let body = {};
      try { body = await request.json(); } catch (_) {}
      const lang = String(body.language || "").toLowerCase().trim() === "en" ? "en" : "ru";
      await saveStoredLang(env.DB, lang);
      return json({ ok: true, language: lang });
    }

    if (method === "GET" && path === "/status") {
      const reqLangHeader = String(request.headers.get("X-Lang") || "").toLowerCase().trim();
      const reqLang = reqLangHeader === "en" ? "en" : (reqLangHeader === "ru" ? "ru" : "");
      const heavyEmpty = { running: false, total_count: 0, heavy_dir_count: 0, external_count: 0, topic_title: "" };
      const cacheEmpty = { thumbs_bytes: 0, video_cache_bytes: 0 };
      const authed = await isAuthorized(request, env);
      if (!authed) {
        return json({
          app_name: "TG SmartCloud",
          language: reqLang,
          cloud_mode: true,
          is_local_client: false,
          ocr_available: false,
          install_warning: "",
          auth: { mode: "cloud", authorized: false, user: null, forum_title: "TG SmartCloud" },
          auth_mode: "cloud",
          stats: {},
          upload: { running: false },
          sync: { running: false },
          ocr: { running: false },
          heavy: heavyEmpty,
          heavy_files_count: 0,
          heavy_dir_count: 0,
          heavy_external_count: 0,
          inbox_count: 0,
          inbox_path: "",
          lan_url: url.origin,
          cache_stats: cacheEmpty,
          backup_telegram_url: "",
          settings: {},
        });
      }
      const [stats, botUser] = await Promise.all([getStats(env.DB), getCloudBotUser(env)]);
      return json({
        app_name: "TG SmartCloud",
        language: reqLang,
        cloud_mode: true,
        is_local_client: false,
        ocr_available: false,
        install_warning: "",
        auth: {
          mode: "cloud",
          authorized: true,
          user: botUser,
          forum_id: env.CHAT_ID || null,
          forum_title: "TG SmartCloud",
        },
        auth_mode: "cloud",
        stats,
        upload: { running: false, paused: false },
        sync: { running: false },
        ocr: { running: false, status_text: "" },
        heavy: heavyEmpty,
        heavy_files_count: 0,
        heavy_dir_count: 0,
        heavy_external_count: 0,
        inbox_count: 0,
        inbox_path: reqLang === "en" ? "Cloud mode" : "Облачный режим",
        uploaded_path: "",
        lan_url: url.origin,
        cache_stats: cacheEmpty,
        backup_telegram_url: "",
        settings: {},
      });
    }

    if (method === "GET" && path === "/qr") {
      if (!(await isAuthorized(request, env))) {
        return errorJson(ct(getReqLang(request), "authRequired"), 401);
      }
      const qrUrl = `https://api.qrserver.com/v1/create-qr-code/?size=280x280&margin=12&data=${encodeURIComponent(url.origin)}`;
      const qrResp = await fetch(qrUrl);
      if (!qrResp.ok) return errorJson(ct(getReqLang(request), "qrFail"), 502);
      return new Response(qrResp.body, {
        status: 200,
        headers: {
          "Content-Type": qrResp.headers.get("Content-Type") || "image/png",
          "Cache-Control": "private, max-age=3600",
          "X-Content-Type-Options": "nosniff",
        },
      });
    }

    if (method === "POST" && path === "/auth/login") {
      const lang = getReqLang(request);
      await saveStoredLang(env.DB, lang);
      const expectedPhone = normalizePhone(env.OWNER_PHONE || "");
      const ownerId = String(env.OWNER_TG_ID || "").trim();
      if (!expectedPhone || !getSigningSecret(env) || !ownerId || !String(env.BOT_TOKEN || "").trim()) {
        return errorJson(ct(lang, "notConfigured"), 503);
      }
      if (!/^\d{5,20}$/.test(ownerId)) {
        return errorJson(ct(lang, "badOwnerTgId"), 400);
      }
      const ip = getClientIp(request);
      const nowSec = Math.floor(Date.now() / 1000);
      let attemptRow = null;
      if (ip) {
        try {
          attemptRow = await env.DB.prepare(
            "SELECT fails, locked_until FROM login_attempts WHERE ip = ?"
          ).bind(ip).first();
        } catch (e) {
          if (!isMissingTableError(e)) throw e;
          await env.DB.prepare(
            "CREATE TABLE IF NOT EXISTS login_attempts (ip TEXT PRIMARY KEY, fails INTEGER NOT NULL DEFAULT 0, locked_until INTEGER NOT NULL DEFAULT 0)"
          ).run();
        }
      }

      if (attemptRow && Number(attemptRow.locked_until) > nowSec) {
        const waitMin = Math.max(1, Math.ceil((Number(attemptRow.locked_until) - nowSec) / 60));
        return errorJson(ct(lang, "tooManyWait", { min: waitMin }), 429);
      }

      const body = await request.json().catch(() => ({}));
      const submittedPhone = normalizePhone(body.phone || "");
      if (submittedPhone.length >= 7 && constantTimeEqual(submittedPhone, expectedPhone)) {
        if (attemptRow && ip) {
          await env.DB.prepare("DELETE FROM login_attempts WHERE ip = ?").bind(ip).run();
        }

        const ensureAuthTable = () => env.DB.prepare(
          `CREATE TABLE IF NOT EXISTS auth_requests (
            token TEXT PRIMARY KEY,
            ip TEXT,
            ua TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            tg_msg_id INTEGER,
            expires_at INTEGER NOT NULL,
            created_at INTEGER NOT NULL
          )`
        ).run();

        try {
          await env.DB.prepare("DELETE FROM auth_requests WHERE expires_at < ?").bind(nowSec).run();
        } catch (e) {
          if (!isMissingTableError(e)) throw e;
          await ensureAuthTable();
        }

        const pendingStats = await env.DB.prepare(
          "SELECT COUNT(*) AS cnt, MAX(created_at) AS last_at FROM auth_requests WHERE status = 'pending' AND expires_at >= ?"
        ).bind(nowSec).first();
        const pendingCount = Number(pendingStats?.cnt || 0);
        const lastSentAt = Number(pendingStats?.last_at || 0);
        if (lastSentAt > 0 && nowSec - lastSentAt < 30) {
          const waitSec = Math.max(1, 30 - (nowSec - lastSentAt));
          return errorJson(ct(lang, "alreadySent", { sec: waitSec }), 429);
        }
        if (pendingCount >= 3) {
          return errorJson(ct(lang, "tooManyPending"), 429);
        }

        const reqToken = randomHex(24);
        const expiresAt = nowSec + 180;
        const device = describeDevice(request.headers.get("User-Agent") || "");
        const { country, city } = getClientGeo(request);
        const geoStr = formatGeoLabel(country, city);
        const msgText = ct(lang, "tgLoginTitle", {
          device,
          ip: ip || ct(lang, "ipUnknown"),
          geo: geoStr ? ` (${geoStr})` : "",
        });

        let sent;
        try {
          sent = await tgCall(env, "sendMessage", {
            chat_id: ownerId,
            text: msgText,
            reply_markup: {
              inline_keyboard: [
                [
                  { text: ct(lang, "tgApproveBtn"), callback_data: `auth_ok:${reqToken}` },
                  { text: ct(lang, "tgDenyBtn"), callback_data: `auth_no:${reqToken}` },
                ],
              ],
            },
          });
        } catch (tgErr) {
          const em = String(tgErr?.message || tgErr || "").toLowerCase();
          if (em.includes("bot can't initiate") || em.includes("bot was blocked") || em.includes("forbidden")) {
            return errorJson(ct(lang, "botStartRequired"), 400);
          }
          if (em.includes("chat not found") || em.includes("user not found")) {
            return errorJson(ct(lang, "chatNotFound"), 400);
          }
          return errorJson(String(tgErr?.message || tgErr || "Telegram error"), 502);
        }

        await env.DB.prepare(
          `INSERT INTO auth_requests (token, ip, ua, status, tg_msg_id, expires_at, created_at)
           VALUES (?, ?, ?, 'pending', ?, ?, ?)`
        ).bind(reqToken, ip || "local", device, Number(sent?.message_id || 0), expiresAt, nowSec).run();

        await recordAuthLog(env.DB, request, { event: "tg_sent", phone: "Владелец" });

        return json({
          ok: false,
          pending_tg: true,
          request_token: reqToken,
          expires_in: 180,
        });
      }

      let lockedUntil = 0;
      let nextFails = 1;
      if (ip) {
        nextFails = (attemptRow && Number(attemptRow.locked_until) <= nowSec && Number(attemptRow.fails) >= 5)
          ? 1
          : (Number(attemptRow?.fails || 0) + 1);
        lockedUntil = nextFails >= 5 ? (nowSec + 900) : 0; // 15 мин блокировки после 5 попыток
        await env.DB.prepare(
          `INSERT INTO login_attempts (ip, fails, locked_until)
           VALUES (?, ?, ?)
           ON CONFLICT(ip) DO UPDATE SET fails = excluded.fails, locked_until = excluded.locked_until`
        ).bind(ip, nextFails, lockedUntil).run();
      }

      const rawInputPhone = String(body.phone || "").trim().slice(0, 32) || "—";
      const device = describeDevice(request.headers.get("User-Agent") || "");
      const { country, city } = getClientGeo(request);
      const geoStr = formatGeoLabel(country, city);
      const budget = await consumeWrongPhoneBudget(env.DB, nowSec);
      if (budget.allowLog) {
        await recordAuthLog(env.DB, request, {
          event: lockedUntil > 0 ? "locked" : "wrong_phone",
          phone: rawInputPhone,
        });
      }

      if (budget.allowTg) {
        const suffix = budget.isLimitNotice ? ct(lang, "tgSpamSuffix") : "";
        const ipText = ip || ct(lang, "ipUnknown");
        const geoText = geoStr ? ` (${geoStr})` : "";
        const alertText = lockedUntil > 0
          ? ct(lang, "tgLockedAlert", { phone: rawInputPhone, ip: ipText, geo: geoText, device, suffix })
          : ct(lang, "tgWrongAlert", { phone: rawInputPhone, attempt: ip ? `\n#${nextFails}/5` : "", ip: ipText, geo: geoText, device, suffix });
        await tgCall(env, "sendMessage", {
          chat_id: ownerId,
          text: alertText,
        }).catch(() => {});
      }

      await new Promise((r) => setTimeout(r, 600));
      if (lockedUntil > 0) {
        return errorJson(ct(lang, "locked15"), 429);
      }
      return errorJson(ct(lang, "wrongPhone"), 401);
    }

    if (method === "POST" && path === "/auth/cancel") {
      const lang = getReqLang(request);
      const body = await request.json().catch(() => ({}));
      const reqToken = String(body.token || "").trim();
      if (!reqToken) return json({ ok: true });
      const row = await env.DB.prepare(
        "SELECT tg_msg_id, ua, ip FROM auth_requests WHERE token = ? AND status = 'pending' LIMIT 1"
      ).bind(reqToken).first();
      if (row) {
        await env.DB.prepare("DELETE FROM auth_requests WHERE token = ?").bind(reqToken).run();
        await recordAuthLog(env.DB, request, { event: "canceled", phone: "Owner" });
        const ownerId = String(env.OWNER_TG_ID || "").trim();
        if (ownerId && row.tg_msg_id) {
          await tgCall(env, "editMessageText", {
            chat_id: ownerId,
            message_id: Number(row.tg_msg_id),
            text: ct(lang, "tgCanceledMsg", { device: row.ua || "—", ip: row.ip || "—" }),
          }).catch(() => {});
        }
      }
      return json({ ok: true });
    }

    if ((method === "POST" || method === "GET") && path === "/auth/poll") {
      const lang = getReqLang(request);
      let reqToken = "";
      if (method === "POST") {
        const body = await request.json().catch(() => ({}));
        reqToken = String(body.token || "").trim();
      } else {
        reqToken = String(url.searchParams.get("token") || "").trim();
      }
      if (!reqToken) return errorJson(ct(lang, "noToken"), 400);
      const nowSec = Math.floor(Date.now() / 1000);
      const row = await env.DB.prepare(
        "SELECT token, status, expires_at FROM auth_requests WHERE token = ? LIMIT 1"
      ).bind(reqToken).first();

      if (!row || Number(row.expires_at) < nowSec) {
        if (row) await env.DB.prepare("DELETE FROM auth_requests WHERE token = ?").bind(reqToken).run();
        return json({ status: "expired" });
      }
      if (row.status === "denied") {
        await env.DB.prepare("DELETE FROM auth_requests WHERE token = ?").bind(reqToken).run();
        await recordAuthLog(env.DB, request, { event: "denied", phone: "Владелец" });
        return json({ status: "denied" });
      }
      if (row.status === "approved") {
        const delRes = await env.DB.prepare("DELETE FROM auth_requests WHERE token = ? AND status = 'approved'")
          .bind(reqToken)
          .run();
        if (!delRes?.meta?.changes) {
          return json({ status: "expired" });
        }
        await recordAuthLog(env.DB, request, { event: "approved", phone: "Владелец" });
        const sessionToken = await createSessionToken(env);
        return json({ status: "approved", ok: true }, 200, {
          "Set-Cookie": buildSessionCookie(request, sessionToken, SESSION_TTL_SEC),
        });
      }
      return json({ status: "pending" });
    }

    if (method === "POST" && path === "/tg-webhook") {
      const expectedSecret = String(env.TG_WEBHOOK_SECRET || "").trim();
      if (!expectedSecret) {
        return errorJson("Webhook secret is not configured", 503);
      }
      const hdr = request.headers.get("X-Telegram-Bot-Api-Secret-Token") || "";
      if (!constantTimeEqual(hdr, expectedSecret)) {
        return errorJson("Forbidden", 403);
      }

      const update = await request.json().catch(() => ({}));
      const ownerId = String(env.OWNER_TG_ID || "").trim();
      const lang = await getStoredLang(env.DB, "ru");
      const nowSec = Math.floor(Date.now() / 1000);

      if (update.callback_query) {
        const cq = update.callback_query;
        const fromId = String(cq.from?.id || "");
        const data = String(cq.data || "");

        if (!ownerId || fromId !== ownerId) {
          await tgCall(env, "answerCallbackQuery", {
            callback_query_id: cq.id,
            text: ct(lang, "tgAccessDenied"),
            show_alert: true,
          }).catch(() => {});
          return json({ ok: true });
        }

        const isApprove = data.startsWith("auth_ok:");
        const isDeny = data.startsWith("auth_no:");
        if (isApprove || isDeny) {
          const reqToken = data.split(":")[1] || "";
          const row = await env.DB.prepare(
            "SELECT token, ua, ip, status, expires_at FROM auth_requests WHERE token = ? LIMIT 1"
          ).bind(reqToken).first();

          const chatId = cq.message?.chat?.id;
          const msgId = cq.message?.message_id;

          if (!row || Number(row.expires_at) < nowSec || row.status !== "pending") {
            await tgCall(env, "answerCallbackQuery", {
              callback_query_id: cq.id,
              text: ct(lang, "tgExpiredAlert"),
            }).catch(() => {});
            if (chatId && msgId) {
              await tgCall(env, "editMessageText", {
                chat_id: chatId,
                message_id: msgId,
                text: ct(lang, "tgExpiredMsg"),
              }).catch(() => {});
            }
            return json({ ok: true });
          }

          const newStatus = isApprove ? "approved" : "denied";
          await env.DB.prepare("UPDATE auth_requests SET status = ? WHERE token = ?")
            .bind(newStatus, reqToken)
            .run();

          await tgCall(env, "answerCallbackQuery", {
            callback_query_id: cq.id,
            text: isApprove ? ct(lang, "tgApprovedToast") : ct(lang, "tgDeniedToast"),
          }).catch(() => {});

          if (chatId && msgId) {
            const label = isApprove
              ? ct(lang, "tgApprovedMsg", { device: row.ua || "—", ip: row.ip || "—" })
              : ct(lang, "tgDeniedMsg", { device: row.ua || "—", ip: row.ip || "—" });
            await tgCall(env, "editMessageText", {
              chat_id: chatId,
              message_id: msgId,
              text: label,
            }).catch(() => {});
          }
        }
        return json({ ok: true });
      }

      const grpMsg = update.message || update.edited_message;
      if (grpMsg && grpMsg.chat?.type === "private") {
        const fromId = String(grpMsg.from?.id || "");
        if (ownerId && fromId === ownerId) {
          await tgCall(env, "sendMessage", {
            chat_id: ownerId,
            text: ct(lang, "tgBotReady"),
          }).catch(() => {});
        }
      } else if (grpMsg) {
        await handleHeavyInboxMessage(env, grpMsg, ownerId);
      }
      return json({ ok: true });
    }

    if (method === "POST" && path === "/auth/logout") {
      return json({ ok: true }, 200, {
        "Set-Cookie": buildSessionCookie(request, "", 0),
      });
    }

    // 2) Проверка авторизации для всех остальных /api/*
    if (!(await isAuthorized(request, env))) {
      return errorJson(ct(getReqLang(request), "authRequired"), 401);
    }

    if (method === "GET" && path === "/auth/logs") {
      let rows = [];
      try {
        const { results } = await env.DB.prepare(
          `SELECT id, event, phone, ip, country, city, device, ua, created_at
           FROM auth_logs
           ORDER BY id DESC
           LIMIT 100`
        ).all();
        rows = results || [];
      } catch (e) {
        if (!isMissingTableError(e)) throw e;
        await ensureAuthLogsTable(env.DB);
      }
      return json({
        ok: true,
        logs: rows,
        session_ttl_days: Math.round(SESSION_TTL_SEC / 86400),
      });
    }

    if (method === "DELETE" && path === "/auth/logs") {
      try {
        await env.DB.prepare("DELETE FROM auth_logs").run();
      } catch (e) {
        if (!isMissingTableError(e)) throw e;
      }
      return json({ ok: true });
    }

    if (method === "POST" && path === "/auth/revoke-all") {
      const nowSec = Math.floor(Date.now() / 1000);
      const setRevoke = () => env.DB.prepare(
        `INSERT INTO cache_kv (k, v, updated_at) VALUES ('min_session_iat', ?, ?)
         ON CONFLICT(k) DO UPDATE SET v = excluded.v, updated_at = excluded.updated_at`
      ).bind(String(nowSec), nowSec).run();
      try {
        await setRevoke();
      } catch (e) {
        if (!isMissingTableError(e)) throw e;
        await ensureCacheTable(env.DB);
        await setRevoke();
      }
      await recordAuthLog(env.DB, request, { event: "revoke_all", phone: "Владелец" });
      return json({ ok: true, revoked_before: nowSec }, 200, {
        "Set-Cookie": buildSessionCookie(request, "", 0),
      });
    }

    // 3) Миниатюры из отдельной базы D1 (THUMBS_DB) строго после авторизации
    const thumbMatch = path.match(/^\/thumbs\/([^/]+)$/);
    if (method === "GET" && thumbMatch) {
      const rawKey = decodeURIComponent(thumbMatch[1]);
      let itemId = /^\d+$/.test(rawKey) ? Number(rawKey) : null;
      let fallbackRow = null;

      if (itemId === null) {
        fallbackRow = await env.DB.prepare(
          "SELECT id, thumb_file_id, bot_file_id, media_type, file_size FROM items WHERE thumb_path = ? LIMIT 1"
        )
          .bind(rawKey)
          .first();
        if (fallbackRow) itemId = Number(fallbackRow.id);
      }

      if (env.THUMBS_DB && itemId !== null) {
        const thumbRow = await env.THUMBS_DB
          .prepare("SELECT data FROM thumbs WHERE id = ? LIMIT 1")
          .bind(itemId)
          .first();
        if (thumbRow && thumbRow.data) {
          const bytes = thumbRow.data instanceof Uint8Array
            ? thumbRow.data
            : new Uint8Array(thumbRow.data);
          let contentType = "image/jpeg";
          if (bytes.length >= 12 && bytes[0] === 0x52 && bytes[1] === 0x49 && bytes[2] === 0x46 && bytes[3] === 0x46 && bytes[8] === 0x57 && bytes[9] === 0x45) {
            contentType = "image/webp";
          } else if (bytes.length >= 4 && bytes[0] === 0x89 && bytes[1] === 0x50 && bytes[2] === 0x4e && bytes[3] === 0x47) {
            contentType = "image/png";
          }
          return new Response(bytes, {
            status: 200,
            headers: {
              "Content-Type": contentType,
              "Cache-Control": "private, max-age=31536000, immutable",
            },
          });
        }
      }

      // Резервный фоллбэк (если запись добавлена без THUMBS_DB)
      if (!fallbackRow && itemId !== null) {
        fallbackRow = await env.DB.prepare(
          "SELECT id, thumb_file_id, bot_file_id, media_type, file_size FROM items WHERE id = ? LIMIT 1"
        )
          .bind(itemId)
          .first();
      }
      const fileId = fallbackRow?.thumb_file_id
        || (fallbackRow?.media_type === "photo" && Number(fallbackRow?.file_size || 0) <= 5 * 1024 * 1024 ? fallbackRow?.bot_file_id : null);
      if (!fileId) {
        return errorJson("Миниатюра не найдена", 404);
      }

      const tgResp = await fetchTelegramFile(env, fileId);
      const bodyBuf = await tgResp.arrayBuffer();
      return new Response(bodyBuf, {
        status: 200,
        headers: {
          "Content-Type": tgResp.headers.get("Content-Type") || "image/jpeg",
          "Cache-Control": "private, max-age=31536000, immutable",
        },
      });
    }

    // 4) Topics
    if (method === "GET" && path === "/topics") {
      const topics = await getCachedOrCompute(env.DB, "topics", 21600, async () => {
        const { results } = await env.DB.prepare(
          `SELECT
            t.topic_id,
            t.title,
            t.kind,
            t.year,
            t.month,
            COUNT(i.id) AS item_count,
            COALESCE(SUM(i.file_size), 0) AS total_size,
            (
              SELECT COALESCE(i2.thumb_path, CASE WHEN i2.thumb_file_id IS NOT NULL THEN CAST(i2.id AS TEXT) ELSE NULL END)
              FROM items i2
              WHERE i2.topic_id = t.topic_id
                AND i2.deleted_at IS NULL
                AND (i2.thumb_path IS NOT NULL OR i2.thumb_file_id IS NOT NULL)
              ORDER BY i2.taken_at DESC, i2.msg_id DESC
              LIMIT 1
            ) AS cover_thumb
          FROM topics t
          LEFT JOIN items i ON i.topic_id = t.topic_id AND i.deleted_at IS NULL
          WHERE t.kind NOT IN ('backup', 'thumbs')
          GROUP BY t.topic_id
          ORDER BY
            CASE WHEN t.kind = 'screenshots' THEN 0 ELSE 1 END,
            t.year DESC,
            t.month DESC,
            t.title ASC`
        ).all();
        return results || [];
      });
      return json(topics);
    }

    // 5) Years
    if (method === "GET" && path === "/years") {
      const years = await getCachedOrCompute(env.DB, "years", 21600, async () => {
        const { results } = await env.DB.prepare(
          `SELECT substr(taken_at, 1, 4) AS year, COUNT(*) AS count
           FROM items
           WHERE deleted_at IS NULL
             AND is_live_video = 0
           GROUP BY year
           ORDER BY year DESC`
        ).all();
        return (results || [])
          .filter((r) => /^\d{4}$/.test(String(r.year || "")))
          .map((r) => ({ year: Number(r.year), count: Number(r.count) }));
      });
      return json(years);
    }

    // 6) Memories ("В этот день в прошлые годы")
    if (method === "GET" && path === "/memories") {
      const now = new Date();
      const curYear = now.getUTCFullYear();
      const mm = String(now.getUTCMonth() + 1).padStart(2, "0");
      const dd = String(now.getUTCDate()).padStart(2, "0");
      const md = `${mm}-${dd}`;
      const isLeapYear = curYear % 4 === 0 && (curYear % 100 !== 0 || curYear % 400 === 0);
      const includeFeb29 = mm === "02" && dd === "28" && !isLeapYear;
      const curYearStart = `${curYear}-01-01`;
      const items = await getCachedOrCompute(env.DB, `memories:${curYear}-${md}`, 21600, async () => {
        const mdClause = includeFeb29 ? "i.month_day IN ('02-28', '02-29')" : "i.month_day = ?";
        const bindArgs = includeFeb29 ? [curYear, curYearStart] : [curYear, md, curYearStart];
        const { results } = await env.DB.prepare(
          `SELECT i.*, t.title AS topic_title, (? - CAST(substr(i.taken_at, 1, 4) AS INTEGER)) AS years_ago
           FROM items i
           LEFT JOIN topics t ON t.topic_id = i.topic_id
           WHERE i.deleted_at IS NULL
             AND i.is_live_video = 0
             AND i.is_screenshot = 0
             AND ${mdClause}
             AND i.taken_at < ?
           ORDER BY i.taken_at DESC
           LIMIT 200`
        ).bind(...bindArgs).all();
        return (results || []).map(normalizeItemRow);
      });
      return json({ items, count: items.length });
    }

    // 7) Places (карта)
    if (method === "GET" && path === "/places") {
      const items = await getCachedOrCompute(env.DB, "places_v2", 21600, async () => {
        const { results } = await env.DB.prepare(
          `SELECT i.id, i.msg_id, i.topic_id, i.filename, i.media_type, i.mime_type,
                  i.file_size, i.width, i.height, i.taken_at, i.is_screenshot, i.is_favorite,
                  i.tags, i.thumb_path, i.hd_thumb_path, i.duration, i.camera,
                  i.gps_lat, i.gps_lon, i.bot_file_id, i.thumb_file_id, i.live_video_id,
                  i.uploaded_at, t.title AS topic_title
           FROM items i
           LEFT JOIN topics t ON t.topic_id = i.topic_id
           WHERE i.deleted_at IS NULL
             AND i.is_live_video = 0
             AND i.gps_lat IS NOT NULL AND i.gps_lon IS NOT NULL
           ORDER BY i.taken_at DESC
           LIMIT 1000`
        ).all();
        return (results || []).map(normalizeItemRow);
      });
      return json({ items, count: items.length });
    }

    // 8) Albums CRUD
    if (method === "GET" && path === "/albums") {
      const albums = await getCachedOrCompute(env.DB, "albums_v2", 21600, async () => {
        const { results } = await env.DB.prepare(
          `SELECT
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
              SELECT COALESCE(i2.thumb_path, CASE WHEN i2.thumb_file_id IS NOT NULL THEN CAST(i2.id AS TEXT) ELSE NULL END)
              FROM album_items ai2
              JOIN items i2 ON i2.id = ai2.item_id
              WHERE ai2.album_id = a.id
                AND i2.deleted_at IS NULL
                AND (i2.thumb_path IS NOT NULL OR i2.thumb_file_id IS NOT NULL)
              ORDER BY i2.taken_at DESC
              LIMIT 1
            ) AS cover_thumb
          FROM albums a
          LEFT JOIN album_items ai ON ai.album_id = a.id
          LEFT JOIN items i ON i.id = ai.item_id AND i.deleted_at IS NULL
          GROUP BY a.id
          ORDER BY a.name ASC`
        ).all();
        return results || [];
      });
      return json(albums);
    }

    if (method === "POST" && path === "/albums") {
      const body = await request.json().catch(() => ({}));
      const name = String(body.name || "").trim();
      if (!name) return errorJson("Название альбома не может быть пустым", 400);
      await env.DB.prepare("INSERT OR IGNORE INTO albums (name) VALUES (?)").bind(name).run();
      const row = await env.DB.prepare("SELECT id, name FROM albums WHERE name = ?").bind(name).first();
      await invalidateCache(env.DB, ["albums_v2"]);
      return json(row);
    }

    const albumMatch = path.match(/^\/albums\/(\d+)$/);
    if (method === "DELETE" && albumMatch) {
      const aid = Number(albumMatch[1]);
      await env.DB.batch([
        env.DB.prepare("DELETE FROM album_items WHERE album_id = ?").bind(aid),
        env.DB.prepare("DELETE FROM albums WHERE id = ?").bind(aid),
      ]);
      await invalidateCache(env.DB, ["albums_v2"]);
      return json({ ok: true });
    }

    const albumItemsMatch = path.match(/^\/albums\/(\d+)\/items$/);
    if (method === "POST" && albumItemsMatch) {
      const aid = Number(albumItemsMatch[1]);
      const body = await request.json().catch(() => ({}));
      const ids = Array.isArray(body.ids) ? body.ids.map(Number).filter(Number.isFinite) : [];
      if (ids.length) {
        const stmts = ids.map((iid) =>
          env.DB.prepare("INSERT OR IGNORE INTO album_items (album_id, item_id) VALUES (?, ?)").bind(aid, iid)
        );
        await env.DB.batch(stmts);
        await invalidateCache(env.DB, ["albums_v2"]);
      }
      return json({ ok: true, added: ids.length });
    }

    const albumRemoveMatch = path.match(/^\/albums\/(\d+)\/items\/remove$/);
    if (method === "POST" && albumRemoveMatch) {
      const aid = Number(albumRemoveMatch[1]);
      const body = await request.json().catch(() => ({}));
      const ids = Array.isArray(body.ids) ? body.ids.map(Number).filter(Number.isFinite) : [];
      if (ids.length) {
        for (let i = 0; i < ids.length; i += 80) {
          const chunk = ids.slice(i, i + 80);
          const ph = chunk.map(() => "?").join(",");
          await env.DB.prepare(`DELETE FROM album_items WHERE album_id = ? AND item_id IN (${ph})`)
            .bind(aid, ...chunk)
            .run();
        }
        await invalidateCache(env.DB, ["albums_v2"]);
      }
      return json({ ok: true, removed: ids.length });
    }

    // 9) Items list
    if (method === "GET" && path === "/items") {
      const topicId = url.searchParams.get("topic_id");
      const albumId = url.searchParams.get("album_id");
      const year = url.searchParams.get("year");
      const view = url.searchParams.get("view") || "all";
      const search = (url.searchParams.get("search") || "").trim();
      const limit = Math.min(1000, Math.max(1, Number(url.searchParams.get("limit") || 240)));
      const offset = Math.max(0, Number(url.searchParams.get("offset") || 0));
      const beforeTakenAt = url.searchParams.get("before_taken_at");
      const beforeMsgIdRaw = url.searchParams.get("before_msg_id");
      const beforeMsgId = beforeMsgIdRaw !== null && beforeMsgIdRaw !== "" ? Number(beforeMsgIdRaw) : NaN;
      const useCursor = Boolean(beforeTakenAt && Number.isFinite(beforeMsgId));

      const clauses = ["i.deleted_at IS NULL"];
      const params = [];
      let joins = "LEFT JOIN topics t ON t.topic_id = i.topic_id";

      if (albumId) {
        joins += " INNER JOIN album_items ai ON ai.item_id = i.id";
        clauses.push("ai.album_id = ?");
        params.push(Number(albumId));
      }
      if (topicId) {
        clauses.push("i.topic_id = ?");
        params.push(Number(topicId));
      }

      let mediaType = null;
      if (view === "screenshots") {
        clauses.push("i.is_screenshot = 1");
      } else if (view === "favorites") {
        clauses.push("i.is_favorite = 1");
      } else if (view === "photos") {
        mediaType = "photo";
        clauses.push("i.media_type = 'photo'");
        clauses.push("i.is_screenshot = 0");
      } else if (view === "videos") {
        mediaType = "video";
        clauses.push("i.media_type = 'video'");
      }

      if (year && /^\d{4}$/.test(String(year))) {
        const yNum = Number(year);
        clauses.push("i.taken_at >= ? AND i.taken_at < ?");
        params.push(`${yNum}-01-01`, `${yNum + 1}-01-01`);
      } else if (year) {
        clauses.push("substr(i.taken_at, 1, 4) = ?");
        params.push(String(year));
      }
      if (mediaType !== "video") {
        clauses.push("i.is_live_video = 0");
      }
      if (search) {
        const sLow = search.toLowerCase().trim();
        const like = `%${search}%`;
        const extraOr = [];
        const extraParams = [];

        const monthAliases = [
          ["01", ["январ", "january", "jan"]],
          ["02", ["феврал", "february", "feb"]],
          ["03", ["март", "march", "mar"]],
          ["04", ["апрел", "april", "apr"]],
          ["05", ["мая", "май", "may"]],
          ["06", ["июн", "june", "jun"]],
          ["07", ["июл", "july", "jul"]],
          ["08", ["август", "august", "aug"]],
          ["09", ["сентябр", "september", "sep", "sept"]],
          ["10", ["октябр", "october", "oct"]],
          ["11", ["ноябр", "november", "nov"]],
          ["12", ["декабр", "december", "dec"]],
        ];
        const ymMatch = sLow.match(/\b(19\d{2}|20\d{2})\b/);
        for (const [mm, names] of monthAliases) {
          if (names.some((n) => sLow === n || sLow.startsWith(n + " ") || sLow.endsWith(" " + n) || (sLow.length >= 4 && sLow.includes(n)))) {
            if (ymMatch) {
              extraOr.push("substr(i.taken_at, 1, 7) = ?");
              extraParams.push(`${ymMatch[1]}-${mm}`);
            } else {
              extraOr.push("substr(i.taken_at, 6, 2) = ?");
              extraParams.push(mm);
            }
            break;
          }
        }
        if (["screenshot", "screenshots", "#screenshot", "скриншот", "скриншоты", "#скриншот", "снимок экрана"].some((k) => sLow.includes(k))) {
          extraOr.push("i.is_screenshot = 1");
        }

        const baseOr = "(i.filename LIKE ? OR i.tags LIKE ? OR t.title LIKE ? OR i.camera LIKE ? OR i.ocr_text LIKE ?" + (extraOr.length ? " OR " + extraOr.join(" OR ") : "") + ")";
        clauses.push(baseOr);
        params.push(like, like, like, like, like, ...extraParams);
      }

      const whereSql = clauses.length ? `WHERE ${clauses.join(" AND ")}` : "";
      let total = null;
      if (offset === 0 && !useCursor) {
        if (!albumId && !topicId && !year && !search) {
          const st = await getStats(env.DB);
          if (view === "all") total = st.total_items;
          else if (view === "photos") total = st.total_non_screenshot_photos;
          else if (view === "videos") total = st.total_all_videos;
          else if (view === "screenshots") total = st.total_screenshots;
          else if (view === "favorites") total = st.total_favorites;
        }
        if (total === null) {
          const countRow = await env.DB
            .prepare(`SELECT COUNT(*) AS cnt FROM items i ${joins} ${whereSql}`)
            .bind(...params)
            .first();
          total = Number(countRow?.cnt || 0);
        }
      }

      const pageClauses = [...clauses];
      const pageParams = [...params];
      if (useCursor) {
        pageClauses.push("(i.taken_at, i.msg_id) < (?, ?)");
        pageParams.push(beforeTakenAt, beforeMsgId);
      }
      const pageWhereSql = pageClauses.length ? `WHERE ${pageClauses.join(" AND ")}` : "";
      const limitSql = useCursor ? "LIMIT ?" : "LIMIT ? OFFSET ?";
      const limitParams = useCursor ? [limit + 1] : [limit + 1, offset];

      const { results } = await env.DB
        .prepare(
          `SELECT i.*, t.title AS topic_title
           FROM items i
           ${joins}
           ${pageWhereSql}
           ORDER BY i.taken_at DESC, i.msg_id DESC
           ${limitSql}`
        )
        .bind(...pageParams, ...limitParams)
        .all();

      const rawRows = results || [];
      const hasMore = rawRows.length > limit;
      const items = (hasMore ? rawRows.slice(0, limit) : rawRows).map(normalizeItemRow);
      return json({
        items,
        count: items.length,
        total: total !== null ? total : (useCursor ? null : offset + items.length + (hasMore ? 1 : 0)),
        has_more: hasMore,
      });
    }

    // 10) Stream / Download original from Telegram
    const streamMatch = path.match(/^\/items\/(\d+)\/(stream|download)$/);
    if (method === "GET" && streamMatch) {
      const itemId = Number(streamMatch[1]);
      const action = streamMatch[2];
      const item = await env.DB
        .prepare("SELECT id, msg_id, topic_id, filename, mime_type, file_size, taken_at, bot_file_id FROM items WHERE id = ?")
        .bind(itemId)
        .first();
      if (!item) return errorJson("Файл не найден", 404);
      const tgUrl = buildTelegramMessageUrl(env.CHAT_ID, item.topic_id, item.msg_id);
      if (Number(item.file_size || 0) > MAX_BOT_DOWNLOAD_BYTES) {
        return json({
          detail: "Файл больше 20 МБ — лимит скачивания Telegram Bot API. Откройте оригинал напрямую в Telegram.",
          telegram_url: tgUrl,
          too_big: true,
        }, 400);
      }
      if (!item.bot_file_id && item.msg_id) {
        item.bot_file_id = await recoverBotFileId(env, item);
      }
      if (!item.bot_file_id) {
        return json({
          detail: "Не удалось получить файл через бота — откройте оригинал напрямую в Telegram.",
          telegram_url: tgUrl,
          too_big: true,
        }, 400);
      }
      let tgResp;
      try {
        const rangeHeader = action === "stream" ? request.headers.get("Range") : null;
        tgResp = await fetchTelegramFile(env, item.bot_file_id, rangeHeader);
      } catch (e) {
        const msg = String(e.message || e);
        if (msg.toLowerCase().includes("too big")) {
          return json({
            detail: "Файл больше 20 МБ — лимит скачивания Telegram Bot API. Откройте оригинал напрямую в Telegram.",
            telegram_url: tgUrl,
            too_big: true,
          }, 400);
        }
        return errorJson(msg, 502);
      }

      const headers = new Headers();
      const contentType = item.mime_type || tgResp.headers.get("Content-Type") || "application/octet-stream";
      headers.set("Content-Type", contentType);
      if (action === "stream" && !tgResp.headers.get("Content-Range") && contentType.startsWith("image/")) {
        headers.set("Cache-Control", "private, max-age=86400");
      }
      if (action === "download") {
        headers.set("Content-Disposition", `attachment; filename*=UTF-8''${encodeURIComponent(item.filename)}`);
        const { httpDate } = parseTakenAtZipParts(item.taken_at);
        if (httpDate) headers.set("Last-Modified", httpDate);
      }
      for (const h of ["Content-Length", "Content-Range", "Accept-Ranges"]) {
        const val = tgResp.headers.get(h);
        if (val) headers.set(h, val);
      }
      return new Response(tgResp.body, { status: tgResp.status, headers });
    }

    // 11) Favorite & Tags
    const favMatch = path.match(/^\/items\/(\d+)\/favorite$/);
    if (method === "POST" && favMatch) {
      const itemId = Number(favMatch[1]);
      const row = await env.DB.prepare("SELECT is_favorite FROM items WHERE id = ?").bind(itemId).first();
      if (!row) return errorJson("Файл не найден", 404);
      const newVal = row.is_favorite ? 0 : 1;
      await env.DB.prepare("UPDATE items SET is_favorite = ? WHERE id = ?").bind(newVal, itemId).run();
      await invalidateCache(env.DB, ["stats"]);
      return json({ ok: true, is_favorite: Boolean(newVal) });
    }

    const tagsMatch = path.match(/^\/items\/(\d+)\/tags$/);
    if (method === "PATCH" && tagsMatch) {
      const itemId = Number(tagsMatch[1]);
      const body = await request.json().catch(() => ({}));
      const cleaned = sanitizeTags(body.tags);
      await env.DB.prepare("UPDATE items SET tags = ? WHERE id = ?").bind(cleaned, itemId).run();
      return json({ ok: true, tags: cleaned });
    }

    if (method === "POST" && path === "/items/batch-tag") {
      const body = await request.json().catch(() => ({}));
      const ids = Array.isArray(body.ids) ? body.ids.map(Number).filter(Number.isFinite) : [];
      const newTags = sanitizeTags(body.tag).split(" ").filter(Boolean);
      if (!ids.length || !newTags.length) return json({ ok: true, updated: 0 });

      const rows = [];
      for (let i = 0; i < ids.length; i += 80) {
        const chunk = ids.slice(i, i + 80);
        const ph = chunk.map(() => "?").join(",");
        const { results } = await env.DB.prepare(`SELECT id, tags FROM items WHERE id IN (${ph})`).bind(...chunk).all();
        rows.push(...(results || []));
      }

      const updates = [];
      for (const row of rows) {
        const existing = String(row.tags || "").split(/\s+/).filter(Boolean);
        for (const nt of newTags) {
          if (!existing.includes(nt)) existing.push(nt);
        }
        updates.push(env.DB.prepare("UPDATE items SET tags = ? WHERE id = ?").bind(existing.join(" "), Number(row.id)));
      }
      for (let i = 0; i < updates.length; i += 80) {
        await env.DB.batch(updates.slice(i, i + 80));
      }
      return json({ ok: true, updated: updates.length });
    }

    // 12) Trash (24h "Недавно удалённые") & Soft Delete
    if (method === "GET" && path === "/trash") {
      const { results } = await env.DB.prepare(
        `SELECT i.*, t.title AS topic_title
         FROM items i
         LEFT JOIN topics t ON t.topic_id = i.topic_id
         WHERE i.deleted_at IS NOT NULL
           AND i.is_live_video = 0
         ORDER BY i.deleted_at DESC, i.id DESC`
      ).all();
      const nowMs = Date.now();
      let hasExpired = false;
      const items = (results || []).map((raw) => {
        const d = normalizeItemRow(raw);
        let hoursLeft = TRASH_RETENTION_HOURS;
        try {
          const delStr = String(d.deleted_at || "").slice(0, 19);
          const delMs = Date.parse(delStr.includes("T") ? `${delStr}Z` : `${delStr.replace(" ", "T")}Z`);
          if (Number.isFinite(delMs)) {
            const elapsedH = (nowMs - delMs) / 3600000;
            hoursLeft = Math.max(0, Math.round((TRASH_RETENTION_HOURS - elapsedH) * 10) / 10);
          }
        } catch (_) {}
        if (hoursLeft <= 0) hasExpired = true;
        return { ...d, hours_left: hoursLeft };
      });
      if (hasExpired && typeof context.waitUntil === "function") {
        context.waitUntil(purgeTrashItemsCloud(env, null, TRASH_RETENTION_HOURS).catch(() => {}));
      }
      return json({ items, count: items.length, retention_hours: TRASH_RETENTION_HOURS });
    }

    if (method === "POST" && path === "/trash/restore") {
      const body = await request.json().catch(() => ({}));
      const rawIds = Array.isArray(body.ids) ? body.ids.map(Number).filter(Number.isFinite) : null;
      let restored = 0;
      if (rawIds === null) {
        const res = await env.DB.prepare("UPDATE items SET deleted_at = NULL WHERE deleted_at IS NOT NULL").run();
        restored = Number(res?.meta?.changes || 0);
      } else if (rawIds.length) {
        const expanded = await expandWithLiveCompanions(env.DB, rawIds);
        for (let i = 0; i < expanded.length; i += 80) {
          const chunk = expanded.slice(i, i + 80);
          const ph = chunk.map(() => "?").join(",");
          const res = await env.DB
            .prepare(`UPDATE items SET deleted_at = NULL WHERE id IN (${ph}) AND deleted_at IS NOT NULL`)
            .bind(...chunk)
            .run();
          restored += Number(res?.meta?.changes || 0);
        }
      }
      await invalidateCache(env.DB);
      return json({ ok: true, restored });
    }

    if (method === "POST" && path === "/trash/purge") {
      const body = await request.json().catch(() => ({}));
      const rawIds = Array.isArray(body.ids) ? body.ids.map(Number).filter(Number.isFinite) : null;
      const res = await purgeTrashItemsCloud(env, rawIds);
      return json(res);
    }

    const delItemMatch = path.match(/^\/items\/(\d+)$/);
    if (method === "DELETE" && delItemMatch) {
      const itemId = Number(delItemMatch[1]);
      const expanded = await expandWithLiveCompanions(env.DB, [itemId]);
      const nowIso = new Date().toISOString().slice(0, 19);
      if (expanded.length) {
        const ph = expanded.map(() => "?").join(",");
        await env.DB
          .prepare(`UPDATE items SET deleted_at = ? WHERE id IN (${ph}) AND deleted_at IS NULL`)
          .bind(nowIso, ...expanded)
          .run();
      }
      await invalidateCache(env.DB);
      return json({ ok: true, trashed: expanded.length });
    }

    if (method === "POST" && path === "/items/batch-delete") {
      const body = await request.json().catch(() => ({}));
      const ids = Array.isArray(body.ids) ? body.ids.map(Number).filter(Number.isFinite) : [];
      if (!ids.length) return json({ ok: true, deleted: 0, trashed: 0 });

      const expanded = await expandWithLiveCompanions(env.DB, ids);
      const nowIso = new Date().toISOString().slice(0, 19);
      for (let i = 0; i < expanded.length; i += 80) {
        const chunk = expanded.slice(i, i + 80);
        const ph = chunk.map(() => "?").join(",");
        await env.DB
          .prepare(`UPDATE items SET deleted_at = ? WHERE id IN (${ph}) AND deleted_at IS NULL`)
          .bind(nowIso, ...chunk)
          .run();
      }
      await invalidateCache(env.DB);
      return json({ ok: true, deleted: expanded.length, trashed: expanded.length });
    }

    // 13a) Batch metadata lookup for client-side parallel ZIP builder (any batch size, chunked by 80)
    if (method === "POST" && path === "/items/batch-meta") {
      const body = await request.json().catch(() => ({}));
      const rawIds = Array.isArray(body.ids) ? body.ids.map(Number).filter((n) => Number.isFinite(n) && n > 0) : [];
      const seen = new Set();
      const orderedIds = [];
      for (const id of rawIds) {
        if (!seen.has(id)) {
          seen.add(id);
          orderedIds.push(id);
        }
      }
      if (!orderedIds.length) return json({ items: [] });

      const byId = new Map();
      for (let i = 0; i < orderedIds.length; i += 80) {
        const chunk = orderedIds.slice(i, i + 80);
        const ph = chunk.map(() => "?").join(",");
        const { results } = await env.DB
          .prepare(`SELECT id, msg_id, topic_id, filename, file_size, taken_at, bot_file_id FROM items WHERE id IN (${ph}) AND deleted_at IS NULL`)
          .bind(...chunk)
          .all();
        for (const row of results || []) {
          byId.set(Number(row.id), row);
        }
      }
      const items = orderedIds.map((id) => byId.get(id)).filter(Boolean);
      return json({ items });
    }

    // 13b) Batch ZIP (Store до ~25 МБ, чтобы не упереться в лимит 128 МБ RAM Worker)
    if (method === "POST" && path === "/items/batch-zip") {
      const body = await request.json().catch(() => ({}));
      const ids = Array.isArray(body.ids) ? body.ids.map(Number).filter(Number.isFinite) : [];
      if (!ids.length) return errorJson("Не выбраны файлы", 400);
      const ph = ids.slice(0, 60).map(() => "?").join(",");
      const { results } = await env.DB
        .prepare(`SELECT id, msg_id, topic_id, filename, file_size, taken_at, bot_file_id FROM items WHERE id IN (${ph}) AND deleted_at IS NULL`)
        .bind(...ids.slice(0, 60))
        .all();
      const items = results || [];
      if (!items.length) return errorJson("Не выбраны файлы", 400);

      const eligible = [];
      const skippedLarge = [];
      for (const it of items) {
        if (!it.bot_file_id && it.msg_id && Number(it.file_size || 0) <= MAX_BOT_DOWNLOAD_BYTES) {
          it.bot_file_id = await recoverBotFileId(env, it);
        }
        if (!it.bot_file_id || Number(it.file_size || 0) > MAX_BOT_DOWNLOAD_BYTES) {
          skippedLarge.push(it.filename);
        } else {
          eligible.push(it);
        }
      }
      if (!eligible.length) {
        const firstUrl = buildTelegramMessageUrl(env.CHAT_ID, items[0].topic_id, items[0].msg_id);
        return json({
          detail: "Все выбранные файлы больше 20 МБ — их можно скачать напрямую из Telegram.",
          skipped_large: skippedLarge,
          telegram_url: firstUrl,
        }, 413);
      }

      const estSize = eligible.reduce((s, it) => s + Number(it.file_size || 0), 0);
      if (estSize > 25 * 1024 * 1024) {
        return errorJson("Общий размер выбранных файлов больше 25 МБ — для облачного ZIP выберите меньше файлов или нажмите «Скачать».", 400);
      }

      const usedNames = new Set();
      const plan = eligible.map((it) => {
        let name = it.filename;
        if (usedNames.has(name)) {
          const dot = name.lastIndexOf(".");
          name = dot > 0 ? `${name.slice(0, dot)}_${it.id}${name.slice(dot)}` : `${name}_${it.id}`;
        }
        usedNames.add(name);
        return { it, name };
      });

      const entries = new Array(plan.length);
      let cursor = 0;
      const workerCount = Math.min(4, plan.length);
      const workers = Array.from({ length: workerCount }, async () => {
        while (true) {
          const idx = cursor++;
          if (idx >= plan.length) return;
          const { it, name } = plan[idx];
          try {
            const tgResp = await fetchTelegramFile(env, it.bot_file_id);
            const data = new Uint8Array(await tgResp.arrayBuffer());
            entries[idx] = { name, data, taken_at: it.taken_at };
          } catch (dlErr) {
            const msg = String(dlErr?.message || dlErr || "");
            if (msg.toLowerCase().includes("too big")) {
              skippedLarge.push(it.filename);
              entries[idx] = null;
            } else {
              throw new Error(`Не удалось скачать ${it.filename}: ${msg}`);
            }
          }
        }
      });
      try {
        await Promise.all(workers);
      } catch (e) {
        return errorJson(String(e?.message || "Не удалось скачать файлы для архива"), 502);
      }
      const packed = entries.filter(Boolean);
      if (!packed.length) return errorJson("Не удалось скачать файлы для архива", 400);
      const zipBytes = buildZipStore(packed);
      const zipHeaders = {
        "Content-Type": "application/zip",
        "Content-Disposition": "attachment; filename=tg_smartcloud.zip",
        "X-Skipped-Large-Count": String(skippedLarge.length),
      };
      return new Response(zipBytes, { status: 200, headers: zipHeaders });
    }

    // 14) Similar / Duplicates по dhash в D1 (с кэшированием в cache_kv)
    if (method === "GET" && path === "/similar") {
      const mode = url.searchParams.get("mode") || "normal";
      const includeScr = url.searchParams.get("include_screenshots") === "true";
      const cacheKey = `similar_v2:${mode}:${includeScr ? 1 : 0}`;
      const simRes = await getCachedOrCompute(env.DB, cacheKey, 21600, async () => {
        const presets = {
          strict: { maxHamming: 4, windowSec: 900 },
          normal: { maxHamming: 7, windowSec: 900 },
          wide: { maxHamming: 10, windowSec: 1800 },
        };
        const preset = presets[mode] || presets.normal;
        const scrSql = includeScr ? "" : "AND i.is_screenshot = 0";
        const { results } = await env.DB.prepare(
          `SELECT i.id, i.msg_id, i.topic_id, i.filename, i.media_type, i.mime_type,
                  i.file_size, i.width, i.height, i.taken_at, i.is_screenshot, i.is_favorite,
                  i.tags, i.thumb_path, i.hd_thumb_path, i.duration, i.camera,
                  i.gps_lat, i.gps_lon, i.bot_file_id, i.thumb_file_id, i.dhash,
                  i.live_video_id, i.uploaded_at, t.title AS topic_title
           FROM items i
           LEFT JOIN topics t ON t.topic_id = i.topic_id
           WHERE i.deleted_at IS NULL
             AND i.is_live_video = 0
             AND i.media_type = 'photo' AND i.dhash IS NOT NULL ${scrSql}
             AND NOT EXISTS (SELECT 1 FROM similar_ignored si WHERE si.item_id = i.id)
           ORDER BY i.taken_at DESC
           LIMIT 3000`
        ).all();

        const items = (results || []).map(normalizeItemRow);
        const tsList = items.map((it) => {
          const t = Date.parse(String(it.taken_at || "").slice(0, 19));
          return Number.isFinite(t) ? t / 1000 : null;
        });
        const visited = new Set();
        const groups = [];
        let hasMore = false;

        for (let i = 0; i < items.length; i++) {
          const base = items[i];
          if (visited.has(base.id)) continue;
          const group = [base];
          const baseTs = tsList[i];
          for (let j = i + 1; j < Math.min(items.length, i + 21); j++) {
            const cand = items[j];
            if (visited.has(cand.id)) continue;
            const dist = hammingHex64(base.dhash, cand.dhash);
            if (dist > preset.maxHamming) continue;
            const candTs = tsList[j];
            if (dist > 1 && baseTs !== null && candTs !== null && Math.abs(baseTs - candTs) > preset.windowSec) {
              continue;
            }
            group.push(cand);
          }
          if (group.length > 1) {
            for (const g of group) visited.add(g.id);
            group.sort((a, b) => Number(b.file_size || 0) - Number(a.file_size || 0));
            groups.push({ count: group.length, date: group[0].taken_at, items: group });
            if (groups.length >= 80) {
              hasMore = true;
              break;
            }
          }
        }
        return { groups, has_more: hasMore };
      });
      return json(simRes);
    }

    if (method === "POST" && path === "/similar/ignore") {
      const body = await request.json().catch(() => ({}));
      const ids = Array.isArray(body.ids) ? body.ids.map(Number).filter(Number.isFinite) : [];
      if (ids.length) {
        const stmts = ids.map((iid) =>
          env.DB.prepare("INSERT OR IGNORE INTO similar_ignored (item_id) VALUES (?)").bind(iid)
        );
        await env.DB.batch(stmts);
        await invalidateCache(env.DB, [
          "similar_v2:strict:0", "similar_v2:strict:1",
          "similar_v2:normal:0", "similar_v2:normal:1",
          "similar_v2:wide:0", "similar_v2:wide:1",
        ]);
      }
      return json({ ok: true, ignored: ids.length });
    }

    // 15) Прямая загрузка файлов из облачного браузера / iPhone в Telegram + D1
    if (method === "POST" && path === "/upload/files") {
      const form = await request.formData();
      const files = form.getAll("files");
      const thumbBlobs = form.getAll("thumb");
      const rawTags = String(form.get("tags") || "");
      const forceScr = form.get("force_screenshot") === "true";
      const widthVal = Number(form.get("width")) || null;
      const heightVal = Number(form.get("height")) || null;
      const clientTs = Number(form.get("last_modified")) || 0;

      const results = [];
      for (let fileIdx = 0; fileIdx < files.length; fileIdx++) {
        const f = files[fileIdx];
        const thumbBlob = thumbBlobs[fileIdx] || (files.length === 1 ? thumbBlobs[0] : null);
        if (!f || typeof f === "string") continue;
        const filename = f.name || "upload.bin";
        if (f.size === 0) {
          results.push({ status: "error", filename, error: ct(getReqLang(request), "fileEmpty") });
          continue;
        }
        if (f.size > MAX_BOT_UPLOAD_BYTES) {
          results.push({ status: "error", filename, error: ct(getReqLang(request), "fileTooBig") });
          continue;
        }

        const ext = filename.includes(".") ? filename.slice(filename.lastIndexOf(".")).toLowerCase() : "";
        const isVideo = [".mov", ".mp4", ".m4v", ".avi", ".mkv", ".webm", ".3gp"].includes(ext)
          || String(f.type || "").startsWith("video/");
        const mediaType = isVideo ? "video" : "photo";
        const isScreenshot = forceScr || filename.toLowerCase().startsWith("screenshot") || ext === ".png";
        const takenDate = clientTs > 0 ? new Date(clientTs) : new Date();
        const takenIso = takenDate.toISOString().slice(0, 19);

        // Проверка дубликатов по имени + размеру
        const dup = await env.DB
          .prepare("SELECT 1 FROM items WHERE filename = ? AND file_size = ? AND deleted_at IS NULL LIMIT 1")
          .bind(filename, f.size)
          .first();
        if (dup) {
          results.push({ status: "skipped", reason: "duplicate", filename });
          continue;
        }

        const topicTitle = isScreenshot ? SCREENSHOTS_TOPIC_TITLE : formatMonthTopicTitle(takenDate);
        const topicId = isScreenshot
          ? await getOrCreateTopic(env, SCREENSHOTS_TOPIC_TITLE, "screenshots")
          : await getOrCreateTopic(env, topicTitle, "month", takenDate.getUTCFullYear(), takenDate.getUTCMonth() + 1);

        let tags = sanitizeTags(rawTags);
        if (isScreenshot && !tags.includes("#скриншот")) {
          tags = [tags, "#скриншот"].filter(Boolean).join(" ");
        }

        const caption = `📅 ${takenIso.replace("T", " ").slice(0, 16)} | ${filename}${tags ? `\n${tags}` : ""}`;
        const tgFd = new FormData();
        tgFd.append("chat_id", String(env.CHAT_ID));
        tgFd.append("caption", caption.slice(0, 1020));
        if (topicId > 0) tgFd.append("message_thread_id", String(topicId));
        tgFd.append("document", f, filename);
        if (thumbBlob && typeof thumbBlob !== "string") {
          tgFd.append("thumbnail", thumbBlob, "thumb.jpg");
        }

        try {
          const msg = await tgCall(env, "sendDocument", null, tgFd);
          const doc = msg.document || {};
          const botFileId = doc.file_id || null;
          const thumbFileId = (doc.thumbnail || doc.thumb || {}).file_id || null;

          const uploadMonthDay = takenIso.length >= 10 ? takenIso.slice(5, 10) : null;
          await env.DB.prepare(
            `INSERT INTO items (
              msg_id, topic_id, filename, media_type, mime_type, file_size,
              width, height, taken_at, month_day, is_live_video, is_screenshot, is_favorite, tags,
              bot_file_id, thumb_file_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 0, ?, ?, ?)`
          ).bind(
            Number(msg.message_id),
            topicId,
            filename,
            mediaType,
            f.type || "application/octet-stream",
            f.size,
            widthVal,
            heightVal,
            takenIso,
            uploadMonthDay,
            isScreenshot ? 1 : 0,
            tags,
            botFileId,
            thumbFileId,
          ).run();

          const inserted = await env.DB.prepare("SELECT id FROM items WHERE msg_id = ?").bind(Number(msg.message_id)).first();
          if (env.THUMBS_DB && inserted?.id && thumbBlob && typeof thumbBlob !== "string") {
            const thumbBytes = new Uint8Array(await thumbBlob.arrayBuffer());
            await env.THUMBS_DB.prepare("INSERT OR REPLACE INTO thumbs (id, data) VALUES (?, ?)")
              .bind(Number(inserted.id), thumbBytes)
              .run();
            await env.DB.prepare("UPDATE items SET thumb_path = ? WHERE id = ?")
              .bind(String(inserted.id), Number(inserted.id))
              .run();
          }
          results.push({ status: "uploaded", item_id: inserted?.id, msg_id: msg.message_id, topic_title: topicTitle, filename });
        } catch (e) {
          results.push({ status: "error", filename, error: String(e.message || e) });
        }
      }
      await pairLivePhotos(env.DB);
      await invalidateCache(env.DB);
      return json({ ok: true, results });
    }

    // 16) Sync (Live Photos + очистка пустых папок)
    if (method === "POST" && path === "/sync") {
      const paired = await pairLivePhotos(env.DB);
      const cleaned = await cleanupEmptyMonthTopics(env);
      await invalidateCache(env.DB);
      return json({ ok: true, paired, cleaned });
    }

    return errorJson("Метод не поддерживается в облачном режиме", 404);
  } catch (e) {
    const raw = String(e?.message || e || "Внутренняя ошибка сервера");
    if (raw.includes("daily row read limit") || raw.includes("7500")) {
      return errorJson("Достигнут суточный лимит чтений бесплатной базы Cloudflare D1. Доступ автоматически восстановится в 02:00 ночи (00:00 UTC).", 429);
    }
    return errorJson(raw, 500);
  }
}
