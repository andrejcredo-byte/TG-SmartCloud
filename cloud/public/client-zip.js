// Client-side Store ZIP builder & parallel cloud downloader (bypasses Worker 25 MB cap)
const _ZIP_CRC32_TABLE = (() => {
  const t = new Uint32Array(256);
  for (let i = 0; i < 256; i++) {
    let c = i;
    for (let k = 0; k < 8; k++) c = (c & 1) ? (0xedb88320 ^ (c >>> 1)) : (c >>> 1);
    t[i] = c >>> 0;
  }
  return t;
})();

function _zipCrc32Chunks(chunks) {
  let c = 0xffffffff;
  for (const ch of chunks) {
    for (let i = 0; i < ch.length; i++) c = _ZIP_CRC32_TABLE[(c ^ ch[i]) & 0xff] ^ (c >>> 8);
  }
  return (c ^ 0xffffffff) >>> 0;
}

function _zipParseLocalTakenAt(takenAt) {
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
    year = now.getFullYear();
    month = now.getMonth() + 1;
    day = now.getDate();
    hour = now.getHours();
    minute = now.getMinutes();
    second = now.getSeconds();
  }
  const dosYear = Math.min(2107, Math.max(1980, year)) - 1980;
  const dosDate = (dosYear << 9) | (month << 5) | day;
  const dosTime = (hour << 11) | (minute << 5) | (second >> 1);
  const unixSec = Math.floor(new Date(year, month - 1, day, hour, minute, second).getTime() / 1000);
  let extra = new Uint8Array(0);
  if (matched && Number.isFinite(unixSec) && unixSec >= 0 && unixSec <= 0x7fffffff) {
    extra = new Uint8Array(9);
    const ev = new DataView(extra.buffer);
    ev.setUint16(0, 0x5455, true); // 'UT' Extended Timestamp
    ev.setUint16(2, 5, true);
    ev.setUint8(4, 1);
    ev.setUint32(5, unixSec >>> 0, true);
  }
  return { dosDate, dosTime, extra };
}

