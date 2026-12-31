<div align="center">

<p><a href="README.md">Русский</a> | <b>English</b></p>

<img src="web/icon-192.png" alt="Telegram Gallery" width="88" />

# Telegram Gallery

**Free, unlimited photo & video gallery in Apple Photos style — an alternative to iCloud, Google Photos, and Yandex Disk**  
Works as a web app and installs to your phone's home screen in one tap — no App Store or Google Play needed  
*Original photos & videos are stored in your private Telegram group*

<p>
  <img src="https://img.shields.io/badge/OS-macOS%20%7C%20Windows-0a84ff?style=flat-square" alt="macOS & Windows" />
  <img src="https://img.shields.io/badge/Python-3.10%2B-30d158?style=flat-square" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Cloud-Telegram%20Bot%20API-26A5E4?style=flat-square&logo=telegram&logoColor=white" alt="Telegram Bot API" />
  <img src="https://img.shields.io/badge/Price-100%25%20Free-5856d6?style=flat-square" alt="100% Free" />
  <img src="https://img.shields.io/badge/License-MIT-8e8e93?style=flat-square" alt="MIT License" />
</p>

<p>
  <a href="#-screenshots">Screenshots</a> •
  <a href="#-quick-start">Install (Mac / Windows)</a> •
  <a href="#-2-minute-telegram-setup">Telegram Setup</a> •
  <a href="#-guides--faq">Guides &amp; FAQ</a> •
  <a href="#-telegram-gallery-on-ios--android-via-cloudflare">iOS / Android</a>
</p>

</div>

---

## 🖼 Screenshots

<img src="docs/en/demo-gallery.jpg" alt="Telegram Gallery Library" width="100%" />

| 🗺 Places Map (Esri / OSM) | ✨ On This Day (Stories) |
|---|---|
| <img src="docs/en/demo-map.jpg" alt="Places Map" width="100%" /> | <img src="docs/en/demo-stories.jpg" alt="On This Day Stories" width="100%" /> |

### 📱 Mobile Interface (iPhone / Android)

<p align="center">
  <img src="docs/en/demo-mobile.jpg" alt="Telegram Gallery on iPhone" width="320" />
</p>

---

## 🚀 Quick Start

> [!TIP]
> **Install with an AI agent:** paste this page link into **Antigravity**, **Codex**, **Cursor**, or **Claude Code** and say:  
> `Install and launch Telegram Gallery, and help me connect my Telegram bot.`  
> *(AI instructions are in [AGENTS.md](AGENTS.md).)*

