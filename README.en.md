<div align="center">

<p><a href="README.md">Русский</a> | <b>English</b></p>

<img src="web/icon-192.png" alt="TG SmartCloud" width="88" />

# TG SmartCloud

**Personal Apple Photos-style photo & video gallery powered by a private Telegram group**  
*Uncompressed originals • Runs on macOS, Windows, and your phone over Wi-Fi • 100% free*

<p>
  <img src="https://img.shields.io/badge/OS-macOS%20%7C%20Windows-0a84ff?style=flat-square" alt="macOS & Windows" />
  <img src="https://img.shields.io/badge/Python-3.12%E2%80%933.14-30d158?style=flat-square" alt="Python 3.12-3.14" />
  <img src="https://img.shields.io/badge/Cloud-Telegram%20Bot%20API-26A5E4?style=flat-square&logo=telegram&logoColor=white" alt="Telegram Bot API" />
  <img src="https://img.shields.io/badge/Price-100%25%20Free-5856d6?style=flat-square" alt="100% Free" />
  <img src="https://img.shields.io/badge/License-MIT-8e8e93?style=flat-square" alt="MIT License" />
</p>

<p>
  <a href="#-screenshots">Screenshots</a> •
  <a href="#-quick-start">Install (Mac / Windows)</a> •
  <a href="#-2-minute-telegram-setup">Telegram Setup</a> •
  <a href="#-guides--faq">Guides &amp; FAQ</a> •
  <a href="#%EF%B8%8F-optional-final-step-personal-site-on-cloudflare">Cloudflare</a>
</p>

</div>

---

## 🖼 Screenshots

<img src="docs/en/demo-gallery.jpg" alt="TG SmartCloud Library" width="100%" />

| 🗺 Places Map (Esri / OSM) | ✨ On This Day (Stories) |
|---|---|
| <img src="docs/en/demo-map.jpg" alt="Places Map" width="100%" /> | <img src="docs/en/demo-stories.jpg" alt="On This Day Stories" width="100%" /> |

### 📱 Mobile Interface (iPhone / Android)

<p align="center">
  <img src="docs/en/demo-mobile.jpg" alt="TG SmartCloud on iPhone" width="320" />
</p>

---

## ✨ Key Features

- **Uncompressed originals:** HEIC, JPG, PNG, BMP, TIFF, RAW (DNG/ARW/CR2/CR3/NEF/ORF/RW2/PEF/SRW/RAF/RAW), GIF, WebP, MOV, MP4, M4V, WebM, 3GP, AVI, MKV, WMV, MPG/MPEG, MTS/M2TS, FLV, VOB, ASF, OGV + automatic **iPhone Live Photo** pairing into a single tile.
- **Auto-organized Telegram folders:** monthly topics (`2025 — December`), dedicated `Screenshots` topic, or **keep your computer folders as matching Albums & Telegram topics** (ideal for old archives like `2014 Turkey`, `2016 Wedding`), plus automatic cleanup of empty folders.
- **Apple Liquid Glass interface (RU / EN):** two gallery layouts (**By Day | Grid** — continuous iPhone-style feed with smooth `1–10×` pinch-to-zoom on mobile and a live scroll date), year filter, Favorites, Albums (manage via long-press on mobile and right-click on desktop), `#hashtags`, search by filename, date, camera, and tags, with instant `RU | EN` switching on the login screen and inside the app.
- **Smart views:** **On This Day** Stories, **Places** map with smart clustering (no API keys), **Similar / Duplicates** finder (*Duplicates / Bursts / Similar* + screenshot toggle), and a 24-hour **Recently Deleted** Trash.
- **Phone access over Wi-Fi** via QR code (plus optional **Cloudflare** site below for access anywhere).
- **2-click launch** with no Docker or complex setup (`Start-Mac.command` on Mac, `Start-Windows.bat` on Windows).

