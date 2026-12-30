// Cloudflare phone authentication + owner info card helpers (loaded after app.js).
const CLOUD_COUNTRY_DEFS = [
  ["RU", "7"], ["KZ", "7"], ["BY", "375"], ["UA", "380"], ["UZ", "998"],
  ["KG", "996"], ["TJ", "992"], ["AM", "374"], ["AZ", "994"], ["GE", "995"],
  ["MD", "373"], ["US", "1"], ["CA", "1"], ["GB", "44"], ["DE", "49"],
  ["FR", "33"], ["ES", "34"], ["IT", "39"], ["PT", "351"], ["NL", "31"],
  ["BE", "32"], ["CH", "41"], ["AT", "43"], ["PL", "48"], ["CZ", "420"],
  ["SK", "421"], ["HU", "36"], ["RO", "40"], ["BG", "359"], ["GR", "30"],
  ["TR", "90"], ["IL", "972"], ["AE", "971"], ["TH", "66"], ["VN", "84"],
  ["ID", "62"], ["JP", "81"], ["KR", "82"], ["CN", "86"], ["IN", "91"],
  ["AU", "61"], ["NZ", "64"], ["BR", "55"], ["MX", "52"],
];

let _cloudPollTimer = null;
let _cloudPendingToken = "";

function _getCountryDisplayName(isoCode, lang) {
  try {
    if (typeof Intl !== "undefined" && typeof Intl.DisplayNames === "function") {
      const dn = new Intl.DisplayNames([lang === "en" ? "en" : "ru"], { type: "region" });
      const label = dn.of(isoCode);
      if (label) return label;
    }
  } catch (_) {}
  return isoCode;
}

function populateCloudCountrySelect() {
  const sel = $("cloudCountrySelect");
  const dialInput = $("cloudDialInput");
  if (!sel) return;
  const lang = getUiLang();
  const prevVal = sel.value || (lang === "en" ? "US|1" : "RU|7");
  sel.innerHTML = "";
  const phOpt = document.createElement("option");
  phOpt.value = "";
  phOpt.textContent = t("cloud.countryPh");
  sel.appendChild(phOpt);
  for (const [iso, dial] of CLOUD_COUNTRY_DEFS) {
    const opt = document.createElement("option");
    opt.value = `${iso}|${dial}`;
    opt.textContent = `${_getCountryDisplayName(iso, lang)} (+${dial})`;
    sel.appendChild(opt);
  }
  const hasPrev = Array.from(sel.options).some((o) => o.value === prevVal);
  sel.value = hasPrev ? prevVal : (lang === "en" ? "US|1" : "RU|7");
  if (dialInput && !dialInput.value.trim()) {
    const parts = (sel.value || "").split("|");
    dialInput.value = parts[1] || (lang === "en" ? "1" : "7");
  }
}

function syncCloudCountryByDial(dialDigits) {
  const sel = $("cloudCountrySelect");
  if (!sel) return;
  const match = CLOUD_COUNTRY_DEFS.find(([, d]) => d === dialDigits);
  sel.value = match ? `${match[0]}|${match[1]}` : "";
}

function stopCloudAuthPoll() {
  if (_cloudPollTimer) {
    clearInterval(_cloudPollTimer);
    _cloudPollTimer = null;
  }
}

async function cancelCloudLogin() {
  stopCloudAuthPoll();
  const tok = _cloudPendingToken;
  _cloudPendingToken = "";
  if (tok) {
    api("/api/auth/cancel", {
      method: "POST",
      body: JSON.stringify({ token: tok }),
    }).catch(() => {});
  }
  if ($("authTgWaitBox")) $("authTgWaitBox").classList.add("hidden");
  if ($("authCloudForm")) $("authCloudForm").classList.remove("hidden");
  if ($("cloudLoginBtn")) $("cloudLoginBtn").disabled = false;
}