Download [**`Telegram-Gallery.zip`**](https://github.com/andrejcredo-byte/Telegram-Gallery/releases/latest/download/Telegram-Gallery.zip) and pick your OS:

<details>
<summary><b>🍏 macOS</b></summary>
<br />

**Option 1 — one command (fastest):**
1. Open **Terminal** (`⌘` + `Space` → `Terminal` → **Enter**).
2. Paste this command and press **Enter**:
   ```bash
   curl -fL --connect-timeout 15 --max-time 90 https://raw.githubusercontent.com/andrejcredo-byte/Telegram-Gallery/main/install-mac.sh -o /tmp/telegram-gallery.sh && bash /tmp/telegram-gallery.sh && rm -f /tmp/telegram-gallery.sh
   ```
3. It extracts the app into **`~/Telegram-Gallery`** (your home folder), removes the macOS quarantine block, and downloads **Python 3.12** plus the required gallery components (photo/video processing and Telegram connection) — in 1–2 minutes, the gallery opens in your browser automatically.
4. **Keep the Terminal window open** while using the gallery — just minimize it.

**Option 2 — manually via ZIP:**
1. **Extract the archive** (double-click `Telegram-Gallery.zip`).
2. **Open the Terminal app** (`⌘` + `Space` → `Terminal` → **Enter**).
3. Type **`bash`** followed by a space *(don't press Enter yet)*.
4. **Drag `Start-Mac.command`** from the extracted folder right into the Terminal window and press **Enter**.
5. Wait 1–2 minutes while **Python 3.12** and the gallery components (photo/video processing and Telegram connection) download — the gallery will open in your browser automatically.
6. **Keep the Terminal window open** while using the gallery — just minimize it.

*Next time, you can simply double-click `Start-Mac.command` to start.*

</details>

<details>
<summary><b>🪟 Windows</b></summary>
<br />

1. Before extracting: right-click **`Telegram-Gallery.zip`** → **Properties** → check **Unblock** → **OK** *(prevents SmartScreen warning)*.
2. **Extract to `C:\Telegram-Gallery`** and double-click **`Start-Windows.bat`**.
3. Wait 1–2 minutes while the script automatically downloads **Python 3.12** and the gallery components (photo/video processing and Telegram connection) — the gallery will open in your browser automatically.
4. **Keep the console window open** while using the gallery — just minimize it.

</details>

---

## 🤖 2-Minute Telegram Setup

1. Open **[@BotFather](https://t.me/BotFather)** → send `/newbot` → enter any display **name** (e.g. `My Photos`) and a unique Latin **username** ending in `bot` (e.g. `alex_photos_2026_bot`) → **copy the token**.
2. Paste the token into **Telegram Gallery** and click **Next →** *(the app detects your exact `@username` automatically)*.
3. Create a **new private group** (not a channel, e.g. `My Cloud`).
4. In group settings, turn on **Topics** *(strictly before the first message!)*.
5. Add your bot to the group *(copy its exact `@username` right from the setup screen and paste it into member search)*.
6. Send any message in the `General` topic (e.g. `Hi`).
7. Under **Administrators**, select your bot and enable 2 permissions:
   - ✅ **Manage Topics**
   - ✅ **Delete Messages**
8. Click **Check & open gallery**.

---

## 📥 Uploading Photos & Videos

### 💻 On Your Computer
Click **Upload** → **Choose folder…** or **Choose files…**:
- **Read-only:** originals on disk are never deleted, moved, or renamed (`.AAE` files are skipped).
- **Folders as albums & topics:** when subfolders exist (e.g. `2014 Turkey`), the option enables automatically — each folder becomes both an album and a Telegram topic.
- **Resumable:** you can close the tab, pause, or stop — re-running automatically skips already-uploaded files.
- **Videos >50 MB:** never copied (**0 extra bytes** on disk); they go into a separate queue in the same window for batch sending (50 at a time) *(details below)*.

### 📱 On Your Phone (Cloudflare site)
Tap **`+`** and pick photos/videos up to **50 MB** *(best for fresh photos — upload archives and videos from PC, as cloud uploads skip video previews, dates, and GPS)*.

<details>
<summary><b>📲 How to copy originals from iPhone / Android to your computer</b></summary>
<br />

- **iPhone (Mac):** USB cable → **Image Capture** → Download All to any folder.
- **iPhone (Windows):** on iPhone *Settings → Photos → Transfer to Mac or PC → **Keep Originals*** → copy `DCIM` over USB to any folder.
- **iCloud "Optimize Storage":** USB misses cloud-only originals — request a full copy at **[privacy.apple.com](https://privacy.apple.com)** (*iCloud Photos*).
- **Android:** USB **File Transfer (MTP)** *(on Mac: [OpenMTP](https://openmtp.ganeshrvel.com/))* → copy from `DCIM/Camera`, `Pictures/Screenshots`, `Pictures/Telegram`, `WhatsApp Images`. **Do not copy** `DCIM/.thumbnails/`.

</details>

---

## 📚 Guides & FAQ

<details>
<summary><b>📁 <code>data/</code> folder and disk usage</b></summary>
<br />

| Path | Contents | Size |
|---|---|---|
| `data/thumbs/` | `1024px` preview cache | ~150–200 KB/photo (10,000 photos ≈ 1.5–2 GB) |
| `data/video_cache/` | Temporary played-video cache | Auto-capped at **500 MB** + Clear button |
| `data/tg_cloud.db` | Catalog database (dates, tags, albums, GPS) | ~1 MB per 1,300 photos |
| `data/config.json` | **Bot token** and settings *(never share)* | < 1 KB |
| `data/old_databases/` | Backup of previous DB on group switch or restore | Created only when needed |

- Originals on disk are never copied — metadata and caches live in `data/`.
- The viewer shows fast local `1024px` previews while Telegram stores **uncompressed originals** (the **Original** button always pulls the source file).

</details>

<details>
<summary><b>🎬 Large videos &gt; 50 MB and the 20 MB limit (+ Windows)</b></summary>
<br />

Telegram Bot API limits: upload — **up to 50 MB** (app uses a ~47–49 MB safety margin), in-browser view/download — **up to 20 MB**.

### Videos > 50 MB (up to 2 GB / 4 GB with Premium)
1. They automatically appear in **Large files (over 50 MB)** inside **Upload** with zero copying on disk.
2. Click **Prepare & start sorting** — the app creates a **`📥 Files > 50 MB`** topic and shows **Open Topic in Telegram**.
3. Click **📋 Copy…** *(batches up to 50)* → paste into that topic (**`⌘V`** → `•••` → **Send without compression** on Mac, or **`Ctrl+V`** → **as File** on Windows) → **Send**. *(If Telegram on macOS mishandles clipboard video, use **Show in Finder** — **Show in Explorer** on Windows — and drag the files in.)*
4. If there are > 50 files, copy the next batch right away — Telegram uploads them in the background. The bot moves each video into its month or folder topic (~15–20/min) and removes temporary messages.

### Files > 20 MB & Windows notes
- Files **> 20 MB** show an **Open in Telegram** button instead of direct browser download.
- **Windows:** for HEVC (`.MOV`) videos, the viewer always has a **Telegram** fallback button; to view `.HEIC` in File Explorer, install free **HEIF Image Extensions** from the Microsoft Store; RAW files are stored uncompressed (previews use the embedded JPEG).

</details>

<details>
<summary><b>💾 Backups, moving to a new PC, Trash (24h), and switching groups</b></summary>
<br />

- **Auto-backup (`Backup`):** after uploads and changes to albums/favorites/tags/Trash, a compressed copy of `tg_cloud.db` (~1–5 MB, no media) goes to the **`Backup`** topic (3 PC copies + 2 Cloudflare change backups kept). Manual backup, restore, topic link, and video cache cleanup live under the backup status in the sidebar footer (mobile: **`⋯`** menu).
- **Moving to a new PC:** copy the `data/` folder over. If the old PC is gone, connect the same bot, download the latest `tg_cloud_backup_*.db.gz` from **`Backup`** *(if you used Cloudflare, you can select it together with `tg_cloud_phone_backup_*.json.gz`)*, and click **Restore from backup**. Thumbnails reload automatically as you scroll.
- **Trash (24h):** deleted items (including Live Photo pairs) move to **Recently Deleted** and are permanently removed after 24 hours or via **Empty Trash**. If Telegram blocks deleting a message older than 48h, the bot overwrites it with a `deleted.txt` placeholder (`Deleted via Telegram Gallery`).
- **Switching group / bot:** button in the sidebar footer. Photos in the old Telegram group are never deleted; the previous DB is saved in `data/old_databases/`.

</details>

<details>
<summary><b>❓ FAQ &amp; Disclaimer</b></summary>
<br />

- **Do albums duplicate photos?** No — they are virtual collections in the database. Deleting an album does not delete photos from your Library or Telegram.
- **Are 10–30s pauses (`FloodWait`) normal during upload?** Yes, that's Telegram's rate limit; the bot waits and resumes automatically without losing files.
- **Why do messenger images or old scans have odd dates?** They lack EXIF — the app tries the filename or folder year first, then falls back to the earliest file timestamp on disk.
- **How do I export the entire archive back?** Up to 20 MB — straight from the gallery (including ZIP with dates preserved). For the entire archive including large videos, use **Telegram Desktop → `•••` → Export chat history**.
- **Do I need to remove empty Telegram topics manually?** No, they are cleaned up automatically.
- **Error 400 when reconnecting:** Telegram only keeps bot updates for 24 hours — send any message in `General` and connect again.
- **Disclaimer:** Telegram offers no guarantee of permanent storage. Keep a second copy of irreplaceable archives on an external drive.

</details>

---

## 📱 Telegram Gallery on iOS / Android (via Cloudflare)

Open your gallery from your phone anywhere — even when your computer is turned off. No credit card, custom domain, or R2 needed (Cloudflare gives you a free `*.workers.dev` address).

> **What you need beforehand (free):**
> - A **Cloudflare** account (site + two free D1 databases: catalog and previews).
> - A **GitHub** (or GitLab) account — only the site code template is copied there (you can tick **Create private Git repository**).

### Setup Without a Terminal

[![Deploy to Cloudflare](https://deploy.workers.cloudflare.com/button)](https://deploy.workers.cloudflare.com/?url=https://github.com/andrejcredo-byte/Telegram-Gallery/tree/main/cloud)

1. On your **computer**, click the **Phone** button in the top bar — a 3-step wizard opens (**Create site → Settings → Connect**).
2. **Step 1 (Create site):** click **Open Cloudflare ↗** *(above or inside the wizard)* → on Cloudflare, sign in to a free account, connect **GitHub**, and tick **Create private Git repository** (to keep your copy private).
3. **Step 2 (Settings):** fill in 4 fields on Cloudflare:
   - `BOT_TOKEN` — copy from the wizard;
   - `CHAT_ID` — copy from the same step *(starts with `-100`)*;
   - `OWNER_PHONE` — your phone with `+` (e.g. `+15551234567`);
   - `OWNER_TG_ID` — **digits only** (get it instantly in [@userinfobot](https://t.me/userinfobot)).
   - All other secrets, both D1 databases (`DB` and `THUMBS_DB`), and bot login are configured automatically.
   - Click **Deploy** on Cloudflare and, while the site launches (~1 min), click **Open bot ↗** in the wizard and tap **`Start`** — without it, login buttons can't be sent.
4. **Step 3 (Connect):** on Cloudflare, open your new site link (`.workers.dev`) → sign in with your phone number and confirm in Telegram → click **Connect Computer (Connection Code)** *(if the site already has photos, click **Phone** in the top bar)*.
5. Copy the site URL and code into the wizard on your PC → **Connect & sync to site**.
   - The app transfers **only the photo list and `400px` previews** (originals are already in Telegram) and shows a **QR code** for your site with a **Site updates** card. Tapping a photo smoothly loads the full original from Telegram on top (up to 20 MB).
   - On your phone: **Share → Add to Home Screen** for full-screen mode.

> **Keeping phone and computer in sync:** upload large archives from your PC. Your site then runs without your computer — everything you do on your phone (favorites, tags, albums, 24h Trash, new photos) auto-saves to the **`Backup`** topic (`tg_cloud_phone_backup_*.json.gz`) and pulls into your PC app next time it runs.  
> **Sorting videos >50 MB on your computer:** Telegram doesn't allow one bot to send website login buttons and sort large videos on your PC at the same time (error `409`). Click **Switch to PC & sort** — when done, the app restores site login automatically *(if it doesn't, open the cloud site once)*.

### Free Tier Limits
- **Storage:** two `500 MB` D1 databases (`DB` and `THUMBS_DB`). Previews are compressed to `400px` JPEG (`15–25 KB`, max `42 KB`), fitting **~10,000–15,000 photos**; beyond that, remaining previews load straight from Telegram.
- **Reads:** `5M rows/day` (fast browsing with minimal quota usage).
- **Writes:** `100k rows/day`. Initial sync of **10,000 photos** ≈ `80,000` writes (rows + indexes) + `10,000` (previews). If your archive is larger, progress is saved locally — click **Resume Sync** the next day.

### Privacy
- The site and databases live in **your own** Cloudflare account.
- Original photos and videos are **never stored on Cloudflare** — only metadata and `400px` previews.
- Every page and preview requires login (phone number + tap confirmation in your bot).

> [!WARNING]
> **Do not upload to the gallery:** seed phrases, passport details, or bank details.

<details>
<summary><b>🔐 Security, sessions, changing your phone, and removing the site</b></summary>
<br />

- **Wrong-phone attempts:** rejected + Telegram alert to your bot (number, IP, city, device; max 5 per 5 min) and a **15-minute** IP lockout after **5 failed attempts**.
- **Session length:** **7 days**, then re-confirm in your bot.
- **Single owner:** one `OWNER_PHONE` and one `OWNER_TG_ID`.
- **Changing your phone number:** Cloudflare → your Worker → **Settings → Variables and Secrets** → update **`OWNER_PHONE`**. *Note:* existing 7-day sessions remain valid until expiry *(change `AUTH_SECRET` to revoke them immediately)*.
- **Rotating the connection code:** **New Code** button on the site (**Phone** in the desktop top bar). If `SYNC_TOKEN` is manually pinned in Cloudflare Secrets, update it there instead.
- **Removing the site:** delete the Worker and two D1 databases in Cloudflare — Telegram originals and your local PC DB stay untouched.

</details>

<details>
<summary><b>🤖 AI Prompt for Step-by-Step Cloudflare Setup</b></summary>

```text
Follow this README and AGENTS.md.
Help me set up my own free Telegram Gallery site on Cloudflare (the cloud/ folder inside the repository).
Explain in plain everyday language with no terminal commands — browser clicks only (CLI deploys require git clone since the ZIP omits cloud/).
I already have the local Telegram Gallery desktop app connected to my Telegram bot (@BotFather) and topics group.
Walk me through:
1. Signing into GitHub (optionally ticking Create private Git repository) and Cloudflare, then deploying cloud/ via Deploy to Cloudflare.
2. Filling in the 4 fields: BOT_TOKEN, CHAT_ID, OWNER_PHONE (with country code), OWNER_TG_ID (digits only from @userinfobot).
3. Opening my bot DM in Telegram and tapping Start before my first login.
4. First login via Telegram bot button confirmation and adding the icon to my phone's Home Screen.
5. Sending my catalog and 400px previews from the desktop app (Phone button) using the site URL and connection code.
6. Reminding me about the webhook/getUpdates (409) conflict during >50 MB desktop sorting.
If any error appears, explain it simply and tell me which button to click.
```

</details>

---

<div align="center">
  <sub>Licensed under <a href="LICENSE">MIT</a> • Built for private, effortless personal photo archives</sub>
</div>