> [!NOTE]
> **100% free and under your control:** the app runs on your own computer with no subscriptions or third-party servers. The only external requests go directly to official `api.telegram.org` (to your own bot) and OSM/Esri map tiles **only** when you open the Places tab (your photos are never sent to any map server). *(The optional Cloudflare site at the end of this guide is only enabled if you choose to deploy it to your own free account.)*

---

## ⚠️ Important to Know Before Starting

> [!IMPORTANT]
> 1. **You need a NEW private group with Topics** — Telegram bots cannot read old message history from existing groups.
> 2. **Golden rule:** upload and delete photos **only through TG SmartCloud**, not manually in Telegram chat (the only exception is the `📥 Files > 50 MB` topic).
> 3. **For videos over 50 MB**, you will need the **Telegram** app installed on your computer (regular Telegram for macOS or Telegram Desktop — so they can be sent without compression).

> [!WARNING]
> - **Move the `TG-SmartCloud` folder out of Downloads and keep it safe!** Extract it to a permanent local folder (`~/TG-SmartCloud` on Mac or `C:\TG-SmartCloud` on Windows) — **NOT** in Downloads and **NOT** in iCloud Drive / OneDrive / Dropbox.
> - **Disk usage:** crisp `1024px` preview thumbnails are cached in `data/thumbs/` so your gallery scrolls instantly. For a large **~150 GB (~15–20k photos)** archive, previews take about **2–4 GB** *(40–50× smaller than originals)*. If you accidentally delete the folder, your originals in Telegram stay safe — you can restore the catalog from the `Backup` topic and thumbnails will re-download automatically.
> - **Wi-Fi access is protected by a QR key:** your phone opens the gallery with zero password typing via the secret key embedded in the QR code, while other devices on the same Wi-Fi network are blocked.

---

## 🚀 Quick Start

> [!TIP]
> **Easiest way (with an AI assistant):** paste this repository link into **Antigravity**, **Cursor**, or **Claude Code** and say:  
> `Install TG SmartCloud into a TG-SmartCloud folder (Home folder on Mac, C:\ on Windows), launch it, and walk me through connecting my Telegram bot.`

