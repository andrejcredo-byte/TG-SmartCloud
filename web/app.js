const t = (key, vars) => (window.I18N ? window.I18N.t(key, vars) : key);
const tPlural = (baseKey, count, vars) => (window.I18N ? window.I18N.tPlural(baseKey, count, vars) : String(count));
const getUiLang = () => (window.I18N ? window.I18N.getLang() : "ru");
const getUiLocale = () => (window.I18N ? window.I18N.getLocale() : "ru-RU");
const formatTopicDisplayTitle = (topic) => (window.I18N ? window.I18N.formatTopicTitle(topic) : (topic && topic.title) || "");

function getViewTitle(view) {
  const map = {
    all: "nav.all",
    favorites: "nav.favorites",
    photos: "nav.photos",
    videos: "nav.videos",
    screenshots: "nav.screenshots",
    places: "nav.places",
    similar: "nav.similar",
    trash: "nav.trash",
  };
  return t(map[view] || "nav.all");
}

function safeLocalGet(key, fallback = "") {
  try {
    const val = window.localStorage ? window.localStorage.getItem(key) : null;
    return val === null ? fallback : val;
  } catch (_) {
    return fallback;
  }
}

function safeLocalSet(key, val) {
  try {
    if (window.localStorage) window.localStorage.setItem(key, String(val));
  } catch (_) {}
}

function safeSessionGet(key, fallback = "") {
  try {
    const val = window.sessionStorage ? window.sessionStorage.getItem(key) : null;
    return val === null ? fallback : val;
  } catch (_) {
    return fallback;
  }
}

function safeSessionSet(key, val) {
  try {
    if (window.sessionStorage) window.sessionStorage.setItem(key, String(val));
  } catch (_) {}
}

const state = {
  forumId: null,
  cloudMode: false,
  isLocalClient: false,
  galleryMode: safeLocalGet("tg_gallery_mode") === "grid" ? "grid" : "days",
  sortOrder: safeLocalGet("tg_sort_order") === "asc" ? "asc" : "desc",
  pickedFolder: null,
  pickedFiles: null,
  lanUrl: "",
  lanIps: [],
  qrMode: "ip",
  qrSelectedIp: "",
  activeZipJobId: null,
  zipCancelledByUser: false,
  lbLoadToken: 0,
  lbCloseTimer: null,
  storyCloseTimer: null,
  stopRequestedUI: false,
  pendingConnect: null,
  view: "all", // all | favorites | photos | videos | screenshots | places | similar | trash
  topicId: null,
  albumId: null,
  year: null,
  mobileTab: "library",
  inCollectionDetail: false,
  pageTitle: t("nav.all"),
  heavyTopicTitle: "",
  hostPlatform: "",
  heavySummary: null,
  lastStatusData: null,
  langSynced: false,
  search: "",
  items: [],
  trashItems: [],
  similarItems: [],
  similarMode: "normal",
  similarIncludeScreenshots: false,
  similarHasMore: false,
  totalItems: 0,
  hasMore: false,
  loadingMore: false,
  loadToken: 0,
  screenToken: 0,
  loadingStartedAt: 0,
  renderedCount: 0,
  pendingGalleryReload: false,
  wasUploadBusy: false,
  topics: [],
  albums: [],
  years: [],
  memories: [],
  memoryGroups: [],
  story: { open: false, groupIdx: 0, slideIdx: 0, paused: false, holdPaused: false, durationMs: 4500, elapsedMs: 0, rafId: null, lastTick: 0 },
  stats: {},
  lightboxIndex: -1,
  selectMode: false,
  selectedIds: new Set(),
  deleting: false,
  deleteText: "",
  deletePct: 0,
  lastSelectedIndex: -1,
  justMarqueeDragged: false,
  mobileCols: Number(safeLocalGet("tg_mobile_cols", "3") || 3),
  desktopTile: Number(safeLocalGet("tg_desktop_tile", "160") || 160),
  leafletMap: null,
  leafletTileGroup: null,
  mapStyle: safeLocalGet("tg_map_style", "dark") || "dark",
  mapTileErrorNotified: false,
  navBack: [],
  navForward: [],
  navIndex: 0,
  lastEdgeNavAt: 0,
  pendingRestoreScrollY: null,
  renderedQueryKey: "",
  gridPinching: false,
  suppressClickUntil: 0,
  storyCloseTimer: null,
  lbCloseTimer: null,
  lastNavDir: "",
  lbImmersive: false,
  pollTimer: null,
  toastTimer: null,
  zoom: {
    scale: 1, tx: 0, ty: 0,
    isPinching: false, pinchStartDist: 0, pinchStartScale: 1,
    isPanning: false, panStartX: 0, panStartY: 0, panOriginX: 0, panOriginY: 0,
    touchStartX: 0, touchStartY: 0, lastTapTime: 0, hadMultiTouch: false,
  },
};

const $ = (id) => document.getElementById(id);

function showToast(msg, durationMs = 4200) {
  const el = $("appToast");
  if (!el) return;
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => {
    el.classList.add("hidden");
  }, durationMs);
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatBytes(bytes) {
  const units = getUiLang() === "en" ? ["B", "KB", "MB", "GB", "TB"] : ["Б", "КБ", "МБ", "ГБ", "ТБ"];
  if (!bytes) return `0 ${units[0]}`;
  let i = 0, val = bytes;
  while (val >= 1024 && i < units.length - 1) { val /= 1024; i++; }
  return `${val.toFixed(val >= 10 || i === 0 ? 0 : 1)} ${units[i]}`;
}

function formatDuration(sec) {
  if (!sec || isNaN(sec)) return "";
  const total = Math.round(sec);
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

function formatDayHeader(isoStr) {
  if (!isoStr) return t("date.none");
  const d = new Date(isoStr);
  if (isNaN(d.getTime())) return isoStr.slice(0, 10);
  return d.toLocaleDateString(getUiLocale(), { day: "numeric", month: "long", year: "numeric" });
}

function formatDateTime(isoStr) {
  if (!isoStr) return "—";
  const d = new Date(isoStr);
  if (isNaN(d.getTime())) return isoStr;
  return d.toLocaleString(getUiLocale(), { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

function pluralYears(n) {
  return tPlural("pl.yearAgo", n);
}

function pluralCopies(n) {
  return tPlural("pl.copy", n);
}

function pluralFiles(n) {
  return tPlural("pl.file", n);
}

function openGlassDialog({
  title = t("dialog.confirmTitle"),
  message = "",
  confirmText = t("dialog.ok"),
  cancelText = t("dialog.cancel"),
  danger = false,
  input = false,
  placeholder = "",
  defaultValue = "",
  choices = null,
}) {
  const modal = $("glassDialogModal");
  if (!modal) {
    if (input) return Promise.resolve(window.prompt(message, defaultValue));
    return Promise.resolve(window.confirm(message));
  }
  const titleEl = $("glassDialogTitle");
  const msgEl = $("glassDialogMsg");
  const choicesEl = $("glassDialogChoices");
  const inputWrap = $("glassDialogInputWrap");
  const inputEl = $("glassDialogInput");
  const cancelBtn = $("glassDialogCancelBtn");
  const okBtn = $("glassDialogOkBtn");

  titleEl.textContent = title;
  msgEl.textContent = message;
  msgEl.classList.toggle("hidden", !message);
  okBtn.textContent = confirmText;
  cancelBtn.textContent = cancelText;
  cancelBtn.classList.toggle("hidden", !cancelText);
  okBtn.classList.toggle("btn-danger", Boolean(danger));
  okBtn.classList.toggle("btn-primary", !danger);

  inputWrap.classList.toggle("hidden", !input);
  inputEl.value = defaultValue || "";
  inputEl.placeholder = placeholder || "";

  choicesEl.innerHTML = "";
  const hasChoices = Array.isArray(choices) && choices.length > 0;
  choicesEl.classList.toggle("hidden", !hasChoices);

  return new Promise((resolve) => {
    let settled = false;
    const finish = (val) => {
      if (settled) return;
      settled = true;
      document.removeEventListener("keydown", onKeyDown, true);
      okBtn.onclick = null;
      cancelBtn.onclick = null;
      modal.onclick = null;
      modal.classList.remove("is-open");
      setTimeout(() => {
        if (!modal.classList.contains("is-open")) {
          modal.classList.add("hidden");
        }
      }, 170);
      resolve(val);
    };

    if (hasChoices) {
      choices.forEach((ch) => {
        const pill = document.createElement("button");
        pill.type = "button";
        pill.className = "glass-dialog-choice-pill";
        pill.textContent = ch.label;
        pill.onclick = () => finish({ choice: ch.value });
        choicesEl.appendChild(pill);
      });
    }

    const onConfirm = () => {
      if (input) finish(inputEl.value);
      else finish(true);
    };
    const onCancel = () => finish(input ? null : false);

    const onKeyDown = (e) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        onCancel();
      } else if (e.key === "Enter") {
        if (document.activeElement === cancelBtn) {
          e.preventDefault();
          e.stopPropagation();
          onCancel();
          return;
        }
        if (document.activeElement && document.activeElement.classList.contains("glass-dialog-choice-pill")) {
          return;
        }
        if (!input || document.activeElement === inputEl || document.activeElement === okBtn) {
          e.preventDefault();
          e.stopPropagation();
          onConfirm();
        }
      }
    };

    okBtn.onclick = onConfirm;
    cancelBtn.onclick = onCancel;
    modal.onclick = (e) => { if (e.target === modal) onCancel(); };
    document.addEventListener("keydown", onKeyDown, true);

    modal.classList.remove("hidden", "is-open");
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        modal.classList.add("is-open");
      });
    });
    if (input) {
      setTimeout(() => { inputEl.focus({ preventScroll: true }); inputEl.select(); }, 80);
    } else if (danger) {
      setTimeout(() => { cancelBtn.focus({ preventScroll: true }); }, 80);
    }
  });
}

function uiConfirm(message, { title = t("dialog.confirmTitle"), confirmText = t("dialog.confirmBtn"), cancelText = t("dialog.cancel"), danger = false } = {}) {
  return openGlassDialog({ title, message, confirmText, cancelText, danger, input: false });
}

function uiPrompt(message, { title = t("dialog.promptTitle"), placeholder = "", defaultValue = "", confirmText = t("info.saveBtn"), cancelText = t("dialog.cancel"), choices = null } = {}) {
  return openGlassDialog({ title, message, confirmText, cancelText, danger: false, input: true, placeholder, defaultValue, choices });
}

async function refreshStatsOnly() {
  try {
    const data = await api("/api/status");
    state.stats = data.stats || {};
    updateStatsUI(state.stats);
    await Promise.all([loadTopics(), loadYears(), loadAlbums()]);
  } catch (_) {}
}

function formatApiErrorDetail(detail, fallback) {
  if (!detail) return fallback;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const parts = detail.map((d) => (d && typeof d === "object" ? (d.msg || JSON.stringify(d)) : String(d))).filter(Boolean);
    return parts.join("; ") || fallback;
  }
  if (typeof detail === "object") return detail.message || detail.msg || JSON.stringify(detail);
  return String(detail);
}

async function api(url, options = {}) {
  const headers = new Headers(options.headers || {});
  if (!headers.has("X-Lang")) headers.set("X-Lang", getUiLang());
  if (!headers.has("X-Requested-With")) headers.set("X-Requested-With", "TGSmartCloud");
  if (typeof options.body === "string" && !headers.has("Content-Type") && /^\s*[\{\[]/.test(options.body)) {
    headers.set("Content-Type", "application/json");
  }
  const res = await fetch(url, { ...options, headers });
  if (!res.ok) {
    let msg = t("err.http", { status: res.status });
    try {
      const data = await res.json();
      msg = formatApiErrorDetail(data.detail || data.error, msg);
      if (res.status === 401 && data && data.lan_locked && url !== "/api/status") {
        refreshStatus().catch(() => {});
      }
    } catch (_) {}
    throw new Error(msg);
  }
  return res.json();
}

const MOBILE_COL_STEPS = [1, 2, 3, 4, 5, 7, 10];

function normalizeMobileCols(val) {
  const n = Number(val);
  if (!Number.isFinite(n)) return 3;
  let best = 3;
  let bestDist = Infinity;
  for (const step of MOBILE_COL_STEPS) {
    const d = Math.abs(step - n);
    if (d < bestDist) { bestDist = d; best = step; }
  }
  return best;
}

function applyGridPrefs() {
  state.mobileCols = normalizeMobileCols(state.mobileCols);
  document.documentElement.style.setProperty("--mobile-cols", String(state.mobileCols));
  document.documentElement.style.setProperty("--desktop-tile", `${state.desktopTile}px`);
  $("desktopZoomSlider").value = String(state.desktopTile);
  document.querySelectorAll(".cols-segmented button").forEach((b) => {
    b.classList.toggle("active", Number(b.dataset.cols) === state.mobileCols);
  });
  const wrap = $("galleryWrap");
  if (wrap) {
    wrap.classList.toggle("is-dense-grid", state.mobileCols >= 5);
    wrap.classList.toggle("is-micro-grid", state.mobileCols >= 8);
    wrap.classList.toggle("is-single-col", state.mobileCols === 1);
  }
}

async function switchLanguage(nextLang) {
  if (!window.I18N) return;
  const lang = window.I18N.setLang(nextLang, { persist: true });
  state.langSynced = true;
  if ($("mobileMoreMenu")) $("mobileMoreMenu").classList.add("hidden");
  if ($("authError")) $("authError").classList.add("hidden");
  try {
    const langRes = await fetch("/api/language", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Lang": lang, "X-Requested-With": "TGSmartCloud" },
      body: JSON.stringify({ language: lang }),
    });
    if (langRes.ok) {
      const langData = await langRes.json().catch(() => null);
      if (langData && langData.heavy_topic_title) {
        state.heavyTopicTitle = langData.heavy_topic_title;
        if (state.lastStatusData && state.lastStatusData.heavy) {
          state.lastStatusData.heavy.topic_title = langData.heavy_topic_title;
        }
      }
    }
  } catch (_) {}

  if (!state.topicId && !state.albumId) {
    state.pageTitle = getViewTitle(state.view);
  } else if (state.topicId) {
    const tp = state.topics.find((x) => x.topic_id === state.topicId);
    if (tp) state.pageTitle = formatTopicDisplayTitle(tp);
  }

  renderPickedFolderUI();
  updateStatsUI(state.stats || {});
  updateBackupStatusUI(state.lastBackupTs);
  if (typeof populateCloudCountrySelect === "function") populateCloudCountrySelect();
  if ($("cfSyncTokenInput") && _cfHasSavedToken && !$("cfSyncTokenInput").value) {
    $("cfSyncTokenInput").placeholder = t("cf.tokenSavedPlaceholder");
  }
  syncCloudWizardDynamicLabels();
  if ($("mobileSelectBtn") && state.selectMode) {
    $("mobileSelectBtn").textContent = t("topbar.done");
  }
  try {
    const freshStatus = await api("/api/status");
    updateToolsAndLocalUI(freshStatus);
    updateBannerUI(freshStatus.upload, freshStatus.heavy);
    const u = (freshStatus.auth && freshStatus.auth.user) || {};
    if ($("userBadge") && freshStatus.auth && freshStatus.auth.authorized) {
      $("userBadge").textContent = u.username ? `@${u.username}` : (u.first_name || "Telegram");
    }
  } catch (_) {
    if (state.lastStatusData) {
      updateToolsAndLocalUI(state.lastStatusData);
    }
  }
  if ($("appShell") && !$("appShell").classList.contains("hidden")) {
    renderYearsBar();
    renderMemories();
    if (!state.items.length && state.view === "all") {
      renderGallery();
    }
    if ($("qrModal") && !$("qrModal").classList.contains("hidden")) {
      updateQrModalView();
    }
    if (state.topics.length) {
      loadTopics().catch(() => {});
    }
    if (state.mobileTab === "collections" && !state.inCollectionDetail) {
      renderCollections();
    } else if (state.view === "trash") {
      renderTrashScreen();
    } else if (state.view === "similar") {
      renderSimilarScreen();
    } else if (state.view !== "places") {
      loadItems(true);
    }
    updateMobileHeader();
  }
}

async function init() {
  if (window.history && "scrollRestoration" in window.history) {
    try { window.history.scrollRestoration = "manual"; } catch (_) {}
  }
  // Global capture-phase guard to swallow ghost clicks after closing Stories / long-press / pinch
  document.addEventListener("click", (e) => {
    if (Date.now() < state.suppressClickUntil) {
      e.preventDefault();
      e.stopPropagation();
    }
  }, true);

  // Stop unwanted whole-page pinch zoom on iOS WebKit (Safari & Chrome); photo pinch in Lightbox & map zoom keep working!
  const allowNativePinch = (target) => Boolean(target && target.closest("#placesMap, .leaflet-container"));
  ["gesturestart", "gesturechange", "gestureend"].forEach((evt) => {
    document.addEventListener(evt, (e) => {
      if (!allowNativePinch(e.target) && e.cancelable) e.preventDefault();
    }, { passive: false });
  });
  document.addEventListener("touchstart", (e) => {
    if (e.touches && e.touches.length >= 2 && !allowNativePinch(e.target) && !e.target.closest("#lightboxStage")) {
      if (e.cancelable) e.preventDefault();
    }
  }, { passive: false });

  if (window.I18N) window.I18N.applyI18n(document);
  applyGridPrefs();
  bindEvents();
  bindLightboxGestures();
  bindGridPinchZoom();
  bindInfoSheetSwipe();
  bindTimelineScrubber();
  bindDesktopMarqueeSelect();
  bindContextMenu();
  bindInfiniteScroll();
  bindEdgeSwipeNavigation();
  bindScrollHeaderEffect();
  if (window.history && window.history.replaceState) {
    try {
      window.history.replaceState({ tgNav: true, navIndex: 0, snap: captureNavSnapshot(), scrollY: 0 }, "");
    } catch (_) {}
  }
  try {
    await refreshStatus();
  } catch (e) {
    $("authScreen").classList.remove("hidden");
    $("appShell").classList.add("hidden");
    $("mobileNav").classList.add("hidden");
    $("authError").textContent = e && e.message ? e.message : t("auth.connectFailed");
    $("authError").classList.remove("hidden");
  }
  if (!state.pollTimer) {
    state.pollTimer = setTimeout(pollBackgroundStatus, 2500);
  }
}

function renderPickedFolderUI() {
  const infoEl = $("pickedFolderInfo");
  const pickBtn = $("pickFolderBtn");
  const pickFilesBtn = $("pickFilesBtn");
  const startBtn = $("startPickedFolderBtn");
  if (!infoEl || !pickBtn || !startBtn) return;

  const pfiles = state.pickedFiles;
  const pf = state.pickedFolder;

  if (pfiles && Array.isArray(pfiles.paths) && pfiles.paths.length > 0) {
    infoEl.classList.remove("hidden");
    if ($("pickedFolderName")) $("pickedFolderName").textContent = t("upload.filesLabel");
    const cnt = Number(pfiles.count || pfiles.paths.length || 0);
    const heavyCnt = Number(pfiles.heavy_count || 0);
    const sizeStr = formatBytes(Number(pfiles.total_bytes || 0));
    if ($("pickedFolderBadge")) $("pickedFolderBadge").textContent = String(cnt);
    if ($("pickedFolderMeta")) {
      $("pickedFolderMeta").textContent = heavyCnt > 0
        ? t("upload.filesFoundHeavy", { count: cnt, size: sizeStr, heavy: heavyCnt })
        : t("upload.filesFound", { count: cnt, size: sizeStr });
    }
    const pfHeavyDetails = $("pickedFolderHeavyDetails");
    const pfHeavySummary = $("pickedFolderHeavySummary");
    const pfHeavyList = $("pickedFolderHeavyList");
    const pfHeavyFiles = Array.isArray(pfiles.heavy_files) ? pfiles.heavy_files : [];
    if (pfHeavyDetails && pfHeavySummary && pfHeavyList) {
      if (pfHeavyFiles.length > 0) {
        pfHeavySummary.textContent = t("upload.heavyListSummary", { count: pfHeavyFiles.length });
        pfHeavyList.innerHTML = pfHeavyFiles
          .map((f) => `<div class="heavy-file-row"><span class="heavy-file-name" title="${escapeHtml(f.name || "")}">${escapeHtml(f.name || "")}</span><span class="heavy-file-meta">${escapeHtml(formatBytes(f.size || 0))}</span></div>`)
          .join("");
        pfHeavyDetails.classList.remove("hidden");
      } else {
        pfHeavyDetails.classList.add("hidden");
        pfHeavyDetails.open = false;
        pfHeavyList.innerHTML = "";
      }
    }
    const skippedEl = $("pickedFolderSkipped");
    if (skippedEl) {
      const skippedCnt = Number(pfiles.unsupported_count || 0);
      const skippedExts = Array.isArray(pfiles.unsupported_exts) ? pfiles.unsupported_exts : [];
      if (skippedCnt > 0) {
        skippedEl.textContent = skippedExts.length
          ? t("upload.folderSkipped", { count: skippedCnt, exts: skippedExts.join(", ") })
          : t("upload.folderSkippedPlain", { count: skippedCnt });
        skippedEl.classList.remove("hidden");
      } else {
        skippedEl.textContent = "";
        skippedEl.classList.add("hidden");
      }
    }
    if ($("preserveFoldersRow")) $("preserveFoldersRow").classList.add("hidden");
    if ($("pickedFolderAlbumsPreview")) $("pickedFolderAlbumsPreview").classList.add("hidden");
    pickBtn.classList.remove("btn-primary");
    pickBtn.textContent = t("upload.pickBtn");
    if (pickFilesBtn) {
      pickFilesBtn.classList.remove("btn-primary");
      pickFilesBtn.textContent = t("upload.pickFilesBtn");
    }
    startBtn.classList.remove("hidden");
    startBtn.disabled = cnt <= 0;
    return;
  }

  if (!pf || !pf.path) {
    infoEl.classList.add("hidden");
    startBtn.classList.add("hidden");
    pickBtn.classList.add("btn-primary");
    pickBtn.textContent = t("upload.pickBtn");
    if (pickFilesBtn) {
      pickFilesBtn.classList.remove("btn-primary");
      pickFilesBtn.textContent = t("upload.pickFilesBtn");
    }
    return;
  }

  infoEl.classList.remove("hidden");
  if ($("pickedFolderName")) $("pickedFolderName").textContent = pf.name || pf.path;
  const cnt = Number(pf.count || 0);
  const heavyCnt = Number(pf.heavy_count || 0);
  const skippedCnt = Number(pf.unsupported_count || 0);
  const skippedExts = Array.isArray(pf.unsupported_exts) ? pf.unsupported_exts : [];
  const albumNames = Array.isArray(pf.album_names) ? pf.album_names : [];

  if ($("pickedFolderBadge")) $("pickedFolderBadge").textContent = String(cnt);
  if ($("pickedFolderMeta")) {
    if (cnt === 0) {
      $("pickedFolderMeta").textContent = t("upload.folderNoneFound");
    } else if (heavyCnt > 0) {
      $("pickedFolderMeta").textContent = t("upload.folderFoundHeavy", { count: cnt, heavy: heavyCnt });
    } else {
      $("pickedFolderMeta").textContent = t("upload.folderFound", { count: cnt });
    }
  }
  const pfHeavyDetails = $("pickedFolderHeavyDetails");
  const pfHeavySummary = $("pickedFolderHeavySummary");
  const pfHeavyList = $("pickedFolderHeavyList");
  const pfHeavyFiles = Array.isArray(pf.heavy_files) ? pf.heavy_files : [];
  if (pfHeavyDetails && pfHeavySummary && pfHeavyList) {
    if (pfHeavyFiles.length > 0) {
      pfHeavySummary.textContent = t("upload.heavyListSummary", { count: pfHeavyFiles.length });
      pfHeavyList.innerHTML = pfHeavyFiles
        .map((f) => `<div class="heavy-file-row"><span class="heavy-file-name" title="${escapeHtml(f.name || "")}">${escapeHtml(f.name || "")}</span><span class="heavy-file-meta">${escapeHtml(formatBytes(f.size || 0))}</span></div>`)
        .join("");
      pfHeavyDetails.classList.remove("hidden");
    } else {
      pfHeavyDetails.classList.add("hidden");
      pfHeavyDetails.open = false;
      pfHeavyList.innerHTML = "";
    }
  }
  const skippedEl = $("pickedFolderSkipped");
  if (skippedEl) {
    if (skippedCnt > 0) {
      skippedEl.textContent = skippedExts.length
        ? t("upload.folderSkipped", { count: skippedCnt, exts: skippedExts.join(", ") })
        : t("upload.folderSkippedPlain", { count: skippedCnt });
      skippedEl.classList.remove("hidden");
    } else {
      skippedEl.textContent = "";
      skippedEl.classList.add("hidden");
    }
  }
  const preserveRow = $("preserveFoldersRow");
  const preserveCheck = $("preserveFoldersCheck");
  const albumsPreview = $("pickedFolderAlbumsPreview");
  if (preserveRow && preserveCheck) {
    const showPreserve = cnt > 0;
    preserveRow.classList.toggle("hidden", !showPreserve);
    preserveCheck.checked = Boolean(pf.preserve_folders);
    if (albumsPreview) {
      if (showPreserve && pf.preserve_folders && albumNames.length > 0) {
        const shown = albumNames.slice(0, 3).join(", ");
        const extra = albumNames.length > 3 ? t("upload.folderAlbumsMore", { n: albumNames.length - 3 }) : "";
        albumsPreview.textContent = t("upload.folderAlbumsPreview", {
          count: albumNames.length,
          list: `${shown}${extra}`,
        });
        albumsPreview.classList.remove("hidden");
      } else {
        albumsPreview.textContent = "";
        albumsPreview.classList.add("hidden");
      }
    }
  }
  pickBtn.classList.remove("btn-primary");
  pickBtn.textContent = t("upload.pickOtherBtn");
  startBtn.classList.remove("hidden");
  startBtn.disabled = cnt <= 0;
}

function updateToolsAndLocalUI(data) {
  state.lastStatusData = data;
  if (!state.langSynced && window.I18N) {
    state.langSynced = true;
    const serverLang = window.I18N.normalizeLang(data.language);
    if (serverLang) {
      if (serverLang !== getUiLang()) {
        window.I18N.setLang(serverLang, { persist: true });
        api("/api/status").then((fresh) => {
          updateToolsAndLocalUI(fresh);
          updateBannerUI(fresh.upload, fresh.heavy);
        }).catch(() => {});
      }
    } else if (!data.lan_locked) {
      // First-run: sync auto-detected browser language to backend silently
      fetch("/api/language", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Lang": getUiLang(), "X-Requested-With": "TGSmartCloud" },
        body: JSON.stringify({ language: getUiLang() }),
      }).catch(() => {});
    }
  }
  state.cloudMode = Boolean(data.cloud_mode);
  state.lanLocked = !state.cloudMode && Boolean(data.lan_locked);
  state.isLocalClient = !state.cloudMode && Boolean(data.is_local_client);
  state.hostPlatform = String(data.platform || state.hostPlatform || "");
  state.lanUrl = data.lan_url || "";
  state.lanIps = Array.isArray(data.lan_ips) ? data.lan_ips : (state.lanUrl ? [state.lanUrl] : []);

  if ($("authCloudPane")) $("authCloudPane").classList.toggle("hidden", !state.cloudMode);
  if ($("authBotPane")) $("authBotPane").classList.toggle("hidden", state.cloudMode);
  if ($("logoutBtn")) $("logoutBtn").textContent = state.cloudMode ? t("nav.signOut") : t("nav.switchBot");
  if ($("menuLogoutBtn")) $("menuLogoutBtn").classList.toggle("hidden", !state.cloudMode);
  if ($("openQrBtn")) $("openQrBtn").title = state.cloudMode ? t("topbar.phoneTitleCloud") : t("topbar.phoneTitle");
  if ($("qrModalTitle")) $("qrModalTitle").textContent = state.cloudMode ? t("qr.titleCloud") : t("qr.title");
  if ($("backupFooterStatus")) $("backupFooterStatus").classList.remove("hidden");
  if ($("mobileBackupStatus")) $("mobileBackupStatus").classList.remove("hidden");
  if ($("menuBackupCacheBtn")) $("menuBackupCacheBtn").classList.remove("hidden");
  if ($("clearVideoCacheBtn")) $("clearVideoCacheBtn").classList.toggle("hidden", state.cloudMode);
  if ($("cacheSizeText")) $("cacheSizeText").classList.toggle("hidden", state.cloudMode);
  if ($("backupModalTitle")) $("backupModalTitle").textContent = state.cloudMode ? t("backup.titleCloud") : t("backup.title");
  if ($("backupDbBtn") && !$("backupDbBtn").disabled) {
    $("backupDbBtn").textContent = state.cloudMode ? t("backup.nowBtnCloud") : t("backup.nowBtn");
  }
  if ($("backupModalHint")) {
    $("backupModalHint").innerHTML = state.cloudMode ? t("backup.hintCloud") : t("backup.hint");
  }
  if ($("emptyMainDesc")) $("emptyMainDesc").textContent = state.cloudMode ? t("empty.mainDescCloud") : t("empty.mainDesc");
  if ($("trashInfoText")) $("trashInfoText").innerHTML = state.cloudMode ? t("trash.infoCloud") : t("trash.info");
  if ($("similarSearchDesc")) $("similarSearchDesc").textContent = state.cloudMode ? t("sim.searchingDescCloud") : t("sim.searchingDesc");

  if ($("installWarningBanner") && $("installWarningText")) {
    const warn = (state.isLocalClient && !safeSessionGet("tg_install_warn_dismissed")) ? (data.install_warning || "") : "";
    if (warn) {
      $("installWarningText").innerHTML = `<b>${escapeHtml(t("banner.installWarnPrefix"))}</b> ${escapeHtml(warn)}`;
      $("installWarningBanner").classList.remove("hidden");
    } else {
      $("installWarningBanner").classList.add("hidden");
    }
  }

  const uploadModalEl = $("uploadModal");
  if (uploadModalEl) {
    const isRemote = state.cloudMode || !state.isLocalClient;
    uploadModalEl.classList.toggle("is-remote-client", isRemote);
    if ($("uploadModalTitle")) {
      $("uploadModalTitle").textContent = state.cloudMode
        ? t("upload.titleCloud")
        : (isRemote ? t("upload.titlePhone") : t("upload.titlePc"));
    }
    if ($("pcUploadSection")) {
      $("pcUploadSection").classList.toggle("hidden", isRemote);
    }
    if ($("directUploadBlock")) {
      $("directUploadBlock").classList.toggle("hidden", !isRemote);
    }
    if ($("cloudUploadNotice")) {
      const hasAnyItems = Number((data.stats && data.stats.total_items) || state.totalItems || 0) > 0;
      $("cloudUploadNotice").classList.toggle("hidden", !state.cloudMode || hasAnyItems);
    }
    if (state.cloudMode) {
      if ($("dropzoneTitle")) $("dropzoneTitle").textContent = t("upload.dropTitleCloud");
      if ($("dropzoneSub")) $("dropzoneSub").textContent = t("upload.dropSubCloud");
    }
  }

  const cs = data.cache_stats || {};
  if ($("cacheSizeText")) {
    $("cacheSizeText").textContent = t("backup.cacheSize", {
      thumbs: formatBytes(cs.thumbs_bytes || 0),
      videos: formatBytes(cs.video_cache_bytes || 0),
    });
  }

  updateBackupStatusUI(data.last_backup_ts, data.backup_telegram_url);
  if ($("restoreDbBtn")) {
    $("restoreDbBtn").classList.toggle("hidden", !state.isLocalClient);
  }

  const heavy = data.heavy || {};
  const heavyCnt = Number(data.heavy_files_count ?? heavy.total_count ?? 0);
  const heavyDirCnt = Number(data.heavy_dir_count ?? heavy.heavy_dir_count ?? 0);
  const heavyExtCnt = Number(data.heavy_external_count ?? heavy.external_count ?? 0);
  state.heavySummary = heavy;
  if ($("heavyFilesCountBadge")) $("heavyFilesCountBadge").textContent = String(heavyCnt);
  state.heavyTopicTitle = heavy.topic_title || (getUiLang() === "en" ? "📥 Files > 50 MB" : "📥 Файлы более 50 МБ");
  const prevRestoreCloudHint = Boolean(state._lastRestoreCloudHint);
  const restoreCloudHint = Boolean(heavy.restore_cloud_hint && !heavy.running);
  state._lastRestoreCloudHint = restoreCloudHint;
  if (restoreCloudHint && !prevRestoreCloudHint) {
    showToast(t("upload.heavyRestoreCloudToast"), 8000);
  }
  const hasWebhookConflict = Boolean(heavy.webhook_conflict && !heavy.running);
  if ($("heavyBox")) {
    $("heavyBox").classList.toggle("hidden", heavyCnt <= 0 && !heavy.running && !restoreCloudHint);
  }
  const isMacHost = state.hostPlatform === "darwin";
  if ($("heavyStatusText")) {
    if (heavy.status_text && (heavy.running || heavy.done > 0 || heavy.pending > 0 || hasWebhookConflict || restoreCloudHint)) {
      $("heavyStatusText").textContent = heavy.status_text;
    } else {
      $("heavyStatusText").innerHTML = t("upload.heavyDesc", { topic: escapeHtml(state.heavyTopicTitle) });
    }
  }
  if ($("heavyPasteHint")) {
    const showHint = Boolean(heavy.running && state.isLocalClient && heavyCnt > 0);
    $("heavyPasteHint").classList.toggle("hidden", !showHint);
    if (showHint) {
      const hintKey = isMacHost ? "upload.heavyHintMac" : "upload.heavyHintWin";
      $("heavyPasteHint").innerHTML = t(hintKey, { topic: escapeHtml(state.heavyTopicTitle) });
    }
  }
  if ($("heavyWarnings")) {
    const warns = [];
    const miss = Number(heavy.missing_count || 0);
    const over2 = Number(heavy.over_2gb_count || 0);
    const over4 = Number(heavy.over_4gb_count || 0);
    if (miss > 0) warns.push(t("upload.heavyWarnOffline", { count: miss }));
    if (over2 > 0) warns.push(t("upload.heavyWarnOver2gb", { count: over2 }));
    if (over4 > 0) warns.push(t("upload.heavyWarnOver4gb", { count: over4 }));
    $("heavyWarnings").classList.toggle("hidden", warns.length === 0);
    if (warns.length > 0) {
      $("heavyWarnings").innerHTML = warns.map((w) => `<div>${escapeHtml(w)}</div>`).join("");
    }
  }
  const hListDetails = $("heavyFilesListDetails");
  const hListSummary = $("heavyFilesListSummary");
  const hListEl = $("heavyFilesList");
  const hFiles = Array.isArray(heavy.files) ? heavy.files : [];
  if (hListDetails && hListSummary && hListEl) {
    if (hFiles.length > 0) {
      const uniqueFolders = new Set(hFiles.map((f) => f.folder || "").filter(Boolean));
      const showFolderTag = uniqueFolders.size > 1;
      const revealTitle = isMacHost ? t("upload.heavyRevealBtn") : t("upload.heavyRevealBtnWin");
      hListSummary.textContent = t("upload.heavyQueueListSummary", { count: hFiles.length });
      hListEl.innerHTML = hFiles
        .map((f, idx) => {
          const folderBadge = showFolderTag && f.folder
            ? `<span class="heavy-file-folder" title="${escapeHtml(f.folder)}">${escapeHtml(f.folder)}</span>`
            : "";
          const rowIndex = Number.isInteger(f.index) ? f.index : idx;
          const pendingAttr = f.pending_id != null ? ` data-pending-id="${escapeHtml(String(f.pending_id))}"` : "";
          const revealBtn = (state.isLocalClient && f.exists !== false)
            ? `<button type="button" class="heavy-file-reveal-btn" data-heavy-idx="${rowIndex}"${pendingAttr} title="${escapeHtml(revealTitle)}" aria-label="${escapeHtml(revealTitle)}">↗</button>`
            : "";
          return `<div class="heavy-file-row"><span class="heavy-file-name" title="${escapeHtml(f.name || "")}">${f.copied ? '<span class="heavy-file-copied">✓</span>' : ""}${escapeHtml(f.name || "")}</span>${folderBadge}<span class="heavy-file-meta">${escapeHtml(formatBytes(f.size || 0))}</span>${revealBtn}</div>`;
        })
        .join("");
      hListEl.querySelectorAll(".heavy-file-reveal-btn").forEach((btn) => {
        btn.onclick = async (e) => {
          e.preventDefault();
          e.stopPropagation();
          btn.disabled = true;
          try {
            const payload = {};
            const pid = btn.getAttribute("data-pending-id");
            const hIdx = Number(btn.getAttribute("data-heavy-idx"));
            if (pid !== null && pid !== "") payload.pending_id = Number(pid);
            else if (Number.isInteger(hIdx)) payload.index = hIdx;
            await api("/api/heavy/reveal", { method: "POST", body: JSON.stringify(payload) });
          } catch (err) {
            showToast(err.message, 5000);
          } finally {
            btn.disabled = false;
          }
        };
      });
      hListDetails.classList.remove("hidden");
    } else {
      hListDetails.classList.add("hidden");
      hListDetails.open = false;
      hListEl.innerHTML = "";
    }
  }
  const allCopied = Boolean(heavy.all_copied && heavyCnt > 0);
  if ($("heavyAllCopiedNote")) {
    $("heavyAllCopiedNote").classList.toggle("hidden", !(heavy.running && allCopied));
  }
  if ($("heavyLastEvent")) {
    if (heavy.last_event) {
      $("heavyLastEvent").textContent = t("upload.heavyLastEvent", { name: heavy.last_event });
      $("heavyLastEvent").classList.remove("hidden");
    } else {
      $("heavyLastEvent").classList.add("hidden");
    }
  }
  if ($("heavyRestoreCloudNote")) {
    $("heavyRestoreCloudNote").classList.toggle("hidden", !restoreCloudHint);
  }
  if ($("prepareHeavyBtn")) {
    const showPrepare = !heavy.running && heavyCnt > 0;
    $("prepareHeavyBtn").classList.toggle("hidden", !showPrepare);
    $("prepareHeavyBtn").disabled = Boolean(heavy.running);
    $("prepareHeavyBtn").textContent = heavy.running
      ? t("upload.heavyRunningBtn")
      : (hasWebhookConflict ? t("upload.heavySwitchBtn") : t("upload.heavyPrepareBtn"));
  }
  if ($("copyHeavyBatchBtn")) {
    const copyBtn = $("copyHeavyBatchBtn");
    const showCopy = Boolean(heavy.running && state.isLocalClient && heavyCnt > 0);
    copyBtn.classList.toggle("hidden", !showCopy);
    if (showCopy) {
      const batchSize = Number(heavy.batch_size || 50);
      const nextStart = Number(heavy.next_batch_start || 1);
      const nextEnd = Number(heavy.next_batch_end || Math.min(batchSize, heavyCnt));
      const copiedCnt = Number(heavy.copied_count || 0);
      if (allCopied) {
        copyBtn.classList.remove("btn-primary");
        copyBtn.textContent = t("upload.heavyCopyAgainBtn", { count: heavyCnt });
      } else {
        copyBtn.classList.add("btn-primary");
        if (heavyCnt <= batchSize && copiedCnt === 0) {
          copyBtn.textContent = t("upload.heavyCopyAllBtn", { count: heavyCnt });
        } else {
          copyBtn.textContent = t("upload.heavyCopyBatchBtn", { start: nextStart, end: nextEnd, total: heavyCnt });
        }
      }
      copyBtn.disabled = false;
    }
  }
  if ($("openHeavyTgBtn")) {
    const hUrl = (heavy && heavy.topic_telegram_url) || "";
    const showHeavyTg = Boolean(state.isLocalClient && heavyCnt > 0 && hUrl);
    $("openHeavyTgBtn").classList.toggle("hidden", !showHeavyTg);
    $("openHeavyTgBtn").href = hUrl || "#";
  }
  if ($("revealHeavyFilesBtn")) {
    const revealBtn = $("revealHeavyFilesBtn");
    revealBtn.classList.toggle("hidden", !(state.isLocalClient && heavyCnt > 0));
    revealBtn.textContent = isMacHost ? t("upload.heavyRevealBtn") : t("upload.heavyRevealBtnWin");
  }
  if ($("stopHeavyBtn")) {
    $("stopHeavyBtn").classList.toggle("hidden", !heavy.running);
  }
  if ($("clearHeavyExternalBtn")) {
    $("clearHeavyExternalBtn").classList.toggle("hidden", !(state.isLocalClient && !heavy.running && heavyExtCnt > 0));
  }
}