async function submitCloudLogin() {
  const errEl = $("authError");
  const btn = $("cloudLoginBtn");
  const dialRaw = String($("cloudDialInput")?.value || "").replace(/\D/g, "");
  const phoneRaw = String($("cloudPhoneInput")?.value || "").replace(/\D/g, "");
  const fullPhone = `+${dialRaw}${phoneRaw}`;
  if (errEl) errEl.classList.add("hidden");
  if (fullPhone.length < 8) {
    if (errEl) {
      errEl.textContent = t("cloud.phoneShort");
      errEl.classList.remove("hidden");
    }
    return;
  }
  if (btn) btn.disabled = true;
  try {
    const res = await api("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ phone: fullPhone }),
    });
    const pendingToken = String((res && (res.token || res.request_token)) || "");
    const isPending = Boolean(res && pendingToken && (res.status === "pending" || res.pending_tg));
    if (isPending) {
      _cloudPendingToken = pendingToken;
      if ($("authCloudForm")) $("authCloudForm").classList.add("hidden");
      if ($("authTgWaitBox")) $("authTgWaitBox").classList.remove("hidden");
      if ($("authTgWaitText")) $("authTgWaitText").innerHTML = t("cloud.waitDesc");
      stopCloudAuthPoll();
      _cloudPollTimer = setInterval(async () => {
        if (!_cloudPendingToken) { stopCloudAuthPoll(); return; }
        try {
          const poll = await api("/api/auth/poll", {
            method: "POST",
            body: JSON.stringify({ token: _cloudPendingToken }),
          });
          if (poll.status === "approved") {
            stopCloudAuthPoll();
            _cloudPendingToken = "";
            window.location.reload();
            return;
          } else if (poll.status === "denied") {
            stopCloudAuthPoll();
            _cloudPendingToken = "";
            if ($("authTgWaitBox")) $("authTgWaitBox").classList.add("hidden");
            if ($("authCloudForm")) $("authCloudForm").classList.remove("hidden");
            if (btn) btn.disabled = false;
            if (errEl) { errEl.textContent = t("cloud.deniedErr"); errEl.classList.remove("hidden"); }
          } else if (poll.status === "expired") {
            stopCloudAuthPoll();
            _cloudPendingToken = "";
            if ($("authTgWaitBox")) $("authTgWaitBox").classList.add("hidden");
            if ($("authCloudForm")) $("authCloudForm").classList.remove("hidden");
            if (btn) btn.disabled = false;
            if (errEl) { errEl.textContent = t("cloud.expiredErr"); errEl.classList.remove("hidden"); }
          }
        } catch (_) {}
      }, 1500);
    }
  } catch (e) {
    if (btn) btn.disabled = false;
    if (errEl) {
      errEl.textContent = (e && e.message) || t("cloud.loginErr");
      errEl.classList.remove("hidden");
    }
  }
}

async function copyCloudInput(inputEl) {
  const val = String(inputEl?.value || "");
  if (!val) { showToast(t("cf.emptyVal")); return; }
  try {
    await navigator.clipboard.writeText(val);
    showToast(t("cloud.copied"));
  } catch (_) {
    try {
      inputEl.select();
      document.execCommand("copy");
      showToast(t("cloud.copied"));
    } catch (__) {
      showToast(t("cf.copyErr"));
    }
  }
}