Download **[`TG-SmartCloud.zip` from Releases](https://github.com/andrejcredo-byte/TG-SmartCloud/releases/latest)** *(or clone this repo with `git clone`)* and follow the guide for your OS:

<details>
<summary><b>🍏 Install &amp; Run on macOS (click to expand)</b></summary>
<br />

1. **Install Python 3.12–3.14:** download the lightweight `.pkg` installer (~40 MB) from **[python.org/downloads/macos](https://www.python.org/downloads/macos/)** and install it like a normal app.  
   *(This avoids downloading 700 MB of Xcode Command Line Tools on a clean Mac. If Python 3.10+ is already installed, you can skip this step.)*
2. Extract `TG-SmartCloud.zip` to a permanent folder, e.g. `~/TG-SmartCloud`.
3. **First launch (bypasses macOS Gatekeeper from any folder):** open **Terminal**, type **`bash `** *(with a trailing space)*, drag **`Start-Mac.command`** from Finder into Terminal, and press **Enter**.
   - The script automatically clears macOS quarantine flags from the entire folder — **after that, just double-click `Start-Mac.command` normally**.
   - On first run it automatically creates `.venv`, installs dependencies (**1–2 minutes**), and opens `http://localhost:8765`.
   - **Keep the Terminal window open while using the gallery — just minimize it!**
   - If port `8765` is busy, change `"port": 8765` in `data/config.json` (for example to `8766`).

</details>

<details>
<summary><b>🪟 Install &amp; Run on Windows (click to expand)</b></summary>
<br />

1. **Install Python 3.12–3.14:** download from **[python.org/downloads/windows](https://www.python.org/downloads/windows/)** and make sure to check **`✅ Add Python to PATH`** on the very first installer screen.
2. **Before extracting the ZIP:** right-click `TG-SmartCloud.zip` → **Properties → check "Unblock" → OK** *(prevents Windows SmartScreen warnings)*.
3. Extract the archive to a simple path like **`C:\TG-SmartCloud`**.
4. **Double-click `Start-Windows.bat`**.
   - On first run it automatically creates `.venv`, installs dependencies (**1–2 minutes**), and opens `http://127.0.0.1:8765`.
   - If Windows Firewall asks for permission, allow **Private networks** *(and verify in Windows Settings → Network & Internet → Wi-Fi that your home Wi-Fi is set to "Private network" so your phone can connect)*.
   - **Keep the console window open while using the gallery — just minimize it!**
   - If port `8765` is busy, open `data/config.json` in Notepad and change `"port": 8765` to `8766`.

</details>

---

## 🤖 2-Minute Telegram Setup

Follow these steps in **exact order** so connection succeeds on the first try:

1. In Telegram, open **[@BotFather](https://t.me/BotFather)** → send `/newbot` → choose a name and username ending in `bot` → **copy the token**.
2. Create a **new private group** (e.g. `TG SmartCloud`) and **add `@your_bot` immediately** during creation.
3. Open group settings → **turn on Topics**.  
   *Do this **BEFORE** sending the first message — enabling Topics converts the group into a supergroup.*
4. In group settings, open **Administrators → Add Admin → `@your_bot`** and enable:
   - ✅ **Manage Topics**
   - ✅ **Delete Messages**
5. Send any message in the group (`General` topic) — e.g. `Hello` or `1`.  
   **Pin the `General` topic at the top of the group right away** *(long-press on phone or right-click on desktop → **Pin**)* — that way it won't get buried under dozens of album topics if you ever need to reconnect the bot. *(After your first backup, it's also handy to pin the **`Backup`** topic the same way.)*
6. Paste your bot token into **TG SmartCloud** *(you can switch `RU | EN` right in the top-right corner before connecting)* and click **Connect bot and open gallery**.

> 💡 **If you see Error 400 when reconnecting later:** Telegram only keeps bot updates for 24 hours. Send a fresh message (`Hello`) in **any topic** of your group (e.g. your pinned `General` topic) and click **Connect bot and open gallery** again.

---

## 📥 How Uploading Works

The **Upload** window adapts automatically to your device:

### 💻 On Your Computer ("Upload" button)
1. **Primary method — choose any folder on your computer (recommended):**
   - Click **Upload → Choose folder…** — your native Finder (macOS) or File Explorer (Windows) opens.
   - The app scans the folder (including subfolders) and shows the folder name, how many supported photos/videos were found, and how many other (unsupported) files will be skipped.
   - **Keep folders as albums & Telegram topics:** if subfolders are found (e.g. `2014 Turkey`, `2016 Wedding`), this checkbox turns on automatically — each folder becomes both an **Album** in the gallery and a matching **Topic** in your Telegram group (including large `> 50 MB` videos after sorting). You can also enable it in one click for flat folders.
   - Click **Start upload** — the dialog closes and a **progress bar appears at the top of the gallery** (showing the current file, progress, and **Pause** / **Stop** buttons). Photos appear in your library as they upload. *(For a large archive, test with a small 5–10 photo folder first.)*
   - *Closed the browser tab or stopped mid-upload?* No problem: uploads run inside the TG SmartCloud app window (`Start-Mac.command` / `Start-Windows.bat`). If you stop partway through, running the upload again later automatically skips already-uploaded files.
   - **Strictly read-only:** the app **never deletes, moves, or renames** any file in your folder (including Apple `.AAE` sidecars) — your originals remain untouched.
   - **Large videos (>50 MB):** they are **never copied** (**0 extra bytes** on your computer's drive, even from external hard drives!) — the app queues them and lets you paste them into Telegram in batches of up to 50 with one click.
2. **Secondary method — `inbox/` folder (optional, safe to skip):**
   - Compact card with a queue counter and **Upload all from `inbox/`** / **Open `inbox/`** buttons.
   - Handy as a drop queue (e.g. when importing from iPhone). After upload, files up to 50 MB move to `uploaded/`, and files >50 MB move to `heavy_files/` (nothing is ever deleted automatically).
3. **"Large files (over 50 MB)" card:**
   - Completely **hidden while count is `0`**. As soon as a video >50 MB is encountered, it appears automatically.

### 📱 On Your Phone (`+` button)
- One clean **Upload from Phone** picker — no computer folders or extra buttons.
- Select photos and videos from your phone library (uploaded uncompressed; keep your screen unlocked while sending).

<details>
<summary><b>📲 How to copy 100% original files from iPhone / Android to your computer</b></summary>
<br />

> [!TIP]
> **iPhone with iCloud "Optimize Storage":** USB transfer may miss originals stored only in iCloud. Request a free full archive of originals via **[privacy.apple.com](https://privacy.apple.com)** ("Request a copy of your data → iCloud Photos") or download originals to your Mac, then pick the extracted folder with **Choose folder…**.

- **🍏 iPhone + Mac:** connect via USB → open built-in **Image Capture** → pick any folder on your Mac (or `TG-SmartCloud/inbox`) → "Download All". Copies 100% uncompressed `.HEIC`, `.MOV`, and Live Photo pairs.
- **🪟 iPhone + Windows:** on iPhone go to *Settings → Photos → Transfer to Mac or PC → **Keep Originals***, temporarily set *Auto-Lock → Never*, connect via USB → copy files from `Apple iPhone → Internal Storage → DCIM` to any folder on your PC (or `C:\TG-SmartCloud\inbox`).
- **🤖 Android (Windows & Mac):** connect via USB → switch USB mode to **File Transfer (MTP)** *(on Mac, free **[OpenMTP](https://openmtp.ganeshrvel.com/)** works great)* → copy into any folder on your PC from:
  - `DCIM/Camera`
  - `Pictures/Screenshots`
  - `Pictures/Telegram` and `Android/media/com.whatsapp/WhatsApp/Media/WhatsApp Images`
  - **Do NOT copy** hidden `DCIM/.thumbnails/` — those are low-res junk thumbnails!

</details>

---

## 📚 Guides & FAQ

<details>
<summary><b>📁 Folders, local cache, and disk space</b></summary>
<br />

| Folder / file | Contents | Disk space |
|---|---|---|
| `data/thumbs/` | Local `1024px` preview cache for instant scrolling | ~150–200 KB/photo (**10,000 photos ≈ 1.5–2 GB; ~150 GB archive ≈ 2–4 GB**) |
| `data/video_cache/` | Temporary cache of played videos | Auto-capped at **500 MB** + **Clear video cache** button in **Backup & Cache** |
| `data/tg_cloud.db` | Local catalog database (dates, tags, albums, GPS, favorites) | ~1 MB per 1,300 photos |
| `data/config.json` | **Your secret bot token** and settings *(never share this file!)* | < 1 KB |
| `data/old_databases/` | Automatic backups of your previous DB when switching groups or restoring | Created only on group switch or restore |
| `inbox/` | Optional upload drop-folder (if not using Choose folder) | Emptied into `uploaded/` as files finish |
| `uploaded/` | Originals uploaded via `inbox/` (`YYYY-MM/`; Apple `.AAE` → `uploaded/_aae/`). Files uploaded from a chosen PC folder are never touched or copied here | Safe to delete once verified in Telegram |
| `heavy_files/` | Large files `> 50 MB` uploaded from `inbox/` or your phone *(videos from chosen folders and external drives are never copied here — **0 extra bytes**)* | Cleared after sorting below |

> **Quality note:** the viewer displays fast local **`1024px`** previews while Telegram stores **100% uncompressed originals** — the **Original** button always downloads the full original from Telegram.

</details>

<details>
<summary><b>🎬 Large videos &gt; 50 MB and the 20 MB limit (+ Windows notes)</b></summary>
<br />

Telegram bots have two built-in Telegram limits: uploading via a bot — **up to 50 MB**, downloading/streaming via a bot — **up to 20 MB**. *(The app keeps a small safety margin of ~47–49 MB because macOS and Windows count megabytes differently — binary MiB vs decimal MB — so videos right near 50 MB route safely to the large-files queue.)*

### How to upload videos > 50 MB uncompressed (up to 2 GB / 4 GB with Premium)
1. Any video over 50 MB automatically joins the unified **Large files (over 50 MB)** card inside **Upload** *(files from a chosen PC folder or external drive stay untouched in place — zero extra disk space used)*.
2. Click **Prepare & start sorting** — a **`📥 Files > 50 MB`** topic opens in your Telegram group, and the button switches to **📋 Copy …** (in batches of up to **50** per click, showing the live range).
3. Click **📋 Copy…** → open **`📥 Files > 50 MB`** in Telegram → paste (**`⌘V`** → `•••` → **Send without compression** on Mac, or **`Ctrl+V`** → **as File** on Windows) → **Send**.
4. If you have more than 50 files, click again for the next batch (`51–100`, etc.) right away **without waiting** for the first batch to finish — Telegram uploads the whole queue in the background.
5. The bot reads the shooting date (or folder album if folder preservation was enabled), moves each video into its proper month or folder topic (~15–20/min), removes the temporary message, and replies *"✅ All large files sorted!"* *(your originals on your drive or external HDD are never touched)*.

### Viewing files > 20 MB & Windows notes
- Any file **> 20 MB** shows an **Open in Telegram** (`t.me/c/...`) button instead of direct browser download.
- **Windows:**
  - Some iPhone videos use **HEVC (`.MOV`)**, which Windows browsers may not decode without a codec — so every video always has a **Telegram** button in the top bar of the viewer.
  - To view downloaded `.HEIC` files in Windows File Explorer, install the free **HEIF Image Extensions** from the Microsoft Store.
  - Camera RAW files (`.dng`, `.arw`, `.cr2`, `.cr3`, `.nef`, `.orf`, `.rw2`, `.pef`, `.srw`, `.raf`) are stored uncompressed; previews use the embedded JPEG inside the RAW file.

</details>

<details>
<summary><b>📱 Phone access over home Wi-Fi (QR code)</b></summary>
<br />

### Over home Wi-Fi
1. On your computer click **Phone** in the top bar and scan the QR code with your phone *(both on the same Wi-Fi; the secret key in the QR code remembers your phone automatically while blocking any other devices on the network)*.
2. If your PC has multiple network interfaces (e.g. a VPN), you can switch the IP, copy the link, or click **New QR Key** right inside the QR dialog.
3. On **Mac + iPhone**, switch to the **`.local`** tab (`http://YourMac.local:8765`) — it keeps working even if your router changes IPs.

### Notes for iPhone & Android over home Wi-Fi
- **iPhone (use Safari):** *Share → Add to Home Screen* opens full-screen without the address bar. Downloaded originals save to **Files → Downloads** *(tap Share → Save to Photos from there)*.
- **Android (Chrome):** *Menu → Add to Home screen*. Over local `HTTP`, Chrome creates a shortcut with the browser address bar.
- **Need access away from home (even when your PC is off)?** On your computer, click the **Phone** button in the top bar → **Cloudflare** tab — full setup guide is at the bottom of this README.

</details>

<details>
<summary><b>💾 Backup &amp; Cache, Recently Deleted (24h), switching groups, and moving to a new PC</b></summary>
<br />

### Automatic catalog backups & "Backup & Cache" window
- **Right after every upload**, as well as after changes to **albums, favorites, tags, and Trash** (plus on startup if the database changed since the last snapshot), TG SmartCloud automatically saves a compressed copy of `tg_cloud.db` (~1–5 MB, **no media**) to the **`Backup`** topic in your group and keeps the latest 3 copies.
- The last backup status is always visible in the sidebar footer on PC (and in the **`⋯`** menu on phone). Click it to open **Backup & Cache**, which has:
  - last backup status;
  - **Back up database to Telegram** (manual backup);
  - **Restore from backup**;
  - **Open Backup in Telegram** (direct dynamic link to your group's `Backup` topic);
  - **Clear video cache** and local cache disk usage.
- *Tip:* you can pin the `Backup` and `General` topics at the top manually in Telegram (right-click / long-press → **Pin**). For reconnecting after Error 400, sending a fresh message in **any** topic of the group works.

### Moving to a new computer or reinstalling
- **Fastest way:** copy the entire `data/` folder into `TG-SmartCloud/` on the new PC and launch the app.
- **If the old PC is gone:** connect the same bot (send a fresh `Hello` or `1` in `General`) → download the latest `tg_cloud_backup_*.db.gz` from the **`Backup`** topic → click **Restore gallery from backup** right on the empty gallery screen *(or click Backup status in the sidebar footer → Restore from backup)* and select the file — **your entire gallery returns in seconds, and thumbnails reload automatically as you scroll!**

### Recently Deleted (24-hour Trash)
- Deleted items (including paired Live Photo `.MOV` clips) move instantly to **Recently Deleted** while originals temporarily remain in Telegram — making delete & restore instantaneous.
- After **24 hours** (or immediately via **Empty Trash**), the bot permanently deletes the messages from Telegram in batches.
- *About Telegram's 48-hour limit:* in some groups Telegram blocks bots from deleting messages older than 48 hours. When that happens, TG SmartCloud automatically replaces the message media with a tiny `deleted.txt` placeholder ("🗑 Deleted") so the original photo is genuinely gone from chat and Telegram Desktop exports.

### Switching group or bot
Click **Switch group / bot** in the sidebar footer. When connecting a new group, the app asks whether to clear the old local index (photos in your old Telegram group are **never deleted**, and a backup of the old database is kept in `data/old_databases/`).

</details>

<details>
<summary><b>❓ FAQ &amp; Honest Disclaimer</b></summary>
<br />

- **Do Albums duplicate photos?**  
  No — just like Apple Photos and Google Photos, albums are virtual collections in your local database:
  - adding a photo to an album **does not copy** the file in Telegram;
  - deleting an album **does not delete** the photos from your Library or Telegram;
  - deleting a photo sends it to Recently Deleted everywhere, including albums;
  - albums are included in automatic `Backup` snapshots.
- **I see 10–30 second pauses (`FloodWait`) during large uploads — is that normal?**  
  Yes, that is Telegram's standard rate limit. The bot automatically waits the exact requested time and resumes without losing any files.
- **What are `.AAE` files next to iPhone photos?**  
  Apple Photos edit sidecar files. When uploading from a **chosen computer folder**, they are simply skipped and left untouched (strict read-only); when using `inbox/`, they are neatly moved to `uploaded/_aae/` without deletion.
- **Why do WhatsApp / Telegram images or old scans sometimes have the wrong date?**  
  Messengers and scanners strip embedded shooting dates (EXIF), so the app tries to recover the date from the filename (`IMG-20240512-...`, `15.07.2012.jpg`, Android/VK Unix timestamps) or a year in the folder name (`2014 Turkey`), falling back to the earliest file timestamp on disk.
- **How do I export my entire archive back to my computer years later?**  
  Individual items and selections up to 20 MB download straight from the gallery (including fast ZIP archives with original shooting dates preserved). To bulk-export your entire archive including large `> 20 MB` videos, open your group in **Telegram Desktop → `•••` → Export chat history** — Telegram downloads all originals to disk with no size limits.
- **Do I need to delete empty folders/topics in Telegram manually?**  
  No — empty month and folder topics are cleaned up automatically after emptying Trash or clicking the refresh button 🔄.
- **Disclaimer:** Telegram provides no legal guarantee of permanent storage. Always keep a second copy of irreplaceable family archives on an external drive!

</details>

---

## ☁️ Optional Final Step: Personal Site on Cloudflare

Want to open your gallery from your phone **anywhere** — like a personal iCloud / Google Photos — **even when your computer is turned off**? Connect your own free Cloudflare site (**no credit card** and **no custom domain needed** — Cloudflare gives you a free `*.workers.dev` address automatically).

> **What you'll need beforehand (all free, no credit card, no domain, no R2):**
> - A **Cloudflare** account (hosts your site and two free D1 databases: catalog and previews).
> - A **GitHub** (or GitLab) account — when you click the button, Cloudflare copies **only the site code template** into your own repo (no photos, passwords, or tokens are ever stored there; you can tick **Create private Git repository** to keep it private).
> - **Roles & two-way sync:** always upload big folder archives and videos **through the desktop app**. Your Cloudflare site then runs autonomously anywhere (even if you never turn on your PC again): all your phone edits (favorites, tags, albums, 24h auto-cleaned Trash, and fresh phone photos) **automatically back up to the `Backup` topic in Telegram** (`tg_cloud_phone_backup_*.json.gz`) and sync back into your PC database whenever the desktop app runs.

> [!TIP]
> **Short route for Mac/Windows + Cloudflare (what you can skip):**
> 1. Launch the desktop app (`Start-Mac.command` / `Start-Windows.bat`) and connect your Telegram bot.
> 2. Test with 5–10 photos → upload your full archive *(and sort any `>50 MB` videos now, before Cloudflare)*.
> 3. You can **skip** the **`inbox/`** folder and the **`Wi-Fi IP`** / **`.local`** tabs — they are not needed for Cloudflare.
> 4. Follow the 3 steps below (open the `Cloudflare` tab in the desktop app first — don't click the button below until your bot is connected locally).

### Setup in 3 Click-Only Steps (No Terminal)

[![Deploy to Cloudflare](https://deploy.workers.cloudflare.com/button)](https://deploy.workers.cloudflare.com/?url=https://github.com/andrejcredo-byte/TG-SmartCloud/tree/main/cloud)

1. On your **computer**, click the **Phone** button in the top bar of the desktop app → **`Cloudflare`** tab.
2. Click **[Deploy to Cloudflare](https://deploy.workers.cloudflare.com/?url=https://github.com/andrejcredo-byte/TG-SmartCloud/tree/main/cloud)** *(inside the `Cloudflare` tab or above; the `cloud/` folder is pulled directly from GitHub)* → connect **GitHub** and **Cloudflare** *(optionally tick **Create private Git repository**; no card, domain, or R2 needed)* → fill in the 4 fields:
   - `BOT_TOKEN` — copy using the **Copy** button right inside the **`Cloudflare`** tab;
   - `CHAT_ID` — copy using the **Copy** button right inside the same tab *(starts with `-100`)*;
   - `OWNER_PHONE` — your phone with country code (e.g., `+15551234567`) — enter it directly in Cloudflare *(optional in the desktop app — just a scratchpad)*;
   - `OWNER_TG_ID` — **digits only** (not `@username` — get yours in a second from [@userinfobot](https://t.me/userinfobot)) — can also be entered directly in Cloudflare.
   - All internal secrets, both **D1 database** schemas (`DB` and `THUMBS_DB`), and the Telegram login bot webhook are created and configured **automatically**.
3. **First, open your bot DM in Telegram and tap `Start`** — without this, Telegram blocks the bot from sending you login approval buttons.
   - Then open your new `*.workers.dev` site → sign in with your phone number and confirm in your Telegram bot → on a **computer**, click the **Phone** button in the site's top bar *(on a **smartphone**: **`⋯` menu → Phone / Connection Code**, where **Sign out** also lives)* → copy the site URL and **Connection Code** back into the desktop app → click **Send to Site**.
   - A **live progress bar** tracks syncing of **only metadata and compressed `400px` previews** (originals are already in Telegram!).
   - On your phone, tap **Share → Add to Home Screen** for a full-screen app experience.
   - Tapping a photo instantly displays the preview and smoothly loads the **crisp full original from Telegram** on top (for files up to 20 MB).

> 💡 **Note on large-file (>50 MB) sorting with Cloudflare active:** Telegram does not allow one bot to receive website login buttons (`webhook`) and poll new desktop messages (`getUpdates`) at the same time (error `409`). Sort large videos on your PC **before** enabling the cloud site. If the site is already live, click **Switch to PC & sort** inside the large-files box (this temporarily switches the bot back to your computer), and once sorting finishes, open your cloud site once to restore login buttons automatically.

### Honest Free Tier Limits
- **Preview storage (two separate `500 MB` D1 databases: `DB` for catalog and `THUMBS_DB` for previews; up to 10 free DBs per account):** before sending, local `1024px` previews are automatically compressed to `400px` JPEG (typically `15–25 KB`, max `42 KB`). `THUMBS_DB` (`500 MB`) holds **~10,000–15,000 photos**; if it ever fills up, the site keeps working and loads remaining previews straight from Telegram.
- **Reads (`5M rows/day`):** queries are indexed and cached so daily browsing uses only a tiny fraction of the limit.
- **Writes (`100k rows/day`):** the initial sync of **10,000 items** uses roughly **~80,000 writes** (rows + indexes) plus **~10,000** for previews. If your archive is larger and hits the daily limit, **progress is saved in your local database** (survives closing tabs or rebooting): click **Resume Sync** the next day to continue right where you stopped.

### Privacy
- The site and databases live inside **your own Cloudflare account**, not the author's.
- Original photos and videos are **never stored on Cloudflare** — only metadata (dates, names, locations) and small `400px` previews.
- Every page and every preview requires login (your phone number + tap confirmation in your own Telegram bot). Direct links from strangers are rejected.
- *Honest note:* just like Google Drive / iCloud, previews sit on Cloudflare's storage. If you prefer 100% local-only privacy without any third-party cloud, simply skip this optional final step.

<details>
<summary><b>🔐 Security, sessions, changing your phone, and removing the site</b></summary>
<br />

- **Wrong-phone attempts:** if someone enters another phone number, sign-in is rejected, an alert goes **straight to your personal Telegram bot** (entered number, IP, city, and device; up to 5 alerts per 5 minutes), and that IP is locked out for **15 minutes** after **5 failed attempts**.
- **Session length:** **7 days** — after that, the site asks you to confirm again in your Telegram bot.
- **Single owner:** the site supports one `OWNER_PHONE` and one `OWNER_TG_ID` (where login confirmation buttons are sent).
- **Changing your phone number:** open your Worker in the Cloudflare dashboard → **Settings → Variables and Secrets** → update **`OWNER_PHONE`** and save. Previous sessions signed in with the old number are invalidated immediately.
- **Rotating the connection code:** clicking **New Code** on the site (via the **Phone** button on desktop, or **`⋯` → Phone / Connection Code** on mobile) immediately revokes the old code used by your desktop app.
- **Removing the cloud site:** delete the Worker and the two D1 databases in Cloudflare — your originals in Telegram and local database on your computer remain untouched.

</details>

<details>
<summary><b>🤖 Bonus: Copy-Paste AI Prompt for Step-by-Step Help</b></summary>

```text
Follow this README strictly.
Help me set up my own free TG SmartCloud site on Cloudflare (the cloud/ folder inside the repository).
Explain everything in plain everyday language without terminal commands or jargon — browser clicks only.
I already have the local TG SmartCloud desktop app connected to my Telegram bot (@BotFather) and topics group.
Walk me through:
1. Signing into free GitHub (ticking Create private Git repository) and Cloudflare accounts, then deploying cloud/ via Deploy to Cloudflare (no credit card, no domain, no R2).
2. Filling in the 4 fields: BOT_TOKEN, CHAT_ID, OWNER_PHONE (with country code), OWNER_TG_ID (digits only from @userinfobot).
3. Remind me to open my bot DM in Telegram and tap Start before my first login on the site.
4. First login via Telegram bot button confirmation and adding the app icon to my phone's Home Screen.
5. Sending my library metadata and 400px previews from the desktop app (Phone button in the top bar → Cloudflare) using the site URL and connection code.
6. Remind me that >50 MB desktop sorting conflicts with the active cloud bot webhook (409).
If any error appears, explain it simply and tell me which exact button to click.
```

</details>

---

<div align="center">
  <sub>Licensed under <a href="LICENSE">MIT</a> • Built for private, effortless personal photo archives</sub>
</div>