function syncInboxDetailsState() {}

async function refreshStatus() {
  const data = await api("/api/status");
  updateToolsAndLocalUI(data);
  const auth = data.auth || {};
  state.forumId = (auth && (auth.forum_id || auth.bot_chat_id)) || null;

  if (!auth.authorized) {
    $("authScreen").classList.remove("hidden");
    $("appShell").classList.add("hidden");
    $("mobileNav").classList.add("hidden");
    return;
  }

  $("authScreen").classList.add("hidden");
  $("appShell").classList.remove("hidden");
  if (!state.selectMode) $("mobileNav").classList.remove("hidden");

  const u = auth.user || {};
  $("userBadge").textContent = u.username ? `@${u.username}` : (u.first_name || "Telegram");

  state.stats = data.stats || {};
  updateStatsUI(state.stats);
  updateBannerUI(data.upload, data.heavy);

  await Promise.all([loadTopics(), loadAlbums(), loadYears(), loadMemories()]);
  await loadCurrentScreen();
}

function scheduleNextPoll(delayMs) {
  if (state.pollTimer) clearTimeout(state.pollTimer);
  state.pollTimer = setTimeout(pollBackgroundStatus, delayMs);
}

async function pollBackgroundStatus() {
  if (state.cloudMode || document.hidden || $("appShell").classList.contains("hidden")) {
    scheduleNextPoll(2500);
    return;
  }
  let nextDelay = 2500;
  try {
    const prevTotal = Number(state.stats && state.stats.total_items !== undefined ? state.stats.total_items : -1);
    const prevTrash = Number(state.stats && state.stats.total_trash !== undefined ? state.stats.total_trash : -1);
    const data = await api("/api/status");
    updateToolsAndLocalUI(data);
    syncInboxDetailsState(data.inbox_count);
    state.stats = data.stats || {};
    updateStatsUI(state.stats);
    const nextTotal = Number(state.stats.total_items || 0);
    const nextTrash = Number(state.stats.total_trash || 0);
    const statsChanged = prevTotal >= 0 && (nextTotal !== prevTotal || nextTrash !== prevTrash);
    const isMediaJobRunning = Boolean(
      (data.upload && data.upload.running)
      || (data.heavy && data.heavy.running)
    );
    if (data.upload && data.upload.running && !data.upload.paused) {
      nextDelay = 900;
    }
    const mediaJobJustFinished = state.wasUploadBusy && !isMediaJobRunning;
    state.wasUploadBusy = isMediaJobRunning;
    updateBannerUI(data.upload, data.heavy);

    // Only refresh topics/albums/years/gallery when items actually changed or a media upload job ran/finished.
    // Never rebuild gallery DOM while Lightbox is open or while selecting items!
    if (statsChanged || isMediaJobRunning || mediaJobJustFinished) {
      await Promise.all([loadTopics(), loadAlbums(), loadYears(), statsChanged ? loadMemories() : Promise.resolve()]);
      const lbOpen = $("lightbox") && !$("lightbox").classList.contains("hidden");
      const storyOpen = state.story && state.story.open;
      if (state.view === "trash") {
        if (prevTrash >= 0 && nextTrash !== prevTrash) await renderTrashScreen();
      } else if (!["places", "similar"].includes(state.view) && (statsChanged || (mediaJobJustFinished && state.items.length < 300))) {
        if (lbOpen || storyOpen || state.selectMode) {
          state.pendingGalleryReload = true;
        } else {
          state.pendingGalleryReload = false;
          await loadItems(true);
        }
      }
    }
  } catch (_) {}
  scheduleNextPoll(nextDelay);
}

function formatLocalBackupDate(ts) {
  const num = Number(ts);
  if (!Number.isFinite(num) || num <= 0) return "";
  const d = new Date(num * 1000);
  if (Number.isNaN(d.getTime())) return "";
  const pad = (n) => String(n).padStart(2, "0");
  const hhmm = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
  const now = new Date();
  const sameDay = (a, b) =>
    a.getFullYear() === b.getFullYear() &&
    a.getMonth() === b.getMonth() &&
    a.getDate() === b.getDate();
  if (sameDay(d, now)) return t("backup.todayAt", { time: hhmm });
  const yest = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
  if (sameDay(d, yest)) return t("backup.yesterdayAt", { time: hhmm });
  const dateStr = getUiLang() === "en"
    ? d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })
    : `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${d.getFullYear()}`;
  return t("backup.dateAt", { date: dateStr, time: hhmm });
}

function updateBackupStatusUI(ts, backupUrl = undefined) {
  state.lastBackupTs = ts || null;
  if (backupUrl !== undefined) {
    state.backupTelegramUrl = backupUrl || "";
  }
  const formatted = formatLocalBackupDate(ts);
  const shortText = formatted ? t("backup.shortAt", { date: formatted }) : t("backup.shortNone");
  const modalText = formatted
    ? t("backup.modalAt", { date: formatted })
    : t("backup.modalNone");

  if ($("backupFooterText")) $("backupFooterText").textContent = shortText;
  const dot = $("backupFooterStatus") ? $("backupFooterStatus").querySelector(".backup-dot") : null;
  if (dot) dot.classList.toggle("is-ok", Boolean(formatted));
  if ($("backupModalStatus")) $("backupModalStatus").textContent = modalText;
  if ($("mobileBackupStatus")) $("mobileBackupStatus").textContent = shortText;
  const tgBtn = $("openBackupTgBtn");
  if (tgBtn) {
    const url = state.backupTelegramUrl || "";
    tgBtn.classList.toggle("hidden", !url);
    tgBtn.href = url || "#";
  }
}

function updateStatsUI(stats) {
  $("countAll").textContent = stats.total_items || 0;
  $("countFavorites").textContent = stats.total_favorites || 0;
  $("countPhotos").textContent = Math.max(0, (stats.total_photos || 0) - (stats.total_screenshots || 0));
  $("countVideos").textContent = stats.total_videos || 0;
  $("countScreenshots").textContent = stats.total_screenshots || 0;
  $("countPlaces").textContent = stats.total_places || 0;
  if ($("countTrash")) $("countTrash").textContent = stats.total_trash || 0;
  $("storageStats").textContent = t("stats.summary", {
    files: pluralFiles(stats.total_items || 0),
    size: formatBytes(stats.total_size || 0),
  });
}

function updateBannerUI(upload, heavyState = null) {
  const banner = $("statusBanner");
  const pauseBtn = $("pauseUploadBtn");
  const stopBtn = $("stopUploadBtn");
  const heavyBtn = $("bannerHeavyBtn");
  const progTrack = banner ? banner.querySelector(".progress-bar") : null;
  const heavyCount = Number((heavyState && heavyState.total_count) ?? (state.heavySummary && state.heavySummary.total_count) ?? 0);
  if (heavyBtn) {
    const showHeavyBtn = Boolean(state.isLocalClient && heavyCount > 0 && upload && upload.running && !state.deleting);
    heavyBtn.classList.toggle("hidden", !showHeavyBtn);
    heavyBtn.classList.remove("btn-primary");
    if (showHeavyBtn) heavyBtn.textContent = t("banner.heavyBtn", { count: heavyCount });
  }
  const fill = $("statusProgressFill");
  const pctEl = $("statusProgressPct");
  if (state.deleting) {
    banner.classList.remove("hidden");
    if (progTrack) progTrack.classList.remove("hidden");
    pauseBtn.classList.add("hidden");
    if (stopBtn) stopBtn.classList.add("hidden");
    $("statusBannerText").textContent = state.deleteText || t("banner.deleting");
    const delPct = Math.max(0, Math.min(100, Math.round(Number(state.deletePct || 8))));
    if (fill) {
      fill.classList.remove("is-indeterminate");
      fill.classList.add("is-active");
      fill.style.width = `${delPct}%`;
    }
    if (pctEl) {
      pctEl.classList.remove("hidden");
      pctEl.textContent = `${delPct}%`;
    }
    return;
  }
  if (upload && upload.running) {
    banner.classList.remove("hidden");
    if (progTrack) progTrack.classList.remove("hidden");
    pauseBtn.classList.remove("hidden");
    pauseBtn.textContent = upload.paused ? t("banner.resume") : t("banner.pause");
    pauseBtn.classList.toggle("btn-primary", Boolean(upload.paused));
    if (stopBtn) {
      stopBtn.classList.remove("hidden");
      stopBtn.disabled = Boolean(state.stopRequestedUI);
      stopBtn.textContent = state.stopRequestedUI ? t("banner.stopping") : t("banner.stop");
    }
    $("statusBannerText").textContent = upload.status_text || t("banner.uploading");
    const processed = (upload.done || 0) + (upload.skipped || 0) + (upload.failed || 0) + (upload.heavy || 0);
    const bytesTotal = Number(upload.bytes_total || 0);
    const bytesSent = Number(upload.bytes_sent || 0);
    let pct = 0;
    if (bytesTotal > 0) {
      pct = Math.max(0, Math.min(100, Math.round((Math.min(bytesSent, bytesTotal) / bytesTotal) * 100)));
    } else if (upload.total > 0) {
      pct = Math.max(0, Math.min(100, Math.round((processed / upload.total) * 100)));
    }
    if (fill) {
      const isActivelyUploading = !upload.paused;
      const showIndeterminate = isActivelyUploading && pct <= 0;
      fill.classList.toggle("is-active", isActivelyUploading && !showIndeterminate);
      fill.classList.toggle("is-indeterminate", showIndeterminate);
      fill.style.width = showIndeterminate ? "36%" : `${isActivelyUploading ? Math.max(4, pct) : pct}%`;
    }
    if (pctEl) {
      pctEl.classList.remove("hidden");
      pctEl.textContent = `${pct}%`;
    }
  } else if (heavyState && heavyState.running) {
    state.stopRequestedUI = false;
    banner.classList.remove("hidden");
    if (progTrack) progTrack.classList.remove("hidden");
    pauseBtn.classList.add("hidden");
    if (stopBtn) stopBtn.classList.add("hidden");
    $("statusBannerText").textContent = heavyState.status_text || t("banner.heavyWaiting");
    const pct = heavyState.total > 0 ? Math.max(8, Math.round((heavyState.done / heavyState.total) * 100)) : 12;
    if (fill) {
      fill.classList.remove("is-indeterminate");
      fill.classList.add("is-active");
      fill.style.width = `${pct}%`;
    }
    if (pctEl) pctEl.classList.add("hidden");
  } else if (state.isLocalClient && heavyCount > 0) {
    state.stopRequestedUI = false;
    banner.classList.remove("hidden");
    if (progTrack) progTrack.classList.add("hidden");
    pauseBtn.classList.add("hidden");
    if (stopBtn) stopBtn.classList.add("hidden");
    if (fill) fill.classList.remove("is-active", "is-indeterminate");
    if (pctEl) pctEl.classList.add("hidden");
    $("statusBannerText").textContent = t("banner.heavyPendingNotice", { count: heavyCount });
    if (heavyBtn) {
      heavyBtn.classList.remove("hidden");
      heavyBtn.classList.add("btn-primary");
      heavyBtn.textContent = t("banner.heavyBtn", { count: heavyCount });
    }
  } else {
    state.stopRequestedUI = false;
    banner.classList.add("hidden");
    if (progTrack) progTrack.classList.remove("hidden");
    if (stopBtn) stopBtn.classList.add("hidden");
    if (fill) fill.classList.remove("is-active", "is-indeterminate");
    if (pctEl) pctEl.classList.add("hidden");
  }
}

async function loadYears() {
  state.years = await api("/api/years");
  renderYearsBar();
}

function bindHorizontalDesktopScroll(el) {
  if (!el || el.dataset.hscrollBound === "1") return;
  el.dataset.hscrollBound = "1";

  let wrap = el.parentElement;
  if (!wrap || !wrap.classList.contains("hscroll-wrap")) {
    wrap = document.createElement("div");
    wrap.className = "hscroll-wrap";
    if (el.parentNode) {
      el.parentNode.insertBefore(wrap, el);
      wrap.appendChild(el);
    }
  }

  let prevBtn = wrap.querySelector(".hscroll-arrow.prev");
  let nextBtn = wrap.querySelector(".hscroll-arrow.next");
  if (!prevBtn) {
    prevBtn = document.createElement("button");
    prevBtn.type = "button";
    prevBtn.className = "hscroll-arrow prev hidden";
    prevBtn.setAttribute("aria-label", "Scroll left");
    prevBtn.textContent = "‹";
    wrap.appendChild(prevBtn);
  }
  if (!nextBtn) {
    nextBtn = document.createElement("button");
    nextBtn.type = "button";
    nextBtn.className = "hscroll-arrow next hidden";
    nextBtn.setAttribute("aria-label", "Scroll right");
    nextBtn.textContent = "›";
    wrap.appendChild(nextBtn);
  }

  const updateArrows = () => {
    const isHidden = el.classList.contains("hidden");
    const overflow = !isHidden && el.scrollWidth > el.clientWidth + 2;
    el.classList.toggle("is-scrollable", overflow);
    const canPrev = overflow && el.scrollLeft > 2;
    const canNext = overflow && el.scrollLeft < el.scrollWidth - el.clientWidth - 2;
    prevBtn.classList.toggle("hidden", !canPrev);
    nextBtn.classList.toggle("hidden", !canNext);
    wrap.classList.toggle("has-prev", canPrev);
    wrap.classList.toggle("has-next", canNext);
  };
  el._updateHScrollArrows = updateArrows;

  prevBtn.onclick = (e) => {
    e.stopPropagation();
    el.scrollBy({ left: -Math.max(160, Math.round(el.clientWidth * 0.7)), behavior: "smooth" });
  };
  nextBtn.onclick = (e) => {
    e.stopPropagation();
    el.scrollBy({ left: Math.max(160, Math.round(el.clientWidth * 0.7)), behavior: "smooth" });
  };

  el.addEventListener("scroll", updateArrows, { passive: true });
  el.addEventListener("wheel", (e) => {
    if (el.scrollWidth <= el.clientWidth + 2) return;
    if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) {
      e.preventDefault();
      el.scrollLeft += e.deltaY;
    }
  }, { passive: false });

  let dragging = false;
  let moved = false;
  let startX = 0;
  let startScroll = 0;
  el.addEventListener("mousedown", (e) => {
    if (e.button !== 0 || el.scrollWidth <= el.clientWidth + 2) return;
    dragging = true;
    moved = false;
    startX = e.clientX;
    startScroll = el.scrollLeft;
    el.classList.add("is-dragging");
  });
  window.addEventListener("mousemove", (e) => {
    if (!dragging) return;
    const dx = e.clientX - startX;
    if (Math.abs(dx) > 6) moved = true;
    el.scrollLeft = startScroll - dx;
  });
  window.addEventListener("mouseup", () => {
    if (!dragging) return;
    dragging = false;
    el.classList.remove("is-dragging");
    if (moved) {
      el.dataset.suppressClick = "1";
      setTimeout(() => { delete el.dataset.suppressClick; }, 60);
    }
  });
  el.addEventListener("click", (e) => {
    if (el.dataset.suppressClick === "1") {
      e.preventDefault();
      e.stopPropagation();
    }
  }, true);

  if (typeof ResizeObserver !== "undefined") {
    const ro = new ResizeObserver(updateArrows);
    ro.observe(el);
  } else {
    window.addEventListener("resize", updateArrows, { passive: true });
  }
  requestAnimationFrame(updateArrows);
}

function renderYearsBar() {
  const bar = $("yearsBar");
  const show = state.years.length > 1
    && !["places", "similar", "trash"].includes(state.view)
    && state.topicId === null
    && state.albumId === null
    && !(state.mobileTab === "collections" && !state.inCollectionDetail);
  const prevScroll = bar.scrollLeft;
  bar.classList.toggle("hidden", !show);
  if (!show) {
    if (bar._updateHScrollArrows) bar._updateHScrollArrows();
    return;
  }

  bar.innerHTML = "";
  const allBtn = document.createElement("button");
  allBtn.className = "year-pill" + (state.year === null ? " active" : "");
  allBtn.textContent = t("nav.allYears");
  allBtn.onclick = () => { if (state.selectMode) setSelectMode(false); state.year = null; renderYearsBar(); loadItems(true); };
  bar.appendChild(allBtn);

  for (const y of state.years) {
    const btn = document.createElement("button");
    btn.className = "year-pill" + (state.year === y.year ? " active" : "");
    btn.textContent = `${y.year} (${y.count})`;
    btn.onclick = () => { if (state.selectMode) setSelectMode(false); state.year = y.year; renderYearsBar(); loadItems(true); };
    bar.appendChild(btn);
  }
  bar.scrollLeft = prevScroll;
  bindHorizontalDesktopScroll(bar);
  const activeBtn = bar.querySelector(".year-pill.active");
  if (activeBtn && typeof activeBtn.scrollIntoView === "function") {
    try { activeBtn.scrollIntoView({ inline: "nearest", block: "nearest", behavior: "smooth" }); } catch (_) {}
  }
  if (bar._updateHScrollArrows) requestAnimationFrame(bar._updateHScrollArrows);
}

async function loadMemories() {
  try {
    const data = await api("/api/memories");
    state.memories = (data.items || []).filter((m) => m.media_type === "photo");
    renderMemories();
  } catch (_) {}
}

function renderMemories() {
  const wrap = $("memoriesWrap");
  const show = state.memories.length > 0
    && state.view === "all"
    && state.topicId === null
    && state.albumId === null
    && state.year === null
    && !state.search.trim()
    && !(state.mobileTab === "collections" && !state.inCollectionDetail);

  wrap.classList.toggle("hidden", !show);
  if (!show) return;

  // Group memories into 1 story card per year (newest year first)
  const byYear = new Map();
  for (const m of state.memories) {
    const yr = String((m.taken_at || "").slice(0, 4) || "0");
    if (!byYear.has(yr)) byYear.set(yr, []);
    byYear.get(yr).push(m);
  }
  const groups = Array.from(byYear.entries())
    .sort((a, b) => Number(b[0]) - Number(a[0]))
    .map(([year, items]) => ({
      year,
      yearsAgo: items[0].years_ago || Math.max(1, new Date().getFullYear() - Number(year)),
      dateLabel: formatDayHeader(items[0].taken_at),
      cover: (items.find((x) => x.thumb_path) || items[0]).thumb_path || "",
      items,
    }));
  state.memoryGroups = groups;

  wrap.innerHTML = `<div class="memories-title">${escapeHtml(t("memories.title"))}</div><div class="memories-row" id="memoriesRow"></div>`;
  const row = $("memoriesRow");
  groups.forEach((g, gi) => {
    const card = document.createElement("div");
    card.className = "memory-card";
    card.innerHTML = `
      ${g.cover ? `<img src="/api/thumbs/${encodeURIComponent(g.cover)}" alt="" loading="lazy" decoding="async" />` : ""}
      <div class="memory-count-badge">${g.items.length}</div>
      <div class="memory-overlay">
        <div class="memory-years">${escapeHtml(pluralYears(g.yearsAgo))}</div>
        <div class="memory-date">${escapeHtml(g.dateLabel)}</div>
      </div>
    `;
    card.onclick = () => openStoryViewer(gi, 0);
    row.appendChild(card);
  });
  bindHorizontalDesktopScroll(row);
}

/* Stories / Slideshow Player for "On This Day" */
function stopStoryTimer() {
  if (state.story.rafId) {
    cancelAnimationFrame(state.story.rafId);
    state.story.rafId = null;
  }
}

function updateStoryPauseIcon() {
  const btn = $("storyPauseBtn");
  if (!btn) return;
  btn.innerHTML = state.story.paused
    ? `<svg class="sf-icon" viewBox="0 0 24 24"><path d="M8 5v14l11-7z" fill="currentColor"/></svg>`
    : `<svg class="sf-icon" viewBox="0 0 24 24"><rect x="6" y="5" width="4" height="14" rx="1"/><rect x="14" y="5" width="4" height="14" rx="1"/></svg>`;
}

function openStoryViewer(groupIdx, slideIdx = 0) {
  if (!state.memoryGroups.length) return;
  state.story.open = true;
  state.story.groupIdx = Math.max(0, Math.min(groupIdx, state.memoryGroups.length - 1));
  state.story.slideIdx = slideIdx;
  state.story.paused = false;
  state.story.holdPaused = false;
  const viewer = $("storyViewer");
  const card = $("storyCard");
  if (card) {
    card.style.transition = "";
    card.style.transform = "";
    card.style.borderRadius = "";
  }
  viewer.style.background = "";
  viewer.classList.remove("hidden");
  updateStoryPauseIcon();
  renderStorySlide("open");
}

function closeStoryViewer(opts = {}) {
  if (state.storyCloseTimer) {
    clearTimeout(state.storyCloseTimer);
    state.storyCloseTimer = null;
  }
  stopStoryTimer();
  const wasOpen = state.story.open;
  state.story.open = false;
  state.story.holdPaused = false;
  if (wasOpen && opts && opts.fromTouch) {
    state.suppressClickUntil = Math.max(state.suppressClickUntil, Date.now() + 450);
  }
  const backdrop = $("storyBackdrop");
  if (backdrop) backdrop.style.backgroundImage = "none";
  const card = $("storyCard");
  if (card) {
    card.style.transition = "";
    card.style.transform = "";
    card.style.borderRadius = "";
    card.classList.remove("story-anim-group-next", "story-anim-group-prev", "story-anim-open");
  }
  const viewer = $("storyViewer");
  viewer.style.background = "";
  viewer.classList.add("hidden");
}

function triggerStoryAnimation(el, cls) {
  if (!el || !cls) return;
  el.classList.remove(
    "story-anim-open",
    "story-anim-slide-next",
    "story-anim-slide-prev",
    "story-anim-group-next",
    "story-anim-group-prev"
  );
  // Force reflow so rapid taps replay the transition smoothly
  void el.offsetWidth;
  el.classList.add(cls);
}

function preloadNextStoryThumb() {
  const g = state.memoryGroups[state.story.groupIdx];
  if (!g) return;
  let nextItem = null;
  if (state.story.slideIdx + 1 < g.items.length) {
    nextItem = g.items[state.story.slideIdx + 1];
  } else if (state.story.groupIdx + 1 < state.memoryGroups.length) {
    const ng = state.memoryGroups[state.story.groupIdx + 1];
    if (ng && ng.items.length) nextItem = ng.items[0];
  }
  if (!nextItem) return;
  if (nextItem.thumb_path) {
    const pre = new Image();
    pre.src = `/api/thumbs/${encodeURIComponent(nextItem.thumb_path)}`;
  }
  if (nextItem.media_type === "photo" && !isTelegramOnly(nextItem)) {
    const preFull = new Image();
    preFull.src = `/api/items/${nextItem.id}/stream`;
  }
}

function renderStorySlide(transition = "") {
  stopStoryTimer();
  const g = state.memoryGroups[state.story.groupIdx];
  if (!g || !g.items.length) { closeStoryViewer(); return; }
  const sIdx = Math.max(0, Math.min(state.story.slideIdx, g.items.length - 1));
  state.story.slideIdx = sIdx;
  const item = g.items[sIdx];

  const yearCountHint = state.memoryGroups.length > 1
    ? t("story.yearCounter", { cur: state.story.groupIdx + 1, all: state.memoryGroups.length })
    : "";
  $("storyTitle").textContent = `${pluralYears(g.yearsAgo)} (${g.year})`;
  $("storySub").textContent = t("story.sub", { date: g.dateLabel, idx: sIdx + 1, total: g.items.length, years: yearCountHint });
  $("storyFavBtn").classList.toggle("btn-fav-active", Boolean(item.is_favorite));

  // Build segmented top bars (GPU scaleX, zero layout reflow per frame)
  const bars = $("storyBars");
  bars.innerHTML = "";
  let activeBarEl = null;
  g.items.forEach((_, idx) => {
    const track = document.createElement("div");
    track.className = "story-bar-track";
    const fill = document.createElement("div");
    fill.className = "story-bar-fill";
    fill.style.transform = idx < sIdx ? "scaleX(1)" : "scaleX(0)";
    if (idx === sIdx) {
      fill.id = "storyActiveBar";
      activeBarEl = fill;
    }
    track.appendChild(fill);
    bars.appendChild(track);
  });

  const thumbUrl = item.thumb_path ? `/api/thumbs/${encodeURIComponent(item.thumb_path)}` : "";
  const backdrop = $("storyBackdrop");
  if (backdrop) {
    backdrop.style.backgroundImage = thumbUrl ? `url("${thumbUrl}")` : "none";
  }

  const card = $("storyCard");
  const img = $("storyImage");

  state.story.elapsedMs = 0;
  state.story.lastTick = performance.now();

  const mySlideToken = (state.story._slideToken = (state.story._slideToken || 0) + 1);
  img.classList.remove("hidden");
  img.src = thumbUrl;
  if (!isTelegramOnly(item)) {
    const fullUrl = `/api/items/${item.id}/stream`;
    const hiImg = new Image();
    hiImg.onload = () => {
      if (state.story._slideToken !== mySlideToken || !state.story.open) return;
      if (!hiImg.naturalWidth) return;
      img.src = fullUrl;
    };
    hiImg.onerror = () => {};
    hiImg.src = fullUrl;
  }

  if (transition === "open") {
    triggerStoryAnimation(card, "story-anim-open");
  } else if (transition === "group-next") {
    triggerStoryAnimation(card, "story-anim-group-next");
  } else if (transition === "group-prev") {
    triggerStoryAnimation(card, "story-anim-group-prev");
  } else if (transition === "slide-next") {
    triggerStoryAnimation(img, "story-anim-slide-next");
  } else if (transition === "slide-prev") {
    triggerStoryAnimation(img, "story-anim-slide-prev");
  }

  preloadNextStoryThumb();

  const tick = (now) => {
    if (!state.story.open) return;
    const dt = Math.min(now - state.story.lastTick, 120);
    state.story.lastTick = now;
    if (!document.hidden && !state.story.paused && !state.story.holdPaused) {
      if (isPlayableVideo) {
        if (vid.duration && !isNaN(vid.duration) && activeBarEl) {
          const ratio = Math.min(1, Math.max(0, vid.currentTime / vid.duration));
          activeBarEl.style.transform = `scaleX(${ratio})`;
        }
      } else {
        state.story.elapsedMs += dt;
        const ratio = Math.min(1, state.story.elapsedMs / state.story.durationMs);
        if (activeBarEl) activeBarEl.style.transform = `scaleX(${ratio})`;
        if (state.story.elapsedMs >= state.story.durationMs) {
          nextStorySlide();
          return;
        }
      }
    }
    state.story.rafId = requestAnimationFrame(tick);
  };
  state.story.rafId = requestAnimationFrame(tick);
}

function nextStorySlide(fromTouch = false) {
  const g = state.memoryGroups[state.story.groupIdx];
  if (!g) { closeStoryViewer({ fromTouch }); return; }
  if (state.story.slideIdx + 1 < g.items.length) {
    state.story.slideIdx += 1;
    renderStorySlide("slide-next");
  } else if (state.story.groupIdx + 1 < state.memoryGroups.length) {
    state.story.groupIdx += 1;
    state.story.slideIdx = 0;
    renderStorySlide("group-next");
  } else {
    closeStoryViewer({ fromTouch });
  }
}

function prevStorySlide() {
  if (state.story.slideIdx > 0) {
    state.story.slideIdx -= 1;
    renderStorySlide("slide-prev");
  } else if (state.story.groupIdx > 0) {
    state.story.groupIdx -= 1;
    const prevG = state.memoryGroups[state.story.groupIdx];
    state.story.slideIdx = Math.max(0, prevG.items.length - 1);
    renderStorySlide("group-prev");
  } else {
    renderStorySlide("slide-prev");
  }
}

function switchStoryGroup(delta, fromTouch = false) {
  const nextGroup = state.story.groupIdx + delta;
  if (nextGroup < 0) {
    renderStorySlide("slide-prev");
    return;
  }
  if (nextGroup >= state.memoryGroups.length) {
    closeStoryViewer({ fromTouch });
    return;
  }
  state.story.groupIdx = nextGroup;
  state.story.slideIdx = 0;
  renderStorySlide(delta > 0 ? "group-next" : "group-prev");
}

function bindStoryGestures() {
  const viewer = $("storyViewer");
  const card = $("storyCard");
  if (!viewer || !card) return;

  let startX = 0;
  let startY = 0;
  let startTime = 0;
  let active = false;
  let swipingDown = false;
  let holdTimer = null;
  let didHold = false;
  let lastTouchEnd = 0;

  const isInteractiveTarget = (target, clientY) => {
    if (!target) return false;
    return Boolean(target.closest(".story-header, .story-actions, button, a"));
  };

  const clearHold = () => {
    if (holdTimer) { clearTimeout(holdTimer); holdTimer = null; }
    if (state.story.holdPaused) {
      state.story.holdPaused = false;
      state.story.lastTick = performance.now();
    }
  };

  const navigateByTapX = (clientX, fromTouch = false) => {
    const w = window.innerWidth || card.clientWidth || 1;
    if (clientX < w * 0.34) prevStorySlide();
    else nextStorySlide(fromTouch);
  };

  card.addEventListener("touchstart", (e) => {
    if (!state.story.open || e.touches.length !== 1) return;
    const t = e.touches[0];
    if (isInteractiveTarget(e.target, t.clientY)) return;
    active = true;
    swipingDown = false;
    didHold = false;
    startX = t.clientX;
    startY = t.clientY;
    startTime = Date.now();
    holdTimer = setTimeout(() => {
      if (!active || swipingDown) return;
      didHold = true;
      state.story.holdPaused = true;
    }, 200);
  }, { passive: true });

  card.addEventListener("touchmove", (e) => {
    if (!active || e.touches.length !== 1) return;
    const t = e.touches[0];
    const dx = t.clientX - startX;
    const dy = t.clientY - startY;
    if (Math.hypot(dx, dy) > 12) clearHold();
    if (!swipingDown && dy > 16 && dy > Math.abs(dx) * 1.25) {
      swipingDown = true;
      card.style.transition = "none";
    }
    if (swipingDown) {
      const pull = Math.max(0, dy);
      const scale = Math.max(0.84, 1 - pull / 900);
      const radius = Math.min(34, pull / 5);
      card.style.transform = `translate3d(0, ${pull}px, 0) scale(${scale})`;
      card.style.borderRadius = `${radius}px`;
      viewer.style.background = `rgba(0, 0, 0, ${Math.max(0.18, 0.98 - pull / 420)})`;
    }
  }, { passive: true });

  const finishTouch = (e) => {
    if (!active) return;
    active = false;
    lastTouchEnd = Date.now();
    const wasHold = didHold;
    clearHold();
    const t = (e.changedTouches && e.changedTouches[0]) || null;
    const dx = t ? t.clientX - startX : 0;
    const dy = t ? t.clientY - startY : 0;

    if (swipingDown) {
      swipingDown = false;
      if (dy > 95) {
        if (e.cancelable) e.preventDefault();
        card.style.transition = "transform 0.22s cubic-bezier(0.2, 0.8, 0.2, 1), opacity 0.2s ease";
        card.style.transform = "translate3d(0, 100%, 0) scale(0.85)";
        if (state.storyCloseTimer) clearTimeout(state.storyCloseTimer);
        state.storyCloseTimer = setTimeout(() => {
          state.storyCloseTimer = null;
          if (viewer.classList.contains("hidden")) return;
          closeStoryViewer({ fromTouch: true });
        }, 180);
      } else {
        card.style.transition = "transform 0.24s cubic-bezier(0.2, 0.8, 0.2, 1), border-radius 0.24s ease";
        card.style.transform = "";
        card.style.borderRadius = "";
        viewer.style.background = "";
      }
      return;
    }

    if (wasHold) {
      if (e.cancelable) e.preventDefault();
      return;
    }

    // Horizontal swipe switches between year stories (or slides if only 1 year)
    if (Math.abs(dx) > 48 && Math.abs(dx) > Math.abs(dy) * 1.15) {
      if (e.cancelable) e.preventDefault();
      if (state.memoryGroups.length > 1) switchStoryGroup(dx < 0 ? 1 : -1, true);
      else if (dx < 0) nextStorySlide(true);
      else prevStorySlide();
      return;
    }

    // Short tap anywhere (including black area left/right of vertical photo) advances/rewinds
    if (Math.hypot(dx, dy) < 16 && Date.now() - startTime < 350 && t) {
      if (e.cancelable) e.preventDefault();
      navigateByTapX(t.clientX, true);
    }
  };

  card.addEventListener("touchend", finishTouch, { passive: false });
  card.addEventListener("touchcancel", finishTouch, { passive: true });

  // Desktop / mouse click navigation across entire story viewport (no accidental close on black sides)
  card.addEventListener("click", (e) => {
    if (!state.story.open) return;
    if (Date.now() - lastTouchEnd < 450) return;
    if (isInteractiveTarget(e.target, e.clientY)) return;
    navigateByTapX(e.clientX);
  });
}

function toggleStoryPause() {
  state.story.paused = !state.story.paused;
  state.story.lastTick = performance.now();
  updateStoryPauseIcon();
}