async function loadCloudInfoCard(fallbackUrl) {
  const card = $("cloudSyncCard");
  if (!card) return;
  card.classList.remove("hidden");
  const urlInput = $("cloudSiteUrlInput");
  const tokenInput = $("cloudSyncTokenInput");
  const whEl = $("cloudWebhookStatus");
  if (urlInput) urlInput.value = fallbackUrl || window.location.origin;
  try {
    const data = await api("/api/cloud/info");
    if (urlInput && data.url) urlInput.value = data.url;
    if (tokenInput) tokenInput.value = data.sync_token || "";
    if (whEl) {
      whEl.textContent = data.webhook_ok
        ? t("cloud.webhookOk")
        : (data.webhook_error ? `${t("cloud.webhookErr")} (${data.webhook_error})` : t("cloud.webhookErr"));
    }
  } catch (e) {
    if (whEl) whEl.textContent = (e && e.message) || t("cloud.webhookErr");
  }

  const copyWithFeedback = (inp, pill, label) => {
    if (!inp) return;
    if (typeof copyFieldText === "function") {
      copyFieldText(inp.value, pill, label);
    } else {
      copyCloudInput(inp);
    }
  };
  if ($("copyCloudUrlBtn")) $("copyCloudUrlBtn").onclick = () => copyWithFeedback(urlInput, $("cloudUrlPill"), $("copyCloudUrlLabel"));
  if (urlInput) urlInput.onclick = () => copyWithFeedback(urlInput, $("cloudUrlPill"), $("copyCloudUrlLabel"));
  if ($("copyCloudTokenBtn")) $("copyCloudTokenBtn").onclick = () => copyWithFeedback(tokenInput, $("cloudTokenPill"), $("copyCloudTokenLabel"));
  if (tokenInput) tokenInput.onclick = () => copyWithFeedback(tokenInput, $("cloudTokenPill"), $("copyCloudTokenLabel"));

  const hasItems = Number(typeof state !== "undefined" && state ? (state.totalItems || (state.items && state.items.length) || 0) : 0) > 0;
  if ($("qrModalTitle")) {
    $("qrModalTitle").textContent = hasItems ? t("qr.titleCloud") : t("cloud.syncTitle");
  }

  const siteUrl = (urlInput && urlInput.value) || fallbackUrl || window.location.origin;
  const qrWrap = $("cloudSiteQrWrap");
  const qrImg = $("cloudSiteQrImg");
  if (qrWrap && qrImg) {
    const cleanUrl = /^https?:\/\//i.test(String(siteUrl || "").trim()) ? String(siteUrl).trim() : "";
    const qrSrc = cleanUrl ? buildCloudQrSvgDataUrl(cleanUrl) : "";
    if (qrSrc && hasItems) {
      qrImg.src = qrSrc;
      qrWrap.classList.remove("hidden");
    } else {
      qrWrap.classList.add("hidden");
    }
  }
  const hintsBox = $("cloudInfoHintsBox");
  if (hintsBox) {
    const isStandalonePwa = Boolean(
      (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches)
      || window.navigator.standalone === true
    );
    hintsBox.classList.toggle("hidden", isStandalonePwa || !hasItems);
    if (hasItems) hintsBox.open = false;
  }
  const connectDetails = $("cloudConnectDetails");
  if (connectDetails) {
    connectDetails.classList.toggle("hidden", hasItems);
    connectDetails.open = !hasItems;
  }

  const regenBtn = $("regenCloudTokenBtn");
  if (regenBtn) {
    regenBtn.onclick = async () => {
      const ok = await uiConfirm(t("cloud.regenConfirm"));
      if (!ok) return;
      try {
        const d = await api("/api/cloud/regenerate-sync-token", { method: "POST" });
        if (tokenInput) tokenInput.value = d.sync_token || "";
        showToast(t("cloud.tokenRegened"));
      } catch (e) {
        showToast((e && e.message) || "Error", 4500);
      }
    };
  }
}

function bindCloudAuthEvents() {
  populateCloudCountrySelect();
  const sel = $("cloudCountrySelect");
  const dialInput = $("cloudDialInput");
  const phoneInput = $("cloudPhoneInput");
  if (sel) {
    sel.onchange = () => {
      const val = String(sel.value || "");
      if (val.includes("|") && dialInput) {
        dialInput.value = val.split("|")[1];
      }
      if (phoneInput) phoneInput.focus();
    };
  }
  if (dialInput) {
    dialInput.oninput = () => {
      const digits = dialInput.value.replace(/\D/g, "").slice(0, 4);
      dialInput.value = digits;
      syncCloudCountryByDial(digits);
    };
    dialInput.onkeydown = (e) => { if (e.key === "Enter") submitCloudLogin(); };
  }
  if (phoneInput) {
    phoneInput.onpaste = (e) => {
      const txt = (e.clipboardData?.getData("text") || "").trim();
      if (!txt.startsWith("+")) return;
      const digits = txt.replace(/\D/g, "");
      if (digits.length < 8) return;
      e.preventDefault();
      let matched = "";
      for (const [, d] of CLOUD_COUNTRY_DEFS) {
        if (digits.startsWith(d) && d.length > matched.length) matched = d;
      }
      if (matched && dialInput) {
        dialInput.value = matched;
        syncCloudCountryByDial(matched);
        phoneInput.value = digits.slice(matched.length);
      } else {
        phoneInput.value = digits;
      }
    };
    phoneInput.onkeydown = (e) => { if (e.key === "Enter") submitCloudLogin(); };
  }
  if ($("cloudLoginBtn")) $("cloudLoginBtn").onclick = submitCloudLogin;
  if ($("authTgCancelBtn")) $("authTgCancelBtn").onclick = cancelCloudLogin;
}

