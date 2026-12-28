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

  if ($("copyCloudUrlBtn")) $("copyCloudUrlBtn").onclick = () => copyCloudInput(urlInput);
  if ($("copyCloudTokenBtn")) $("copyCloudTokenBtn").onclick = () => copyCloudInput(tokenInput);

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
  const whBtn = $("fixCloudWebhookBtn");
  if (whBtn) {
    whBtn.onclick = async () => {
      try {
        const d = await api("/api/cloud/webhook", { method: "POST" });
        if (whEl) whEl.textContent = d && d.ok ? t("cloud.webhookOk") : t("cloud.webhookErr");
      } catch (e) {
        if (whEl) whEl.textContent = (e && e.message) || t("cloud.webhookErr");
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