async function downloadAlbumById(album) {
  if (!album || !album.id) return;
  try {
    const allItems = [];
    let offset = 0;
    const pageLimit = 1000;
    for (let page = 0; page < 20; page++) {
      const qs = new URLSearchParams({ album_id: String(album.id), limit: String(pageLimit), offset: String(offset) });
      const data = await api(`/api/items?${qs.toString()}`);
      const batch = (data && Array.isArray(data.items)) ? data.items : [];
      allItems.push(...batch);
      if (batch.length < pageLimit || (data && !data.has_more)) break;
      offset += batch.length;
    }
    if (!allItems.length) {
      showToast(t("album.emptyDownload"), 3000);
      return;
    }
    await zipItemsByIds(allItems.map((it) => it.id), allItems);
  } catch (err) {
    showToast(err.message, 4500);
  }
}

function showAlbumInfo(album) {
  if (!album) return;
  const total = Number(album.item_count || 0);
  const lines = [];
  if (!total) {
    lines.push(t("album.infoEmpty"));
  } else {
    lines.push(t("album.infoFiles", {
      total,
      photos: Number(album.photo_count || 0),
      videos: Number(album.video_count || 0),
    }));
    lines.push(t("album.infoSize", { size: formatBytes(Number(album.total_size || 0)) }));
    const large = Number(album.large_count || 0);
    if (large > 0) {
      lines.push(t("album.infoLarge", { count: large }));
    }
    if (album.min_date && album.max_date) {
      const d1 = formatDateTime(album.min_date).split(",")[0];
      const d2 = formatDateTime(album.max_date).split(",")[0];
      lines.push(t("album.infoPeriod", { from: d1, to: d2 }));
    }
  }
  openGlassDialog({
    title: album.name,
    message: lines.join("\n"),
    confirmText: t("dialog.ok"),
    cancelText: "",
    danger: false,
    input: false,
  });
}

function bindLongPress(el, onTrigger, delayMs = 450) {
  let timer = null;
  let startX = 0;
  let startY = 0;
  let triggered = false;
  const cancel = () => {
    if (timer) { clearTimeout(timer); timer = null; }
    el.classList.remove("long-pressing");
  };
  el.addEventListener("touchstart", (e) => {
    triggered = false;
    if (e.touches.length !== 1) { cancel(); return; }
    const pt = e.touches[0];
    startX = pt.clientX;
    startY = pt.clientY;
    el.classList.add("long-pressing");
    timer = setTimeout(() => {
      timer = null;
      triggered = true;
      el.classList.remove("long-pressing");
      state.suppressClickUntil = Math.max(state.suppressClickUntil, Date.now() + 380);
      if (navigator.vibrate) try { navigator.vibrate(12); } catch (_) {}
      onTrigger(startX, startY);
    }, delayMs);
  }, { passive: true });
  el.addEventListener("touchmove", (e) => {
    if (!timer) return;
    if (e.touches.length !== 1) { cancel(); return; }
    const pt = e.touches[0];
    if (Math.hypot(pt.clientX - startX, pt.clientY - startY) > 10) cancel();
  }, { passive: true });
  el.addEventListener("touchend", (e) => {
    if (triggered && e.cancelable) e.preventDefault();
    cancel();
  }, { passive: false });
  el.addEventListener("touchcancel", cancel, { passive: true });
  el.addEventListener("contextmenu", (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (triggered) return;
    onTrigger(e.clientX, e.clientY);
  });
  return () => {
    if (triggered) {
      triggered = false;
      return true;
    }
    return false;
  };
}

function openAlbumContextMenu(album, clientX, clientY) {
  const menu = $("contextMenu");
  if (!menu || !album) return;
  closeContextMenu();
  const iconZip = `<svg class="sf-icon" viewBox="0 0 24 24"><path d="M12 4v11"/><path d="m7.5 11.5 4.5 4.5 4.5-4.5"/><path d="M5 19h14"/></svg>`;
  const iconInfo = `<svg class="sf-icon" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 16v-4M12 8h.01"/></svg>`;
  const iconTrash = `<svg class="sf-icon" viewBox="0 0 24 24"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v3"/></svg>`;
  menu.innerHTML = "";
  const head = document.createElement("div");
  head.className = "context-menu-header";
  head.textContent = album.name;
  menu.appendChild(head);

  const dlBtn = document.createElement("button");
  dlBtn.type = "button";
  dlBtn.className = "context-menu-item";
  dlBtn.innerHTML = `${iconZip}<span>${escapeHtml(t("ctx.downloadAlbum"))}</span>`;
  dlBtn.onclick = () => { closeContextMenu(); downloadAlbumById(album); };
  menu.appendChild(dlBtn);

  const infoBtn = document.createElement("button");
  infoBtn.type = "button";
  infoBtn.className = "context-menu-item";
  infoBtn.innerHTML = `${iconInfo}<span>${escapeHtml(t("ctx.albumInfo"))}</span>`;
  infoBtn.onclick = () => { closeContextMenu(); showAlbumInfo(album); };
  menu.appendChild(infoBtn);

  const sep = document.createElement("div");
  sep.className = "context-menu-sep";
  menu.appendChild(sep);

  const delBtn = document.createElement("button");
  delBtn.type = "button";
  delBtn.className = "context-menu-item danger";
  delBtn.innerHTML = `${iconTrash}<span>${escapeHtml(t("ctx.deleteAlbum"))}</span>`;
  delBtn.onclick = async () => {
    closeContextMenu();
    const ok = await uiConfirm(t("album.deleteConfirm", { name: album.name }), {
      title: t("ctx.deleteAlbum"),
      confirmText: t("ctx.deleteAlbum"),
      danger: true,
    });
    if (!ok) return;
    try {
      await api(`/api/albums/${album.id}`, { method: "DELETE" });
      await loadAlbums();
      if (state.albumId === album.id) {
        state.albumId = null;
        state.pageTitle = t("nav.all");
        state.inCollectionDetail = false;
        updateActiveNav();
        loadCurrentScreen();
      } else if (state.mobileTab === "collections" && !state.inCollectionDetail && window.innerWidth <= 820) {
        renderCollections();
      }
      showToast(t("album.deleted"), 2500);
    } catch (err) {
      showToast(err.message, 4000);
    }
  };
  menu.appendChild(delBtn);
  menu.classList.remove("hidden");
  const mw = menu.offsetWidth || 210;
  const mh = menu.offsetHeight || 150;
  const bottomSafe = window.innerWidth <= 820 ? 96 : 10;
  const x = Math.max(8, Math.min(clientX, window.innerWidth - mw - 8));
  const y = Math.max(8, Math.min(clientY, window.innerHeight - mh - bottomSafe));
  menu.style.left = `${x}px`;
  menu.style.top = `${y}px`;
}

async function loadAlbums() {
  state.albums = await api("/api/albums");
  const nav = $("albumsNav");
  nav.innerHTML = "";
  if (!state.albums.length) {
    return;
  }
  const iconAlb = `<svg class="sf-icon" viewBox="0 0 24 24"><rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 9h8M8 13h5"/></svg>`;
  for (const a of state.albums) {
    const btn = document.createElement("button");
    btn.className = "nav-item" + (state.albumId === a.id ? " active" : "");
    btn.innerHTML = `<span class="nav-item-left">${iconAlb}<span>${escapeHtml(a.name)}</span></span><span class="nav-badge">${Number(a.item_count || 0)}</span>`;
    btn.onclick = () => {
      if (state.selectMode) setSelectMode(false);
      state.albumId = a.id;
      state.topicId = null;
      state.year = null;
      state.view = "all";
      state.pageTitle = a.name;
      updateActiveNav();
      loadAlbums();
      loadTopics();
      loadCurrentScreen();
    };
    btn.oncontextmenu = (e) => {
      e.preventDefault();
      e.stopPropagation();
      openAlbumContextMenu(a, e.clientX, e.clientY);
    };
    nav.appendChild(btn);
  }
}

async function loadTopics() {
  state.topics = await api("/api/topics");
  const nav = $("topicsNav");
  nav.innerHTML = "";
  const iconScreen = `<svg class="sf-icon" viewBox="0 0 24 24"><rect x="6" y="2.5" width="12" height="19" rx="3"/><path d="M10 5.5h4"/></svg>`;
  const iconFolder = `<svg class="sf-icon" viewBox="0 0 24 24"><path d="M3 7a2 2 0 0 1 2-2h4.6a2 2 0 0 1 1.5.7L12.7 7H19a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7Z"/></svg>`;
  const iconCal = `<svg class="sf-icon" viewBox="0 0 24 24"><rect x="3.5" y="5" width="17" height="15.5" rx="3"/><path d="M3.5 9.5h17M8 3v3.5M16 3v3.5"/></svg>`;

  if (!state.topics.length) {
    nav.innerHTML = `<div style="padding:8px 12px;font-size:12px;color:var(--muted);">${escapeHtml(t("nav.topicsEmpty"))}</div>`;
    return;
  }
  for (const tp of state.topics) {
    const icon = tp.kind === "screenshots" ? iconScreen : (tp.kind === "folder" ? iconFolder : iconCal);
    const displayTitle = formatTopicDisplayTitle(tp);
    const btn = document.createElement("button");
    btn.className = "nav-item" + (state.topicId === tp.topic_id ? " active" : "");
    btn.innerHTML = `<span class="nav-item-left">${icon}<span>${escapeHtml(displayTitle)}</span></span><span class="nav-badge">${Number(tp.item_count || 0)}</span>`;
    btn.onclick = () => {
      if (state.selectMode) setSelectMode(false);
      state.topicId = tp.topic_id;
      state.albumId = null;
      state.year = null;
      state.view = "all";
      state.pageTitle = displayTitle;
      updateActiveNav();
      loadTopics();
      loadAlbums();
      loadCurrentScreen();
    };
    nav.appendChild(btn);
  }
}

function updateActiveNav() {
  document.querySelectorAll(".sidebar .nav-item[data-view]").forEach((el) => {
    el.classList.toggle("active", state.topicId === null && state.albumId === null && el.dataset.view === state.view);
  });
}

function captureNavSnapshot() {
  return {
    mobileTab: state.mobileTab,
    inCollectionDetail: state.inCollectionDetail,
    view: state.view,
    topicId: state.topicId,
    albumId: state.albumId,
    year: state.year,
    pageTitle: state.pageTitle,
  };
}

function isSameNavSnapshot(a, b) {
  return a.mobileTab === b.mobileTab
    && a.inCollectionDetail === b.inCollectionDetail
    && a.view === b.view
    && a.topicId === b.topicId
    && a.albumId === b.albumId
    && a.year === b.year;
}

function saveCurrentScrollInHistory() {
  if (!window.history || !window.history.replaceState) return;
  try {
    const curState = window.history.state && window.history.state.tgNav
      ? window.history.state
      : { tgNav: true, navIndex: state.navIndex, snap: captureNavSnapshot() };
    window.history.replaceState({ ...curState, scrollY: window.scrollY || 0 }, "");
  } catch (_) {}
}

function getCurrentQueryKey() {
  return [
    state.mobileTab,
    state.inCollectionDetail ? "1" : "0",
    state.view,
    state.topicId ?? "",
    state.albumId ?? "",
    state.year ?? "",
    state.search.trim(),
    state.galleryMode || "days",
  ].join("|");
}

function closeBatchMoreMenu() {
  const m = $("batchMoreMenu");
  if (m) m.classList.add("hidden");
}

function applyNavSnapshot(snap, direction = "tab", restoreScrollY = null) {
  state.mobileTab = snap.mobileTab;
  state.inCollectionDetail = snap.inCollectionDetail;
  state.view = snap.view;
  state.topicId = snap.topicId;
  state.albumId = snap.albumId;
  state.year = snap.year;
  state.pageTitle = snap.pageTitle;
  state.lastNavDir = direction;
  state.pendingRestoreScrollY = (direction === "pop" && Number.isFinite(restoreScrollY)) ? Math.max(0, restoreScrollY) : 0;
  closeBatchMoreMenu();
  closeContextMenu();
  setSelectMode(false);
  updateActiveNav();
  loadCurrentScreen();
}

function navigateTo(nextPartial, direction = "push") {
  const prev = captureNavSnapshot();
  const next = { ...prev, ...nextPartial };
  if (isSameNavSnapshot(prev, next)) return;
  prev.scrollY = window.scrollY || 0;
  saveCurrentScrollInHistory();
  state.navBack.push(prev);
  if (state.navBack.length > 25) state.navBack.shift();
  state.navForward = [];
  state.navIndex += 1;
  if (window.history && window.history.pushState) {
    try { window.history.pushState({ tgNav: true, navIndex: state.navIndex, snap: next, scrollY: 0 }, ""); } catch (_) {}
  }
  applyNavSnapshot(next, direction, 0);
}

function getOpenModalId() {
  for (const id of ["switchGroupModal", "tgLinkModal", "qrModal", "uploadModal", "backupModal"]) {
    const el = $(id);
    if (el && !el.classList.contains("hidden")) return id;
  }
  return null;
}

function closeTopOverlay(opts = {}) {
  if (state.story.open) { closeStoryViewer({ fromTouch: Boolean(opts.fromTouch) }); return true; }
  if ($("infoSheet") && !$("infoSheet").classList.contains("hidden")) { closeInfoSheet(); return true; }
  if ($("lightbox") && !$("lightbox").classList.contains("hidden")) {
    closeLightbox({ immediate: Boolean(opts.immediate) });
    return true;
  }
  const openModal = getOpenModalId();
  if (openModal) {
    if (openModal === "qrModal") stopCloudSyncPolling();
    $(openModal).classList.add("hidden");
    return true;
  }
  if ($("batchMoreMenu") && !$("batchMoreMenu").classList.contains("hidden")) { closeBatchMoreMenu(); return true; }
  if ($("contextMenu") && !$("contextMenu").classList.contains("hidden")) { closeContextMenu(); return true; }
  if ($("mobileSearchBar") && !$("mobileSearchBar").classList.contains("hidden")) {
    $("mobileSearchBar").classList.add("hidden");
    $("mobileSearchInput").value = "";
    if ($("searchInput")) $("searchInput").value = "";
    if (state.search) { state.search = ""; loadCurrentScreen(); }
    return true;
  }
  return false;
}

function canGoBack() {
  if (state.story.open) return true;
  if ($("infoSheet") && !$("infoSheet").classList.contains("hidden")) return true;
  if ($("lightbox") && !$("lightbox").classList.contains("hidden")) return true;
  if (getOpenModalId()) return true;
  if ($("mobileSearchBar") && !$("mobileSearchBar").classList.contains("hidden")) return true;
  if (state.navBack.length > 0) return true;
  if (state.inCollectionDetail) return true;
  if (state.mobileTab === "collections") return true;
  return false;
}

function canGoForward() {
  if (state.story.open) return false;
  if ($("lightbox") && !$("lightbox").classList.contains("hidden")) return false;
  if (getOpenModalId()) return false;
  return state.navForward.length > 0;
}

function goBack(fromPopstate = false, opts = {}) {
  // Always pop from our own navBack stack synchronously so Chrome iOS history desync can NEVER deadlock Back or swipe!
  if (closeTopOverlay({ immediate: Boolean(opts.immediate || fromPopstate), fromTouch: Boolean(opts.fromTouch) })) {
    return true;
  }
  if (state.navBack.length > 0) {
    const cur = captureNavSnapshot();
    cur.scrollY = window.scrollY || 0;
    const prev = state.navBack.pop();
    state.navForward.push(cur);
    if (state.navForward.length > 25) state.navForward.shift();
    if (!fromPopstate && state.navIndex > 0) state.navIndex -= 1;
    applyNavSnapshot(prev, "pop", Number(prev.scrollY || 0));
    saveCurrentScrollInHistory();
    return true;
  }
  if (state.inCollectionDetail) {
    const cur = captureNavSnapshot();
    state.navForward.push(cur);
    applyNavSnapshot({ ...cur, inCollectionDetail: false }, "pop", 0);
    return true;
  }
  if (state.mobileTab === "collections") {
    const cur = captureNavSnapshot();
    state.navForward.push(cur);
    applyNavSnapshot({
      mobileTab: "library", inCollectionDetail: false,
      view: "all", topicId: null, albumId: null, year: null, pageTitle: t("nav.all"),
    }, "pop", 0);
    return true;
  }
  return false;
}

function goForward() {
  if (!canGoForward()) return false;
  const cur = captureNavSnapshot();
  cur.scrollY = window.scrollY || 0;
  saveCurrentScrollInHistory();
  const next = state.navForward.pop();
  state.navBack.push(cur);
  if (state.navBack.length > 25) state.navBack.shift();
  state.navIndex += 1;
  if (window.history && window.history.pushState) {
    try { window.history.pushState({ tgNav: true, navIndex: state.navIndex, snap: next, scrollY: 0 }, ""); } catch (_) {}
  }
  applyNavSnapshot(next, "push", 0);
  return true;
}

function updateDockSlider() {
  const slider = $("dockSlider");
  const activeBtn = state.mobileTab === "collections" ? $("dockCollectionsBtn") : $("dockLibraryBtn");
  if (!slider || !activeBtn) return;
  const w = activeBtn.offsetWidth;
  if (!w) return;
  slider.style.width = `${w}px`;
  slider.style.transform = `translate3d(${activeBtn.offsetLeft}px, 0, 0)`;
}

function bindScrollHeaderEffect() {
  const hdr = document.querySelector(".mobile-header");
  if (!hdr) return;
  const sync = () => hdr.classList.toggle("scrolled", window.scrollY > 8);
  window.addEventListener("scroll", sync, { passive: true });
  sync();
}

function bindEdgeSwipeNavigation() {
  const leftPill = $("edgeSwipeLeft");
  const rightPill = $("edgeSwipeRight");
  const mainEl = document.querySelector(".main");
  if (!leftPill || !rightPill || !mainEl) return;

  window.addEventListener("popstate", () => {
    const now = Date.now();
    if (now - state.lastEdgeNavAt < 350) return;
    state.lastEdgeNavAt = now;
    if (closeTopOverlay({ immediate: true, fromTouch: true })) {
      if (window.history && window.history.pushState) {
        try { window.history.pushState({ tgNav: true, navIndex: state.navIndex, snap: captureNavSnapshot(), scrollY: window.scrollY || 0 }, ""); } catch (_) {}
      }
      return;
    }
    if (canGoBack()) goBack(true, { immediate: true, fromTouch: true });
  });

  let mode = null; // "back" | "forward"
  let startX = 0;
  let startY = 0;
  let startTime = 0;
  let locked = false;
  let lastDx = 0;

  const isLightboxVisible = () => Boolean($("lightbox") && !$("lightbox").classList.contains("hidden"));

  const getDragTarget = () => {
    if (isLightboxVisible()) return null;
    return mainEl;
  };

  const resetVisuals = (animate = true) => {
    const target = getDragTarget();
    if (target) {
      target.style.transition = animate ? "transform 0.28s cubic-bezier(0.32, 0.72, 0, 1)" : "none";
      target.style.transform = "";
      if (animate) setTimeout(() => { target.style.transition = ""; }, 290);
    }
    [leftPill, rightPill].forEach((p) => {
      p.style.transition = animate ? "transform 0.24s cubic-bezier(0.32, 0.72, 0, 1), opacity 0.2s ease" : "none";
      p.style.transform = "";
      p.style.opacity = "0";
      p.classList.remove("ready");
    });
  };

  document.addEventListener("touchstart", (e) => {
    mode = null;
    locked = false;
    lastDx = 0;
    if (e.touches.length !== 1) return;
    if (state.story.open || state.gridPinching) return;
    if (state.zoom && state.zoom.scale > 1.05) return;
    if (e.target && e.target.closest("#placesMap, .leaflet-container")) return;
    const t = e.touches[0];
    const vw = window.innerWidth || 390;
    if (t.clientX <= 30 && canGoBack()) {
      mode = "back";
      startX = t.clientX;
      startY = t.clientY;
      startTime = Date.now();
    } else if (t.clientX >= vw - 30 && canGoForward()) {
      mode = "forward";
      startX = t.clientX;
      startY = t.clientY;
      startTime = Date.now();
    }
  }, { passive: true });

  document.addEventListener("touchmove", (e) => {
    if (!mode || e.touches.length !== 1) return;
    const t = e.touches[0];
    const dx = t.clientX - startX;
    const dy = t.clientY - startY;

    if (!locked) {
      const validDir = (mode === "back" && dx > 10) || (mode === "forward" && dx < -10);
      if (Math.abs(dy) > Math.abs(dx) * 1.1 && Math.abs(dy) > 12) {
        mode = null;
        return;
      }
      if (!validDir) return;
      locked = true;
    }

    e.preventDefault();
    lastDx = dx;
    const absDx = Math.abs(dx);
    const progress = Math.min(1, absDx / 86);
    const ready = absDx >= 74;
    const target = getDragTarget();

    if (target) {
      const shift = mode === "back" ? Math.min(absDx * 0.42, 140) : -Math.min(absDx * 0.42, 140);
      target.style.transition = "none";
      target.style.transform = `translate3d(${shift}px, 0, 0)`;
    }

    const pill = mode === "back" ? leftPill : rightPill;
    pill.style.transition = "none";
    pill.style.opacity = String(Math.min(1, progress * 1.15));
    const pillOffset = Math.min(absDx * 0.36, 46);
    const pillScale = 0.72 + progress * 0.34;
    pill.style.transform = mode === "back"
      ? `translate3d(${pillOffset}px, -50%, 0) scale(${pillScale})`
      : `translate3d(${-pillOffset}px, -50%, 0) scale(${pillScale})`;
    pill.classList.toggle("ready", ready);
  }, { passive: false });

  const finishEdgeSwipe = () => {
    if (!mode) return;
    const curMode = mode;
    const wasLocked = locked;
    const dx = lastDx;
    const dt = Math.max(1, Date.now() - startTime);
    const velocity = Math.abs(dx) / dt;
    mode = null;
    locked = false;
    lastDx = 0;

    if (!wasLocked) return;

    const shouldCommit = Math.abs(dx) >= 74 || (Math.abs(dx) >= 34 && velocity > 0.45);
    if (shouldCommit) {
      resetVisuals(false);
      if (curMode === "back") {
        if (Date.now() - state.lastEdgeNavAt < 350) return;
        state.lastEdgeNavAt = Date.now();
        goBack(false, { immediate: true, fromTouch: true });
      } else {
        goForward();
      }
    } else {
      resetVisuals(true);
    }
  };

  document.addEventListener("touchend", finishEdgeSwipe, { passive: true });
  document.addEventListener("touchcancel", finishEdgeSwipe, { passive: true });
}

function animateScreenTransition(el, dir) {
  if (!el || !dir) return;
  el.classList.remove("screen-anim-push", "screen-anim-pop", "screen-anim-tab");
  void el.offsetWidth;
  if (dir === "push") el.classList.add("screen-anim-push");
  else if (dir === "pop") el.classList.add("screen-anim-pop");
  else if (dir === "tab") el.classList.add("screen-anim-tab");
}

function isMobileViewport() {
  return window.innerWidth <= 820 || (window.matchMedia && window.matchMedia("(pointer: coarse)").matches);
}

function updateScrubberVisibility() {
  const scrubber = $("timelineScrubber");
  if (!scrubber) return;
  const showCollections = state.mobileTab === "collections" && !state.inCollectionDetail && window.innerWidth <= 820;
  const isGallery = !showCollections && !["places", "similar", "trash"].includes(state.view);
  const shouldShow = !isMobileViewport() && isGallery && state.items.length >= 15;
  scrubber.classList.toggle("hidden", !shouldShow);
  if (!shouldShow && $("scrubberPill")) $("scrubberPill").classList.add("hidden");
}

async function loadCurrentScreen() {
  const token = ++state.screenToken;
  const showCollections = state.mobileTab === "collections" && !state.inCollectionDetail && window.innerWidth <= 820;
  const isPlaces = state.view === "places";
  const isSimilar = state.view === "similar";
  const isTrash = state.view === "trash";
  if ($("menuGalleryOptions")) {
    $("menuGalleryOptions").classList.toggle("hidden", showCollections || isPlaces || isSimilar || isTrash);
  }

  $("collectionsWrap").classList.toggle("hidden", !showCollections);
  $("placesWrap").classList.toggle("hidden", showCollections || !isPlaces);
  $("similarWrap").classList.toggle("hidden", showCollections || !isSimilar);
  if ($("trashWrap")) $("trashWrap").classList.toggle("hidden", showCollections || !isTrash);
  $("galleryWrap").classList.toggle("hidden", showCollections || isPlaces || isSimilar || isTrash);
  updateFloatingScrollDate();
  $("scrollSentinel").classList.toggle("hidden", showCollections || isPlaces || isSimilar || isTrash || !state.hasMore);

  $("mobileBackBtn").classList.toggle("hidden", !state.inCollectionDetail);
  $("mobileSelectBtn").classList.toggle("hidden", showCollections || isPlaces || isSimilar || isTrash);
  $("mobilePageTitle").textContent = showCollections ? t("nav.collections") : state.pageTitle;
  $("dockLibraryBtn").classList.toggle("active", state.mobileTab === "library");
  $("dockCollectionsBtn").classList.toggle("active", state.mobileTab === "collections");
  requestAnimationFrame(updateDockSlider);

  const navDir = state.lastNavDir;
  state.lastNavDir = "";
  const activeScreenEl = showCollections
    ? $("collectionsWrap")
    : isPlaces
      ? $("placesWrap")
      : isSimilar
        ? $("similarWrap")
        : isTrash
          ? $("trashWrap")
          : $("galleryWrap");
  if (navDir) animateScreenTransition(activeScreenEl, navDir);

  updateScrubberVisibility();
  renderYearsBar();
  renderMemories();

  const targetScrollY = Number.isFinite(state.pendingRestoreScrollY) ? state.pendingRestoreScrollY : 0;
  state.pendingRestoreScrollY = null;

  const restoreScrollNow = () => {
    if (token !== state.screenToken) return;
    window.scrollTo({ top: targetScrollY, behavior: "auto" });
    requestAnimationFrame(() => {
      if (token !== state.screenToken) return;
      window.scrollTo({ top: targetScrollY, behavior: "auto" });
      updateFloatingScrollDate();
    });
  };

  if (showCollections) {
    renderCollections();
    restoreScrollNow();
  } else if (isPlaces) {
    window.scrollTo({ top: 0, behavior: "auto" });
    await renderPlacesMap(token);
  } else if (isSimilar) {
    window.scrollTo({ top: 0, behavior: "auto" });
    await renderSimilarScreen(token);
  } else if (isTrash) {
    window.scrollTo({ top: 0, behavior: "auto" });
    await renderTrashScreen(token);
  } else {
    const qKey = getCurrentQueryKey();
    const wrap = $("galleryWrap");
    if (wrap && state.renderedQueryKey !== qKey) {
      wrap.innerHTML = `<div class="empty-state" style="padding:52px 16px;opacity:0.55;"><div style="font-size:13.5px;color:var(--muted);">${escapeHtml(t("gallery.loadingMore"))}</div></div>`;
      state.items = [];
      state.renderedCount = 0;
    }
    if (targetScrollY === 0) window.scrollTo({ top: 0, behavior: "auto" });
    await loadItems(true);
    if (token === state.screenToken) restoreScrollNow();
  }
}

async function renderTrashScreen(expectedToken = null) {
  const token = expectedToken ?? ++state.screenToken;
  const wrap = $("trashWrap");
  if (!wrap) return;
  wrap.innerHTML = `<div class="empty-state"><h3>${escapeHtml(t("trash.loading"))}</h3></div>`;
  try {
    const data = await api("/api/trash");
    if (token !== state.screenToken || state.view !== "trash") return;
    const items = data.items || [];
    state.trashItems = items;

    const headerHtml = `
      <div class="trash-header-card">
        <div class="trash-header-top">
          <div>
            <div style="font-size:17px;font-weight:700;">${escapeHtml(t("trash.heading", { count: items.length }))}</div>
          </div>
          ${items.length ? `
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button id="trashRestoreAllBtn" class="btn">${escapeHtml(t("trash.restoreAllBtn"))}</button>
              <button id="trashPurgeAllBtn" class="btn btn-danger">${escapeHtml(t("trash.purgeAllBtn"))}</button>
            </div>
          ` : ""}
        </div>
        <div id="trashInfoText" class="trash-info-text">${t(state.cloudMode ? "trash.infoCloud" : "trash.info")}</div>
      </div>
    `;

    if (!items.length) {
      wrap.innerHTML = headerHtml + `<div class="empty-state"><h3>${escapeHtml(t("trash.emptyTitle"))}</h3><p>${escapeHtml(t("trash.emptyDesc"))}</p></div>`;
      return;
    }

    wrap.innerHTML = headerHtml + `<div class="trash-grid" id="trashGrid"></div>`;
    const grid = $("trashGrid");

    items.forEach((item) => {
      const card = document.createElement("div");
      card.className = "trash-card";
      const thumbUrl = item.thumb_path ? `/api/thumbs/${encodeURIComponent(item.thumb_path)}` : "";
      const hrs = Math.max(0, Math.ceil(Number(item.hours_left ?? 24)));
      const hrsText = hrs <= 0 ? t("trash.soon") : t("trash.hoursLeft", { h: hrs });
      card.innerHTML = `
        <div class="trash-card-media">
          ${thumbUrl ? `<img src="${thumbUrl}" alt="${escapeHtml(item.filename)}" loading="lazy" decoding="async" />` : ""}
          <span class="trash-hours-pill">${escapeHtml(hrsText)}</span>
        </div>
        <div class="trash-card-actions">
          <button class="btn trash-restore-one" data-id="${item.id}" title="${escapeHtml(t("trash.restoreOneTitle"))}">${escapeHtml(t("trash.restoreOne"))}</button>
          <button class="btn btn-danger trash-purge-one" data-id="${item.id}" title="${escapeHtml(t("trash.purgeOneTitle"))}">${escapeHtml(t("trash.purgeOne"))}</button>
        </div>
      `;
      grid.appendChild(card);
    });

    const runPurge = async (idsOrNull, confirmText) => {
      const ok = await uiConfirm(confirmText, {
        title: t("trash.purgeTitle"),
        confirmText: t("trash.purgeConfirmBtn"),
        danger: true,
      });
      if (!ok) return;
      state.deleting = true;
      state.deleteText = t("banner.purgingTrash");
      state.deletePct = 35;
      updateBannerUI(state.lastStatusData?.upload, state.lastStatusData?.heavy);
      try {
        const res = await api("/api/trash/purge", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ids: idsOrNull }),
        });
        const failed = res.failed_telegram || [];
        if (failed.length) {
          showToast(t("trash.purgedPartial", { purged: res.purged, failed: failed.length }), 6500);
        } else if (res.replaced_via_edit > 0) {
          showToast(t("trash.purgedOver48", { files: pluralFiles(res.purged) }), 5000);
        } else {
          showToast(t("trash.purgedOk", { files: pluralFiles(res.purged || 0) }));
        }
        await refreshStatsOnly();
        await renderTrashScreen();
      } catch (e) {
        showToast(t("trash.purgeErr", { err: e.message }), 5000);
      } finally {
        state.deleting = false;
        updateBannerUI(state.lastStatusData?.upload, state.lastStatusData?.heavy);
      }
    };

    if ($("trashRestoreAllBtn")) {
      $("trashRestoreAllBtn").onclick = async () => {
        try {
          await api("/api/trash/restore", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ ids: null }),
          });
          showToast(t("trash.restoredAll"));
          await refreshStatsOnly();
          await renderTrashScreen();
        } catch (e) {
          showToast(t("trash.restoreErr", { err: e.message }), 5000);
        }
      };
    }
    if ($("trashPurgeAllBtn")) {
      $("trashPurgeAllBtn").onclick = () => runPurge(null, t("trash.purgeAllConfirm", { files: pluralFiles(items.length) }));
    }

    grid.querySelectorAll(".trash-restore-one").forEach((btn) => {
      btn.onclick = async () => {
        try {
          const id = Number(btn.dataset.id);
          await api("/api/trash/restore", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ ids: [id] }),
          });
          showToast(t("trash.restoredOne"));
          await refreshStatsOnly();
          await renderTrashScreen();
        } catch (e) {
          showToast(t("trash.restoreErr", { err: e.message }), 5000);
        }
      };
    });
    grid.querySelectorAll(".trash-purge-one").forEach((btn) => {
      btn.onclick = () => {
        const id = Number(btn.dataset.id);
        runPurge([id], t("trash.purgeOneConfirm"));
      };
    });
  } catch (e) {
    wrap.innerHTML = `<div class="empty-state"><h3>${escapeHtml(t("err.title"))}</h3><p>${escapeHtml(e.message)}</p></div>`;
  }
}

function renderCollections() {
  const wrap = $("collectionsWrap");
  const st = state.stats || {};
  const photosOnly = Math.max(0, (st.total_photos || 0) - (st.total_screenshots || 0));

  const typeCards = [
    { view: "favorites", title: t("nav.favorites"), count: st.total_favorites || 0, color: "#ff375f", bg: "rgba(255, 55, 95, 0.16)", icon: `<svg class="sf-icon" viewBox="0 0 24 24"><path d="M12 20.5s-7.5-4.8-9.2-9.2A5.1 5.1 0 0 1 12 6.8a5.1 5.1 0 0 1 9.2 4.5C19.5 15.7 12 20.5 12 20.5Z"/></svg>` },
    { view: "photos", title: t("nav.photos"), count: photosOnly, color: "#0a84ff", bg: "rgba(10, 132, 255, 0.16)", icon: `<svg class="sf-icon" viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="16" rx="3.5"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="m4 17 5-5 4 4 3-3 4 4"/></svg>` },
    { view: "videos", title: t("nav.videos"), count: st.total_videos || 0, color: "#bf5af2", bg: "rgba(191, 90, 242, 0.16)", icon: `<svg class="sf-icon" viewBox="0 0 24 24"><rect x="3" y="6" width="14" height="12" rx="3"/><path d="m17 10 4-2.5v9L17 14"/></svg>` },
    { view: "screenshots", title: t("nav.screenshots"), count: st.total_screenshots || 0, color: "#30d158", bg: "rgba(48, 209, 88, 0.16)", icon: `<svg class="sf-icon" viewBox="0 0 24 24"><rect x="6" y="2.5" width="12" height="19" rx="3"/><path d="M10 5.5h4"/></svg>` },
    { view: "places", title: t("nav.placesFull"), count: st.total_places || 0, color: "#ff9f0a", bg: "rgba(255, 159, 10, 0.16)", icon: `<svg class="sf-icon" viewBox="0 0 24 24"><path d="M12 21s-6-5.2-6-10a6 6 0 1 1 12 0c0 4.8-6 10-6 10Z"/><circle cx="12" cy="11" r="2.2"/></svg>` },
    { view: "similar", title: t("nav.similarFull"), count: "", color: "#ff375f", bg: "rgba(255, 55, 95, 0.14)", icon: `<svg class="sf-icon" viewBox="0 0 24 24"><rect x="4" y="4" width="11" height="11" rx="2.5"/><rect x="9" y="9" width="11" height="11" rx="2.5"/></svg>` },
    { view: "trash", title: t("nav.trash"), count: st.total_trash || 0, color: "#ff453a", bg: "rgba(255, 69, 58, 0.16)", icon: `<svg class="sf-icon" viewBox="0 0 24 24"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v3"/></svg>` },
  ];

  const hasAlbums = state.albums && state.albums.length > 0;
  wrap.innerHTML = `
    <div class="coll-section-head" style="margin-top:2px;">
      <div class="coll-section-title">${escapeHtml(t("nav.mediaTypes"))}</div>
    </div>
    <div class="coll-types-list" id="collTypesList"></div>

    <div class="coll-section-head">
      <div class="coll-section-title">${escapeHtml(t("nav.albums"))}</div>
      <button id="mobileNewAlbumBtn" class="coll-pill-btn">${escapeHtml(t("mobile.newAlbumBtn"))}</button>
    </div>
    ${hasAlbums
      ? `<div class="coll-folders-grid is-3col" id="collAlbumsGrid"></div>`
      : `<button id="mobileEmptyAlbumBtn" class="coll-empty-row"><span>${escapeHtml(t("mobile.firstAlbumBtn"))}</span><svg class="sf-icon" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg></button>`}

    <div class="coll-section-head">
      <div class="coll-section-title">${escapeHtml(t("nav.topics"))}</div>
    </div>
    <div class="coll-folders-grid is-3col" id="collFoldersGrid"></div>
  `;

  $("mobileNewAlbumBtn").onclick = promptCreateAlbum;
  if ($("mobileEmptyAlbumBtn")) $("mobileEmptyAlbumBtn").onclick = promptCreateAlbum;

  const chevronSvg = `<svg class="coll-chevron" viewBox="0 0 24 24"><path d="m9 6 6 6-6 6"/></svg>`;
  const typesList = $("collTypesList");
  for (const c of typeCards) {
    const btn = document.createElement("button");
    btn.className = "coll-type-row";
    btn.innerHTML = `
      <span class="coll-type-left">
        <span class="coll-type-icon" style="color:${c.color};background:${c.bg};">${c.icon}</span>
        <span class="coll-type-name">${escapeHtml(c.title)}</span>
      </span>
      <span class="coll-type-right">
        <span class="coll-type-count">${c.count}</span>
        ${chevronSvg}
      </span>
    `;
    btn.onclick = () => {
      navigateTo({
        view: c.view, topicId: null, albumId: null, year: null,
        pageTitle: c.title, inCollectionDetail: true,
      }, "push");
    };
    typesList.appendChild(btn);
  }

  const albumsGrid = $("collAlbumsGrid");
  if (albumsGrid) {
    for (const a of state.albums) {
      const card = document.createElement("button");
      card.type = "button";
      card.className = "coll-folder-card";
      const coverHtml = a.cover_thumb ? `<img src="/api/thumbs/${encodeURIComponent(a.cover_thumb)}" alt="" loading="lazy" decoding="async" />` : `<div class="coll-folder-empty">${escapeHtml(t("mobile.albumPlaceholder"))}</div>`;
      card.innerHTML = `${coverHtml}<div class="coll-folder-overlay"><div class="coll-folder-title">${escapeHtml(a.name)}</div><div class="coll-folder-sub">${escapeHtml(pluralFiles(Number(a.item_count || 0)))}</div></div>`;
      const consumeLongPress = bindLongPress(card, (cx, cy) => {
        openAlbumContextMenu(a, cx, cy);
      });
      card.onclick = (e) => {
        if (consumeLongPress()) {
          e.preventDefault();
          e.stopPropagation();
          return;
        }
        navigateTo({
          view: "all", albumId: a.id, topicId: null, year: null,
          pageTitle: a.name, inCollectionDetail: true,
        }, "push");
      };
      albumsGrid.appendChild(card);
    }
  }

  const foldersGrid = $("collFoldersGrid");
  for (const tp of state.topics) {
    const displayTitle = formatTopicDisplayTitle(tp);
    const card = document.createElement("button");
    card.className = "coll-folder-card";
    const coverHtml = tp.cover_thumb ? `<img src="/api/thumbs/${encodeURIComponent(tp.cover_thumb)}" alt="" loading="lazy" decoding="async" />` : `<div class="coll-folder-empty">—</div>`;
    card.innerHTML = `${coverHtml}<div class="coll-folder-overlay"><div class="coll-folder-title">${escapeHtml(displayTitle)}</div><div class="coll-folder-sub">${escapeHtml(pluralFiles(Number(tp.item_count || 0)))}</div></div>`;
    card.onclick = () => {
      navigateTo({
        view: "all", topicId: tp.topic_id, albumId: null, year: null,
        pageTitle: displayTitle, inCollectionDetail: true,
      }, "push");
    };
    foldersGrid.appendChild(card);
  }
}