/* Offline QR Code SVG generator (ISO/IEC 18004, Byte mode UTF-8, ECC-L, Versions 1..10, bit-exact with Python qrcode) */
const _QR_PATTERN_POS = [
  [], [6, 18], [6, 22], [6, 26], [6, 30],
  [6, 34], [6, 22, 38], [6, 24, 42], [6, 26, 46], [6, 28, 50],
];
const _QR_RS_L = [
  [1, 26, 19],
  [1, 44, 34],
  [1, 70, 55],
  [1, 100, 80],
  [1, 134, 108],
  [2, 86, 68],
  [2, 98, 78],
  [2, 121, 97],
  [2, 146, 116],
  [2, 86, 68, 2, 87, 69],
];
const _QR_EXP = new Uint8Array(256);
const _QR_LOG = new Uint8Array(256);
(function _initQrGfTables() {
  let x = 1;
  for (let i = 0; i < 8; i++) _QR_EXP[i] = 1 << i;
  for (let i = 8; i < 256; i++) {
    _QR_EXP[i] = _QR_EXP[i - 4] ^ _QR_EXP[i - 5] ^ _QR_EXP[i - 6] ^ _QR_EXP[i - 8];
  }
  for (let i = 0; i < 255; i++) _QR_LOG[_QR_EXP[i]] = i;
})();