function _buildClientZipStoreBlob(entries) {
  const enc = new TextEncoder();
  const localParts = [];
  const centralParts = [];
  let offset = 0;

  for (const { name, chunks, size, taken_at } of entries) {
    const nameBytes = enc.encode(name);
    const crc = _zipCrc32Chunks(chunks);
    const { dosDate, dosTime, extra } = _zipParseLocalTakenAt(taken_at);

    const lfh = new Uint8Array(30 + nameBytes.length + extra.length);
    const lv = new DataView(lfh.buffer);
    lv.setUint32(0, 0x04034b50, true);
    lv.setUint16(4, 20, true);
    lv.setUint16(6, 0x0800, true);
    lv.setUint16(8, 0, true);
    lv.setUint16(10, dosTime, true);
    lv.setUint16(12, dosDate, true);
    lv.setUint32(14, crc, true);
    lv.setUint32(18, size >>> 0, true);
    lv.setUint32(22, size >>> 0, true);
    lv.setUint16(26, nameBytes.length, true);
    lv.setUint16(28, extra.length, true);
    lfh.set(nameBytes, 30);
    if (extra.length) lfh.set(extra, 30 + nameBytes.length);

    localParts.push(lfh);
    for (const ch of chunks) localParts.push(ch);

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
    cv.setUint32(20, size >>> 0, true);
    cv.setUint32(24, size >>> 0, true);
    cv.setUint16(28, nameBytes.length, true);
    cv.setUint16(30, extra.length, true);
    cv.setUint32(38, (0o100644 << 16) >>> 0, true);
    cv.setUint32(42, offset >>> 0, true);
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
  ev.setUint32(12, centralSize >>> 0, true);
  ev.setUint32(16, offset >>> 0, true);

  return new Blob([...localParts, ...centralParts, eocd], { type: "application/zip" });
}

async function runCloudClientZip(ctx) {
  const { selectedItems, targetIds, largeItems, btn, prev, card, cancelBtn } = ctx;
    // Cloudflare Pages mode: 5x parallel streaming downloads + client-side Store ZIP Blob (no 25 MB Worker cap!)
    const abortCtrl = new AbortController();
    state.activeZipJobId = "cloud";
    if (cancelBtn) {
      cancelBtn.disabled = false;
      cancelBtn.onclick = () => {
        state.zipCancelledByUser = true;
        cancelBtn.disabled = true;
        abortCtrl.abort();
      };
    }
    try {
      let metaItems = selectedItems;
      try {
        const metaRes = await api("/api/items/batch-meta", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ids }),
          signal: abortCtrl.signal,
        });
        if (metaRes && Array.isArray(metaRes.items) && metaRes.items.length) {
          metaItems = metaRes.items;
        }
      } catch (metaErr) {
        if (state.zipCancelledByUser || abortCtrl.signal.aborted) {
          showToast(t("dl.zipCancelled"), 3000);
          return;
        }
        if (!metaItems.length) throw metaErr;
      }

      const cloudLarge = metaItems.filter((it) => isTelegramOnly(it));
      const cloudSmall = metaItems.filter((it) => !isTelegramOnly(it));
      if (!cloudSmall.length) {
        if (cloudLarge.length) {
          openTelegramFallbackModal(cloudLarge, t("dl.allOver20", { count: cloudLarge.length }));
          return;
        }
        throw new Error(t("dl.zipFailed"));
      }

      const estTotalBytes = cloudSmall.reduce((s, it) => s + Math.max(0, Number(it.file_size || 0)), 0);
      const maxBrowserZipBytes = isIOSDevice() ? 600 * 1024 * 1024 : 1200 * 1024 * 1024;
      if (estTotalBytes > maxBrowserZipBytes) {
        throw new Error(t("dl.zipCloudLimit", { size: formatBytes(estTotalBytes) }));
      }

      const usedNames = new Set();
      const plan = cloudSmall.map((it) => {
        let name = String(it.filename || `file_${it.id}`);
        if (usedNames.has(name)) {
          const dot = name.lastIndexOf(".");
          name = dot > 0 ? `${name.slice(0, dot)}_${it.id}${name.slice(dot)}` : `${name}_${it.id}`;
        }
        usedNames.add(name);
        return { it, name };
      });

      let doneCount = 0;
      let bytesDone = 0;
      const dynamicSkipped = [];
      let lastPaintAt = 0;
      const paint = (force = false) => {
        const now = performance.now();
        if (!force && now - lastPaintAt < 80) return;
        lastPaintAt = now;
        renderZipProgress(doneCount, plan.length, bytesDone, cloudLarge.length + dynamicSkipped.length);
      };
      paint(true);

      const packedEntries = new Array(plan.length);
      let cursor = 0;
      const workerCount = Math.min(5, plan.length);

      const downloadOne = async (it, name) => {
        let lastErr = null;
        for (let attempt = 0; attempt < 3; attempt++) {
          if (state.zipCancelledByUser || abortCtrl.signal.aborted) return null;
          let addedBytes = 0;
          try {
            const res = await fetch(`/api/items/${it.id}/download`, {
              headers: { "X-Lang": getUiLang() },
              signal: abortCtrl.signal,
            });
            if (!res.ok) {
              const errData = await res.json().catch(() => ({}));
              if (res.status === 413 || (res.status === 400 && (errData.too_big || errData.telegram_url))) {
                dynamicSkipped.push(it);
                return null;
              }
              if (res.status >= 500 && attempt < 2) {
                await new Promise((r) => setTimeout(r, 700 * (attempt + 1)));
                continue;
              }
              throw new Error(errData.detail || t("err.http", { status: res.status }));
            }
            const chunks = [];
            let size = 0;
            if (res.body && typeof res.body.getReader === "function") {
              const reader = res.body.getReader();
              while (true) {
                const { done, value } = await reader.read();
                if (done) break;
                if (value && value.byteLength) {
                  chunks.push(value);
                  size += value.byteLength;
                  bytesDone += value.byteLength;
                  addedBytes += value.byteLength;
                  paint(false);
                }
              }
            } else {
              const buf = new Uint8Array(await res.arrayBuffer());
              chunks.push(buf);
              size = buf.byteLength;
              bytesDone += size;
              addedBytes += size;
              paint(false);
            }
            return { name, chunks, size, taken_at: it.taken_at };
          } catch (err) {
            bytesDone = Math.max(0, bytesDone - addedBytes);
            if (state.zipCancelledByUser || abortCtrl.signal.aborted || err.name === "AbortError") {
              return null;
            }
            lastErr = err;
            if (attempt < 2) {
              await new Promise((r) => setTimeout(r, 700 * (attempt + 1)));
              continue;
            }
            throw lastErr;
          }
        }
        throw lastErr || new Error(t("dl.zipFailed"));
      };

      const workers = Array.from({ length: workerCount }, async () => {
        while (true) {
          if (state.zipCancelledByUser || abortCtrl.signal.aborted) return;
          const idx = cursor++;
          if (idx >= plan.length) return;
          const { it, name } = plan[idx];
          const entry = await downloadOne(it, name);
          packedEntries[idx] = entry;
          doneCount++;
          paint(true);
        }
      });

      await Promise.all(workers);

      if (state.zipCancelledByUser || abortCtrl.signal.aborted) {
        showToast(t("dl.zipCancelled"), 3000);
        return;
      }

      const finalEntries = packedEntries.filter(Boolean);
      const totalSkipped = cloudLarge.length + dynamicSkipped.length;
      if (!finalEntries.length) {
        if (totalSkipped > 0) {
          openTelegramFallbackModal([...cloudLarge, ...dynamicSkipped], t("dl.allOver20", { count: totalSkipped }));
          return;
        }
        throw new Error(t("dl.zipFailed"));
      }

      renderZipProgress(plan.length, plan.length, bytesDone, totalSkipped);
      const zipBlob = _buildClientZipStoreBlob(finalEntries);
      const blobUrl = URL.createObjectURL(zipBlob);
      const a = document.createElement("a");
      a.href = blobUrl;
      a.download = `telegram_gallery_${finalEntries.length}.zip`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(blobUrl), 60000);
      showToast(t("dl.zipStarted", { files: pluralFiles(finalEntries.length) }), 3500);
      maybeShowIOSHttpDownloadHint();
      if (totalSkipped > 0) {
        openTelegramFallbackModal(
          [...cloudLarge, ...dynamicSkipped].length ? [...cloudLarge, ...dynamicSkipped] : selectedItems[0],
          t("dl.zipSkipped", { count: totalSkipped })
        );
      }
      return;
    } catch (e) {
      if (state.zipCancelledByUser || abortCtrl.signal.aborted || e.name === "AbortError") {
        showToast(t("dl.zipCancelled"), 3000);
      } else {
        showToast(t("dl.zipErr", { err: e.message }), 5000);
      }
      return;
    } finally {
      state.activeZipJobId = null;
      state.zipCancelledByUser = false;
      if (card) card.classList.add("hidden");
      if (btn) { btn.textContent = prev; btn.disabled = false; }
    }
}