function setPlacesMapStyle(styleKey) {
  const valid = ["dark", "standard", "satellite"].includes(styleKey) ? styleKey : "dark";
  state.mapStyle = valid;
  safeLocalSet("tg_map_style", valid);
  state.mapTileErrorNotified = false;

  document.querySelectorAll("#mapStyleSwitcher button").forEach((b) => {
    b.classList.toggle("active", b.dataset.mapStyle === valid);
  });

  if (!state.leafletMap) return;
  if (state.leafletTileGroup) {
    state.leafletMap.removeLayer(state.leafletTileGroup);
    state.leafletTileGroup = null;
  }
  $("placesMap").classList.remove("map-osm-fallback");

  let tileErrCount = 0;
  const attachOfflineHint = (layer) => {
    layer.on("tileerror", () => {
      tileErrCount += 1;
      if (tileErrCount >= 4 && !state.mapTileErrorNotified) {
        state.mapTileErrorNotified = true;
        showToast(t("map.offlineToast"), 5000);
      }
    });
    return layer;
  };

  const layers = [];
  if (valid === "standard") {
    layers.push(attachOfflineHint(L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
    })));
  } else if (valid === "satellite") {
    layers.push(attachOfflineHint(L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 19,
      maxNativeZoom: 18,
    })));
    layers.push(L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 19,
      maxNativeZoom: 16,
      opacity: 0.9,
    }));
  } else {
    // Free native dark basemap (Esri World Dark Gray Base + Reference labels, zero API key)
    layers.push(attachOfflineHint(L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 19,
      maxNativeZoom: 16,
    })));
    layers.push(L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 19,
      maxNativeZoom: 16,
    }));
  }

  state.leafletTileGroup = L.layerGroup(layers).addTo(state.leafletMap);
}

function renderVisiblePlaceClusters() {
  const map = state.leafletMap;
  if (!map) return;
  if (!state.leafletMarkerGroup) {
    state.leafletMarkerGroup = L.layerGroup().addTo(map);
  }
  state.leafletMarkerGroup.clearLayers();
  const places = state.placesItems || [];
  if (!places.length) return;

  const viewBounds = map.getBounds().pad(0.25);
  const zoom = map.getZoom();
  const cellPx = zoom >= 16 ? 24 : 58;
  const buckets = new Map();

  for (let i = 0; i < places.length; i++) {
    const p = places[i];
    if (!viewBounds.contains([p.gps_lat, p.gps_lon])) continue;
    const pt = map.latLngToContainerPoint([p.gps_lat, p.gps_lon]);
    const key = `${Math.floor(pt.x / cellPx)}:${Math.floor(pt.y / cellPx)}`;
    let b = buckets.get(key);
    if (!b) {
      b = { latSum: 0, lonSum: 0, items: [], firstIdx: i };
      buckets.set(key, b);
    }
    b.latSum += Number(p.gps_lat);
    b.lonSum += Number(p.gps_lon);
    b.items.push(p);
  }

  for (const b of buckets.values()) {
    const count = b.items.length;
    const lead = b.items[0];
    const avgLat = b.latSum / count;
    const avgLon = b.lonSum / count;
    const thumbHtml = lead.thumb_path
      ? `<img class="map-pin-thumb" loading="lazy" decoding="async" src="/api/thumbs/${encodeURIComponent(lead.thumb_path)}" />`
      : `<div class="map-pin-thumb" style="background:#0a84ff;"></div>`;
    const badgeHtml = count > 1 ? `<span class="map-pin-badge">${count > 99 ? "99+" : count}</span>` : "";
    const icon = L.divIcon({
      className: "",
      html: `<div class="map-pin-wrap">${thumbHtml}${badgeHtml}</div>`,
      iconSize: [46, 46],
      iconAnchor: [23, 23],
    });
    const marker = L.marker([avgLat, avgLon], { icon }).addTo(state.leafletMarkerGroup);
    marker.on("click", () => {
      if (count === 1) {
        state.items = places;
        openLightbox(b.firstIdx);
        return;
      }
      let minLat = Infinity, maxLat = -Infinity, minLon = Infinity, maxLon = -Infinity;
      for (const it of b.items) {
        if (it.gps_lat < minLat) minLat = it.gps_lat;
        if (it.gps_lat > maxLat) maxLat = it.gps_lat;
        if (it.gps_lon < minLon) minLon = it.gps_lon;
        if (it.gps_lon > maxLon) maxLon = it.gps_lon;
      }
      const sameSpot = (maxLat - minLat) < 0.00035 && (maxLon - minLon) < 0.00035;
      if (sameSpot || zoom >= 15) {
        state.items = b.items;
        openLightbox(0);
      } else {
        map.fitBounds([[minLat, minLon], [maxLat, maxLon]], {
          padding: [56, 56],
          maxZoom: Math.min(16, zoom + 3),
          animate: true,
        });
      }
    });
  }
}

async function renderPlacesMap(expectedToken = null) {
  const token = expectedToken ?? ++state.screenToken;
  const data = await api("/api/places");
  if (token !== state.screenToken || state.view !== "places") return;
  const places = data.items || [];
  state.placesItems = places;
  if (typeof L === "undefined") {
    $("placesMap").innerHTML = `<div class="empty-state"><h3>${escapeHtml(t("map.offlineTitle"))}</h3></div>`;
    return;
  }
  if (!state.leafletMap) {
    state.leafletMap = L.map("placesMap", {
      zoomControl: true,
      attributionControl: false,
      preferCanvas: true,
    }).setView([55.75, 37.62], 4);

    setPlacesMapStyle(state.mapStyle);
    state.leafletMarkerGroup = L.layerGroup().addTo(state.leafletMap);
    state.leafletMap.on("moveend zoomend", renderVisiblePlaceClusters);

    document.querySelectorAll("#mapStyleSwitcher button").forEach((b) => {
      b.onclick = (e) => {
        e.stopPropagation();
        setPlacesMapStyle(b.dataset.mapStyle);
      };
    });
  } else {
    document.querySelectorAll("#mapStyleSwitcher button").forEach((b) => {
      b.classList.toggle("active", b.dataset.mapStyle === state.mapStyle);
    });
  }

  const refreshMapSize = () => {
    if (state.leafletMap) state.leafletMap.invalidateSize({ animate: false });
  };
  requestAnimationFrame(refreshMapSize);
  setTimeout(refreshMapSize, 140);
  setTimeout(refreshMapSize, 380);

  if (state.leafletMarkerGroup) state.leafletMarkerGroup.clearLayers();

  if ($("placesEmptyOverlay")) {
    $("placesEmptyOverlay").classList.toggle("hidden", places.length > 0);
  }
  if (!places.length) return;

  const bounds = places.map((p) => [p.gps_lat, p.gps_lon]);
  renderVisiblePlaceClusters();
  if (bounds.length) {
    setTimeout(() => {
      if (!state.leafletMap) return;
      state.leafletMap.invalidateSize({ animate: false });
      state.leafletMap.fitBounds(bounds, { padding: [40, 40], maxZoom: 13 });
      renderVisiblePlaceClusters();
    }, 160);
  }
}

function syncSimilarSelectionUI() {
  const wrap = $("similarWrap");
  if (!wrap) return;
  wrap.querySelectorAll(".photo-card").forEach((card) => {
    const id = Number(card.dataset.itemId);
    const isSel = state.selectedIds.has(id);
    card.classList.toggle("selected", isSel);
    let chk = card.querySelector(".select-check");
    if (state.selectMode) {
      if (!chk) {
        chk = document.createElement("div");
        chk.className = "select-check";
        card.appendChild(chk);
      }
      chk.innerHTML = isSel ? `<svg style="width:14px;height:14px;stroke:#fff;fill:none;stroke-width:2.5;" viewBox="0 0 24 24"><path d="m5 13 4 4L19 7"/></svg>` : "";
    } else if (chk) {
      chk.remove();
    }
  });
}

function updateSimilarToolbarCounts() {
  const wrap = $("similarWrap");
  if (!wrap) return;
  const cards = Array.from(wrap.querySelectorAll(".similar-group-card"));
  let extraTotal = 0;
  cards.forEach((gc) => {
    const tiles = gc.querySelectorAll(".photo-card");
    const extra = Math.max(0, tiles.length - 1);
    extraTotal += extra;
    const titleSpan = gc.querySelector(".similar-group-title");
    if (titleSpan) titleSpan.textContent = t("sim.groupTitle", { count: tiles.length, date: gc.dataset.dateLabel || "" });
    const keepBtn = gc.querySelector(".keep-best-btn");
    if (keepBtn) keepBtn.textContent = t("sim.deleteCopiesBtn", { copies: pluralCopies(extra) });
  });
  const summaryEl = $("similarSummaryTitle");
  const selectAllBtn = $("selectAllCopiesBtn");
  if (summaryEl) summaryEl.textContent = t("sim.summary", { groups: cards.length, copies: pluralCopies(extraTotal), more: "" });
  if (selectAllBtn) selectAllBtn.textContent = t("sim.selectAllCopies", { count: extraTotal });
  if (!cards.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.innerHTML = `
      <h3>${escapeHtml(t("sim.batchDoneTitle"))}</h3>
      <p>${escapeHtml(state.similarHasMore ? t("sim.batchDoneMore") : t("sim.batchDoneEnd"))}</p>
      <button id="reloadSimilarBtn" class="btn btn-primary" style="padding:10px 18px;">${escapeHtml(t("sim.nextBatchBtn"))}</button>
    `;
    wrap.querySelectorAll(".empty-state").forEach((e) => e.remove());
    wrap.appendChild(empty);
    $("reloadSimilarBtn").onclick = () => renderSimilarScreen();
  }
}

async function ignoreSimilarByIds(ids) {
  if (!ids.length) return;
  try {
    await api("/api/similar/ignore", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ids }),
    });
    if (state.selectMode) setSelectMode(false);
    removeDeletedFromSimilarUI(ids);
  } catch (e) {
    showToast(t("err.generic", { err: e.message }), 5000);
  }
}

function removeDeletedFromSimilarUI(deletedIds) {
  const delSet = new Set(deletedIds);
  state.similarItems = state.similarItems.filter((x) => !delSet.has(x.id));
  const wrap = $("similarWrap");
  if (!wrap) return;
  wrap.querySelectorAll(".photo-card").forEach((tile) => {
    if (delSet.has(Number(tile.dataset.itemId))) tile.remove();
  });
  wrap.querySelectorAll(".similar-group-card").forEach((gc) => {
    const left = gc.querySelectorAll(".photo-card");
    if (left.length < 2) gc.remove();
  });
  wrap.querySelectorAll(".photo-card").forEach((tile, i) => {
    tile.dataset.index = String(i);
  });
  updateSimilarToolbarCounts();
  syncSimilarSelectionUI();
}

function buildSimilarToolbar(groupsCount, extraCount) {
  const toolbar = document.createElement("div");
  toolbar.className = "similar-toolbar";
  const modeHints = {
    strict: t("sim.modeStrictDesc"),
    normal: t("sim.modeNormalDesc"),
    wide: t("sim.modeWideDesc"),
  };
  const modeDesc = (modeHints[state.similarMode] || modeHints.normal)
    + (state.similarIncludeScreenshots ? t("sim.inclScreenshots") : "");
  const modeBtn = (key, label, title) => `<button class="sim-seg-btn sim-mode-btn${state.similarMode === key ? " active" : ""}" data-mode="${key}" title="${escapeHtml(title)}">${escapeHtml(label)}</button>`;
  const scrChecked = state.similarIncludeScreenshots;
  toolbar.innerHTML = `
    <div class="similar-toolbar-info">
      <div id="similarSummaryTitle" class="similar-toolbar-title">${escapeHtml(t("sim.summary", { groups: groupsCount, copies: pluralCopies(extraCount), more: state.similarHasMore ? t("sim.summaryMore") : "" }))}</div>
      <div class="similar-toolbar-hint">${escapeHtml(modeDesc)}</div>
    </div>
    <div class="similar-toolbar-actions">
      <div class="sim-segmented" role="group" aria-label="${escapeHtml(t("sim.modeAria"))}">
        ${modeBtn("strict", t("sim.modeStrict"), t("sim.modeStrictTitle"))}
        ${modeBtn("normal", t("sim.modeNormal"), t("sim.modeNormalTitle"))}
        ${modeBtn("wide", t("sim.modeWide"), t("sim.modeWideTitle"))}
      </div>
      <button id="toggleSimScrBtn" class="sim-toggle-chip${scrChecked ? " active" : ""}" role="switch" aria-checked="${scrChecked ? "true" : "false"}">
        <span class="sim-toggle-box">${scrChecked ? `<svg style="width:11px;height:11px;stroke:#000;fill:none;stroke-width:3;" viewBox="0 0 24 24"><path d="m5 13 4 4L19 7"/></svg>` : ""}</span>
        <span>${escapeHtml(t("nav.screenshots"))}</span>
      </button>
      ${extraCount > 0 ? `<button id="selectAllCopiesBtn" class="btn btn-primary" style="padding:7px 14px;font-size:13px;">${escapeHtml(t("sim.selectAllCopies", { count: extraCount }))}</button>` : ""}
    </div>
  `;
  toolbar.querySelectorAll(".sim-mode-btn").forEach((b) => {
    b.onclick = (e) => {
      e.stopPropagation();
      state.similarMode = b.dataset.mode;
      renderSimilarScreen();
    };
  });
  toolbar.querySelector("#toggleSimScrBtn").onclick = (e) => {
    e.stopPropagation();
    state.similarIncludeScreenshots = !state.similarIncludeScreenshots;
    renderSimilarScreen();
  };
  return toolbar;
}

async function renderSimilarScreen(expectedToken = null) {
  const token = expectedToken ?? ++state.screenToken;
  const wrap = $("similarWrap");
  state.similarItems = [];
  if (state.selectMode) setSelectMode(false);
  wrap.innerHTML = `<div class="empty-state"><h3>${escapeHtml(t("sim.searchingTitle"))}</h3><p id="similarSearchDesc">${escapeHtml(t(state.cloudMode ? "sim.searchingDescCloud" : "sim.searchingDesc"))}</p></div>`;
  const qs = `mode=${encodeURIComponent(state.similarMode)}&include_screenshots=${state.similarIncludeScreenshots ? "true" : "false"}`;
  const data = await api(`/api/similar?${qs}`);
  if (token !== state.screenToken || state.view !== "similar") return;
  const groups = data.groups || [];
  state.similarHasMore = Boolean(data.has_more);

  wrap.innerHTML = "";
  const allExtraIds = [];
  groups.forEach((g) => g.items.slice(1).forEach((x) => allExtraIds.push(x.id)));

  const toolbar = buildSimilarToolbar(groups.length, allExtraIds.length);
  wrap.appendChild(toolbar);

  if (!groups.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.innerHTML = `<h3>${escapeHtml(t("sim.emptyTitle"))}</h3><p>${t("sim.emptyDesc")}</p>`;
    wrap.appendChild(empty);
    return;
  }

  const selAllBtn = $("selectAllCopiesBtn");
  if (selAllBtn) {
    selAllBtn.onclick = (e) => {
      e.stopPropagation();
      state.selectedIds.clear();
      wrap.querySelectorAll(".similar-group-card").forEach((gc) => {
        const tiles = gc.querySelectorAll(".photo-card");
        for (let i = 1; i < tiles.length; i++) {
          state.selectedIds.add(Number(tiles[i].dataset.itemId));
        }
      });
      if (state.selectedIds.size > 0) setSelectMode(true);
    };
  }

  let flatIndex = 0;
  for (const g of groups) {
    const card = document.createElement("div");
    card.className = "similar-group-card";
    card.dataset.dateLabel = formatDayHeader(g.date);
    const extraCount = Math.max(0, g.items.length - 1);
    card.innerHTML = `
      <div class="similar-group-head">
        <span class="similar-group-title">${escapeHtml(t("sim.groupTitle", { count: Number(g.count || 0), date: card.dataset.dateLabel }))}</span>
        <div style="display:flex;gap:6px;align-items:center;">
          <button class="btn ignore-group-btn" style="padding:6px 12px;font-size:12.5px;" title="${escapeHtml(t("sim.keepAllTitle"))}">${escapeHtml(t("sim.keepAllBtn"))}</button>
          <button class="btn btn-danger keep-best-btn" style="padding:6px 12px;font-size:12.5px;">${escapeHtml(t("sim.deleteCopiesBtn", { copies: pluralCopies(extraCount) }))}</button>
        </div>
      </div>
      <div class="similar-row"></div>
    `;
    const row = card.querySelector(".similar-row");
    g.items.forEach((it, idx) => {
      const myFlatIdx = flatIndex++;
      state.similarItems.push(it);
      const tile = document.createElement("div");
      tile.className = "photo-card";
      tile.dataset.itemId = String(it.id);
      tile.dataset.index = String(myFlatIdx);
      tile.innerHTML = `
        ${it.thumb_path ? `<img src="/api/thumbs/${encodeURIComponent(it.thumb_path)}" draggable="false" loading="lazy" decoding="async" />` : ""}
        <div class="badge-ext">${idx === 0 ? escapeHtml(t("sim.bestBadge")) : formatBytes(it.file_size)}</div>
      `;
      tile.onclick = (e) => {
        if (state.justMarqueeDragged) return;
        const curIdx = Number(tile.dataset.index);
        if (e.metaKey || e.ctrlKey) {
          e.preventDefault();
          if (state.selectedIds.has(it.id)) state.selectedIds.delete(it.id);
          else state.selectedIds.add(it.id);
          state.lastSelectedIndex = curIdx;
          if (!state.selectMode && state.selectedIds.size > 0) setSelectMode(true);
          else if (state.selectMode && state.selectedIds.size === 0) setSelectMode(false);
          else { syncSimilarSelectionUI(); updateBatchUI(); }
          return;
        }
        if (e.shiftKey && state.lastSelectedIndex >= 0) {
          const allTiles = Array.from(wrap.querySelectorAll(".photo-card"));
          const from = Math.min(state.lastSelectedIndex, curIdx);
          const to = Math.max(state.lastSelectedIndex, curIdx);
          for (let i = from; i <= to; i++) {
            if (allTiles[i]) state.selectedIds.add(Number(allTiles[i].dataset.itemId));
          }
          state.lastSelectedIndex = curIdx;
          if (!state.selectMode) setSelectMode(true);
          else { syncSimilarSelectionUI(); updateBatchUI(); }
          return;
        }
        if (state.selectMode) {
          if (state.selectedIds.has(it.id)) state.selectedIds.delete(it.id);
          else state.selectedIds.add(it.id);
          state.lastSelectedIndex = curIdx;
          syncSimilarSelectionUI();
          updateBatchUI();
          return;
        }
        state.items = g.items;
        openLightbox(idx);
      };
      row.appendChild(tile);
    });
    card.querySelector(".ignore-group-btn").onclick = async () => {
      const allIds = Array.from(card.querySelectorAll(".photo-card")).map((t) => Number(t.dataset.itemId));
      if (!allIds.length) return;
      await ignoreSimilarByIds(allIds);
    };
    card.querySelector(".keep-best-btn").onclick = async () => {
      const tiles = Array.from(card.querySelectorAll(".photo-card"));
      const curExtraIds = tiles.slice(1).map((t) => Number(t.dataset.itemId));
      if (!curExtraIds.length) return;
      await deleteItemsByIds(curExtraIds);
    };
    wrap.appendChild(card);
  }
}

async function loadItems(reset = true) {
  if (!reset && state.loadingMore) {
    // Recover if iOS suspended a previous background fetch for > 12s
    if (Date.now() - state.loadingStartedAt < 12000) return;
  }
  const token = ++state.loadToken;
  state.loadingMore = true;
  state.loadingStartedAt = Date.now();
  try {
    const offset = reset ? 0 : state.items.length;
    const params = new URLSearchParams();
    params.set("view", state.view);
    if (state.topicId !== null) params.set("topic_id", String(state.topicId));
    if (state.albumId !== null) params.set("album_id", String(state.albumId));
    if (state.year !== null) params.set("year", String(state.year));
    if (state.search.trim()) params.set("search", state.search.trim());
    params.set("sort", state.sortOrder === "asc" ? "asc" : "desc");
    params.set("limit", "240");
    if (reset) {
      params.set("offset", "0");
    } else if (state.cloudMode) {
      const last = state.items.length ? state.items[state.items.length - 1] : null;
      if (last && last.taken_at && last.msg_id != null) {
        params.set("before_taken_at", String(last.taken_at));
        params.set("before_msg_id", String(last.msg_id));
      } else {
        params.set("offset", String(offset));
      }
    } else {
      params.set("offset", String(offset));
    }

    const data = await api(`/api/items?${params.toString()}`);
    if (token !== state.loadToken) return;
    const qKey = getCurrentQueryKey();
    const newItems = data.items || [];
    const prevLen = reset ? 0 : state.items.length;
    if (reset) state.items = newItems;
    else state.items = state.items.concat(newItems);
    if (data.total != null) state.totalItems = data.total;
    else if (reset || state.items.length > state.totalItems) state.totalItems = state.items.length;
    state.hasMore = Boolean(data.has_more);
    const showCollections = state.mobileTab === "collections" && !state.inCollectionDetail && window.innerWidth <= 820;
    const isGallery = !showCollections && !["places", "similar", "trash"].includes(state.view);
    $("scrollSentinel").classList.toggle("hidden", !isGallery || !state.hasMore);
    state.renderedQueryKey = qKey;
    if (reset || prevLen === 0) renderGallery();
    else appendGalleryItems(prevLen);
  } finally {
    if (token === state.loadToken) state.loadingMore = false;
  }
}

function checkScrollLoadMore() {
  if (!state.hasMore || state.loadingMore) return;
  const gallery = $("galleryWrap");
  if (!gallery || gallery.classList.contains("hidden")) return;
  const remaining = document.documentElement.scrollHeight - (window.scrollY + window.innerHeight);
  if (remaining < 750) {
    loadItems(false);
  }
}

function bindInfiniteScroll() {
  const sentinel = $("scrollSentinel");
  const io = new IntersectionObserver((entries) => {
    if (entries[0].isIntersecting && state.hasMore && !state.loadingMore) {
      loadItems(false);
    }
  }, { rootMargin: "650px" });
  io.observe(sentinel);

  // Passive scroll fallback for iOS PWA where IntersectionObserver can miss after app resume
  let scrollCheckTimer = null;
  window.addEventListener("scroll", () => {
    if (scrollCheckTimer) return;
    scrollCheckTimer = setTimeout(() => {
      scrollCheckTimer = null;
      checkScrollLoadMore();
    }, 120);
  }, { passive: true });

  // Recover scroll/loading/map cleanly when returning to the iOS PWA from background
  const onResume = () => {
    if (document.visibilityState === "hidden") return;
    if (state.loadingMore && Date.now() - state.loadingStartedAt > 4000) {
      state.loadingMore = false;
    }
    updateScrubberVisibility();
    if (state.view === "places" && state.leafletMap) {
      setTimeout(() => state.leafletMap && state.leafletMap.invalidateSize({ animate: false }), 120);
    }
    setTimeout(checkScrollLoadMore, 180);
  };
  document.addEventListener("visibilitychange", onResume);
  window.addEventListener("pageshow", onResume);
  window.addEventListener("resize", () => {
    updateScrubberVisibility();
    updateDockSlider();
  }, { passive: true });
}

const CHECK_SVG = `<svg style="width:14px;height:14px;stroke:#fff;fill:none;stroke-width:2.5;" viewBox="0 0 24 24"><path d="m5 13 4 4L19 7"/></svg>`;
const FAV_BADGE_SVG = `<svg style="width:12px;height:12px;fill:currentColor;" viewBox="0 0 24 24"><path d="M12 20.5s-7.5-4.8-9.2-9.2A5.1 5.1 0 0 1 12 6.8a5.1 5.1 0 0 1 9.2 4.5C19.5 15.7 12 20.5 12 20.5Z"/></svg>`;

function stopVideoElement(vidEl) {
  if (!vidEl) return;
  vidEl.pause();
  vidEl.onerror = null;
  vidEl.onended = null;
  if (vidEl.hasAttribute("src")) {
    vidEl.removeAttribute("src");
    vidEl.load();
  }
}

function syncGallerySelectionUI() {
  const wrap = $("galleryWrap");
  if (!wrap) return;
  const cards = wrap.querySelectorAll(".photo-card");
  for (const card of cards) {
    const id = Number(card.dataset.itemId);
    const isSel = state.selectMode && state.selectedIds.has(id);
    card.classList.toggle("selected", isSel);
    let chk = card.querySelector(".select-check");
    if (state.selectMode) {
      if (!chk) {
        chk = document.createElement("div");
        chk.className = "select-check";
        card.appendChild(chk);
      }
      const hasMark = chk.dataset.checked === "1";
      if (isSel !== hasMark) {
        chk.innerHTML = isSel ? CHECK_SVG : "";
        chk.dataset.checked = isSel ? "1" : "0";
      }
    } else if (chk) {
      chk.remove();
    }
  }
}

function removeItemsFromGalleryDOM(ids) {
  const idSet = new Set(ids.map(Number));
  state.items = state.items.filter((x) => !idSet.has(Number(x.id)));
  state.renderedCount = state.items.length;
  const wrap = $("galleryWrap");
  if (!wrap) return;
  if (!state.items.length) {
    renderGallery();
    return;
  }
  const touchedGroups = new Set();
  for (const id of idSet) {
    const card = wrap.querySelector(`.photo-card[data-item-id="${id}"]`);
    if (card) {
      const grp = card.closest(".date-group");
      card.remove();
      if (grp) touchedGroups.add(grp);
    }
  }
  for (const grp of touchedGroups) {
    const grid = grp.querySelector(".photo-grid");
    const count = grid ? grid.children.length : 0;
    if (count === 0) {
      grp.remove();
    } else {
      const span = grp.querySelector(".date-header span");
      if (span) span.textContent = String(count);
    }
  }
  const cards = wrap.querySelectorAll(".photo-card");
  cards.forEach((c, idx) => { c.dataset.index = String(idx); });
  updateScrubberVisibility();
}

const FAV_OUTLINE_SVG = `<svg style="width:13px;height:13px;fill:none;stroke:currentColor;stroke-width:2;" viewBox="0 0 24 24"><path d="M12 20.5s-7.5-4.8-9.2-9.2A5.1 5.1 0 0 1 12 6.8a5.1 5.1 0 0 1 9.2 4.5C19.5 15.7 12 20.5 12 20.5Z"/></svg>`;

function syncCardFavButtonState(btn, isFav) {
  if (!btn) return;
  const active = Boolean(isFav);
  btn.classList.toggle("is-active", active);
  btn.setAttribute("aria-pressed", active ? "true" : "false");
  btn.setAttribute("aria-label", t("lb.favTitle"));
  btn.title = t("lb.favTitle");
  btn.innerHTML = active ? FAV_BADGE_SVG : FAV_OUTLINE_SVG;
}

function createCardFavButton(item) {
  const fav = document.createElement("button");
  fav.type = "button";
  fav.className = "badge-fav";
  syncCardFavButtonState(fav, Boolean(item.is_favorite));
  fav.onclick = async (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (state.selectMode || fav.dataset.busy === "1") return;
    fav.dataset.busy = "1";
    const curItem = state.items.find((x) => Number(x.id) === Number(item.id)) || item;
    const prevFav = Boolean(curItem.is_favorite);
    try {
      const res = await api(`/api/items/${item.id}/favorite`, { method: "POST" });
      const nextFav = Boolean(res.is_favorite);
      item.is_favorite = nextFav ? 1 : 0;
      patchItemFavoriteInDOM(item.id, nextFav, prevFav);
      if (nextFav) {
        fav.classList.remove("fav-pop");
        void fav.offsetWidth;
        fav.classList.add("fav-pop");
      }
      if (state.lbIndex >= 0 && state.items[state.lbIndex] && Number(state.items[state.lbIndex].id) === Number(item.id) && $("lbFavBtn")) {
        $("lbFavBtn").classList.toggle("btn-fav-active", nextFav);
      }
    } catch (err) {
      if (err && err.message) showToast(err.message, 3500);
    } finally {
      fav.dataset.busy = "0";
    }
  };
  return fav;
}

function patchItemFavoriteInDOM(itemId, isFav, prevFavOverride = undefined) {
  const numId = Number(itemId);
  const favVal = isFav ? 1 : 0;
  const listItem = state.items.find((x) => Number(x.id) === numId);
  const prevFav = prevFavOverride !== undefined ? Boolean(prevFavOverride) : (listItem ? Boolean(listItem.is_favorite) : !isFav);
  if (listItem) listItem.is_favorite = favVal;

  if (prevFav !== Boolean(isFav) && state.stats) {
    state.stats.total_favorites = Math.max(0, Number(state.stats.total_favorites || 0) + (isFav ? 1 : -1));
    updateStatsUI(state.stats);
    if (state.mobileTab === "collections" && !state.inCollectionDetail) {
      renderCollections();
    }
  }

  if (state.view === "favorites" && !isFav) {
    removeItemsFromGalleryDOM([numId]);
    return;
  }

  const wrap = $("galleryWrap");
  if (!wrap) return;
  const card = wrap.querySelector(`.photo-card[data-item-id="${numId}"]`);
  if (!card) return;
  const existing = card.querySelector(".badge-fav");
  if (existing) {
    syncCardFavButtonState(existing, Boolean(isFav));
  } else if (listItem) {
    card.appendChild(createCardFavButton(listItem));
  }
}

function setSelectMode(enabled) {
  const changed = state.selectMode !== enabled || (!enabled && state.selectedIds.size > 0);
  state.selectMode = enabled;
  if (!enabled) {
    state.selectedIds.clear();
    closeBatchMoreMenu();
  }
  $("toggleSelectBtn").classList.toggle("btn-primary", enabled);
  $("mobileSelectBtn").textContent = enabled ? t("topbar.done") : t("topbar.select");
  $("mobileSelectBtn").classList.toggle("btn-primary", enabled);
  $("batchBar").classList.toggle("hidden", !enabled);
  $("mobileNav").classList.toggle("hidden", enabled || $("appShell").classList.contains("hidden"));
  updateBatchUI();
  if (!changed) return;
  if (state.view === "similar") syncSimilarSelectionUI();
  else syncGallerySelectionUI();
  if (!enabled && state.pendingGalleryReload && $("lightbox").classList.contains("hidden")) {
    state.pendingGalleryReload = false;
    if (!["places", "similar", "trash"].includes(state.view)) loadItems(true);
  }
}

function updateBatchUI() {
  const inAlbum = state.albumId != null;
  const hasSel = state.selectedIds.size > 0;
  if ($("batchRemoveAlbumBtn")) {
    $("batchRemoveAlbumBtn").classList.toggle("hidden", !inAlbum);
    $("batchRemoveAlbumBtn").disabled = !hasSel;
  }
  if ($("batchMenuRemoveAlbumBtn")) {
    $("batchMenuRemoveAlbumBtn").classList.toggle("hidden", !inAlbum);
    $("batchMenuRemoveAlbumBtn").disabled = !hasSel;
  }
  $("batchCount").textContent = `${state.selectedIds.size}`;
}

function buildPhotoCard(item, index) {
  const card = document.createElement("div");
  const isSelected = state.selectedIds.has(item.id);
  card.className = "photo-card" + (isSelected ? " selected" : "");
  card.dataset.itemId = String(item.id);
  card.dataset.index = String(index);

  let pressTimer = null;
  let justLongPressed = false;
  let lpStartX = 0;
  let lpStartY = 0;
  const cancelCardPress = () => {
    if (pressTimer) { clearTimeout(pressTimer); pressTimer = null; }
  };
  card.addEventListener("touchstart", (e) => {
    justLongPressed = false;
    if (state.selectMode || state.gridPinching || e.touches.length !== 1) {
      cancelCardPress();
      return;
    }
    lpStartX = e.touches[0].clientX;
    lpStartY = e.touches[0].clientY;
    pressTimer = setTimeout(() => {
      pressTimer = null;
      if (state.gridPinching || state.selectMode) return;
      justLongPressed = true;
      state.suppressClickUntil = Math.max(state.suppressClickUntil, Date.now() + 300);
      state.selectedIds.add(item.id);
      state.lastSelectedIndex = Number(card.dataset.index);
      setSelectMode(true);
    }, 480);
  }, { passive: true });
  card.addEventListener("touchend", cancelCardPress, { passive: true });
  card.addEventListener("touchmove", (e) => {
    if (!pressTimer) return;
    if (state.gridPinching || e.touches.length !== 1) { cancelCardPress(); return; }
    const pt = e.touches[0];
    if (Math.hypot(pt.clientX - lpStartX, pt.clientY - lpStartY) > 10) cancelCardPress();
  }, { passive: true });
  card.addEventListener("touchcancel", () => { cancelCardPress(); justLongPressed = false; }, { passive: true });

  card.onclick = (e) => {
    if (justLongPressed) {
      justLongPressed = false;
      e.preventDefault();
      e.stopPropagation();
      return;
    }
    if (state.justMarqueeDragged) return;
    const curIdx = Number(card.dataset.index);
    if (e.metaKey || e.ctrlKey) {
      e.preventDefault();
      if (state.selectedIds.has(item.id)) state.selectedIds.delete(item.id);
      else state.selectedIds.add(item.id);
      state.lastSelectedIndex = curIdx;
      if (!state.selectMode && state.selectedIds.size > 0) {
        setSelectMode(true);
      } else if (state.selectMode && state.selectedIds.size === 0) {
        setSelectMode(false);
      } else {
        const nowSel = state.selectedIds.has(item.id);
        card.classList.toggle("selected", nowSel);
        const chk = card.querySelector(".select-check");
        if (chk) { chk.innerHTML = nowSel ? CHECK_SVG : ""; chk.dataset.checked = nowSel ? "1" : "0"; }
        updateBatchUI();
      }
      return;
    }
    if (e.shiftKey && state.lastSelectedIndex >= 0) {
      const from = Math.min(state.lastSelectedIndex, curIdx);
      const to = Math.max(state.lastSelectedIndex, curIdx);
      for (let i = from; i <= to; i++) if (state.items[i]) state.selectedIds.add(state.items[i].id);
      state.lastSelectedIndex = curIdx;
      if (!state.selectMode) setSelectMode(true);
      else { updateBatchUI(); syncGallerySelectionUI(); }
      return;
    }
    if (state.selectMode) {
      if (state.selectedIds.has(item.id)) state.selectedIds.delete(item.id);
      else state.selectedIds.add(item.id);
      state.lastSelectedIndex = curIdx;
      const nowSel = state.selectedIds.has(item.id);
      card.classList.toggle("selected", nowSel);
      const chk = card.querySelector(".select-check");
      if (chk) { chk.innerHTML = nowSel ? CHECK_SVG : ""; chk.dataset.checked = nowSel ? "1" : "0"; }
      updateBatchUI();
      return;
    }
    openLightbox(curIdx);
  };

  const ext = (item.filename.split(".").pop() || "").toUpperCase();
  if (item.thumb_path) {
    const img = document.createElement("img");
    img.draggable = false;
    img.loading = "lazy";
    img.decoding = "async";
    img.className = "img-fade";
    img.onload = () => img.classList.add("img-loaded");
    img.onerror = () => img.classList.add("img-loaded");
    img.src = `/api/thumbs/${encodeURIComponent(item.thumb_path)}`;
    if (img.complete && img.naturalWidth > 0) img.classList.add("img-loaded");
    img.alt = item.filename;
    card.appendChild(img);
  } else {
    const ph = document.createElement("div");
    ph.className = "photo-placeholder";
    ph.textContent = item.filename;
    card.appendChild(ph);
  }

  if (item.live_video_id) {
    const lbadge = document.createElement("div");
    lbadge.className = "badge-live";
    lbadge.textContent = "LIVE";
    card.appendChild(lbadge);
  } else if (ext && ["HEIC", "DNG", "RAW", "MOV"].includes(ext)) {
    const badge = document.createElement("div");
    badge.className = "badge-ext";
    badge.textContent = ext;
    card.appendChild(badge);
  }

  if (!state.selectMode) {
    card.appendChild(createCardFavButton(item));
  }
  if (item.media_type === "video") {
    const vbadge = document.createElement("div");
    vbadge.className = "badge-video";
    const dur = formatDuration(item.duration);
    vbadge.innerHTML = `<svg style="width:10px;height:10px;fill:currentColor;" viewBox="0 0 24 24"><path d="M7 5v14l12-7z"/></svg>${dur || escapeHtml(t("lb.videoBadge"))}`;
    card.appendChild(vbadge);
  }
  if (state.selectMode) {
    const chk = document.createElement("div");
    chk.className = "select-check";
    chk.innerHTML = isSelected ? CHECK_SVG : "";
    chk.dataset.checked = isSelected ? "1" : "0";
    card.appendChild(chk);
  }
  return card;
}