function _qrGexp(n) {
  while (n < 0) n += 255;
  while (n >= 256) n -= 255;
  return _QR_EXP[n];
}
function _qrGlog(n) {
  if (n < 1) throw new Error(`glog(${n})`);
  return _QR_LOG[n];
}
function _qrPolyNorm(nums, shift) {
  let off = 0;
  while (off < nums.length && nums[off] === 0) off++;
  const out = new Uint8Array(nums.length - off + shift);
  for (let i = 0; i < nums.length - off; i++) out[i] = nums[i + off];
  return out;
}
function _qrPolyMul(a, b) {
  const num = new Uint8Array(a.length + b.length - 1);
  for (let i = 0; i < a.length; i++) {
    if (a[i] === 0) continue;
    for (let j = 0; j < b.length; j++) {
      if (b[j] === 0) continue;
      num[i + j] ^= _qrGexp(_qrGlog(a[i]) + _qrGlog(b[j]));
    }
  }
  return _qrPolyNorm(num, 0);
}
function _qrPolyMod(a, b) {
  if (a.length - b.length < 0) return a;
  const ratio = _qrGlog(a[0]) - _qrGlog(b[0]);
  const num = new Uint8Array(a);
  for (let i = 0; i < b.length; i++) {
    if (b[i] !== 0) num[i] ^= _qrGexp(_qrGlog(b[i]) + ratio);
  }
  return _qrPolyMod(_qrPolyNorm(num, 0), b);
}
function _qrBchDigit(d) {
  let digit = 0;
  while (d !== 0) { digit++; d >>>= 1; }
  return digit;
}
function _qrBchTypeInfo(data) {
  let d = data << 10;
  while (_qrBchDigit(d) - _qrBchDigit(1335) >= 0) {
    d ^= 1335 << (_qrBchDigit(d) - _qrBchDigit(1335));
  }
  return ((data << 10) | d) ^ 21522;
}
function _qrBchTypeNumber(ver) {
  let d = ver << 12;
  while (_qrBchDigit(d) - _qrBchDigit(7973) >= 0) {
    d ^= 7973 << (_qrBchDigit(d) - _qrBchDigit(7973));
  }
  return (ver << 12) | d;
}
function _qrMaskBit(pattern, i, j) {
  switch (pattern) {
    case 0: return (i + j) % 2 === 0;
    case 1: return i % 2 === 0;
    case 2: return j % 3 === 0;
    case 3: return (i + j) % 3 === 0;
    case 4: return (Math.floor(i / 2) + Math.floor(j / 3)) % 2 === 0;
    case 5: return ((i * j) % 2) + ((i * j) % 3) === 0;
    case 6: return (((i * j) % 2) + ((i * j) % 3)) % 2 === 0;
    case 7: return (((i * j) % 3) + ((i + j) % 2)) % 2 === 0;
    default: return false;
  }
}
function _qrLostPoint(mods) {
  const n = mods.length;
  let pts = 0;
  // Level 1: adjacent modules in row/col in same color
  for (let r = 0; r < n; r++) {
    let runR = 1, runC = 1;
    for (let c = 1; c < n; c++) {
      if (mods[r][c] === mods[r][c - 1]) runR++;
      else { if (runR >= 5) pts += 3 + (runR - 5); runR = 1; }
      if (mods[c][r] === mods[c - 1][r]) runC++;
      else { if (runC >= 5) pts += 3 + (runC - 5); runC = 1; }
    }
    if (runR >= 5) pts += 3 + (runR - 5);
    if (runC >= 5) pts += 3 + (runC - 5);
  }
  // Level 2: 2x2 blocks
  for (let r = 0; r < n - 1; r++) {
    for (let c = 0; c < n - 1; c++) {
      const m = mods[r][c];
      if (m === mods[r][c + 1] && m === mods[r + 1][c] && m === mods[r + 1][c + 1]) pts += 3;
    }
  }
  // Level 3: finder-like patterns
  for (let r = 0; r < n; r++) {
    for (let c = 0; c < n - 6; c++) {
      if (mods[r][c] && !mods[r][c + 1] && mods[r][c + 2] && mods[r][c + 3] && mods[r][c + 4] && !mods[r][c + 5] && mods[r][c + 6]) pts += 40;
      if (mods[c][r] && !mods[c + 1][r] && mods[c + 2][r] && mods[c + 3][r] && mods[c + 4][r] && !mods[c + 5][r] && mods[c + 6][r]) pts += 40;
    }
  }
  // Level 4: dark ratio
  let dark = 0;
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (mods[r][c]) dark++;
  const ratio = Math.abs((100 * dark) / (n * n) - 50) / 5;
  pts += Math.floor(ratio) * 10;
  return pts;
}