function syncGalleryModeUI() {
  const mode = state.galleryMode === "grid" ? "grid" : "days";
  document.querySelectorAll("[data-gallery-mode]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.galleryMode === mode);
  });
  updateFloatingScrollDate();
}

function setGalleryMode(mode) {
  const next = mode === "grid" ? "grid" : "days";
  if (state.galleryMode === next) return;
  state.galleryMode = next;
  safeLocalSet("tg_gallery_mode", next);
  syncGalleryModeUI();
  renderGallery();
  updateFloatingScrollDate();
}

function syncSortOrderUI() {
  const order = state.sortOrder === "asc" ? "asc" : "desc";
  document.querySelectorAll("[data-sort-order]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.sortOrder === order);
  });
  const deskBtn = $("desktopSortBtn");
  if (deskBtn) {
    deskBtn.classList.toggle("active", order === "asc");
    deskBtn.title = order === "asc" ? t("sort.oldest") : t("sort.newest");
    deskBtn.setAttribute("aria-label", deskBtn.title);
    deskBtn.innerHTML = order === "asc"
      ? `<svg class="sf-icon" viewBox="0 0 24 24"><path d="M12 19V5"/><path d="m7 10 5-5 5 5"/></svg>`
      : `<svg class="sf-icon" viewBox="0 0 24 24"><path d="M12 5v14"/><path d="m7 14 5 5 5-5"/></svg>`;
  }
}

function setSortOrder(order) {
  const next = order === "asc" ? "asc" : "desc";
  if (state.sortOrder === next) return;
  state.sortOrder = next;
  safeLocalSet("tg_sort_order", next);
  syncSortOrderUI();
  loadItems(true);
}

let _scrollDateRaf = 0;
function findFirstVisibleCardInGrid(grid, thresholdY) {
  const cards = grid.children;
  const n = cards.length;
  if (n === 0) return null;
  let lo = 0;
  let hi = n - 1;
  let ans = 0;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    const r = cards[mid].getBoundingClientRect();
    if (r.bottom < thresholdY) {
      lo = mid + 1;
    } else {
      ans = mid;
      hi = mid - 1;
    }
  }
  return cards[ans] || cards[0];
}

function updateFloatingScrollDate() {
  const deskEl = $("floatingScrollDate");
  const mobEl = $("mobileScrollDate");
  const isMobile = window.innerWidth <= 820;
  const isGalleryView = !["places", "similar", "trash"].includes(state.view)
    && !(state.mobileTab === "collections" && !state.inCollectionDetail)
    && state.galleryMode === "grid"
    && state.items.length > 0;
  if (!isGalleryView) {
    if (deskEl) deskEl.classList.add("hidden");
    if (mobEl) mobEl.classList.add("hidden");
    return;
  }
  const wrap = $("galleryWrap");
  if (!wrap) return;
  const grid = wrap.querySelector(".photo-grid");
  if (!grid || !grid.children.length) {
    if (deskEl) deskEl.classList.add("hidden");
    if (mobEl) mobEl.classList.add("hidden");
    return;
  }
  const headerEl = isMobile ? document.querySelector(".mobile-header") : document.querySelector(".topbar");
  const headerBottom = headerEl ? headerEl.getBoundingClientRect().bottom : (isMobile ? 64 : 72);
  const thresholdY = headerBottom + 8;
  const card = findFirstVisibleCardInGrid(grid, thresholdY);
  const idx = card ? Number(card.dataset.index) : 0;
  const item = state.items[idx] || state.items[0];
  const label = item && item.taken_at ? formatDayHeader(item.taken_at) : "";
  if (deskEl) {
    if (label && !isMobile) {
      if (deskEl.textContent !== label) deskEl.textContent = label;
      deskEl.classList.remove("hidden");
    } else {
      deskEl.classList.add("hidden");
    }
  }
  if (mobEl) {
    if (label && isMobile) {
      if (mobEl.textContent !== label) mobEl.textContent = label;
      mobEl.classList.remove("hidden");
    } else {
      mobEl.classList.add("hidden");
    }
  }
}

function scheduleScrollDateUpdate() {
  if (state.galleryMode !== "grid") return;
  if (_scrollDateRaf) return;
  _scrollDateRaf = requestAnimationFrame(() => {
    _scrollDateRaf = 0;
    updateFloatingScrollDate();
  });
}

function appendGalleryItems(startIndex) {
  const wrap = $("galleryWrap");
  if (!wrap || startIndex >= state.items.length) return;
  const frag = document.createDocumentFragment();

  if (state.galleryMode === "grid") {
    let grid = wrap.firstElementChild && wrap.firstElementChild.classList.contains("photo-grid")
      ? wrap.firstElementChild
      : null;
    if (!grid) {
      grid = document.createElement("div");
      grid.className = "photo-grid is-seamless";
      wrap.appendChild(grid);
    }
    for (let index = startIndex; index < state.items.length; index++) {
      frag.appendChild(buildPhotoCard(state.items[index], index));
    }
    grid.appendChild(frag);
    state.renderedCount = state.items.length;
    updateScrubberVisibility();
    updateFloatingScrollDate();
    return;
  }

  let lastSection = wrap.lastElementChild && wrap.lastElementChild.classList.contains("date-group")
    ? wrap.lastElementChild
    : null;
  let lastKey = lastSection ? lastSection.dataset.dateKey : null;
  let lastGrid = lastSection ? lastSection.querySelector(".photo-grid") : null;

  for (let index = startIndex; index < state.items.length; index++) {
    const item = state.items[index];
    const key = (item.taken_at || "").slice(0, 10) || "unknown";
    if (key === lastKey && lastGrid && lastSection) {
      lastGrid.appendChild(buildPhotoCard(item, index));
      const countEl = lastSection.querySelector(".date-header span");
      if (countEl) countEl.textContent = String(lastGrid.children.length);
    } else {
      const section = document.createElement("div");
      section.className = "date-group";
      section.dataset.dateKey = key;
      section.dataset.label = formatDayHeader(item.taken_at);

      const header = document.createElement("div");
      header.className = "date-header";
      header.innerHTML = `${escapeHtml(section.dataset.label)} <span>1</span>`;
      section.appendChild(header);

      const grid = document.createElement("div");
      grid.className = "photo-grid";
      grid.appendChild(buildPhotoCard(item, index));
      section.appendChild(grid);

      frag.appendChild(section);
      lastSection = section;
      lastKey = key;
      lastGrid = grid;
    }
  }
  wrap.appendChild(frag);
  state.renderedCount = state.items.length;
  updateScrubberVisibility();
  updateFloatingScrollDate();
}

function renderGallery() {
  const wrap = $("galleryWrap");
  wrap.innerHTML = "";
  state.renderedCount = 0;

  if (!state.items.length) {
    updateScrubberVisibility();
    updateFloatingScrollDate();
    const isCleanMainLibrary =
      state.view === "all" &&
      !state.search &&
      !state.topicId &&
      !state.albumId &&
      !state.year;
    if (isCleanMainLibrary) {
      const descText = state.cloudMode ? t("empty.mainDescCloud") : t("empty.mainDesc");
      const actionsHtml = state.cloudMode
        ? `
          <button id="emptyCloudConnectBtn" class="btn btn-primary" type="button">${escapeHtml(t("empty.cloudConnectBtn"))}</button>
          <button id="emptyUploadBtn" class="btn" type="button">${escapeHtml(t("empty.cloudUploadBtn"))}</button>
        `
        : `
          <button id="emptyUploadBtn" class="btn btn-primary" type="button">${escapeHtml(t("empty.uploadBtn"))}</button>
          ${state.isLocalClient ? `<button id="emptyRestoreBackupBtn" class="btn" type="button">${escapeHtml(t("empty.restoreBtn"))}</button>` : ""}
        `;
      wrap.innerHTML = `
        <div class="empty-state">
          <svg class="sf-icon" style="width:44px;height:44px;opacity:0.45;" viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="16" rx="3.5"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="m4 17 5-5 4 4 3-3 4 4"/></svg>
          <h3>${escapeHtml(t("empty.title"))}</h3>
          <p id="emptyMainDesc">${escapeHtml(descText)}</p>
          <div class="empty-state-actions">${actionsHtml}</div>
          ${(!state.cloudMode && state.isLocalClient) ? `<div class="empty-state-hint">${t("empty.restoreHint")}</div>` : ""}
        </div>
      `;
      if ($("emptyCloudConnectBtn")) {
        $("emptyCloudConnectBtn").onclick = () => {
          updateQrModalView();
          $("qrModal").classList.remove("hidden");
        };
      }
      if ($("emptyUploadBtn")) {
        $("emptyUploadBtn").onclick = () => $("openUploadBtn").click();
      }
      if ($("emptyRestoreBackupBtn")) {
        $("emptyRestoreBackupBtn").onclick = () => triggerRestoreBackupPicker();
      }
      return;
    }
    const emptySub = state.search
      ? t("empty.searchDesc")
      : state.albumId
        ? t("empty.albumDesc")
        : t("empty.genericDesc");
    wrap.innerHTML = `
      <div class="empty-state">
        <svg class="sf-icon" style="width:44px;height:44px;opacity:0.45;" viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="16" rx="3.5"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="m4 17 5-5 4 4 3-3 4 4"/></svg>
        <h3>${escapeHtml(t("empty.title"))}</h3>
        <p>${escapeHtml(emptySub)}</p>
      </div>
    `;
    return;
  }

  appendGalleryItems(0);
}

/* Mobile two-finger pinch-to-zoom on gallery grid (iOS Photos–style live FLIP card rearrangement: 1 / 2 / 3 / 4 / 5 / 7 / 10 cols) */
function bindGridPinchZoom() {
  const wrap = $("galleryWrap");
  const pill = $("gridZoomPill");
  if (!wrap) return;

  let startDist = 0;
  let startIdx = 2;
  let currentIdx = 2;
  let anchorItemId = null;
  let anchorTop = 0;
  let pillTimer = null;
  let flipCleanupTimer = null;
  let lastStepAt = 0;

  const getDist = (t1, t2) => Math.hypot(t2.clientX - t1.clientX, t2.clientY - t1.clientY);

  const getVisibleCards = (bufferPx = 260) => {
    const out = [];
    const vh = window.innerHeight || 800;
    const cards = wrap.querySelectorAll(".photo-card");
    for (const c of cards) {
      const r = c.getBoundingClientRect();
      if (r.bottom >= -bufferPx && r.top <= vh + bufferPx) {
        out.push({ el: c, rect: r });
      }
    }
    return out;
  };

  const findAnchorCard = (midX, midY) => {
    const cards = getVisibleCards(80);
    let best = null;
    let bestDist = Infinity;
    for (const entry of cards) {
      const r = entry.rect;
      const d = Math.hypot((r.left + r.width / 2) - midX, (r.top + r.height / 2) - midY);
      if (d < bestDist) { bestDist = d; best = { card: entry.el, top: r.top }; }
    }
    return best;
  };

  const showPill = (cols) => {
    if (!pill) return;
    pill.textContent = `${cols}×`;
    pill.classList.remove("hidden");
    pill.style.opacity = "1";
    if (pillTimer) clearTimeout(pillTimer);
  };

  const hidePillSoon = () => {
    if (!pill) return;
    if (pillTimer) clearTimeout(pillTimer);
    pillTimer = setTimeout(() => {
      pill.style.opacity = "0";
      setTimeout(() => {
        if (pill.style.opacity === "0") pill.classList.add("hidden");
      }, 220);
    }, 520);
  };

  const flipToCols = (nextCols) => {
    if (nextCols === normalizeMobileCols(state.mobileCols)) return;
    // 1. Capture live visual FIRST rects, then clear any in-flight transforms so LAST rects are true grid slots
    const firstMap = new Map();
    const prevCards = getVisibleCards(320);
    for (const { el, rect } of prevCards) {
      firstMap.set(el, rect);
    }
    const anchorEl = anchorItemId ? wrap.querySelector(`.photo-card[data-item-id="${anchorItemId}"]`) : null;
    const keepTop = anchorEl ? (firstMap.get(anchorEl)?.top ?? anchorEl.getBoundingClientRect().top) : anchorTop;
    for (const { el } of prevCards) {
      el.style.transition = "none";
      el.style.transform = "";
      el.style.transformOrigin = "";
      el.style.opacity = "";
    }

    // 2. Switch grid columns synchronously
    state.mobileCols = nextCols;
    safeLocalSet("tg_mobile_cols", String(nextCols));
    applyGridPrefs();

    // 3. Pin anchor card under the user's fingers so surrounding tiles fan out / collapse around it
    if (anchorEl) {
      const afterTop = anchorEl.getBoundingClientRect().top;
      const deltaY = afterTop - keepTop;
      if (Math.abs(deltaY) > 1) {
        window.scrollTo({ top: Math.max(0, window.scrollY + deltaY), behavior: "auto" });
      }
      anchorTop = anchorEl.getBoundingClientRect().top;
    }

    // 4. Collect LAST rects for all cards now in/near the viewport
    const lastCards = getVisibleCards(260);
    const animating = [];
    wrap.classList.add("is-grid-animating");

    for (const { el, rect: last } of lastCards) {
      const first = firstMap.get(el);
      if (first && last.width > 0 && last.height > 0) {
        const dx = first.left - last.left;
        const dy = first.top - last.top;
        const sx = first.width / last.width;
        const sy = first.height / last.height;
        if (Math.abs(dx) < 0.5 && Math.abs(dy) < 0.5 && Math.abs(sx - 1) < 0.01) continue;
        el.style.transition = "none";
        el.style.transformOrigin = "top left";
        el.style.transform = `translate3d(${dx.toFixed(1)}px, ${dy.toFixed(1)}px, 0) scale(${sx.toFixed(4)}, ${sy.toFixed(4)})`;
        el.style.opacity = "1";
        animating.push({ el, fadeIn: false });
      } else {
        el.style.transition = "none";
        el.style.opacity = "0";
        el.style.transform = "scale(0.92)";
        el.style.transformOrigin = "center center";
        animating.push({ el, fadeIn: true });
      }
    }

    if (!animating.length) {
      wrap.classList.remove("is-grid-animating");
      return;
    }

    void wrap.offsetHeight;

    requestAnimationFrame(() => {
      for (const { el, fadeIn } of animating) {
        if (fadeIn) {
          el.style.transition = "transform 0.28s cubic-bezier(0.22, 1, 0.36, 1), opacity 0.22s ease";
          el.style.transform = "scale(1)";
          el.style.opacity = "1";
        } else {
          el.style.transition = "transform 0.28s cubic-bezier(0.22, 1, 0.36, 1)";
          el.style.transform = "translate3d(0, 0, 0) scale(1, 1)";
        }
      }
    });

    if (flipCleanupTimer) clearTimeout(flipCleanupTimer);
    flipCleanupTimer = setTimeout(() => {
      flipCleanupTimer = null;
      wrap.classList.remove("is-grid-animating");
      const dirty = wrap.querySelectorAll(".photo-card[style]");
      for (const el of dirty) {
        el.style.transition = "";
        el.style.transform = "";
        el.style.transformOrigin = "";
        el.style.opacity = "";
      }
    }, 310);

    if (nextCols >= 5) checkScrollLoadMore();
    updateFloatingScrollDate();
  };

  const canPinch = () => {
    if (window.innerWidth > 820) return false;
    if (wrap.classList.contains("hidden")) return false;
    if (state.story.open) return false;
    if ($("lightbox") && !$("lightbox").classList.contains("hidden")) return false;
    if (getOpenModalId()) return false;
    return state.items.length > 0;
  };

  wrap.addEventListener("touchstart", (e) => {
    if (e.touches.length === 2 && canPinch()) {
      if (e.cancelable) e.preventDefault();
      const t1 = e.touches[0];
      const t2 = e.touches[1];
      startDist = Math.max(24, getDist(t1, t2));
      startIdx = Math.max(0, MOBILE_COL_STEPS.indexOf(normalizeMobileCols(state.mobileCols)));
      currentIdx = startIdx;
      const midX = (t1.clientX + t2.clientX) / 2;
      const midY = (t1.clientY + t2.clientY) / 2;
      const anchor = findAnchorCard(midX, midY);
      anchorItemId = anchor ? anchor.card.dataset.itemId : null;
      anchorTop = anchor ? anchor.top : midY;
      state.gridPinching = true;
      wrap.classList.add("is-pinching");
      showPill(MOBILE_COL_STEPS[currentIdx]);
    }
  }, { passive: false });

  wrap.addEventListener("touchmove", (e) => {
    if (!state.gridPinching) return;
    if (e.touches.length < 2) return;
    if (e.cancelable) e.preventDefault();
    const d = Math.max(24, getDist(e.touches[0], e.touches[1]));
    const ratio = d / startDist;
    const rawShift = -Math.log2(ratio) / 0.34;
    const targetIdx = Math.max(0, Math.min(MOBILE_COL_STEPS.length - 1, Math.round(startIdx + rawShift)));
    if (targetIdx !== currentIdx) {
      const now = performance.now();
      if (now - lastStepAt < 120) return;
      lastStepAt = now;
      currentIdx += targetIdx > currentIdx ? 1 : -1;
      const nextCols = MOBILE_COL_STEPS[currentIdx];
      showPill(nextCols);
      if (navigator.vibrate) try { navigator.vibrate(6); } catch (_) {}
      flipToCols(nextCols);
    }
  }, { passive: false });

  const endPinch = (e) => {
    if (!state.gridPinching) return;
    if (e.touches && e.touches.length >= 2) return;
    state.gridPinching = false;
    state.suppressClickUntil = Math.max(state.suppressClickUntil, Date.now() + 280);
    wrap.classList.remove("is-pinching");
    hidePillSoon();
    anchorItemId = null;
    checkScrollLoadMore();
    updateFloatingScrollDate();
  };

  wrap.addEventListener("touchend", endPinch, { passive: true });
  wrap.addEventListener("touchcancel", endPinch, { passive: true });
}

/* Lightbox + Live Photo playback + Pinch Zoom */
function resetZoom(animate = false) {
  state.zoom.scale = 1; state.zoom.tx = 0; state.zoom.ty = 0;
  applyZoomTransform(animate);
}

function applyZoomTransform(animate = false) {
  const img = $("lbImage");
  img.style.transition = animate ? "transform 0.22s cubic-bezier(0.2, 0.8, 0.2, 1)" : "none";
  img.style.transform = `translate3d(${state.zoom.tx}px, ${state.zoom.ty}px, 0) scale(${state.zoom.scale})`;
}

const MAX_BOT_DOWNLOAD_BYTES = 20 * 1024 * 1024;

function getTelegramMessageUrl(item) {
  if (!item || !item.msg_id || !state.forumId) return "";
  const raw = String(state.forumId).trim();
  if (!raw) return "";
  const cleanChat = raw.startsWith("-100") ? raw.slice(4) : raw.replace(/^-/, "");
  if (!/^\d+$/.test(cleanChat)) return "";
  const tid = Number(item.topic_id);
  if (Number.isFinite(tid) && tid > 1) {
    return `https://t.me/c/${cleanChat}/${tid}/${Number(item.msg_id)}`;
  }
  return `https://t.me/c/${cleanChat}/${Number(item.msg_id)}`;
}

function isTelegramOnly(item) {
  if (!item) return false;
  if (Number(item.file_size || 0) > MAX_BOT_DOWNLOAD_BYTES) return true;
  return !item.bot_file_id && !item.msg_id;
}

function getTgFallbackTopicLabel(item) {
  if (!item) return "";
  const tp = (state.topics || []).find((x) => x.topic_id === item.topic_id);
  return tp ? formatTopicDisplayTitle(tp) : (item.topic_title || "");
}

function renderTgLinkList(items) {
  const list = $("tgLinkList");
  if (!list) return;
  list.textContent = "";
  for (const it of items) {
    const url = getTelegramMessageUrl(it);
    const row = document.createElement(url ? "a" : "div");
    row.className = "tg-link-row" + (url ? "" : " is-missing");
    if (url) {
      row.href = url;
      row.target = "_blank";
      row.rel = "noopener noreferrer";
      row.title = t("tg.openShort");
      row.addEventListener("click", () => {
        row.classList.add("is-opened");
        go.innerHTML = '<svg class="sf-icon" viewBox="0 0 24 24"><path d="M5 13l4 4L19 7"/></svg>';
      });
    }
    const info = document.createElement("div");
    info.className = "tg-link-info";
    const name = document.createElement("div");
    name.className = "tg-link-name";
    name.textContent = it.filename || t("tg.thisFile");
    name.title = it.filename || "";
    const meta = document.createElement("div");
    meta.className = "tg-link-meta";
    meta.textContent = [it.file_size ? formatBytes(it.file_size) : "", getTgFallbackTopicLabel(it)].filter(Boolean).join(" · ");
    info.append(name, meta);
    const go = document.createElement("span");
    go.className = "tg-link-go";
    go.setAttribute("aria-label", t("tg.openShort"));
    go.innerHTML = url
      ? '<svg class="sf-icon" viewBox="0 0 24 24"><path d="M7 17 17 7M8 7h9v9"/></svg>'
      : "—";
    row.append(info, go);
    list.appendChild(row);
  }
}

function openTelegramFallbackModal(itemOrItems, customMsg = null, tgUrlOverride = null) {
  const modal = $("tgLinkModal");
  const all = (Array.isArray(itemOrItems) ? itemOrItems : [itemOrItems]).filter(Boolean);
  const seen = new Set();
  const items = all.filter((it) => (it.id == null || seen.has(it.id) ? it.id == null : (seen.add(it.id), true)));
  const item = items[0] || null;
  const isList = items.length > 1;
  const url = tgUrlOverride || getTelegramMessageUrl(item);
  if (!modal) {
    showToast(customMsg || t("tg.over20Toast"), 5000);
    return;
  }
  const sizeLabel = item && item.file_size ? ` (${formatBytes(item.file_size)})` : "";
  const nameLabel = item && item.filename ? `«${item.filename}»` : t("tg.thisFile");
  $("tgLinkDesc").textContent = isList
    ? (customMsg || t("tg.listHint", { count: items.length }))
    : (customMsg || t("tg.over20Desc", { name: nameLabel, size: sizeLabel }));
  const anchor = $("tgLinkAnchor");
  const missingEl = $("tgLinkMissing");
  const list = $("tgLinkList");
  if (isList && list) {
    renderTgLinkList(items);
    list.classList.remove("hidden");
    anchor.classList.add("hidden");
    if (missingEl) missingEl.classList.add("hidden");
  } else {
    if (list) { list.classList.add("hidden"); list.textContent = ""; }
    if (url) {
      anchor.href = url;
      anchor.classList.remove("hidden");
      if (missingEl) missingEl.classList.add("hidden");
    } else {
      anchor.href = "#";
      anchor.classList.add("hidden");
      if (missingEl) missingEl.classList.remove("hidden");
    }
  }
  modal.classList.remove("hidden");
}

function preloadLightboxNeighbors(index) {
  [-1, 1].forEach((delta) => {
    const neighbor = state.items[index + delta];
    if (neighbor && neighbor.thumb_path) {
      const pre = new Image();
      pre.src = `/api/thumbs/${encodeURIComponent(neighbor.thumb_path)}`;
    }
  });
}

function openLightbox(index, navHint = "") {
  if (index < 0 || index >= state.items.length) return;
  if (state.lbCloseTimer) {
    clearTimeout(state.lbCloseTimer);
    state.lbCloseTimer = null;
  }
  const lb = $("lightbox");
  lb.classList.remove("lb-closing");
  const wasHidden = lb.classList.contains("hidden");
  state.lightboxIndex = index;
  const item = state.items[index];
  resetZoom(false);
  closeInfoSheet();

  if (wasHidden) {
    state.lbImmersive = false;
    lb.classList.remove("lb-immersive", "lb-closing");
    lb.style.background = "";
    lb.style.transform = "";
    lb.style.transition = "";
  }

  $("lbTitle").textContent = item.filename;
  $("lbFavBtn").classList.toggle("btn-fav-active", Boolean(item.is_favorite));
  $("lbLiveBtn").classList.toggle("hidden", !item.live_video_id);

  // Backup "Открыть в Telegram" button in top bar for ANY video (lifesaver for HEVC .MOV on Windows) or >20MB files
  const lbTgBtn = $("lbTgBtn");
  const tgUrl = getTelegramMessageUrl(item);
  if (lbTgBtn) {
    if (tgUrl && (item.media_type === "video" || isTelegramOnly(item))) {
      lbTgBtn.href = tgUrl;
      lbTgBtn.classList.remove("hidden");
    } else {
      lbTgBtn.classList.add("hidden");
    }
  }

  const imgEl = $("lbImage");
  const vidEl = $("lbVideo");
  const tgOverlay = $("lbTgOverlay");
  imgEl.style.transition = "";
  imgEl.style.transform = "";
  imgEl.style.opacity = "";
  imgEl.classList.remove("lb-slide-next", "lb-slide-prev");
  vidEl.style.transition = "";
  vidEl.style.transform = "";
  vidEl.style.opacity = "";
  vidEl.classList.remove("lb-slide-next", "lb-slide-prev");
  stopVideoElement(vidEl);
  if (tgOverlay) tgOverlay.classList.add("hidden");

  const showTgVideoOverlay = (msgText) => {
    vidEl.pause();
    vidEl.classList.add("hidden");
    imgEl.classList.remove("hidden");
    imgEl.src = item.thumb_path ? `/api/thumbs/${encodeURIComponent(item.thumb_path)}` : "";
    if (tgOverlay) {
      $("lbTgOverlayText").textContent = msgText;
      if (tgUrl) {
        $("lbTgOverlayLink").href = tgUrl;
        $("lbTgOverlayLink").classList.remove("hidden");
      } else {
        $("lbTgOverlayLink").classList.add("hidden");
      }
      tgOverlay.classList.remove("hidden");
    }
  };

  state.lbLoadToken = (state.lbLoadToken || 0) + 1;
  const myLoadToken = state.lbLoadToken;
  if (state.lbCloseTimer) { clearTimeout(state.lbCloseTimer); state.lbCloseTimer = null; }
  lb.classList.remove("lb-closing");
  const baseMeta = `${formatDayHeader(item.taken_at)} • ${formatBytes(item.file_size)}${item.width && item.height ? ` • ${item.width}×${item.height}` : ""}`;
  let initialMetaHint = "";

  if (item.media_type === "video" && !isTelegramOnly(item)) {
    imgEl.classList.add("hidden");
    vidEl.classList.remove("hidden");
    vidEl.poster = item.thumb_path ? `/api/thumbs/${encodeURIComponent(item.thumb_path)}` : "";
    vidEl.src = `/api/items/${item.id}/stream`;
    vidEl.onerror = () => {
      showTgVideoOverlay(t("lb.videoCodecOverlay"));
    };
  } else {
    vidEl.classList.add("hidden");
    imgEl.classList.remove("hidden");
    const thumbUrl = item.thumb_path ? `/api/thumbs/${encodeURIComponent(item.thumb_path)}` : "";
    imgEl.src = thumbUrl;
    if (item.media_type === "video" && isTelegramOnly(item)) {
      const sizeStr = formatBytes(item.file_size);
      showTgVideoOverlay(t("lb.videoOver20Overlay", { size: sizeStr }));
    } else if (item.media_type === "photo") {
      const canLoadOriginal = !isTelegramOnly(item);
      initialMetaHint = canLoadOriginal ? t("lb.loadingOriginal") : t("lb.previewHint");
      if (canLoadOriginal) {
        const fullUrl = `/api/items/${item.id}/stream`;
        const hiImg = new Image();
        hiImg.onload = () => {
          if (state.lbLoadToken !== myLoadToken || state.lightboxIndex !== index) return;
          if (!hiImg.naturalWidth) {
            $("lbMeta").textContent = `${baseMeta}${t("lb.previewHint")}`;
            return;
          }
          imgEl.src = fullUrl;
          $("lbMeta").textContent = `${baseMeta}${t("lb.originalLoaded")}`;
        };
        hiImg.onerror = () => {
          if (state.lbLoadToken !== myLoadToken || state.lightboxIndex !== index) return;
          $("lbMeta").textContent = `${baseMeta}${t("lb.previewHint")}`;
        };
        hiImg.src = fullUrl;
      }
    }
  }

  $("lbMeta").textContent = `${baseMeta}${initialMetaHint}`;
  lb.classList.remove("hidden");

  if (wasHidden) {
    lb.classList.remove("lb-anim-open");
    void lb.offsetWidth;
    lb.classList.add("lb-anim-open");
  } else if (navHint === "next" || navHint === "prev") {
    const mediaEl = imgEl.classList.contains("hidden") ? vidEl : imgEl;
    mediaEl.classList.remove("lb-slide-next", "lb-slide-prev");
    void mediaEl.offsetWidth;
    mediaEl.classList.add(navHint === "next" ? "lb-slide-next" : "lb-slide-prev");
  }

  preloadLightboxNeighbors(index);
}

function playLiveCompanion() {
  const item = state.items[state.lightboxIndex];
  if (!item || !item.live_video_id) return;
  const imgEl = $("lbImage");
  const vidEl = $("lbVideo");
  const restorePhoto = () => {
    stopVideoElement(vidEl);
    vidEl.classList.add("hidden");
    imgEl.classList.remove("hidden");
  };
  imgEl.classList.add("hidden");
  vidEl.classList.remove("hidden");
  vidEl.onerror = () => {
    restorePhoto();
    showToast(t("lb.livePlayErr"));
  };
  vidEl.onended = restorePhoto;
  vidEl.src = `/api/items/${item.live_video_id}/stream`;
  vidEl.play().catch(() => {
    restorePhoto();
    showToast(t("lb.liveVideoErr"));
  });
}

function closeLightbox(opts = {}) {
  const lb = $("lightbox");
  if (lb.classList.contains("hidden")) return;
  if (state.lbCloseTimer) {
    clearTimeout(state.lbCloseTimer);
    state.lbCloseTimer = null;
  }
  const vidEl = $("lbVideo");
  stopVideoElement(vidEl);
  if ($("lbTgOverlay")) $("lbTgOverlay").classList.add("hidden");
  closeInfoSheet();

  const finalizeClose = () => {
    lb.classList.add("hidden");
    lb.classList.remove("lb-closing", "lb-anim-open", "lb-immersive");
    lb.style.background = "";
    lb.style.transform = "";
    lb.style.transition = "";
    const imgEl = $("lbImage");
    if (imgEl) {
      imgEl.classList.remove("lb-slide-next", "lb-slide-prev");
      imgEl.style.transition = "";
      imgEl.style.transform = "";
      imgEl.style.opacity = "";
    }
    vidEl.classList.remove("lb-slide-next", "lb-slide-prev");
    vidEl.style.transition = "";
    vidEl.style.transform = "";
    vidEl.style.opacity = "";
    state.lightboxIndex = -1;
    state.lbImmersive = false;
    if (state.pendingGalleryReload && !state.selectMode) {
      state.pendingGalleryReload = false;
      if (!["places", "similar", "trash"].includes(state.view)) loadItems(true);
    }
  };

  if (opts && opts.immediate) {
    finalizeClose();
    return;
  }
  lb.classList.add("lb-closing");
  state.lbCloseTimer = setTimeout(() => {
    state.lbCloseTimer = null;
    if (!lb.classList.contains("lb-closing")) return;
    finalizeClose();
  }, 190);
}

async function jumpToItemInGallery(item) {
  if (!item) return;
  closeInfoSheet();
  if (typeof closeStoryViewer === "function") closeStoryViewer();
  state.albumId = null;
  state.search = "";
  if ($("searchInput")) $("searchInput").value = "";
  state.view = "all";
  const matchedTopic = item.topic_id != null
    ? (state.topics || []).find((tp) => tp.topic_id === item.topic_id)
    : null;
  if (matchedTopic) {
    state.topicId = matchedTopic.topic_id;
    state.year = null;
    state.pageTitle = formatTopicDisplayTitle(matchedTopic);
  } else {
    state.topicId = null;
    const yr = item.taken_at ? Number(String(item.taken_at).slice(0, 4)) : null;
    state.year = Number.isFinite(yr) && yr > 1970 ? yr : null;
    state.pageTitle = t("nav.all");
  }
  updateActiveNav();
  if (typeof loadTopics === "function") loadTopics();
  await loadCurrentScreen();
  let card = document.querySelector(`.photo-card[data-item-id="${item.id}"]`);
  let guard = 0;
  while (!card && state.hasMore && guard < 15) {
    guard++;
    await loadItems(false);
    card = document.querySelector(`.photo-card[data-item-id="${item.id}"]`);
  }
  if (card) {
    card.scrollIntoView({ behavior: "smooth", block: "center" });
    card.classList.remove("jump-highlight");
    void card.offsetWidth;
    card.classList.add("jump-highlight");
    setTimeout(() => card.classList.remove("jump-highlight"), 4500);
  }
}

function openInfoSheet(overrideItem = null, fromStory = false) {
  const item = overrideItem || state.items[state.lightboxIndex];
  state.infoItem = item || null;
  state.infoFromStory = !!fromStory;
  if ($("infoGalleryWrap")) {
    $("infoGalleryWrap").classList.toggle("hidden", !fromStory);
  }
  if (!item) return;
  $("infoFilename").textContent = item.filename;
  $("infoDate").textContent = formatDateTime(item.taken_at);
  const dims = item.width && item.height ? `${item.width}×${item.height}` : "";
  const ext = (item.filename.split(".").pop() || "").toUpperCase();
  $("infoSize").textContent = [formatBytes(item.file_size), ext, dims].filter(Boolean).join(" • ");
  $("infoCamera").textContent = item.camera || t("info.cameraUnknown");
  const matchedTopic = state.topics.find((tp) => tp.topic_id === item.topic_id);
  $("infoTopic").textContent = matchedTopic ? formatTopicDisplayTitle(matchedTopic) : (item.topic_title || "—");
  $("infoTagsInput").value = item.tags || "";

  if (item.gps_lat != null && item.gps_lon != null) {
    $("infoMapWrap").classList.remove("hidden");
    $("infoMapLink").href = `https://www.openstreetmap.org/?mlat=${encodeURIComponent(item.gps_lat)}&mlon=${encodeURIComponent(item.gps_lon)}#map=16/${encodeURIComponent(item.gps_lat)}/${encodeURIComponent(item.gps_lon)}`;
  } else {
    $("infoMapWrap").classList.add("hidden");
  }
  const tgUrl = getTelegramMessageUrl(item);
  if ($("infoTgWrap") && $("infoTgLink")) {
    if (tgUrl) {
      $("infoTgLink").href = tgUrl;
      $("infoTgWrap").classList.remove("hidden");
    } else {
      $("infoTgWrap").classList.add("hidden");
    }
  }
  const sheet = $("infoSheet");
  sheet.style.transition = ""; sheet.style.transform = "";
  $("infoBackdrop").classList.remove("hidden");
  sheet.classList.remove("hidden");
}