function computeQrMatrix(text, forcedMask = null) {
  const str = String(text || "");
  if (!str) return null;
  const utf8 = typeof TextEncoder !== "undefined"
    ? Array.from(new TextEncoder().encode(str))
    : Array.from(unescape(encodeURIComponent(str)), (ch) => ch.charCodeAt(0));

  let version = 0;
  let blocks = null;
  let totalDataBytes = 0;
  for (let v = 1; v <= 10; v++) {
    const spec = _QR_RS_L[v - 1];
    const bList = [];
    let cap = 0;
    for (let i = 0; i < spec.length; i += 3) {
      for (let k = 0; k < spec[i]; k++) {
        bList.push({ total: spec[i + 1], data: spec[i + 2] });
        cap += spec[i + 2];
      }
    }
    const lenBits = v <= 9 ? 8 : 16;
    if (4 + lenBits + utf8.length * 8 <= cap * 8) {
      version = v;
      blocks = bList;
      totalDataBytes = cap;
      break;
    }
  }
  if (!version || !blocks) return null;

  // Build bit buffer
  const buf = [];
  let bitLen = 0;
  const putBits = (num, len) => {
    for (let i = 0; i < len; i++) {
      const bit = ((num >>> (len - i - 1)) & 1) === 1;
      const idx = Math.floor(bitLen / 8);
      if (buf.length <= idx) buf.push(0);
      if (bit) buf[idx] |= 0x80 >>> (bitLen % 8);
      bitLen++;
    }
  };
  putBits(4, 4); // Byte mode
  putBits(utf8.length, version <= 9 ? 8 : 16);
  for (const b of utf8) putBits(b, 8);
  if (bitLen + 4 <= totalDataBytes * 8) putBits(0, 4);
  while (bitLen % 8 !== 0) putBits(0, 1);
  let padToggle = true;
  while (buf.length < totalDataBytes) {
    putBits(padToggle ? 0xec : 0x11, 8);
    padToggle = !padToggle;
  }

  // RS error correction & interleaving
  let offset = 0;
  let maxDc = 0, maxEc = 0;
  const dcList = [], ecList = [];
  for (const blk of blocks) {
    const dcCount = blk.data;
    const ecCount = blk.total - dcCount;
    if (dcCount > maxDc) maxDc = dcCount;
    if (ecCount > maxEc) maxEc = ecCount;
    const dc = new Uint8Array(dcCount);
    for (let i = 0; i < dcCount; i++) dc[i] = buf[offset + i] & 0xff;
    offset += dcCount;

    let rsPoly = new Uint8Array([1]);
    for (let i = 0; i < ecCount; i++) {
      rsPoly = _qrPolyMul(rsPoly, new Uint8Array([1, _qrGexp(i)]));
    }
    const rawPoly = _qrPolyNorm(dc, rsPoly.length - 1);
    const modPoly = _qrPolyMod(rawPoly, rsPoly);
    const ec = new Uint8Array(ecCount);
    const modOff = modPoly.length - ecCount;
    for (let i = 0; i < ecCount; i++) {
      const mi = i + modOff;
      ec[i] = mi >= 0 ? modPoly[mi] : 0;
    }
    dcList.push(dc);
    ecList.push(ec);
  }
  const codewords = [];
  for (let i = 0; i < maxDc; i++) for (const dc of dcList) if (i < dc.length) codewords.push(dc[i]);
  for (let i = 0; i < maxEc; i++) for (const ec of ecList) if (i < ec.length) codewords.push(ec[i]);

  const buildMatrix = (maskPattern, isTest) => {
    const n = version * 4 + 17;
    const m = Array.from({ length: n }, () => Array(n).fill(null));
    const placeProbe = (row, col) => {
      for (let r = -1; r <= 7; r++) {
        if (row + r < 0 || row + r >= n) continue;
        for (let c = -1; c <= 7; c++) {
          if (col + c < 0 || col + c >= n) continue;
          m[row + r][col + c] =
            (r >= 0 && r <= 6 && (c === 0 || c === 6)) ||
            (c >= 0 && c <= 6 && (r === 0 || r === 6)) ||
            (r >= 2 && r <= 4 && c >= 2 && c <= 4);
        }
      }
    };
    placeProbe(0, 0);
    placeProbe(n - 7, 0);
    placeProbe(0, n - 7);

    // Alignment patterns
    const pos = _QR_PATTERN_POS[version - 1];
    for (const row of pos) {
      for (const col of pos) {
        if (m[row][col] !== null) continue;
        for (let r = -2; r <= 2; r++) {
          for (let c = -2; c <= 2; c++) {
            m[row + r][col + c] = r === -2 || r === 2 || c === -2 || c === 2 || (r === 0 && c === 0);
          }
        }
      }
    }
    // Timing patterns
    for (let r = 8; r < n - 8; r++) if (m[r][6] === null) m[r][6] = r % 2 === 0;
    for (let c = 8; c < n - 8; c++) if (m[6][c] === null) m[6][c] = c % 2 === 0;

    // Format info (ECC-L = 1)
    const fmtBits = _qrBchTypeInfo((1 << 3) | maskPattern);
    for (let i = 0; i < 15; i++) {
      const mod = !isTest && ((fmtBits >>> i) & 1) === 1;
      if (i < 6) m[i][8] = mod;
      else if (i < 8) m[i + 1][8] = mod;
      else m[n - 15 + i][8] = mod;

      if (i < 8) m[8][n - i - 1] = mod;
      else if (i < 9) m[8][15 - i] = mod;
      else m[8][15 - i - 1] = mod;
    }
    m[n - 8][8] = !isTest;

    // Version info (>= 7)
    if (version >= 7) {
      const vBits = _qrBchTypeNumber(version);
      for (let i = 0; i < 18; i++) {
        const mod = !isTest && ((vBits >>> i) & 1) === 1;
        m[Math.floor(i / 3)][(i % 3) + n - 11] = mod;
        m[(i % 3) + n - 11][Math.floor(i / 3)] = mod;
      }
    }

    // Map codewords
    let inc = -1, row = n - 1, bitIdx = 7, byteIdx = 0;
    for (let col = n - 1; col > 0; col -= 2) {
      const cc = col <= 6 ? col - 1 : col;
      while (true) {
        for (let cOff = 0; cOff < 2; cOff++) {
          const c = cc - cOff;
          if (m[row][c] === null) {
            let dark = byteIdx < codewords.length ? ((codewords[byteIdx] >>> bitIdx) & 1) === 1 : false;
            if (_qrMaskBit(maskPattern, row, c)) dark = !dark;
            m[row][c] = dark;
            bitIdx--;
            if (bitIdx === -1) { byteIdx++; bitIdx = 7; }
          }
        }
        row += inc;
        if (row < 0 || row >= n) { row -= inc; inc = -inc; break; }
      }
    }
    return m;
  };

  let bestMask = 0;
  if (forcedMask !== null && forcedMask !== undefined && Number.isInteger(forcedMask) && forcedMask >= 0 && forcedMask <= 7) {
    bestMask = forcedMask;
  } else {
    let minLost = Infinity;
    for (let p = 0; p < 8; p++) {
      const lost = _qrLostPoint(buildMatrix(p, true));
      if (lost < minLost) { minLost = lost; bestMask = p; }
    }
  }
  return buildMatrix(bestMask, false);
}