function closeInfoSheet() {
  $("infoBackdrop").classList.add("hidden");
  const sheet = $("infoSheet");
  sheet.classList.add("hidden");
  sheet.style.transition = ""; sheet.style.transform = "";
}

function bindInfoSheetSwipe() {
  const sheet = $("infoSheet");
  let startY = 0, deltaY = 0, dragging = false;
  sheet.addEventListener("touchstart", (e) => {
    if (e.target.tagName === "INPUT") return;
    startY = e.touches[0].clientY; deltaY = 0; dragging = true; sheet.style.transition = "none";
  }, { passive: true });
  sheet.addEventListener("touchmove", (e) => {
    if (!dragging) return;
    deltaY = e.touches[0].clientY - startY;
    if (deltaY > 0) { e.preventDefault(); sheet.style.transform = `translateY(${deltaY}px)`; }
  }, { passive: false });
  sheet.addEventListener("touchend", () => {
    if (!dragging) return;
    dragging = false; sheet.style.transition = "transform 0.22s ease";
    if (deltaY > 70) { sheet.style.transform = "translateY(100%)"; setTimeout(closeInfoSheet, 200); }
    else sheet.style.transform = "translateY(0)";
  });
  $("infoBackdrop").onclick = closeInfoSheet;
}

function bindLightboxGestures() {
  const lb = $("lightbox");
  const stage = $("lightboxStage");
  const imgEl = $("lbImage");
  const vidEl = $("lbVideo");
  const z = state.zoom;
  const getDist = (t1, t2) => Math.hypot(t2.clientX - t1.clientX, t2.clientY - t1.clientY);

  let dragAxis = null; // "x" | "y"
  let dragStartTime = 0;
  let lastDx = 0;
  let lastDy = 0;
  let movedDuringTouch = false;
  let singleTapTimer = null;
  let touchIgnored = false;

  const getActiveMedia = () => (vidEl && !vidEl.classList.contains("hidden") ? vidEl : imgEl);

  const isVideoControlsArea = (target, clientY) => {
    if (!target || target.tagName !== "VIDEO") return false;
    const r = target.getBoundingClientRect();
    return clientY > r.bottom - 56;
  };

  const resetSwipeVisuals = () => {
    const media = getActiveMedia();
    if (media && z.scale <= 1.05) {
      media.style.transition = "transform 0.24s cubic-bezier(0.32, 0.72, 0, 1)";
      media.style.transform = "";
      media.style.opacity = "";
    }
    lb.style.background = "";
    z.isPinching = false;
    z.isPanning = false;
    dragAxis = null;
    movedDuringTouch = false;
    touchIgnored = false;
    if (singleTapTimer) { clearTimeout(singleTapTimer); singleTapTimer = null; }
  };

  stage.addEventListener("touchstart", (e) => {
    touchIgnored = false;
    movedDuringTouch = false;
    if (e.target && e.target.closest("button, a, #lbTgOverlay")) {
      touchIgnored = true;
      return;
    }
    const firstTouch = e.touches[0];
    if (firstTouch && isVideoControlsArea(e.target, firstTouch.clientY)) {
      touchIgnored = true;
      return;
    }
    const media = getActiveMedia();
    media.classList.remove("lb-slide-next", "lb-slide-prev");
    lb.classList.remove("lb-anim-open");
    if (e.touches.length >= 2) {
      if (media === vidEl) {
        touchIgnored = true;
        return;
      }
      z.isPinching = true; z.hadMultiTouch = true; z.isPanning = false;
      dragAxis = null;
      z.pinchStartDist = getDist(e.touches[0], e.touches[1]); z.pinchStartScale = z.scale;
      return;
    }
    const t = e.touches[0];
    // Yield left-edge swipe to global edge-back gesture
    if (t.clientX <= 30 && z.scale <= 1.05) {
      dragAxis = null;
      touchIgnored = true;
      return;
    }
    z.touchStartX = t.clientX; z.touchStartY = t.clientY; z.hadMultiTouch = false;
    dragAxis = null;
    dragStartTime = Date.now();
    lastDx = 0;
    lastDy = 0;
    if (z.scale > 1.05 && media === imgEl) {
      z.isPanning = true; z.panStartX = t.clientX; z.panStartY = t.clientY; z.panOriginX = z.tx; z.panOriginY = z.ty;
    }
  }, { passive: true });

  stage.addEventListener("touchmove", (e) => {
    if (touchIgnored) return;
    if (z.isPinching && e.touches.length >= 2) {
      e.preventDefault();
      movedDuringTouch = true;
      z.scale = Math.max(1, Math.min(4.5, z.pinchStartScale * (getDist(e.touches[0], e.touches[1]) / z.pinchStartDist)));
      if (z.scale <= 1.02) { z.tx = 0; z.ty = 0; }
      applyZoomTransform(false); return;
    }
    if (z.isPanning && e.touches.length === 1 && z.scale > 1.05) {
      const pdx = e.touches[0].clientX - z.panStartX;
      const pdy = e.touches[0].clientY - z.panStartY;
      if (Math.hypot(pdx, pdy) >= 10) movedDuringTouch = true;
      e.preventDefault();
      z.tx = z.panOriginX + pdx;
      z.ty = z.panOriginY + pdy;
      applyZoomTransform(false);
      return;
    }
    if (e.touches.length !== 1 || z.hadMultiTouch || z.scale > 1.05) return;
    if (z.touchStartX <= 30) return;

    const t = e.touches[0];
    const dx = t.clientX - z.touchStartX;
    const dy = t.clientY - z.touchStartY;
    lastDx = dx;
    lastDy = dy;
    if (Math.hypot(dx, dy) >= 10) movedDuringTouch = true;

    if (!dragAxis && (Math.abs(dx) > 10 || Math.abs(dy) > 10)) {
      dragAxis = Math.abs(dx) >= Math.abs(dy) ? "x" : "y";
    }
    if (!dragAxis) return;
    e.preventDefault();

    const media = getActiveMedia();
    if (dragAxis === "y") {
      if (dy > 0) {
        const scale = Math.max(0.76, 1 - dy / 900);
        const alpha = Math.max(0.12, 0.96 - dy / 420);
        media.style.transition = "none";
        media.style.transform = `translate3d(${dx * 0.28}px, ${dy}px, 0) scale(${scale})`;
        lb.style.background = `rgba(0, 0, 0, ${alpha})`;
      }
    } else if (dragAxis === "x") {
      const atStart = state.lightboxIndex <= 0 && dx > 0;
      const atEnd = state.lightboxIndex >= state.items.length - 1 && dx < 0;
      const effDx = (atStart || atEnd) ? dx * 0.28 : dx;
      media.style.transition = "none";
      media.style.transform = `translate3d(${effDx}px, 0, 0)`;
    }
  }, { passive: false });

  stage.addEventListener("touchend", (e) => {
    if (touchIgnored) { touchIgnored = false; return; }
    if (z.isPinching) {
      if (e.touches.length < 2) {
        z.isPinching = false;
        if (z.scale < 1.08) resetZoom(true);
      }
      return;
    }

    const t = e.changedTouches[0];
    const dx = t ? t.clientX - z.touchStartX : 0;
    const dy = t ? t.clientY - z.touchStartY : 0;
    const dt = Math.max(1, Date.now() - dragStartTime);
    const axis = dragAxis;
    dragAxis = null;
    const wasPanning = z.isPanning;
    z.isPanning = false;

    const media = getActiveMedia();

    // Tap / Double-tap MUST run BEFORE returning for zoomed state so double-tap zoom-out works!
    if (!z.hadMultiTouch && !axis && !movedDuringTouch && Math.abs(dx) < 12 && Math.abs(dy) < 12) {
      const now = Date.now();
      if (media === imgEl && now - z.lastTapTime < 280) {
        if (singleTapTimer) { clearTimeout(singleTapTimer); singleTapTimer = null; }
        if (z.scale > 1.1) resetZoom(true);
        else { z.scale = 2.5; z.tx = 0; z.ty = 0; applyZoomTransform(true); }
        z.lastTapTime = 0;
        return;
      }
      z.lastTapTime = now;
      if (e.target && e.target.closest("#lbImage")) {
        singleTapTimer = setTimeout(() => {
          singleTapTimer = null;
          state.lbImmersive = !state.lbImmersive;
          lb.classList.toggle("lb-immersive", state.lbImmersive);
        }, 285);
      }
      return;
    }

    if (wasPanning || z.hadMultiTouch || z.scale > 1.05) return;
    if (z.touchStartX <= 30) return;

    if (axis === "y") {
      const velY = dy / dt;
      if (dy > 95 || (dy > 42 && velY > 0.5)) {
        media.style.transition = "transform 0.2s cubic-bezier(0.32, 0.72, 0, 1), opacity 0.18s ease";
        media.style.transform = `translate3d(${dx * 0.25}px, ${Math.max(dy + 180, 360)}px, 0) scale(0.72)`;
        media.style.opacity = "0";
        closeLightbox();
        return;
      }
      if (dy < -65) {
        media.style.transition = "transform 0.24s cubic-bezier(0.32, 0.72, 0, 1)";
        media.style.transform = "";
        lb.style.background = "";
        openInfoSheet();
        return;
      }
      media.style.transition = "transform 0.26s cubic-bezier(0.32, 0.72, 0, 1)";
      media.style.transform = "";
      lb.style.background = "";
      return;
    }

    if (axis === "x") {
      const velX = Math.abs(dx) / dt;
      const commit = Math.abs(dx) > 65 || (Math.abs(dx) > 28 && velX > 0.42);
      if (commit && dx > 0 && state.lightboxIndex > 0) {
        openLightbox(state.lightboxIndex - 1, "prev");
      } else if (commit && dx < 0 && state.lightboxIndex < state.items.length - 1) {
        openLightbox(state.lightboxIndex + 1, "next");
      } else {
        media.style.transition = "transform 0.28s cubic-bezier(0.32, 0.72, 0, 1)";
        media.style.transform = "";
      }
    }
  });

  stage.addEventListener("touchcancel", () => {
    resetSwipeVisuals();
  }, { passive: true });
}

function bindDesktopMarqueeSelect() {
  const box = $("marqueeBox");
  if (!box) return;
  const EDGE_ZONE = 92;
  let activeWrap = null;
  let dragged = false;
  let startPageX = 0;
  let startPageY = 0;
  let curClientX = 0;
  let curClientY = 0;
  let baseSelection = new Set();
  let lastAnchorIdx = -1;
  let autoScrollRaf = 0;
  let scrollSyncRaf = 0;

  const stopAutoScroll = () => {
    if (autoScrollRaf) {
      cancelAnimationFrame(autoScrollRaf);
      autoScrollRaf = 0;
    }
  };

  const computeAutoScrollSpeed = () => {
    if (!activeWrap || !dragged) return 0;
    if (curClientY < EDGE_ZONE) {
      const ratio = Math.min(1.6, (EDGE_ZONE - curClientY) / EDGE_ZONE);
      return -Math.ceil(2 + 24 * ratio * ratio);
    }
    const bottomLimit = window.innerHeight - EDGE_ZONE;
    if (curClientY > bottomLimit) {
      const ratio = Math.min(1.6, (curClientY - bottomLimit) / EDGE_ZONE);
      return Math.ceil(2 + 24 * ratio * ratio);
    }
    return 0;
  };

  const activateDragIfNeeded = () => {
    const dx = (curClientX + window.scrollX) - startPageX;
    const dy = (curClientY + window.scrollY) - startPageY;
    if (!dragged && Math.hypot(dx, dy) < 8) return false;
    if (!dragged) {
      dragged = true;
      if (!state.selectMode) {
        state.selectMode = true;
        $("toggleSelectBtn").classList.add("btn-primary");
        $("batchBar").classList.remove("hidden");
      }
      box.classList.remove("hidden");
    }
    return true;
  };

  const applyMarqueeAtCurrentPointer = () => {
    if (!activeWrap || !dragged) return;
    const scrollX = window.scrollX;
    const scrollY = window.scrollY;
    const curPageX = curClientX + scrollX;
    const curPageY = curClientY + scrollY;

    const docLeft = Math.min(startPageX, curPageX);
    const docRight = Math.max(startPageX, curPageX);
    const docTop = Math.min(startPageY, curPageY);
    const docBottom = Math.max(startPageY, curPageY);

    // Viewport-space selection rect (can extend negative/past viewport so scrolled-off top cards stay selected!)
    const vpLeft = docLeft - scrollX;
    const vpRight = docRight - scrollX;
    const vpTop = docTop - scrollY;
    const vpBottom = docBottom - scrollY;

    // Clamp visual fixed overlay to viewport bounds to keep GPU backdrop-filter lightweight
    const visLeft = Math.max(-2, vpLeft);
    const visRight = Math.min(window.innerWidth + 2, vpRight);
    const visTop = Math.max(-2, vpTop);
    const visBottom = Math.min(window.innerHeight + 2, vpBottom);
    const visW = Math.max(0, visRight - visLeft);
    const visH = Math.max(0, visBottom - visTop);
    if (visW <= 0 || visH <= 0) {
      box.classList.add("hidden");
    } else {
      box.classList.remove("hidden");
      box.style.left = `${visLeft}px`;
      box.style.top = `${visTop}px`;
      box.style.width = `${visW}px`;
      box.style.height = `${visH}px`;
    }

    const nextSelection = new Set(baseSelection);
    let hitIdx = -1;
    activeWrap.querySelectorAll(".photo-card").forEach((card) => {
      const r = card.getBoundingClientRect();
      const intersects = !(r.right < vpLeft || r.left > vpRight || r.bottom < vpTop || r.top > vpBottom);
      const id = Number(card.dataset.itemId);
      if (intersects) {
        nextSelection.add(id);
        const cIdx = Number(card.dataset.index);
        if (Number.isFinite(cIdx)) hitIdx = cIdx;
      }
      const isSel = nextSelection.has(id);
      card.classList.toggle("selected", isSel);
      let chk = card.querySelector(".select-check");
      if (!chk) {
        chk = document.createElement("div");
        chk.className = "select-check";
        card.appendChild(chk);
      }
      const hasMark = chk.dataset.checked === "1";
      if (isSel !== hasMark) {
        chk.innerHTML = isSel ? CHECK_SVG : "";
        chk.dataset.checked = isSel ? "1" : "0";
      }
    });
    if (hitIdx >= 0) lastAnchorIdx = hitIdx;
    state.selectedIds = nextSelection;
    updateBatchUI();
  };

  const autoScrollTick = () => {
    autoScrollRaf = 0;
    const speed = computeAutoScrollSpeed();
    if (!speed) return;
    window.scrollBy(0, speed);
    if (speed > 0) checkScrollLoadMore();
    applyMarqueeAtCurrentPointer();
    autoScrollRaf = requestAnimationFrame(autoScrollTick);
  };

  const ensureAutoScrollLoop = () => {
    if (!autoScrollRaf && computeAutoScrollSpeed() !== 0) {
      autoScrollRaf = requestAnimationFrame(autoScrollTick);
    }
  };

  const finishMarquee = () => {
    stopAutoScroll();
    if (scrollSyncRaf) {
      cancelAnimationFrame(scrollSyncRaf);
      scrollSyncRaf = 0;
    }
    if (!activeWrap) return;
    const wasSimilar = activeWrap.id === "similarWrap";
    activeWrap = null;
    if (dragged) {
      dragged = false;
      box.classList.add("hidden");
      if (lastAnchorIdx >= 0) state.lastSelectedIndex = lastAnchorIdx;
      state.justMarqueeDragged = true;
      setTimeout(() => { state.justMarqueeDragged = false; }, 80);
      if (state.selectedIds.size === 0) setSelectMode(false);
      else if (wasSimilar) syncSimilarSelectionUI();
      else syncGallerySelectionUI();
    }
  };

  ["galleryWrap", "similarWrap"].forEach((wrapId) => {
    const el = $(wrapId);
    if (!el) return;
    el.addEventListener("dragstart", (e) => {
      e.preventDefault();
    });
    el.addEventListener("mousedown", (e) => {
      if (e.button !== 0 || e.target.closest("button, input, a, .similar-toolbar")) return;
      activeWrap = el;
      dragged = false;
      curClientX = e.clientX;
      curClientY = e.clientY;
      startPageX = e.clientX + window.scrollX;
      startPageY = e.clientY + window.scrollY;
      lastAnchorIdx = -1;
      baseSelection = (e.shiftKey || e.metaKey || e.ctrlKey) ? new Set(state.selectedIds) : new Set();
    });
  });

  window.addEventListener("mousemove", (e) => {
    if (!activeWrap) return;
    if (e.buttons !== undefined && (e.buttons & 1) === 0) {
      finishMarquee();
      return;
    }
    curClientX = e.clientX;
    curClientY = e.clientY;
    if (!activateDragIfNeeded()) return;
    e.preventDefault();
    applyMarqueeAtCurrentPointer();
    if (computeAutoScrollSpeed() !== 0) ensureAutoScrollLoop();
    else stopAutoScroll();
  });

  window.addEventListener("scroll", () => {
    if (!activeWrap) return;
    if (!activateDragIfNeeded()) return;
    if (scrollSyncRaf) return;
    scrollSyncRaf = requestAnimationFrame(() => {
      scrollSyncRaf = 0;
      if (!activeWrap || !dragged) return;
      applyMarqueeAtCurrentPointer();
      if (window.scrollY + window.innerHeight > document.documentElement.scrollHeight - 750) {
        checkScrollLoadMore();
      }
    });
  }, { passive: true });

  window.addEventListener("mouseup", finishMarquee);
  window.addEventListener("blur", finishMarquee);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") finishMarquee();
  });
}

function bindTimelineScrubber() {
  const scrubber = $("timelineScrubber"), thumb = $("scrubberThumb"), pill = $("scrubberPill");
  let dragging = false;
  let cachedHeight = 0;
  let scrollRaf = 0;
  let hidePillTimer = null;

  const measureHeight = () => {
    const h = scrubber.getBoundingClientRect().height;
    if (h > 0) cachedHeight = h;
    return cachedHeight;
  };
  window.addEventListener("resize", () => { cachedHeight = 0; }, { passive: true });

  const setThumbY = (ratio, h) => {
    const y = ratio * Math.max(0, h - 36);
    thumb.style.transform = `translate3d(0, ${y}px, 0)`;
  };

  const scrollToY = (clientY) => {
    const rect = scrubber.getBoundingClientRect();
    cachedHeight = rect.height || cachedHeight || 1;
    const ratio = Math.max(0, Math.min(1, (clientY - rect.top) / cachedHeight));
    const maxScroll = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
    window.scrollTo({ top: ratio * maxScroll, behavior: "auto" });
    setThumbY(ratio, cachedHeight);
    const groups = document.querySelectorAll(".date-group");
    let label = "";
    for (const g of groups) {
      const top = g.getBoundingClientRect().top;
      if (top <= 140) label = g.dataset.label || label;
      else break;
    }
    if (!label && groups.length) label = groups[0].dataset.label || "";
    if (label) {
      pill.textContent = label;
      const pillY = Math.max(80, Math.min(window.innerHeight - 90, clientY));
      pill.style.transform = `translate3d(0, ${pillY}px, 0) translateY(-50%)`;
      pill.classList.remove("hidden");
    }
  };
  scrubber.addEventListener("pointerdown", (e) => {
    dragging = true;
    if (hidePillTimer) { clearTimeout(hidePillTimer); hidePillTimer = null; }
    scrubber.setPointerCapture(e.pointerId);
    scrollToY(e.clientY);
  });
  scrubber.addEventListener("pointermove", (e) => { if (dragging) scrollToY(e.clientY); });
  const endDrag = () => {
    dragging = false;
    if (hidePillTimer) clearTimeout(hidePillTimer);
    hidePillTimer = setTimeout(() => pill.classList.add("hidden"), 450);
  };
  scrubber.addEventListener("pointerup", endDrag);
  scrubber.addEventListener("pointercancel", endDrag);
  window.addEventListener("scroll", () => {
    if (dragging || scrollRaf) return;
    scrollRaf = requestAnimationFrame(() => {
      scrollRaf = 0;
      if (dragging || scrubber.classList.contains("hidden")) return;
      const h = cachedHeight || measureHeight();
      if (!h) return;
      const maxScroll = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
      const ratio = Math.max(0, Math.min(1, window.scrollY / maxScroll));
      setThumbY(ratio, h);
    });
  }, { passive: true });
}

async function promptCreateAlbum() {
  const name = await uiPrompt(t("album.newPrompt"), {
    title: t("album.newTitle"),
    placeholder: t("album.newPlaceholder"),
    confirmText: t("album.createBtn"),
  });
  if (!name || !name.trim()) return;
  try {
    await api("/api/albums", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: name.trim() }) });
    await loadAlbums();
    if (state.mobileTab === "collections" && !state.inCollectionDetail) renderCollections();
  } catch (e) {
    showToast(t("album.createErr", { err: e.message }), 5000);
  }
}

async function removeItemsFromCurrentAlbumByIds(ids) {
  if (!ids.length || state.albumId == null) return;
  try {
    const res = await api(`/api/albums/${state.albumId}/items/remove`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ids }),
    });
    const removedCount = Number((res && res.removed) || ids.length);
    setSelectMode(false);
    await Promise.all([loadAlbums(), loadItems(true)]);
    showToast(t("album.removedFromAlbum", { files: pluralFiles(removedCount) }), 3000);
  } catch (e) {
    showToast(e.message, 4000);
  }
}

async function addItemsToAlbumByIds(ids) {
  if (!ids.length) return;
  try {
    let targetAlbum = null;
    if (!state.albums.length) {
      const name = await uiPrompt(t("album.emptyAddPrompt"), {
        title: t("album.addTitle"),
        placeholder: t("album.addPlaceholder"),
        confirmText: t("album.createAddBtn"),
      });
      if (!name || !name.trim()) return;
      targetAlbum = await api("/api/albums", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: name.trim() }) });
    } else {
      const choices = state.albums.map((a) => ({ label: a.name, value: a }));
      const ans = await uiPrompt(t("album.pickPrompt", { files: pluralFiles(ids.length) }), {
        title: t("album.addTitle"),
        placeholder: t("album.pickPlaceholder"),
        confirmText: t("album.createAddBtn"),
        choices,
      });
      if (!ans) return;
      if (typeof ans === "object" && ans.choice) {
        targetAlbum = ans.choice;
      } else if (typeof ans === "string" && ans.trim()) {
        targetAlbum = await api("/api/albums", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: ans.trim() }) });
      } else {
        return;
      }
    }
    await api(`/api/albums/${targetAlbum.id}/items`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ids }) });
    if (state.selectMode) setSelectMode(false);
    await loadAlbums();
    showToast(t("album.addedToast", { name: targetAlbum.name }));
  } catch (e) {
    showToast(t("album.err", { err: e.message }), 5000);
  }
}

async function addSelectedToAlbum() {
  await addItemsToAlbumByIds(Array.from(state.selectedIds));
}

async function deleteItemsByIds(ids) {
  if (!ids.length || state.deleting) return;
  const pool = state.view === "similar" ? state.similarItems : state.items;
  const msg = ids.length === 1
    ? t("trash.moveConfirmOne", { name: (pool.find((x) => x.id === ids[0]) || {}).filename || t("ctx.fileFallback") })
    : t("trash.moveConfirmMany", { files: pluralFiles(ids.length) });
  const ok = await uiConfirm(msg, {
    title: t("trash.moveTitle"),
    confirmText: t("trash.purgeOne"),
    danger: true,
  });
  if (!ok) return;

  if (state.selectMode) setSelectMode(false);

  state.deleting = true;
  state.deleteText = t("banner.movingTrash");
  state.deletePct = 40;
  updateBannerUI(state.lastStatusData?.upload, state.lastStatusData?.heavy);

  try {
    if (ids.length === 1) {
      await api(`/api/items/${ids[0]}`, { method: "DELETE" });
    } else {
      await api("/api/items/batch-delete", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ids }),
      });
    }
    if (state.view === "similar") {
      removeDeletedFromSimilarUI(ids);
    } else {
      removeItemsFromGalleryDOM(ids);
    }
    showToast(t("trash.movedMany", { files: pluralFiles(ids.length) }));
    await refreshStatsOnly();
  } catch (e) {
    showToast(t("trash.deleteErr", { err: e.message }), 5000);
  } finally {
    state.deleting = false;
    updateBannerUI(state.lastStatusData?.upload, state.lastStatusData?.heavy);
  }
}

async function tagItemsByIds(ids) {
  if (!ids.length) return;
  const tag = await uiPrompt(ids.length === 1 ? t("tag.promptOne") : t("tag.promptMany", { files: pluralFiles(ids.length) }), {
    title: t("tag.title"),
    placeholder: t("tag.placeholder"),
    confirmText: t("info.saveBtn"),
  });
  if (!tag || !tag.trim()) return;
  try {
    await api("/api/items/batch-tag", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ids, tag: tag.trim() }) });
    if (state.selectMode) setSelectMode(false);
    await loadItems(true);
  } catch (e) {
    showToast(t("tag.err", { err: e.message }), 5000);
  }
}

function isIOSDevice() {
  return /iPad|iPhone|iPod/.test(navigator.userAgent)
    || (navigator.platform === "MacIntel" && Number(navigator.maxTouchPoints || 0) > 1);
}

function maybeShowIOSHttpDownloadHint() {
  if (isIOSDevice() && !window.isSecureContext) {
    showToast(t("dl.iphoneToast"), 5500);
  }
}

async function zipItemsByIds(ids, overrideItems = null) {
  if (!ids.length) return;
  if (state.activeZipJobId) return;
  const pool = overrideItems || (state.view === "similar" ? state.similarItems : state.items);
  const idSet = new Set(ids);
  const selectedItems = pool.filter((it) => idSet.has(it.id));
  const largeItems = selectedItems.filter((it) => isTelegramOnly(it));
  const smallItems = selectedItems.filter((it) => !isTelegramOnly(it));

  if (selectedItems.length && !smallItems.length && largeItems.length) {
    openTelegramFallbackModal(
      largeItems,
      t("dl.allOver20", { count: largeItems.length })
    );
    return;
  }

  const targetIds = smallItems.length ? smallItems.map((it) => it.id) : ids;
  const btn = $("batchZipBtn"), prev = btn ? btn.textContent : "ZIP";
  const card = $("zipProgressCard");
  const titleEl = $("zipProgressTitle");
  const pctEl = $("zipProgressPct");
  const fillEl = $("zipProgressFill");
  const metaEl = $("zipProgressMeta");
  const cancelBtn = $("zipCancelBtn");

  const renderZipProgress = (done, total, bytesDone, skippedCnt) => {
    const safeTotal = Math.max(1, Number(total || targetIds.length));
    const safeDone = Math.min(safeTotal, Math.max(0, Number(done || 0)));
    const pct = Math.min(100, Math.max(safeDone > 0 ? 4 : 0, Math.round((safeDone / safeTotal) * 100)));
    if (titleEl) titleEl.textContent = t("dl.zipPrepTitle", { done: safeDone, total: safeTotal });
    if (pctEl) pctEl.textContent = `${pct}%`;
    if (fillEl) fillEl.style.width = `${Math.max(4, pct)}%`;
    if (metaEl) {
      const sizeStr = formatBytes(bytesDone || 0);
      metaEl.textContent = skippedCnt > 0
        ? t("dl.zipPrepMetaSkip", { size: sizeStr, skipped: skippedCnt })
        : t("dl.zipPrepMeta", { size: sizeStr });
    }
    if (btn) btn.textContent = pct > 0 ? `ZIP ${pct}%` : "ZIP...";
  };

  state.zipCancelledByUser = false;
  state.activeZipJobId = "starting";
  if (btn) { btn.textContent = "ZIP..."; btn.disabled = true; }
  if (card) card.classList.remove("hidden");
  renderZipProgress(0, targetIds.length, 0, largeItems.length);

  if (state.cloudMode && typeof runCloudClientZip === "function") {
    return await runCloudClientZip({ selectedItems, targetIds, largeItems, btn, prev, card, cancelBtn });
  }

  if (cancelBtn) {
    cancelBtn.disabled = false;
    cancelBtn.onclick = () => {
      state.zipCancelledByUser = true;
      cancelBtn.disabled = true;
      const curId = state.activeZipJobId;
      if (curId && curId !== "starting") {
        api(`/api/items/batch-zip/jobs/${encodeURIComponent(curId)}/cancel`, { method: "POST" }).catch(() => {});
      }
    };
  }

  try {
    const startRes = await fetch("/api/items/batch-zip/start", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Lang": getUiLang(), "X-Requested-With": "TGSmartCloud" },
      body: JSON.stringify({ ids: targetIds }),
    });
    if (!startRes.ok) {
      const errData = await startRes.json().catch(() => ({}));
      if (startRes.status === 413 && (errData.telegram_url || largeItems.length)) {
        openTelegramFallbackModal(largeItems.length ? largeItems : selectedItems[0], errData.detail, errData.telegram_url);
        return;
      }
      throw new Error(errData.detail || t("dl.zipFailed"));
    }
    const startData = await startRes.json();
    const jobId = startData.job_id;
    state.activeZipJobId = jobId;

    if (state.zipCancelledByUser) {
      api(`/api/items/batch-zip/jobs/${encodeURIComponent(jobId)}/cancel`, { method: "POST" }).catch(() => {});
      showToast(t("dl.zipCancelled"), 3000);
      return;
    }

    while (true) {
      const st = await api(`/api/items/batch-zip/jobs/${encodeURIComponent(jobId)}`);
      const skippedCount = Math.max(largeItems.length, Array.isArray(st.skipped_large) ? st.skipped_large.length : 0);
      renderZipProgress(st.done, st.total, st.bytes_done, skippedCount);

      if (state.zipCancelledByUser || st.status === "cancelled") {
        showToast(t("dl.zipCancelled"), 3000);
        return;
      }
      if (st.status === "error") {
        throw new Error(st.error || t("dl.zipFailed"));
      }
      if (st.status === "ready") {
        renderZipProgress(st.total, st.total, st.bytes_done, skippedCount);
        const addedCount = Number(st.added_count || st.total || targetIds.length);
        const dlUrl = `/api/items/batch-zip/jobs/${encodeURIComponent(jobId)}/download`;
        const a = document.createElement("a");
        a.href = dlUrl;
        a.download = `telegram_gallery_${addedCount}.zip`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        showToast(t("dl.zipStarted", { files: pluralFiles(addedCount) }), 3500);
        maybeShowIOSHttpDownloadHint();
        if (skippedCount > 0) {
          const skippedNames = new Set(Array.isArray(st.skipped_large) ? st.skipped_large : []);
          const matchedLarge = largeItems.length
            ? largeItems
            : selectedItems.filter((it) => skippedNames.has(it.filename));
          openTelegramFallbackModal(
            matchedLarge.length ? matchedLarge : selectedItems[0],
            t("dl.zipSkipped", { count: skippedCount })
          );
        }
        return;
      }
      await new Promise((r) => setTimeout(r, 240));
    }
  } catch (e) {
    if (!state.zipCancelledByUser) showToast(t("dl.zipErr", { err: e.message }), 5000);
  } finally {
    state.activeZipJobId = null;
    state.zipCancelledByUser = false;
    if (card) card.classList.add("hidden");
    if (btn) { btn.textContent = prev; btn.disabled = false; }
  }
}

async function downloadSingleItem(item, triggerBtn = null) {
  if (!item) return;
  if (isTelegramOnly(item)) {
    openTelegramFallbackModal(item);
    return;
  }
  const prevHtml = triggerBtn ? triggerBtn.innerHTML : "";
  if (triggerBtn) { triggerBtn.textContent = t("dl.downloading"); triggerBtn.disabled = true; }
  try {
    const url = `/api/items/${item.id}/download`;
    if (isIOSDevice() && window.isSecureContext && navigator.canShare && item.file_size < 45 * 1024 * 1024) {
      const res = await fetch(url, { headers: { "X-Lang": getUiLang() } });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        if (res.status === 413 || (errData && errData.telegram_url)) {
          openTelegramFallbackModal(item, errData.detail, errData.telegram_url);
          return;
        }
        throw new Error(errData.detail || t("err.http", { status: res.status }));
      }
      const blob = await res.blob();
      const file = new File([blob], item.filename, { type: item.mime_type || blob.type });
      if (navigator.canShare({ files: [file] })) { await navigator.share({ files: [file], title: item.filename }); return; }
    }
    const a = document.createElement("a"); a.href = url; a.download = item.filename;
    document.body.appendChild(a); a.click(); a.remove();
    maybeShowIOSHttpDownloadHint();
  } catch (e) { if (e.name !== "AbortError") showToast(t("dl.err", { err: e.message }), 5000); }
  finally { if (triggerBtn) { triggerBtn.innerHTML = prevHtml; triggerBtn.disabled = false; } }
}

async function downloadCurrentOriginal() {
  const item = state.items[state.lightboxIndex];
  if (!item) return;
  await downloadSingleItem(item, $("lbDownloadBtn"));
}

async function downloadItemsByIds(ids) {
  const idSet = new Set(ids);
  const pool = state.view === "similar" ? state.similarItems : state.items;
  const selectedItems = pool.filter((it) => idSet.has(it.id));
  if (!selectedItems.length) return;
  if (selectedItems.length === 1 && isTelegramOnly(selectedItems[0])) {
    openTelegramFallbackModal(selectedItems[0]);
    if (state.selectMode) setSelectMode(false);
    return;
  }
  const largeItems = selectedItems.filter((it) => isTelegramOnly(it));
  const downloadableItems = selectedItems.filter((it) => !isTelegramOnly(it));
  if (!downloadableItems.length && largeItems.length) {
    openTelegramFallbackModal(largeItems, t("dl.allOver20", { count: largeItems.length }));
    if (state.selectMode) setSelectMode(false);
    return;
  }
  // On iPhone over local HTTP, batch-download multiple files as a single ZIP instead of multiple <a download> triggers
  if (isIOSDevice() && !window.isSecureContext && downloadableItems.length > 1) {
    await zipItemsByIds(selectedItems.map((it) => it.id));
    if (state.selectMode) setSelectMode(false);
    return;
  }
  const btn = $("batchDownloadBtn"), prev = btn ? btn.innerHTML : "";
  if (btn) btn.disabled = true;
  try {
    if (isIOSDevice() && window.isSecureContext && navigator.canShare && downloadableItems.length <= 15) {
      if (btn) btn.textContent = t("dl.preparing", { count: downloadableItems.length });
      const files = [];
      for (const item of downloadableItems) {
        const res = await fetch(`/api/items/${item.id}/download`, { headers: { "X-Lang": getUiLang() } });
        if (!res.ok) continue;
        const blob = await res.blob();
        files.push(new File([blob], item.filename, { type: item.mime_type || blob.type }));
      }
      if (files.length && navigator.canShare({ files })) { await navigator.share({ files }); }
    } else {
      for (let i = 0; i < downloadableItems.length; i++) {
        const item = downloadableItems[i];
        if (btn) btn.textContent = `${i + 1} / ${downloadableItems.length}`;
        const a = document.createElement("a"); a.href = `/api/items/${item.id}/download`; a.download = item.filename;
        document.body.appendChild(a); a.click(); a.remove();
        if (downloadableItems.length > 1) await new Promise((r) => setTimeout(r, 400));
      }
      maybeShowIOSHttpDownloadHint();
    }
    if (largeItems.length) {
      openTelegramFallbackModal(largeItems, t("dl.partialOver20", { count: largeItems.length }));
    }
    if (state.selectMode) setSelectMode(false);
  } catch (e) { if (e.name !== "AbortError") showToast(t("err.generic", { err: e.message }), 5000); }
  finally { if (btn) { btn.innerHTML = prev; btn.disabled = false; } }
}

async function downloadSelectedIndividually() {
  await downloadItemsByIds(Array.from(state.selectedIds));
}

/* macOS Liquid Glass Right-Click Context Menu */
function closeContextMenu() {
  const menu = $("contextMenu");
  if (menu) menu.classList.add("hidden");
  document.querySelectorAll(".photo-card.context-active").forEach((c) => c.classList.remove("context-active"));
}