function buildCloudQrSvgDataUrl(text) {
  const m = computeQrMatrix(text, null);
  if (!m || !m.length) return "";
  const n = m.length;
  const q = 2.2;
  const size = n + q * 2;
  const rrect = (x, y, w, h, r) => {
    const cr = Math.min(r, w / 2, h / 2);
    const f = (v) => Number(v.toFixed(3));
    return `M${f(x + cr)} ${f(y)}h${f(w - cr * 2)}a${f(cr)} ${f(cr)} 0 0 1 ${f(cr)} ${f(cr)}v${f(h - cr * 2)}a${f(cr)} ${f(cr)} 0 0 1 ${f(-cr)} ${f(cr)}h${f(-(w - cr * 2))}a${f(cr)} ${f(cr)} 0 0 1 ${f(-cr)} ${f(-cr)}v${f(-(h - cr * 2))}a${f(cr)} ${f(cr)} 0 0 1 ${f(cr)} ${f(-cr)}z`;
  };
  const isInFinder = (r, c) =>
    (r < 7 && c < 7) ||
    (r < 7 && c >= n - 7) ||
    (r >= n - 7 && c < 7);

  const eyeParts = [];
  const eyes = [
    [0, 0],
    [0, n - 7],
    [n - 7, 0],
  ];
  for (const [er, ec] of eyes) {
    const x = ec + q;
    const y = er + q;
    // Outer 7x7 rounded ring (evenodd cutout) + inner 3x3 rounded square
    eyeParts.push(rrect(x, y, 7, 7, 1.9));
    eyeParts.push(rrect(x + 1, y + 1, 5, 5, 1.15));
    eyeParts.push(rrect(x + 2, y + 2, 3, 3, 0.95));
  }

  const dotParts = [];
  const s = 0.88;
  const off = (1 - s) / 2;
  for (let r = 0; r < n; r++) {
    const row = m[r];
    for (let c = 0; c < n; c++) {
      if (row[c] && !isInFinder(r, c)) {
        dotParts.push(rrect(c + q + off, r + q + off, s, s, 0.28));
      }
    }
  }

  const fg = "#111827";
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${size} ${size}"><rect width="100%" height="100%" rx="2.4" fill="#ffffff"/><path fill="${fg}" fill-rule="evenodd" d="${eyeParts.join("")}"/><path fill="${fg}" d="${dotParts.join("")}"/></svg>`;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

if (typeof window !== "undefined") {
  window.buildCloudQrSvgDataUrl = buildCloudQrSvgDataUrl;
  window._computeQrMatrixForTest = computeQrMatrix;
}