function openPhotoContextMenu(e, ids, singleItem, singleIndex, cardEl) {
  e.preventDefault();
  e.stopPropagation();
  closeContextMenu();
  if (!ids.length) return;

  if (cardEl && ids.length === 1 && !state.selectedIds.has(ids[0])) {
    cardEl.classList.add("context-active");
  }

  const menu = $("contextMenu");
  const count = ids.length;
  const iconDl = `<svg class="sf-icon" viewBox="0 0 24 24"><path d="M12 4v11"/><path d="m7.5 11.5 4.5 4.5 4.5-4.5"/><path d="M5 19h14"/></svg>`;
  const iconZip = `<svg class="sf-icon" viewBox="0 0 24 24"><path d="M4 7a2 2 0 0 1 2-2h4.5l2 2H18a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V7Z"/><path d="M12 10v5"/></svg>`;
  const iconFav = `<svg class="sf-icon" viewBox="0 0 24 24"><path d="M12 20.5s-7.5-4.8-9.2-9.2A5.1 5.1 0 0 1 12 6.8a5.1 5.1 0 0 1 9.2 4.5C19.5 15.7 12 20.5 12 20.5Z"/></svg>`;
  const iconAlbum = `<svg class="sf-icon" viewBox="0 0 24 24"><rect x="4" y="4" width="16" height="16" rx="3"/><path d="M12 8v8M8 12h8"/></svg>`;
  const iconTag = `<svg class="sf-icon" viewBox="0 0 24 24"><path d="M4 9h16M4 15h16M10 3 8 21M16 3l-2 18"/></svg>`;
  const iconInfo = `<svg class="sf-icon" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 16v-4M12 8h.01"/></svg>`;
  const iconTrash = `<svg class="sf-icon" viewBox="0 0 24 24"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v3"/></svg>`;

  const actions = [];
  if (count > 1) {
    actions.push({ type: "header", label: t("ctx.selected", { count }) });
    actions.push({ icon: iconDl, label: t("ctx.downloadCount", { count }), run: () => downloadItemsByIds(ids) });
    actions.push({ icon: iconZip, label: t("ctx.downloadZip"), run: () => zipItemsByIds(ids) });
  } else {
    actions.push({ type: "header", label: singleItem ? singleItem.filename : t("ctx.fileFallback") });
    actions.push({ icon: iconDl, label: t("ctx.downloadOrig"), run: () => downloadItemsByIds(ids) });
  }

  actions.push({ type: "sep" });
  if (count === 1 && singleItem) {
    actions.push({
      icon: iconFav,
      label: singleItem.is_favorite ? t("ctx.unfav") : t("ctx.fav"),
      run: async () => {
        const prevFav = Boolean(singleItem.is_favorite);
        const res = await api(`/api/items/${singleItem.id}/favorite`, { method: "POST" });
        singleItem.is_favorite = res.is_favorite ? 1 : 0;
        patchItemFavoriteInDOM(singleItem.id, res.is_favorite, prevFav);
      },
    });
  } else if (count > 1) {
    actions.push({
      icon: iconFav,
      label: t("ctx.fav"),
      run: async () => {
        const idSet = new Set(ids);
        const favPool = state.view === "similar" ? state.similarItems : state.items;
        const targets = favPool.filter((it) => idSet.has(it.id) && !it.is_favorite);
        for (const it of targets) {
          try {
            const res = await api(`/api/items/${it.id}/favorite`, { method: "POST" });
            it.is_favorite = res.is_favorite ? 1 : 0;
            patchItemFavoriteInDOM(it.id, res.is_favorite, false);
          } catch (_) {}
        }
      },
    });
  }
  actions.push({ icon: iconAlbum, label: t("ctx.addToAlbum"), run: () => addItemsToAlbumByIds(ids) });
  if (state.albumId != null) {
    const iconAlbumRemove = `<svg class="sf-icon" viewBox="0 0 24 24"><rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 12h8"/></svg>`;
    actions.push({ icon: iconAlbumRemove, label: t("ctx.removeFromAlbum"), run: () => removeItemsFromCurrentAlbumByIds(ids) });
  }
  actions.push({ icon: iconTag, label: t("ctx.addTag"), run: () => tagItemsByIds(ids) });
  if (count === 1 && singleIndex >= 0) {
    actions.push({
      icon: iconInfo,
      label: t("ctx.info"),
      run: () => { openLightbox(singleIndex); openInfoSheet(); },
    });
  }

  if (state.view === "similar") {
    actions.push({ type: "sep" });
    actions.push({
      icon: iconInfo,
      label: count > 1 ? t("ctx.keepHideCount", { count }) : t("ctx.keepHideOne"),
      run: () => ignoreSimilarByIds(ids),
    });
  }
  actions.push({ type: "sep" });
  actions.push({
    icon: iconTrash,
    label: count > 1 ? t("ctx.trashCount", { count }) : t("ctx.trashOne"),
    danger: true,
    run: () => deleteItemsByIds(ids),
  });

  menu.innerHTML = "";
  for (const act of actions) {
    if (act.type === "sep") {
      const sep = document.createElement("div");
      sep.className = "context-menu-sep";
      menu.appendChild(sep);
    } else if (act.type === "header") {
      const hdr = document.createElement("div");
      hdr.className = "context-menu-header";
      hdr.textContent = act.label;
      menu.appendChild(hdr);
    } else {
      const btn = document.createElement("button");
      btn.className = "context-menu-item" + (act.danger ? " danger" : "");
      btn.innerHTML = `${act.icon}<span>${escapeHtml(act.label)}</span>`;
      btn.onclick = (ev) => {
        ev.stopPropagation();
        closeContextMenu();
        Promise.resolve(act.run()).catch((err) => {
          showToast(err && err.message ? err.message : t("err.action"), 5000);
        });
      };
      menu.appendChild(btn);
    }
  }

  menu.style.left = "0px";
  menu.style.top = "0px";
  menu.classList.remove("hidden");
  const mw = menu.offsetWidth || 230;
  const mh = menu.offsetHeight || 220;
  const x = Math.max(8, Math.min(e.clientX, window.innerWidth - mw - 10));
  const y = Math.max(8, Math.min(e.clientY, window.innerHeight - mh - 10));
  menu.style.left = `${x}px`;
  menu.style.top = `${y}px`;
}

function bindContextMenu() {
  ["galleryWrap", "similarWrap"].forEach((wrapId) => {
    const wrap = $(wrapId);
    if (!wrap) return;
    wrap.addEventListener("contextmenu", (e) => {
      const isSim = wrapId === "similarWrap";
      const pool = isSim ? state.similarItems : state.items;
      const card = e.target.closest(".photo-card");
      if (card) {
        const id = Number(card.dataset.itemId);
        const idx = Number(card.dataset.index);
        const item = pool.find((x) => x.id === id) || pool[idx];
        if (state.selectedIds.size > 0 && state.selectedIds.has(id)) {
          const ids = Array.from(state.selectedIds);
          openPhotoContextMenu(e, ids, ids.length === 1 ? item : null, (!isSim && ids.length === 1) ? idx : -1, card);
        } else {
          openPhotoContextMenu(e, [id], item, isSim ? -1 : idx, card);
        }
        return;
      }
      if (state.selectedIds.size > 0) {
        const ids = Array.from(state.selectedIds);
        const singleItem = ids.length === 1 ? pool.find((x) => x.id === ids[0]) : null;
        const singleIdx = (!isSim && singleItem) ? pool.findIndex((x) => x.id === ids[0]) : -1;
        openPhotoContextMenu(e, ids, singleItem, singleIdx, null);
      }
    });
  });

  const closeMenuOutside = (e) => {
    const menu = $("contextMenu");
    if (!menu || menu.classList.contains("hidden")) return;
    if (!e.target.closest("#contextMenu")) closeContextMenu();
  };
  document.addEventListener("mousedown", closeMenuOutside);
  document.addEventListener("touchstart", closeMenuOutside, { passive: true });
  let lastCtxScrollY = window.scrollY;
  window.addEventListener("scroll", () => {
    if (Math.abs(window.scrollY - lastCtxScrollY) > 12) {
      closeContextMenu();
      closeBatchMoreMenu();
    }
    lastCtxScrollY = window.scrollY;
  }, { passive: true });
  window.addEventListener("resize", () => { closeContextMenu(); closeBatchMoreMenu(); });
}

async function toggleCurrentFavorite() {
  const item = state.items[state.lightboxIndex];
  if (!item) return;
  try {
    const prevFav = Boolean(item.is_favorite);
    const res = await api(`/api/items/${item.id}/favorite`, { method: "POST" });
    item.is_favorite = res.is_favorite ? 1 : 0;
    $("lbFavBtn").classList.toggle("btn-fav-active", res.is_favorite);
    patchItemFavoriteInDOM(item.id, res.is_favorite, prevFav);
  } catch (e) {
    showToast(t("err.fav", { err: e.message }), 4500);
  }
}

async function deleteCurrentItem() {
  const item = state.items[state.lightboxIndex];
  if (!item) return;
  const ok = await uiConfirm(t("trash.moveConfirmOne", { name: item.filename }), {
    title: t("trash.moveTitle"),
    confirmText: t("trash.purgeOne"),
    danger: true,
  });
  if (!ok) return;
  try {
    await api(`/api/items/${item.id}`, { method: "DELETE" });
    closeLightbox();
    if (state.view === "similar") {
      removeDeletedFromSimilarUI([item.id]);
    } else if (state.view === "places") {
      state.items = state.items.filter((x) => Number(x.id) !== Number(item.id));
      renderPlacesMap();
    } else {
      removeItemsFromGalleryDOM([item.id]);
    }
    showToast(t("trash.movedOne"));
    refreshStatsOnly();
  } catch (e) {
    showToast(t("trash.deleteErr", { err: e.message }), 5000);
  }
}

async function generateClientUploadThumb(file) {
  const isImg = (file.type && file.type.startsWith("image/")) || /\.(jpe?g|png|webp|gif|heic|heif)$/i.test(file.name || "");
  if (!isImg) return { thumb: null, width: 0, height: 0 };
  return new Promise((resolve) => {
    const objUrl = URL.createObjectURL(file);
    const img = new Image();
    const timer = setTimeout(() => {
      URL.revokeObjectURL(objUrl);
      resolve({ thumb: null, width: 0, height: 0 });
    }, 6000);
    img.onload = () => {
      clearTimeout(timer);
      try {
        const w = img.naturalWidth || 0;
        const h = img.naturalHeight || 0;
        const maxSide = 400;
        const scale = Math.min(1, maxSide / Math.max(w || 1, h || 1));
        const cw = Math.max(1, Math.round((w || maxSide) * scale));
        const ch = Math.max(1, Math.round((h || maxSide) * scale));
        const canvas = document.createElement("canvas");
        canvas.width = cw;
        canvas.height = ch;
        const ctx = canvas.getContext("2d");
        ctx.drawImage(img, 0, 0, cw, ch);
        canvas.toBlob(
          (blob) => {
            URL.revokeObjectURL(objUrl);
            resolve({ thumb: blob || null, width: w, height: h });
          },
          "image/jpeg",
          0.76
        );
      } catch (_) {
        URL.revokeObjectURL(objUrl);
        resolve({ thumb: null, width: 0, height: 0 });
      }
    };
    img.onerror = () => {
      clearTimeout(timer);
      URL.revokeObjectURL(objUrl);
      resolve({ thumb: null, width: 0, height: 0 });
    };
    img.src = objUrl;
  });
}

async function uploadDirectFiles(fileList) {
  const files = Array.from(fileList || []);
  if (!files.length) return;
  const statusEl = $("directUploadStatus");
  let okCount = 0, skipCount = 0, largeCount = 0, errCount = 0;
  let lastErr = "";
  const MAX_CLOUD_BYTES = 47 * 1024 * 1024;
  for (let i = 0; i < files.length; i++) {
    const f = files[i];
    if (state.cloudMode && f.size > MAX_CLOUD_BYTES) {
      largeCount++;
      continue;
    }
    statusEl.textContent = t("upload.directUploading", { idx: i + 1, total: files.length, name: f.name });
    const fd = new FormData();
    fd.append("files", f);
    if (state.cloudMode) {
      if (f.lastModified) fd.append("last_modified", String(f.lastModified));
      const meta = await generateClientUploadThumb(f);
      if (meta.thumb) fd.append("thumb", meta.thumb, "thumb.jpg");
      if (meta.width > 0) fd.append("width", String(meta.width));
      if (meta.height > 0) fd.append("height", String(meta.height));
    }
    try {
      const res = await api("/api/upload/files", { method: "POST", body: fd });
      const r = (res.results || [])[0];
      if (r && r.status === "skipped") skipCount++;
      else if (r && r.status === "heavy_file") largeCount++;
      else if (r && r.status === "uploaded") okCount++;
      else {
        errCount++;
        if (r && r.error) lastErr = `${f.name}: ${r.error}`;
      }
    } catch (e) {
      errCount++;
      if (e && e.message) lastErr = `${f.name}: ${e.message}`;
    }
  }
  const parts = [t("upload.directPartOk", { n: okCount }), t("upload.directPartSkip", { n: skipCount })];
  if (largeCount > 0) parts.push(t("upload.directPartHeavy", { n: largeCount }));
  if (errCount > 0) parts.push(t("upload.directPartErr", { n: errCount }));
  statusEl.textContent = t("upload.directDone", { parts: parts.join(", ") }) + (lastErr ? ` (${lastErr})` : "");
  await refreshStatus();
  if (okCount > 0 && !state.cloudMode) {
    setTimeout(() => { pollBackgroundStatus(); }, 16000);
  }
}

function triggerRestoreBackupPicker() {
  const input = $("restoreBackupInput");
  if (!input) return;
  input.value = "";
  input.click();
}

async function restoreBackupFile(fileOrFiles) {
  const files = Array.isArray(fileOrFiles)
    ? fileOrFiles.filter(Boolean)
    : (fileOrFiles && typeof fileOrFiles.length === "number" ? Array.from(fileOrFiles) : (fileOrFiles ? [fileOrFiles] : []));
  if (!files.length) return;
  const hasSqliteFile = files.some((f) => !/\.json(\.gz)?$/i.test(String(f.name || "")));
  const currentTotal = Number((state.stats && state.stats.total_items) || 0);
  if (currentTotal > 0 && hasSqliteFile) {
    const fileLabel = files.map((f) => f.name).join(" + ");
    const ok = await uiConfirm(
      t("backup.restoreConfirm", { count: currentTotal, file: fileLabel }),
      { title: t("backup.restoreTitle"), confirmText: t("backup.restoreConfirmBtn"), danger: true }
    );
    if (!ok) return;
  }

  const btn = $("restoreDbBtn");
  const prevText = btn ? btn.textContent : "";
  if (btn) { btn.disabled = true; btn.textContent = t("backup.restoringBtn"); }
  showToast(t("backup.restoringToast"), 5000);
  try {
    const fd = new FormData();
    if (files.length === 1) {
      fd.append("file", files[0]);
    } else {
      for (const f of files) fd.append("files", f);
    }
    const res = await api("/api/backup/restore", { method: "POST", body: fd });
    if ($("backupModal")) $("backupModal").classList.add("hidden");
    if ($("uploadModal")) $("uploadModal").classList.add("hidden");
    updateBackupStatusUI(res.last_backup_ts, res.backup_telegram_url);
    if (res.warning) {
      showToast(t("backup.restoredWarn", { count: res.restored_items || 0, warn: res.warning }), 9000);
    } else if (!hasSqliteFile && res.phone_changes_applied !== undefined) {
      showToast(t("backup.phoneAppliedOk", { applied: res.phone_changes_applied || 0, count: res.restored_items || 0 }), 5500);
    } else {
      showToast(t("backup.restoredOk", { count: res.restored_items || 0 }), 5000);
    }
    await refreshStatus();
  } catch (e) {
    showToast(e.message || t("backup.restoreErr"), 6000);
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = prevText; }
  }
}

let _cfPollTimer = null;
let _cfHasSavedToken = false;
let _cfDeployOpened = false;
let _cfForceWizard = false;
let _cfWizardStep = 1;
let _cfLastConnected = false;
let _cfLastSync = null;
let _cfBotUsername = "";

function stopCloudSyncPolling() {
  if (_cfPollTimer) {
    clearInterval(_cfPollTimer);
    _cfPollTimer = null;
  }
}

function getCloudSyncButtonLabel(sync, isConnectedView) {
  if (sync && (sync.paused_quota || sync.phase === "stopped")) {
    return t("cf.syncResumeBtn");
  }
  return isConnectedView ? t("cf.syncNowBtn") : t("cf.syncStartBtn");
}

function syncCloudDeployBtnUI() {
  const btn = $("cfDeployBtn");
  const txt = $("cfDeployBtnText");
  const icon = $("cfDeployBtnIcon");
  const nextBtn = $("cfToStep2Btn");
  const unlocked = Boolean(_cfDeployOpened || _cfForceWizard || _cfHasSavedToken);
  if (btn) btn.classList.toggle("is-opened", _cfDeployOpened);
  if (txt) txt.textContent = _cfDeployOpened ? t("cf.deployOpened") : t("cf.deployBtn");
  if (icon) icon.classList.toggle("hidden", _cfDeployOpened);
  if (nextBtn) {
    nextBtn.disabled = !unlocked;
    nextBtn.classList.toggle("btn-primary", unlocked);
  }
}

function applyCloudBotUsername(username) {
  const clean = String(username || "").trim().replace(/^@+/, "");
  _cfBotUsername = clean;
  const label = $("cfBotUsernameLabel");
  const openBtn = $("cfOpenBotBtn");
  if (label) label.textContent = clean ? `@${clean}` : t("auth.botPlaceholder");
  if (openBtn) {
    if (clean) {
      openBtn.href = `https://t.me/${clean}`;
      openBtn.classList.remove("hidden");
    } else {
      openBtn.href = "#";
      openBtn.classList.add("hidden");
    }
  }
}

function setCloudWizardStep(step) {
  const next = [1, 2, 3].includes(Number(step)) ? Number(step) : 1;
  _cfWizardStep = next;
  const unlocked = Boolean(_cfDeployOpened || _cfForceWizard || _cfHasSavedToken);
  [1, 2, 3].forEach((i) => {
    const pane = $(`cfStep${i}Pane`);
    const pill = $(`cfStepPill${i}`);
    const num = $(`cfStepPill${i}Num`);
    if (pane) pane.classList.toggle("hidden", i !== next);
    if (pill) {
      pill.classList.toggle("active", i === next);
      pill.classList.toggle("done", i < next);
      pill.disabled = i > 1 && !unlocked && i > next;
    }
    if (num) num.textContent = i < next ? "✓" : String(i);
  });
}

function syncCloudWizardDynamicLabels() {
  syncCloudDeployBtnUI();
  applyCloudBotUsername(_cfBotUsername);
  const startBtn = $("cfSyncStartBtn");
  const showConnected = Boolean(_cfLastConnected && !_cfForceWizard);
  if (_cfLastSync) {
    renderCloudSyncProgress(_cfLastSync);
  } else if (startBtn) {
    startBtn.textContent = getCloudSyncButtonLabel(_cfLastSync, showConnected);
    startBtn.classList.toggle("btn-primary", !showConnected);
  }
  [
    ["cfBotTokenPill", "cfCopyBotTokenLabel"],
    ["cfChatIdPill", "cfCopyChatIdLabel"],
    ["cfSiteUrlPill", "cfCopySiteLinkLabel"],
  ].forEach(([pillId, labelId]) => {
    const pill = $(pillId);
    const lbl = $(labelId);
    if (pill && lbl) {
      lbl.textContent = pill.classList.contains("copied") ? t("cf.copiedPill") : t("cf.copyBtn");
    }
  });
}

function renderCloudSyncProgress(sync) {
  if (!sync) return;
  _cfLastSync = sync;
  const wrap = $("cfSyncProgressWrap");
  const msgEl = $("cfSyncMsg");
  const pctEl = $("cfSyncPct");
  const fillEl = $("cfSyncFill");
  const startBtn = $("cfSyncStartBtn");
  const stopBtn = $("cfSyncStopBtn");
  const metaEl = $("cfSyncMeta");

  const running = Boolean(sync.running);
  const showConnected = Boolean(_cfLastConnected && !_cfForceWizard);
  if (startBtn) {
    startBtn.disabled = running;
    startBtn.textContent = getCloudSyncButtonLabel(sync, showConnected);
    startBtn.classList.toggle("btn-primary", !showConnected);
  }
  if (stopBtn) stopBtn.classList.toggle("hidden", !running);

  if (wrap) {
    if (running || sync.message || sync.error) {
      wrap.classList.remove("hidden");
    } else {
      wrap.classList.add("hidden");
    }
  }
  if (msgEl) msgEl.textContent = sync.message || sync.error || "";
  const pct = Math.max(0, Math.min(100, Number(sync.percent || 0)));
  if (pctEl) pctEl.textContent = `${pct}%`;
  if (fillEl) fillEl.style.width = `${pct}%`;

  if (metaEl) {
    if (!showConnected) {
      metaEl.textContent = "";
    } else if (sync.paused_quota || sync.phase === "stopped") {
      metaEl.textContent = t("cf.savedMetaPaused");
    } else if ((sync.last_sync_ts || 0) > 0) {
      const lang = window.I18N && window.I18N.getLang ? window.I18N.getLang() : "ru";
      const d = new Date(Number(sync.last_sync_ts) * 1000);
      const formatted = d.toLocaleString(lang === "en" ? "en-US" : "ru-RU", {
        day: "numeric",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
      });
      metaEl.textContent = t("cf.savedMeta", { date: formatted });
    } else if ((sync.last_item_id || 0) > 0 || (sync.last_thumb_id || 0) > 0) {
      metaEl.textContent = t("cf.savedMetaNoDate");
    } else {
      metaEl.textContent = "";
    }
  }
}

function startCloudSyncPolling() {
  stopCloudSyncPolling();
  _cfPollTimer = setInterval(async () => {
    try {
      const modal = $("qrModal");
      if (!modal || modal.classList.contains("hidden") || state.qrMode !== "cloud") {
        stopCloudSyncPolling();
        return;
      }
      const res = await api("/api/cloud/sync/status");
      if (res && res.sync) {
        renderCloudSyncProgress(res.sync);
        if (!res.sync.running) stopCloudSyncPolling();
      }
    } catch (_) {
      stopCloudSyncPolling();
    }
  }, 850);
}

async function copyFieldText(value, pillEl = null, labelEl = null) {
  const txt = String(value || "").trim();
  if (!txt) {
    showToast(t("cf.emptyVal"));
    return;
  }
  let ok = false;
  try {
    await navigator.clipboard.writeText(txt);
    ok = true;
  } catch (_) {
    const tmp = document.createElement("textarea");
    tmp.value = txt;
    tmp.style.position = "fixed";
    tmp.style.opacity = "0";
    document.body.appendChild(tmp);
    tmp.select();
    try { ok = document.execCommand("copy"); } catch (__) {}
    document.body.removeChild(tmp);
  }
  if (!ok) {
    showToast(t("cf.copyErr"));
    return;
  }
  showToast(t("cf.copied"));
  if (pillEl && labelEl) {
    pillEl.classList.add("copied");
    labelEl.textContent = t("cf.copiedPill");
    clearTimeout(pillEl._copyTimer);
    pillEl._copyTimer = setTimeout(() => {
      pillEl.classList.remove("copied");
      labelEl.textContent = t("cf.copyBtn");
    }, 1700);
  }
}

function syncCloudPaneLayout(isConnected) {
  _cfLastConnected = Boolean(isConnected);
  const showConnected = Boolean(_cfLastConnected && !_cfForceWizard);
  const connectedCard = $("cfConnectedCard");
  const syncCard = $("cfSyncCard");
  const installDetails = $("cfInstallDetails");
  const setupDetails = $("cfSetupDetails");
  const setupWizard = $("cfSetupWizard");
  const syncControls = $("cfSyncControlsWrap");
  const autoSyncRow = $("cfAutoSyncRow");
  const connectedSlot = $("cfConnectedSyncSlot");
  const setupSlot = $("cfSetupSyncSlot");
  const startBtn = $("cfSyncStartBtn");

  if (connectedCard) connectedCard.classList.toggle("hidden", !showConnected);
  if (syncCard) syncCard.classList.toggle("hidden", !showConnected);
  if (installDetails) installDetails.classList.toggle("hidden", !showConnected);
  if (setupDetails) {
    setupDetails.classList.toggle("hidden", !showConnected);
    if (showConnected) setupDetails.open = false;
  }
  if (setupWizard) setupWizard.classList.toggle("hidden", showConnected);
  if (autoSyncRow) autoSyncRow.classList.toggle("hidden", !showConnected);
  if (syncControls) {
    const targetSlot = showConnected ? connectedSlot : setupSlot;
    if (targetSlot && syncControls.parentElement !== targetSlot) {
      targetSlot.appendChild(syncControls);
    }
  }
  if (_cfLastSync) {
    renderCloudSyncProgress(_cfLastSync);
  } else if (startBtn) {
    startBtn.textContent = getCloudSyncButtonLabel(_cfLastSync, showConnected);
    startBtn.classList.toggle("btn-primary", !showConnected);
  }
  if (!showConnected) {
    syncCloudDeployBtnUI();
    setCloudWizardStep(_cfWizardStep);
  }
}

function updateLocalCloudQrPreview(rawUrl) {
  const img = $("cfLocalQrImg");
  const link = $("cfLocalSiteLink");
  if (!img) return;
  let cleanOrigin = "";
  const txt = String(rawUrl || "").trim();
  if (txt) {
    try {
      const parsed = new URL(txt);
      if (parsed.protocol === "https:" && parsed.hostname && parsed.hostname.includes(".")) {
        cleanOrigin = parsed.origin;
      }
    } catch (_) {}
  }
  const svgUrl = cleanOrigin && typeof window.buildCloudQrSvgDataUrl === "function"
    ? window.buildCloudQrSvgDataUrl(cleanOrigin)
    : "";
  if (svgUrl) {
    img.src = svgUrl;
    if (link) {
      link.href = cleanOrigin;
      link.textContent = cleanOrigin;
    }
  } else {
    img.removeAttribute("src");
    if (link) {
      link.href = "#";
      link.textContent = "";
    }
  }
}

async function loadCloudConfigPane() {
  try {
    const data = await api("/api/cloud/config");
    if (!data || !data.ok) return;
    const deployBtn = $("cfDeployBtn");
    const deployMissing = $("cfDeployMissing");
    if (deployBtn && deployMissing) {
      if (data.deploy_url) {
        deployBtn.href = data.deploy_url;
        deployBtn.classList.remove("hidden");
        deployMissing.classList.add("hidden");
      } else {
        deployBtn.classList.add("hidden");
        deployMissing.classList.remove("hidden");
      }
    }
    if ($("cfBotTokenVal")) $("cfBotTokenVal").value = data.bot_token || "";
    if ($("cfChatIdVal")) $("cfChatIdVal").value = data.chat_id || "";
    applyCloudBotUsername(data.bot_username || "");
    if ($("cfSiteUrlInput") && document.activeElement !== $("cfSiteUrlInput")) {
      $("cfSiteUrlInput").value = data.cloud_url || "";
    }
    const effectiveUrl = ($("cfSiteUrlInput") && $("cfSiteUrlInput").value) || data.cloud_url || "";
    _cfHasSavedToken = Boolean(data.has_sync_token);
    const isConnected = Boolean(String(effectiveUrl).trim() && _cfHasSavedToken);
    updateLocalCloudQrPreview(effectiveUrl);
    renderCloudSyncProgress(data.sync);
    syncCloudPaneLayout(isConnected);
    if ($("cfSyncTokenInput")) {
      $("cfSyncTokenInput").placeholder = _cfHasSavedToken
        ? t("cf.tokenSavedPlaceholder")
        : t("cf.syncTokenPlaceholder");
    }
    if ($("cfAutoSyncCheck")) $("cfAutoSyncCheck").checked = Boolean(data.cloud_auto_sync);
    if (data.sync && data.sync.running) startCloudSyncPolling();
  } catch (e) {
    showToast(e.message || "Error");
  }
}

async function saveCloudConfigQuiet({ stayInWizard = false } = {}) {
  const payload = {
    cloud_url: ($("cfSiteUrlInput")?.value || "").trim(),
    cloud_sync_token: ($("cfSyncTokenInput")?.value || "").trim(),
    keep_token: true,
    cloud_auto_sync: Boolean($("cfAutoSyncCheck")?.checked),
  };
  const res = await api("/api/cloud/config", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (res && res.ok) {
    _cfHasSavedToken = Boolean(res.has_sync_token);
    if ($("cfSyncTokenInput") && payload.cloud_sync_token) {
      $("cfSyncTokenInput").value = "";
      $("cfSyncTokenInput").placeholder = t("cf.tokenSavedPlaceholder");
    }
    const effectiveUrl = res.cloud_url || payload.cloud_url;
    updateLocalCloudQrPreview(effectiveUrl);
    if (!stayInWizard) {
      syncCloudPaneLayout(Boolean(String(effectiveUrl || "").trim() && _cfHasSavedToken));
    }
  }
  return res;
}

function updateQrModalView() {
  const cloudPane = $("qrCloudPane");
  const cloudInfoPane = $("qrCloudInfoPane");

  if ($("qrModalTitle")) {
    $("qrModalTitle").textContent = state.cloudMode ? t("qr.titleCloud") : t("qr.title");
  }

  if (state.cloudMode) {
    stopCloudSyncPolling();
    if (cloudPane) cloudPane.classList.add("hidden");
    if (cloudInfoPane) cloudInfoPane.classList.remove("hidden");
    if (typeof loadCloudInfoCard === "function") loadCloudInfoCard(state.lanUrl || window.location.origin);
    return;
  }
  if (cloudInfoPane) cloudInfoPane.classList.add("hidden");
  if (cloudPane) cloudPane.classList.remove("hidden");
  _cfForceWizard = false;
  loadCloudConfigPane();
}

function bindEvents() {
  document.querySelectorAll("[data-lang-btn]").forEach((btn) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      switchLanguage(btn.dataset.langBtn);
    };
  });

  document.querySelectorAll("[data-gallery-mode]").forEach((btn) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      setGalleryMode(btn.dataset.galleryMode);
      if ($("mobileMoreMenu")) $("mobileMoreMenu").classList.add("hidden");
    };
  });
  syncGalleryModeUI();
  document.querySelectorAll("[data-sort-order]").forEach((btn) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      setSortOrder(btn.dataset.sortOrder);
      if ($("mobileMoreMenu")) $("mobileMoreMenu").classList.add("hidden");
    };
  });
  if ($("desktopSortBtn")) {
    $("desktopSortBtn").onclick = (e) => {
      e.stopPropagation();
      setSortOrder(state.sortOrder === "asc" ? "desc" : "asc");
    };
  }
  syncSortOrderUI();
  if ($("cfCopySiteLinkBtn")) {
    $("cfCopySiteLinkBtn").onclick = () => copyFieldText(
      $("cfLocalSiteLink")?.textContent || "",
      $("cfSiteUrlPill"),
      $("cfCopySiteLinkLabel"),
    );
  }
  window.addEventListener("scroll", scheduleScrollDateUpdate, { passive: true });
  document.addEventListener("scroll", scheduleScrollDateUpdate, { capture: true, passive: true });
  window.addEventListener("touchmove", scheduleScrollDateUpdate, { passive: true });
  window.addEventListener("resize", scheduleScrollDateUpdate, { passive: true });

  let authCheckedToken = "";
  let authCheckedBotUsername = "";

  const applyAuthBotUsername = (username) => {
    const clean = String(username || "").trim().replace(/^@+/, "");
    authCheckedBotUsername = clean;
    const label = clean ? `@${clean}` : t("auth.botPlaceholder");
    if ($("authBotUsernameStep3")) $("authBotUsernameStep3").textContent = label;
    if ($("authBotUsernameStep5")) $("authBotUsernameStep5").textContent = label;
    if ($("authBotCopyPill")) $("authBotCopyPill").classList.remove("copied");
    if ($("copyBotUsernameBtn")) {
      $("copyBotUsernameBtn").classList.toggle("hidden", !clean);
      const lbl = $("copyBotUsernameLabel");
      if (lbl) lbl.textContent = t("auth.copyBtn");
    }
  };

  const setAuthWizardStep = (step) => {
    const isStep2 = step === 2;
    if ($("authStep1Pane")) $("authStep1Pane").classList.toggle("hidden", isStep2);
    if ($("authStep2Pane")) $("authStep2Pane").classList.toggle("hidden", !isStep2);
    const pill1 = $("authStepPill1");
    const pill1Num = $("authStepPill1Num");
    const pill2 = $("authStepPill2");
    if (pill1) {
      pill1.classList.toggle("active", !isStep2);
      pill1.classList.toggle("done", isStep2);
    }
    if (pill1Num) pill1Num.textContent = isStep2 ? "✓" : "1";
    if (pill2) pill2.classList.toggle("active", isStep2);
  };

  const openSwitchGroupModal = (res, payload) => {
    state.pendingConnect = payload;
    const modal = $("switchGroupModal");
    const keepBtn = $("switchGroupKeepBtn");
    const resetBtn = $("switchGroupResetBtn");
    if (res.different_chat) {
      $("switchGroupTitle").textContent = t("switch.titleGroup");
      $("switchGroupDesc").innerHTML = t("switch.descGroup", {
        chat: escapeHtml(res.chat_title),
        count: Number(res.existing_items || 0),
      });
      if (keepBtn) keepBtn.classList.add("hidden");
      if (resetBtn) resetBtn.textContent = t("switch.resetGroupBtn");
    } else if (res.different_bot) {
      $("switchGroupTitle").textContent = t("switch.titleBot");
      $("switchGroupDesc").innerHTML = t("switch.descBot", {
        bot: escapeHtml(res.bot_username),
        chat: escapeHtml(res.chat_title),
        count: Number(res.existing_items || 0),
      });
      if (keepBtn) keepBtn.classList.remove("hidden");
      if (resetBtn) resetBtn.textContent = t("switch.resetBotBtn");
    }
    if (modal) modal.classList.remove("hidden");
  };

  const runBotTokenCheck = async () => {
    const bot_token = ($("botTokenInput")?.value || "").trim();
    $("authError").classList.add("hidden");
    if (!bot_token) {
      $("authError").textContent = t("auth.tokenRequired");
      $("authError").classList.remove("hidden");
      return;
    }
    const btn = $("checkBotTokenBtn");
    if (btn) {
      btn.disabled = true;
      btn.textContent = t("auth.checkingToken");
    }
    try {
      const res = await api("/api/auth/bot-check", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ bot_token }),
      });
      authCheckedToken = bot_token;
      applyAuthBotUsername(res?.bot_username || "");
    } catch (e) {
      $("authError").textContent = e.message || t("auth.connectFailed");
      $("authError").classList.remove("hidden");
      if (btn) {
        btn.disabled = false;
        btn.textContent = t("auth.nextBtn");
      }
      return;
    }

    // Smart step: if the group & bot rights are already ready, enter gallery immediately without Step 2.
    try {
      const connected = await api("/api/auth/bot-connect", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ bot_token, chat_id: null, reset_local_db: false, force_new_bot: false }),
      });
      if (connected && connected.needs_confirmation) {
        openSwitchGroupModal(connected, { bot_token, chat_id: null, reset_local_db: false, force_new_bot: false });
        return;
      }
      if ($("switchGroupModal")) $("switchGroupModal").classList.add("hidden");
      state.pendingConnect = null;
      await refreshStatus();
    } catch (e) {
      setAuthWizardStep(2);
      if (e && e.message) {
        $("authError").textContent = e.message;
        $("authError").classList.remove("hidden");
      }
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = t("auth.nextBtn");
      }
    }
  };

  if ($("checkBotTokenBtn")) $("checkBotTokenBtn").onclick = runBotTokenCheck;
  if ($("botTokenInput")) {
    $("botTokenInput").addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        runBotTokenCheck();
      }
    });
    $("botTokenInput").addEventListener("input", () => {
      const val = ($("botTokenInput").value || "").trim();
      if (val !== authCheckedToken) {
        authCheckedToken = "";
        applyAuthBotUsername("");
      }
    });
  }
  if ($("authStepBackBtn")) {
    $("authStepBackBtn").onclick = () => {
      $("authError").classList.add("hidden");
      setAuthWizardStep(1);
    };
  }
  if ($("copyBotUsernameBtn")) {
    let copyTimer = null;
    const doCopyBotUsername = async () => {
      if (!authCheckedBotUsername) return;
      const text = `@${authCheckedBotUsername}`;
      let ok = false;
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          await navigator.clipboard.writeText(text);
          ok = true;
        }
      } catch (_) {}
      if (!ok) {
        try {
          const ta = document.createElement("textarea");
          ta.value = text;
          ta.style.position = "fixed";
          ta.style.opacity = "0";
          document.body.appendChild(ta);
          ta.select();
          ok = document.execCommand("copy");
          document.body.removeChild(ta);
        } catch (_) {}
      }
      if (ok) {
        const pill = $("authBotCopyPill");
        const lbl = $("copyBotUsernameLabel");
        if (pill) pill.classList.add("copied");
        if (lbl) lbl.textContent = t("auth.copiedBtn");
        if (copyTimer) clearTimeout(copyTimer);
        copyTimer = setTimeout(() => {
          if (pill) pill.classList.remove("copied");
          if (lbl) lbl.textContent = t("auth.copyBtn");
        }, 1500);
      }
    };
    $("copyBotUsernameBtn").onclick = doCopyBotUsername;
    if ($("authBotUsernameStep3")) $("authBotUsernameStep3").onclick = doCopyBotUsername;
  }

  const runBotConnect = async (payload) => {
    $("authError").classList.add("hidden");
    $("connectBotBtn").disabled = true;
    $("connectBotBtn").textContent = t("auth.connecting");
    try {
      const res = await api("/api/auth/bot-connect", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (res && res.needs_confirmation) {
        openSwitchGroupModal(res, payload);
        return;
      }
      if ($("switchGroupModal")) $("switchGroupModal").classList.add("hidden");
      state.pendingConnect = null;
      await refreshStatus();
    } catch (e) {
      $("authError").textContent = e.message;
      $("authError").classList.remove("hidden");
    } finally {
      $("connectBotBtn").disabled = false;
      $("connectBotBtn").textContent = t("auth.connectBtn");
    }
  };

  $("connectBotBtn").onclick = async () => {
    const bot_token = authCheckedToken || $("botTokenInput").value.trim();
    if (!bot_token) {
      $("authError").textContent = t("auth.tokenRequired");
      $("authError").classList.remove("hidden");
      setAuthWizardStep(1);
      return;
    }
    await runBotConnect({ bot_token, chat_id: null, reset_local_db: false, force_new_bot: false });
  };

  const closeSwitchModal = () => {
    state.pendingConnect = null;
    if ($("switchGroupModal")) $("switchGroupModal").classList.add("hidden");
  };
  if ($("closeSwitchGroupModal")) $("closeSwitchGroupModal").onclick = closeSwitchModal;
  if ($("switchGroupCancelBtn")) $("switchGroupCancelBtn").onclick = closeSwitchModal;
  if ($("switchGroupResetBtn")) {
    $("switchGroupResetBtn").onclick = async () => {
      if (!state.pendingConnect) return;
      const p = { ...state.pendingConnect, reset_local_db: true };
      closeSwitchModal();
      await runBotConnect(p);
    };
  }
  if ($("switchGroupKeepBtn")) {
    $("switchGroupKeepBtn").onclick = async () => {
      if (!state.pendingConnect) return;
      const p = { ...state.pendingConnect, force_new_bot: true, reset_local_db: false };
      closeSwitchModal();
      await runBotConnect(p);
    };
  }

  const runLogout = async () => {
    if ($("mobileMoreMenu")) $("mobileMoreMenu").classList.add("hidden");
    const ok = await uiConfirm(
      t(state.cloudMode ? "logout.confirmCloud" : "logout.confirm"),
      {
        title: t(state.cloudMode ? "logout.titleCloud" : "logout.title"),
        confirmText: t(state.cloudMode ? "logout.confirmBtnCloud" : "logout.confirmBtn"),
        danger: true,
      }
    );
    if (!ok) return;
    try {
      await api("/api/auth/logout", { method: "POST" });
      location.reload();
    } catch (e) {
      showToast(e.message || t(state.cloudMode ? "logout.errCloud" : "logout.err"), 5000);
    }
  };
  $("logoutBtn").onclick = runLogout;
  if ($("menuLogoutBtn")) $("menuLogoutBtn").onclick = runLogout;
  if (typeof bindCloudAuthEvents === "function") bindCloudAuthEvents();

  if ($("dismissInstallWarningBtn")) {
    $("dismissInstallWarningBtn").onclick = () => {
      safeSessionSet("tg_install_warn_dismissed", "1");
      if ($("installWarningBanner")) $("installWarningBanner").classList.add("hidden");
    };
  }

  document.querySelectorAll(".sidebar .nav-item[data-view]").forEach((el) => {
    el.onclick = () => {
      if (state.selectMode) setSelectMode(false);
      state.view = el.dataset.view; state.topicId = null; state.albumId = null; state.year = null;
      state.pageTitle = getViewTitle(state.view);
      updateActiveNav(); loadTopics(); loadAlbums(); loadCurrentScreen();
    };
  });

  $("createAlbumBtn").onclick = promptCreateAlbum;

  $("dockLibraryBtn").onclick = () => {
    navigateTo({
      mobileTab: "library", inCollectionDetail: false,
      view: "all", topicId: null, albumId: null, year: null, pageTitle: t("nav.all"),
    }, "tab");
  };
  $("dockCollectionsBtn").onclick = () => {
    navigateTo({ mobileTab: "collections", inCollectionDetail: false }, "tab");
  };
  $("mobileBackBtn").onclick = () => {
    goBack(false);
  };

  $("mobileMoreBtn").onclick = (e) => {
    e.stopPropagation();
    closeBatchMoreMenu();
    if ($("menuGalleryOptions")) {
      const showCollections = state.mobileTab === "collections" && !state.inCollectionDetail && window.innerWidth <= 820;
      const isGallery = !showCollections && !["places", "similar", "trash"].includes(state.view);
      $("menuGalleryOptions").classList.toggle("hidden", !isGallery);
    }
    $("mobileMoreMenu").classList.toggle("hidden");
  };
  document.addEventListener("click", (e) => {
    const menu = $("mobileMoreMenu");
    if (menu && !menu.classList.contains("hidden") && !menu.contains(e.target) && !e.target.closest("#mobileMoreBtn")) menu.classList.add("hidden");
    const bm = $("batchMoreMenu");
    if (bm && !bm.classList.contains("hidden") && !bm.contains(e.target) && !e.target.closest("#batchMoreBtn")) bm.classList.add("hidden");
  });
  $("menuSearchBtn").onclick = () => {
    $("mobileMoreMenu").classList.add("hidden");
    const bar = $("mobileSearchBar"); bar.classList.toggle("hidden");
    if (!bar.classList.contains("hidden")) $("mobileSearchInput").focus();
    else {
      $("mobileSearchInput").value = "";
      if ($("searchInput")) $("searchInput").value = "";
      if (state.search) { state.search = ""; loadCurrentScreen(); }
    }
  };
  document.querySelectorAll(".cols-segmented button").forEach((b) => {
    b.onclick = () => { state.mobileCols = Number(b.dataset.cols); safeLocalSet("tg_mobile_cols", String(state.mobileCols)); applyGridPrefs(); $("mobileMoreMenu").classList.add("hidden"); };
  });

  let searchTimer = null;
  const onSearch = (val) => {
    if ($("searchInput") && $("searchInput").value !== val) $("searchInput").value = val;
    if ($("mobileSearchInput") && $("mobileSearchInput").value !== val) $("mobileSearchInput").value = val;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      if (state.selectMode) setSelectMode(false);
      state.search = val;
      if (state.mobileTab === "collections" && !state.inCollectionDetail && val.trim()) {
        state.mobileTab = "library";
      }
      if (val.trim() && ["places", "similar", "trash"].includes(state.view)) {
        state.view = "all";
        state.pageTitle = getViewTitle("all");
        updateActiveNav();
      }
      loadCurrentScreen();
    }, 240);
  };
  $("searchInput").oninput = (e) => onSearch(e.target.value);
  $("mobileSearchInput").oninput = (e) => onSearch(e.target.value);

  $("desktopZoomSlider").oninput = (e) => { state.desktopTile = Number(e.target.value); safeLocalSet("tg_desktop_tile", String(state.desktopTile)); applyGridPrefs(); };

  $("toggleSelectBtn").onclick = () => setSelectMode(!state.selectMode);
  $("mobileSelectBtn").onclick = () => setSelectMode(!state.selectMode);
  $("batchCancelBtn").onclick = () => setSelectMode(false);
  $("batchDownloadBtn").onclick = () => { closeBatchMoreMenu(); downloadSelectedIndividually(); };
  $("batchAlbumBtn").onclick = () => { closeBatchMoreMenu(); addSelectedToAlbum(); };
  if ($("batchRemoveAlbumBtn")) $("batchRemoveAlbumBtn").onclick = () => { closeBatchMoreMenu(); removeItemsFromCurrentAlbumByIds(Array.from(state.selectedIds)); };
  $("batchDeleteBtn").onclick = () => { closeBatchMoreMenu(); deleteItemsByIds(Array.from(state.selectedIds)); };
  $("batchTagBtn").onclick = () => { closeBatchMoreMenu(); tagItemsByIds(Array.from(state.selectedIds)); };
  $("batchZipBtn").onclick = () => { closeBatchMoreMenu(); zipItemsByIds(Array.from(state.selectedIds)); };
  if ($("batchMoreBtn")) {
    $("batchMoreBtn").onclick = (e) => {
      e.stopPropagation();
      const bm = $("batchMoreMenu");
      if (bm) bm.classList.toggle("hidden");
    };
  }
  if ($("batchMenuZipBtn")) $("batchMenuZipBtn").onclick = () => { closeBatchMoreMenu(); zipItemsByIds(Array.from(state.selectedIds)); };
  if ($("batchMenuAlbumBtn")) $("batchMenuAlbumBtn").onclick = () => { closeBatchMoreMenu(); addSelectedToAlbum(); };
  if ($("batchMenuRemoveAlbumBtn")) $("batchMenuRemoveAlbumBtn").onclick = () => { closeBatchMoreMenu(); removeItemsFromCurrentAlbumByIds(Array.from(state.selectedIds)); };
  if ($("batchMenuTagBtn")) $("batchMenuTagBtn").onclick = () => { closeBatchMoreMenu(); tagItemsByIds(Array.from(state.selectedIds)); };

  if ($("pickFolderBtn")) {
    $("pickFolderBtn").onclick = async () => {
      const btn = $("pickFolderBtn");
      const prevText = btn.textContent;
      btn.disabled = true;
      btn.textContent = t("upload.pickingBtn");
      try {
        const res = await api("/api/pick-folder", { method: "POST" });
        if (res && !res.cancelled && res.path) {
          state.pickedFiles = null;
          state.pickedFolder = {
            path: res.path,
            name: res.name || res.path,
            count: Number(res.count || 0),
            heavy_count: Number(res.heavy_count || 0),
            unsupported_count: Number(res.unsupported_count || 0),
            unsupported_exts: Array.isArray(res.unsupported_exts) ? res.unsupported_exts : [],
            album_names: Array.isArray(res.album_names) ? res.album_names : [],
            has_subfolders: Boolean(res.has_subfolders),
            preserve_folders: Boolean(res.has_subfolders),
          };
          renderPickedFolderUI();
        } else {
          btn.textContent = prevText;
        }
      } catch (e) {
        btn.textContent = prevText;
        showToast(e.message || t("upload.folderPickErr"), 5000);
      } finally {
        btn.disabled = false;
        if (state.pickedFolder && state.pickedFolder.path) {
          renderPickedFolderUI();
        }
      }
    };
  }
  if ($("preserveFoldersCheck")) {
    $("preserveFoldersCheck").onchange = (e) => {
      if (!state.pickedFolder) return;
      state.pickedFolder.preserve_folders = Boolean(e.target.checked);
      renderPickedFolderUI();
    };
  }
  if ($("pickFilesBtn")) {
    $("pickFilesBtn").onclick = async () => {
      const btn = $("pickFilesBtn");
      const prevText = btn.textContent;
      btn.disabled = true;
      btn.textContent = t("upload.pickingFilesBtn");
      try {
        const res = await api("/api/pick-files", { method: "POST" });
        if (res && !res.cancelled && Array.isArray(res.paths)) {
          state.pickedFolder = null;
          state.pickedFiles = {
            paths: res.paths,
            count: Number(res.count || res.paths.length || 0),
            total_bytes: Number(res.total_bytes || 0),
            heavy_count: Number(res.heavy_count || 0),
            heavy_files: Array.isArray(res.heavy_files) ? res.heavy_files : [],
            unsupported_count: Number(res.unsupported_count || 0),
            unsupported_exts: Array.isArray(res.unsupported_exts) ? res.unsupported_exts : [],
          };
          renderPickedFolderUI();
        } else {
          btn.textContent = prevText;
        }
      } catch (e) {
        btn.textContent = prevText;
        showToast(e.message || t("upload.folderPickErr"), 5000);
      } finally {
        btn.disabled = false;
        if (state.pickedFiles && Array.isArray(state.pickedFiles.paths) && state.pickedFiles.paths.length > 0) {
          renderPickedFolderUI();
        }
      }
    };
  }
  if ($("startPickedFolderBtn")) {
    $("startPickedFolderBtn").onclick = async () => {
      const pfiles = state.pickedFiles;
      const pf = state.pickedFolder;
      const btn = $("startPickedFolderBtn");
      if (pfiles && Array.isArray(pfiles.paths) && pfiles.paths.length > 0) {
        btn.disabled = true;
        try {
          const res = await api("/api/files/upload", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ paths: pfiles.paths }),
          });
          if (res && res.already_running) {
            showToast(t("upload.folderAlreadyRunning"));
          } else {
            $("uploadModal").classList.add("hidden");
            state.pickedFiles = null;
            renderPickedFolderUI();
            showToast(t("upload.folderStarted", { name: t("upload.filesLabel") }), 4500);
          }
          pollBackgroundStatus();
          setTimeout(() => pollBackgroundStatus(), 500);
        } catch (e) {
          showToast(e.message || t("upload.folderStartErr"), 5000);
        } finally {
          btn.disabled = false;
        }
        return;
      }
      if (!pf || !pf.path) return;
      btn.disabled = true;
      try {
        const res = await api("/api/folder/upload", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            folder_path: pf.path,
            preserve_folders: Boolean(pf.preserve_folders),
          }),
        });
        if (res && res.already_running) {
          showToast(t("upload.folderAlreadyRunning"));
        } else {
          $("uploadModal").classList.add("hidden");
          showToast(t("upload.folderStarted", { name: pf.name }), 4500);
        }
        pollBackgroundStatus();
        setTimeout(() => pollBackgroundStatus(), 500);
      } catch (e) {
        showToast(e.message || t("upload.folderStartErr"), 5000);
      } finally {
        btn.disabled = !state.pickedFolder || Number(state.pickedFolder.count || 0) <= 0;
      }
    };
  }

  if ($("prepareHeavyBtn")) {
    $("prepareHeavyBtn").onclick = async () => {
      const btn = $("prepareHeavyBtn");
      const knownConflict = Boolean(state.heavySummary && state.heavySummary.webhook_conflict);
      const runPrepare = async (switchFromWebhook) => {
        const res = await api("/api/heavy/prepare", {
          method: "POST",
          body: JSON.stringify({ switch_from_webhook: Boolean(switchFromWebhook) }),
        });
        return res;
      };
      let switchNow = false;
      if (knownConflict) {
        const confirmed = await uiConfirm(t("upload.heavySwitchMsg"), {
          title: t("upload.heavySwitchTitle"),
          confirmText: t("upload.heavySwitchBtn"),
        });
        if (!confirmed) return;
        switchNow = true;
      }
      const prevLabel = knownConflict ? t("upload.heavySwitchBtn") : t("upload.heavyPrepareBtn");
      btn.disabled = true;
      btn.textContent = t("upload.heavyPreparingBtn");
      let started = false;
      try {
        let res = await runPrepare(switchNow);
        if (!res.ok && res.webhook_conflict && !switchNow) {
          await pollBackgroundStatus();
          const confirmed = await uiConfirm(t("upload.heavySwitchMsg"), {
            title: t("upload.heavySwitchTitle"),
            confirmText: t("upload.heavySwitchBtn"),
          });
          if (!confirmed) return;
          res = await runPrepare(true);
        }
        if (!res.ok) {
          showToast(res.detail || t("err.action"), 6500);
          await pollBackgroundStatus();
          return;
        }
        if (res.count === 0) {
          showToast(t("upload.heavyEmptyToast"));
        } else {
          started = true;
          const topicName = (res.heavy && res.heavy.topic_title) || state.heavyTopicTitle || (getUiLang() === "en" ? "📥 Files > 50 MB" : "📥 Файлы более 50 МБ");
          showToast(t("upload.heavyReadyToast", { count: res.count, topic: topicName }), 6500);
        }
        await pollBackgroundStatus();
      } catch (e) {
        showToast(e.message, 5000);
      } finally {
        if (!started) {
          btn.disabled = false;
          btn.textContent = (state.heavySummary && state.heavySummary.webhook_conflict)
            ? t("upload.heavySwitchBtn")
            : prevLabel;
        }
      }
    };
  }
  if ($("copyHeavyBatchBtn")) {
    $("copyHeavyBatchBtn").onclick = async () => {
      const btn = $("copyHeavyBatchBtn");
      const prevText = btn.textContent;
      const shouldReset = Boolean(state.heavySummary && state.heavySummary.all_copied);
      btn.disabled = true;
      btn.textContent = t("upload.heavyCopyingBtn");
      try {
        const res = await api("/api/heavy/copy-batch", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ reset: shouldReset }),
        });
        const topicName = (res.heavy && res.heavy.topic_title) || state.heavyTopicTitle || (getUiLang() === "en" ? "📥 Files > 50 MB" : "📥 Файлы более 50 МБ");
        const toastKey = state.hostPlatform === "darwin" ? "upload.heavyCopiedToastMac" : "upload.heavyCopiedToastWin";
        showToast(t(toastKey, { count: res.copied_count || 0, topic: topicName }), 6000);
        if (state.lastStatusData && res.heavy) {
          state.lastStatusData.heavy = res.heavy;
          state.lastStatusData.heavy_files_count = res.heavy.total_count;
          state.lastStatusData.heavy_dir_count = res.heavy.heavy_dir_count;
          state.lastStatusData.heavy_external_count = res.heavy.external_count;
          updateToolsAndLocalUI(state.lastStatusData);
        } else {
          await pollBackgroundStatus();
        }
      } catch (e) {
        btn.disabled = false;
        btn.textContent = prevText;
        showToast(e.message, 5500);
      }
    };
  }
  if ($("revealHeavyFilesBtn")) {
    $("revealHeavyFilesBtn").onclick = async () => {
      const btn = $("revealHeavyFilesBtn");
      btn.disabled = true;
      try {
        await api("/api/heavy/reveal", { method: "POST" });
      } catch (e) {
        showToast(e.message, 5000);
      } finally {
        btn.disabled = false;
      }
    };
  }
  if ($("bannerHeavyBtn")) {
    $("bannerHeavyBtn").onclick = () => {
      $("uploadModal")?.classList.remove("hidden");
      setTimeout(() => {
        $("heavyBox")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }, 60);
    };
  }
  if ($("clearHeavyExternalBtn")) {
    $("clearHeavyExternalBtn").onclick = async () => {
      const btn = $("clearHeavyExternalBtn");
      btn.disabled = true;
      try {
        await api("/api/heavy/clear-external", { method: "POST" });
        showToast(t("upload.heavyClearedToast"), 4000);
        await pollBackgroundStatus();
      } catch (e) {
        showToast(e.message, 5000);
      } finally {
        btn.disabled = false;
      }
    };
  }
  if ($("stopHeavyBtn")) {
    $("stopHeavyBtn").onclick = async () => {
      try {
        await api("/api/heavy/stop", { method: "POST" });
        await pollBackgroundStatus();
      } catch (e) {
        showToast(e.message, 5000);
      }
    };
  }

  if ($("clearVideoCacheBtn")) {
    $("clearVideoCacheBtn").onclick = async () => {
      const btn = $("clearVideoCacheBtn"), prev = t("backup.clearCacheBtn");
      btn.disabled = true;
      btn.textContent = t("backup.clearingCacheBtn");
      try {
        const res = await api("/api/cache/clear-video", { method: "POST" });
        showToast(t("backup.cacheCleared", { size: formatBytes(res.freed_bytes || 0) }));
        await pollBackgroundStatus();
      } catch (e) {
        showToast(e.message, 5000);
      } finally {
        btn.textContent = prev;
        btn.disabled = false;
      }
    };
  }

  $("backupDbBtn").onclick = async () => {
    const defaultLabel = state.cloudMode ? t("backup.nowBtnCloud") : t("backup.nowBtn");
    const btn = $("backupDbBtn");
    btn.textContent = t("backup.savingBtn"); btn.disabled = true;
    try {
      const res = await api("/api/backup", { method: "POST" });
      if (!res || res.ok === false) {
        const errMsg = (res && (res.detail || res.error || res.reason)) || t("backup.errFailed");
        throw new Error(errMsg);
      }
      if (res.last_backup_ts || res.backup_telegram_url !== undefined) {
        updateBackupStatusUI(res.last_backup_ts ?? state.lastBackupTs, res.backup_telegram_url);
      }
      const bkpFile = (res.filename || res.backup_name) || "Backup";
      btn.textContent = t("backup.doneBtn", { file: bkpFile });
      setTimeout(() => { btn.textContent = state.cloudMode ? t("backup.nowBtnCloud") : t("backup.nowBtn"); }, 2500);
    } catch (e) { showToast(e.message, 5000); btn.textContent = defaultLabel; }
    finally { btn.disabled = false; }
  };
  if ($("restoreDbBtn")) {
    $("restoreDbBtn").onclick = () => triggerRestoreBackupPicker();
  }
  if ($("restoreBackupInput")) {
    $("restoreBackupInput").onchange = (e) => {
      const files = e.target && e.target.files;
      if (files && files.length) restoreBackupFile(files);
    };
  }

  const openBackupModal = () => {
    if ($("mobileMoreMenu")) $("mobileMoreMenu").classList.add("hidden");
    if ($("backupModal")) $("backupModal").classList.remove("hidden");
    pollBackgroundStatus();
  };
  if ($("backupFooterStatus")) $("backupFooterStatus").onclick = openBackupModal;
  if ($("menuBackupCacheBtn")) $("menuBackupCacheBtn").onclick = openBackupModal;
  if ($("mobileBackupStatus")) $("mobileBackupStatus").onclick = openBackupModal;
  if ($("closeBackupModal")) $("closeBackupModal").onclick = () => $("backupModal").classList.add("hidden");
  if ($("backupModal")) {
    $("backupModal").onclick = (e) => {
      if (e.target === $("backupModal")) $("backupModal").classList.add("hidden");
    };
  }

  const openUpload = () => {
    if ($("directUploadStatus")) $("directUploadStatus").textContent = "";
    renderPickedFolderUI();
    $("uploadModal").classList.remove("hidden");
    pollBackgroundStatus();
  };
  $("openUploadBtn").onclick = openUpload;
  $("mobileUploadBtn").onclick = openUpload;
  $("closeUploadModal").onclick = () => $("uploadModal").classList.add("hidden");
  if ($("uploadModal")) {
    $("uploadModal").onclick = (e) => {
      if (e.target === $("uploadModal")) $("uploadModal").classList.add("hidden");
    };
  }

  $("openQrBtn").onclick = () => {
    updateQrModalView();
    $("qrModal").classList.remove("hidden");
  };
  $("closeQrModal").onclick = () => {
    stopCloudSyncPolling();
    $("qrModal").classList.add("hidden");
  };
  if ($("qrModal")) {
    $("qrModal").onclick = (e) => {
      if (e.target === $("qrModal")) {
        stopCloudSyncPolling();
        $("qrModal").classList.add("hidden");
      }
    };
  }
  if ($("switchGroupModal")) {
    $("switchGroupModal").onclick = (e) => {
      if (e.target === $("switchGroupModal")) closeSwitchModal();
    };
  }
  if ($("cfToggleBotTokenBtn")) {
    $("cfToggleBotTokenBtn").onclick = () => {
      const inp = $("cfBotTokenVal");
      const btn = $("cfToggleBotTokenBtn");
      if (!inp || !btn) return;
      const show = inp.type === "password";
      inp.type = show ? "text" : "password";
      const eyeOpen = btn.querySelector(".icon-eye-open");
      const eyeOff = btn.querySelector(".icon-eye-off");
      if (eyeOpen) eyeOpen.classList.toggle("hidden", show);
      if (eyeOff) eyeOff.classList.toggle("hidden", !show);
      btn.setAttribute("aria-pressed", show ? "true" : "false");
    };
  }
  if ($("cfDeployBtn")) {
    $("cfDeployBtn").onclick = () => {
      _cfDeployOpened = true;
      syncCloudDeployBtnUI();
      setCloudWizardStep(_cfWizardStep);
    };
  }
  [1, 2, 3].forEach((s) => {
    const pill = $(`cfStepPill${s}`);
    if (pill) {
      pill.onclick = () => {
        if (pill.disabled) return;
        setCloudWizardStep(s);
      };
    }
  });
  if ($("cfToStep2Btn")) {
    $("cfToStep2Btn").onclick = () => {
      if ($("cfToStep2Btn").disabled) return;
      setCloudWizardStep(2);
    };
  }
  if ($("cfBackToStep1Btn")) $("cfBackToStep1Btn").onclick = () => setCloudWizardStep(1);
  if ($("cfToStep3Btn")) $("cfToStep3Btn").onclick = () => setCloudWizardStep(3);
  if ($("cfBackToStep2Btn")) $("cfBackToStep2Btn").onclick = () => setCloudWizardStep(2);
  if ($("cfOpenWizardAgainBtn")) {
    $("cfOpenWizardAgainBtn").onclick = () => {
      _cfForceWizard = true;
      _cfDeployOpened = false;
      _cfWizardStep = 1;
      syncCloudPaneLayout(_cfLastConnected);
    };
  }
  if ($("cfCopyBotTokenBtn")) {
    $("cfCopyBotTokenBtn").onclick = () => copyFieldText(
      $("cfBotTokenVal")?.value,
      $("cfBotTokenPill"),
      $("cfCopyBotTokenLabel"),
    );
  }
  if ($("cfBotTokenVal")) {
    $("cfBotTokenVal").onclick = () => copyFieldText(
      $("cfBotTokenVal")?.value,
      $("cfBotTokenPill"),
      $("cfCopyBotTokenLabel"),
    );
  }
  if ($("cfCopyChatIdBtn")) {
    $("cfCopyChatIdBtn").onclick = () => copyFieldText(
      $("cfChatIdVal")?.value,
      $("cfChatIdPill"),
      $("cfCopyChatIdLabel"),
    );
  }
  if ($("cfChatIdVal")) {
    $("cfChatIdVal").onclick = () => copyFieldText(
      $("cfChatIdVal")?.value,
      $("cfChatIdPill"),
      $("cfCopyChatIdLabel"),
    );
  }
  if ($("cfSiteUrlInput")) {
    $("cfSiteUrlInput").oninput = () => updateLocalCloudQrPreview($("cfSiteUrlInput")?.value);
    $("cfSiteUrlInput").onchange = () => {
      updateLocalCloudQrPreview($("cfSiteUrlInput")?.value);
      saveCloudConfigQuiet({ stayInWizard: true }).catch((e) => { if (e && e.message) showToast(e.message, 4000); });
    };
  }
  if ($("cfSyncTokenInput")) {
    $("cfSyncTokenInput").onchange = () => saveCloudConfigQuiet({ stayInWizard: true }).catch((e) => { if (e && e.message) showToast(e.message, 4000); });
  }
  if ($("cfAutoSyncCheck")) {
    $("cfAutoSyncCheck").onchange = () => saveCloudConfigQuiet().catch((e) => { if (e && e.message) showToast(e.message, 4000); });
  }
  if ($("cfSyncStartBtn")) {
    $("cfSyncStartBtn").onclick = async () => {
      const siteUrl = ($("cfSiteUrlInput")?.value || "").trim();
      const rawTok = ($("cfSyncTokenInput")?.value || "").trim();
      if (!siteUrl) { showToast(t("cf.needUrl")); return; }
      if (!rawTok && !_cfHasSavedToken) { showToast(t("cf.needToken")); return; }
      try {
        _cfForceWizard = false;
        await saveCloudConfigQuiet();
        const res = await api("/api/cloud/sync/start", { method: "POST" });
        if (res && res.sync) renderCloudSyncProgress(res.sync);
        startCloudSyncPolling();
      } catch (e) {
        showToast(e.message || "Error", 5000);
      }
    };
  }
  if ($("cfSyncStopBtn")) {
    $("cfSyncStopBtn").onclick = async () => {
      try {
        const res = await api("/api/cloud/sync/stop", { method: "POST" });
        if (res && res.sync) renderCloudSyncProgress(res.sync);
      } catch (e) {
        showToast(e.message || "Error");
      }
    };
  }
  $("syncBtn").onclick = async () => {
    try {
      const res = await api("/api/sync", { method: "POST" });
      if (res && res.message) showToast(res.message);
      await refreshStatus();
    } catch (e) {
      showToast(t("err.sync", { err: e.message }), 5000);
    }
  };
  $("pauseUploadBtn").onclick = async () => {
    try {
      await api("/api/upload/toggle-pause", { method: "POST" });
      pollBackgroundStatus();
    } catch (e) {
      showToast(e.message, 4500);
    }
  };
  if ($("stopUploadBtn")) {
    $("stopUploadBtn").onclick = async () => {
      const ok = await uiConfirm(t("banner.stopConfirmMsg"), {
        title: t("banner.stopConfirmTitle"),
        confirmText: t("banner.stopConfirmBtn"),
        danger: true,
      });
      if (!ok) return;
      const btn = $("stopUploadBtn");
      state.stopRequestedUI = true;
      btn.disabled = true;
      btn.textContent = t("banner.stopping");
      try {
        await api("/api/upload/stop", { method: "POST" });
        showToast(t("banner.stoppedToast"), 3500);
        pollBackgroundStatus();
        setTimeout(() => pollBackgroundStatus(), 500);
      } catch (e) {
        state.stopRequestedUI = false;
        btn.disabled = false;
        btn.textContent = t("banner.stop");
        showToast(e.message, 4500);
      }
    };
  }
  const dz = $("dropzone"), picker = $("filePicker");
  dz.onclick = () => { picker.value = ""; picker.click(); };
  picker.onchange = () => {
    const picked = Array.from(picker.files || []);
    picker.value = "";
    uploadDirectFiles(picked);
  };
  dz.ondragover = (e) => { e.preventDefault(); dz.classList.add("dragover"); };
  dz.ondragleave = () => dz.classList.remove("dragover");
  dz.ondrop = (e) => { e.preventDefault(); dz.classList.remove("dragover"); uploadDirectFiles(Array.from(e.dataTransfer.files || [])); };

  if ($("closeTgLinkModal")) $("closeTgLinkModal").onclick = () => $("tgLinkModal").classList.add("hidden");
  if ($("tgLinkModal")) {
    $("tgLinkModal").onclick = (e) => {
      if (e.target === $("tgLinkModal")) $("tgLinkModal").classList.add("hidden");
    };
  }
  $("lbCloseBtn").onclick = closeLightbox;
  $("lightbox").onclick = (e) => {
    if (state.zoom.scale > 1.05) return;
    if (!$("infoSheet").classList.contains("hidden")) return;
    if (e.target.closest("#lbImage, #lbVideo, #lbTgOverlay, button, a, #lbBottomPill, .lightbox-title")) return;
    closeLightbox();
  };
  $("lbPrevBtn").onclick = () => openLightbox(state.lightboxIndex - 1);
  $("lbNextBtn").onclick = () => openLightbox(state.lightboxIndex + 1);
  $("lbDownloadBtn").onclick = downloadCurrentOriginal;
  $("lbFavBtn").onclick = toggleCurrentFavorite;
  $("lbDeleteBtn").onclick = deleteCurrentItem;
  $("lbLiveBtn").onclick = playLiveCompanion;
  $("lbInfoBtn").onclick = () => openInfoSheet();
  $("lbBottomPill").onclick = () => openInfoSheet();
  $("closeInfoSheet").onclick = closeInfoSheet;

  $("saveInfoTagsBtn").onclick = async () => {
    const item = state.infoItem || state.items[state.lightboxIndex];
    if (!item) return;
    try {
      const res = await api(`/api/items/${item.id}/tags`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ tags: $("infoTagsInput").value }) });
      item.tags = res.tags; $("infoTagsInput").value = res.tags;
      $("saveInfoTagsBtn").textContent = t("info.savedBtn");
      setTimeout(() => { $("saveInfoTagsBtn").textContent = t("info.saveBtn"); }, 1200);
    } catch (e) {
      showToast(t("info.saveTagsErr", { err: e.message }), 5000);
    }
  };

  document.addEventListener("click", (e) => {
    if (!state.selectMode || state.justMarqueeDragged) return;
    if (e.target.closest(".photo-card, #batchBar, #batchMoreMenu, #zipProgressCard, #contextMenu, #toggleSelectBtn, #mobileSelectBtn, .modal-card, .lightbox, #glassDialogModal, .glass-dialog-backdrop, .topbar, .sidebar, #timelineScrubber, #yearsBar, .similar-toolbar, .mobile-header, .more-menu")) return;
    setSelectMode(false);
  });

  $("storyCloseBtn").onclick = () => closeStoryViewer({ fromTouch: false });
  $("storyPrevBtn").onclick = (e) => { e.stopPropagation(); prevStorySlide(); };
  $("storyNextBtn").onclick = (e) => { e.stopPropagation(); nextStorySlide(); };
  $("storyPauseBtn").onclick = (e) => { e.stopPropagation(); toggleStoryPause(); };
  $("storyFavBtn").onclick = async (e) => {
    e.stopPropagation();
    const g = state.memoryGroups[state.story.groupIdx];
    const item = g && g.items[state.story.slideIdx];
    if (!item) return;
    try {
      const prevFav = Boolean(item.is_favorite);
      const res = await api(`/api/items/${item.id}/favorite`, { method: "POST" });
      item.is_favorite = res.is_favorite ? 1 : 0;
      $("storyFavBtn").classList.toggle("btn-fav-active", res.is_favorite);
      patchItemFavoriteInDOM(item.id, res.is_favorite, prevFav);
    } catch (err) {
      showToast(err.message, 4500);
    }
  };
  $("storyDownloadBtn").onclick = (e) => {
    e.stopPropagation();
    const g = state.memoryGroups[state.story.groupIdx];
    const item = g && g.items[state.story.slideIdx];
    if (!item) return;
    downloadSingleItem(item);
  };
  if ($("storyInfoBtn")) $("storyInfoBtn").onclick = (e) => {
    e.stopPropagation();
    const g = state.memoryGroups[state.story.groupIdx];
    const item = g && g.items[state.story.slideIdx];
    if (!item) return;
    if (!state.story.paused && typeof toggleStoryPause === "function") toggleStoryPause();
    openInfoSheet(item, true);
  };
  if ($("infoGalleryBtn")) $("infoGalleryBtn").onclick = () => {
    if (state.infoItem) jumpToItemInGallery(state.infoItem);
  };
  bindStoryGestures();

  document.addEventListener("keydown", (e) => {
    const tgt = e.target;
    const isTyping = Boolean(
      tgt && (["INPUT", "TEXTAREA", "SELECT"].includes(tgt.tagName) || tgt.isContentEditable)
    );
    if (state.story.open) {
      if (e.key === "Escape") {
        if ($("infoSheet") && !$("infoSheet").classList.contains("hidden")) { closeInfoSheet(); return; }
        closeStoryViewer({ fromTouch: false });
        return;
      }
      if (isTyping) return;
      if (e.key === "ArrowRight") { nextStorySlide(); return; }
      if (e.key === "ArrowLeft") { prevStorySlide(); return; }
      if (e.key === " ") { e.preventDefault(); toggleStoryPause(); return; }
      return;
    }
    if (e.key === "Escape") {
      if ($("switchGroupModal") && !$("switchGroupModal").classList.contains("hidden")) { closeSwitchModal(); return; }
      if ($("tgLinkModal") && !$("tgLinkModal").classList.contains("hidden")) { $("tgLinkModal").classList.add("hidden"); return; }
      if ($("backupModal") && !$("backupModal").classList.contains("hidden")) { $("backupModal").classList.add("hidden"); return; }
      if ($("uploadModal") && !$("uploadModal").classList.contains("hidden")) { $("uploadModal").classList.add("hidden"); return; }
      if ($("qrModal") && !$("qrModal").classList.contains("hidden")) { stopCloudSyncPolling(); $("qrModal").classList.add("hidden"); return; }
      if ($("batchMoreMenu") && !$("batchMoreMenu").classList.contains("hidden")) { closeBatchMoreMenu(); return; }
      if (!$("contextMenu").classList.contains("hidden")) { closeContextMenu(); return; }
      if (!$("infoSheet").classList.contains("hidden")) { closeInfoSheet(); return; }
      if (!$("lightbox").classList.contains("hidden")) { closeLightbox(); return; }
      if (state.selectMode) { setSelectMode(false); return; }
    }
    if (isTyping) return;
    const noOverlaysOpen =
      !getOpenModalId()
      && $("lightbox").classList.contains("hidden")
      && $("glassDialogModal").classList.contains("hidden");
    if (
      noOverlaysOpen
      && (e.metaKey || e.ctrlKey)
      && !e.altKey
      && (e.code === "KeyA" || e.key === "a" || e.key === "A")
    ) {
      if (state.view === "similar" && state.similarItems.length > 0) {
        e.preventDefault();
        state.similarItems.forEach((it) => state.selectedIds.add(it.id));
        state.lastSelectedIndex = state.similarItems.length - 1;
        setSelectMode(true);
        syncSimilarSelectionUI();
        updateBatchUI();
        return;
      }
      if (!["places", "similar", "trash"].includes(state.view) && state.items.length > 0) {
        e.preventDefault();
        state.items.forEach((it) => state.selectedIds.add(it.id));
        state.lastSelectedIndex = state.items.length - 1;
        setSelectMode(true);
        syncGallerySelectionUI();
        updateBatchUI();
        return;
      }
    }
    if ($("lightbox").classList.contains("hidden")) return;
    if (e.key === "ArrowLeft") openLightbox(state.lightboxIndex - 1);
    if (e.key === "ArrowRight") openLightbox(state.lightboxIndex + 1);
  });
}

init();
