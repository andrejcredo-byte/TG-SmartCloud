# Telegram Gallery — AI Agent Setup Guide (`AGENTS.md`)

> **Scope:** Follow this guide when the user asks you to **install, set up, or deploy** Telegram Gallery (including the optional Cloudflare Worker site). If the user is asking to develop or modify the codebase, ignore this setup flow.

## 0. Critical Rule: `git clone`, NOT ZIP (if Cloudflare is requested)
- `Telegram-Gallery.zip` does **not** include the `cloud/` folder (it is excluded via `export-ignore` in `.gitattributes`).
- For a full setup including Cloudflare, **always** run `git clone` into a permanent folder:
  - macOS: `~/Telegram-Gallery`
  - Windows: `C:\Telegram-Gallery`
- **Never** install inside `Downloads/`, iCloud Drive, OneDrive, or Google Drive.

## 1. Local App + Telegram Bot (always do this first)
1. **Start the local app (do NOT run synchronously — both launchers run `uvicorn` in the foreground forever and pause for a keypress on error):**
   - **macOS:** start `bash Start-Mac.command` in a separate Terminal window or background/daemon session (it clears macOS quarantine, auto-installs portable Python 3.12 via `uv` if Python 3.10+ is missing, and opens the browser). Default URL: `http://localhost:8765`.
   - **Windows:** start `Start-Windows.bat` in a separate console window or background/daemon session (it auto-detects Python 3.10+ via `py -3`, `PATH`, and standard install folders — do NOT force a reinstall if 3.10/3.11 is already present). Default URL: `http://127.0.0.1:8765`.
2. **Walk the user through Telegram (they must do this in Telegram):**
   - Open `@BotFather` → `/newbot` → copy the Bot Token.
   - Create a **new private group** and add the bot immediately.
   - Turn on **Topics** in group settings **before** sending the first message.
   - Promote the bot to **Administrator** with **Manage Topics** and **Delete Messages** enabled.
   - Send any message (e.g. `Hi` or `1`) in the `General` topic, and pin `General`.
   - Paste the token into the Telegram Gallery window and connect the bot.
3. **Timing tip:** recommend uploading photos and sorting any `>50 MB` videos on the PC **before** enabling Cloudflare, to avoid the Telegram `409` webhook/`getUpdates` conflict.

## 2. Optional Cloudflare Site (only if the user wants phone access everywhere)
Everything runs on Cloudflare's free tier — **no bank card, no custom domain, no R2, no KV**.

Choose **one** path:

### Path A — Browser button (zero terminal, easiest for most users)
Send the user to click **Deploy to Cloudflare**:
`https://deploy.workers.cloudflare.com/?url=https://github.com/andrejcredo-byte/Telegram-Gallery/tree/main/cloud`

Cloudflare automatically copies `cloud/` to the user's GitHub (they can pick **Create private Git repository**), creates the two D1 databases (`DB` and `THUMBS_DB`), and asks for exactly 4 fields (defined in `cloud/package.json`):
- `BOT_TOKEN` — copy from the **Phone** window (3-step Cloudflare wizard, Step 2) in the local app
- `CHAT_ID` — copy from the same step (starts with `-100`)
- `OWNER_PHONE` — user's phone number with country code (e.g. `+15551234567`)
- `OWNER_TG_ID` — numeric Telegram User ID from `@userinfobot` (digits only, not `@username`)

### Path B — Direct CLI deploy from the agent terminal (requires Node.js)
Run from inside `cloud/` in this **exact** order:
1. `npx --yes wrangler@4 login` *(pause so the user can approve login in their browser)*
2. Create the two free D1 databases:
   ```bash
   npx --yes wrangler@4 d1 create telegram-gallery-db
   npx --yes wrangler@4 d1 create telegram-gallery-thumbs
   ```
3. Put the two returned UUIDs into `cloud/wrangler.jsonc` (`database_id` for `DB` and `THUMBS_DB`).  
   To prevent future `git pull` conflicts, run:
   `git update-index --skip-worktree cloud/wrangler.jsonc`
4. **Deploy first** (the Worker must exist before setting secrets):
   ```bash
   npx --yes wrangler@4 deploy
   ```
5. **Set the 4 secrets after the first deploy** (do not hardcode them in `wrangler.jsonc`, commit them, or print `BOT_TOKEN` to logs). Note that `secret put` reads from `stdin` and will hang in a non-interactive shell unless piped:
   - `printf '%s' "$BOT_TOKEN" | npx --yes wrangler@4 secret put BOT_TOKEN`
   - `printf '%s' "$CHAT_ID" | npx --yes wrangler@4 secret put CHAT_ID`
   - `printf '%s' "$OWNER_PHONE" | npx --yes wrangler@4 secret put OWNER_PHONE`
   - `printf '%s' "$OWNER_TG_ID" | npx --yes wrangler@4 secret put OWNER_TG_ID`
   *(Or have the user run those 4 commands interactively in their own terminal so secrets never enter chat logs.)*
6. **Verify & trigger initialization by calling `/api/status` (NOT `/` or `/api/ping`):**
   - `curl -sS https://<worker>.workers.dev/api/status`
   - `GET /` only serves static assets and `/api/ping` exits early without touching D1. Calling `/api/status` (or opening the site in a browser, which calls `/api/status`) auto-creates the D1 schema (`SCHEMA_VERSION = "4"`) and registers the Telegram `webhook` in the background (skipped only if `heavy_mode_until` is active in `app_config`).

## 3. First Login & Sync (never skip)
1. **Tell the user to open their bot chat in Telegram and tap `Start` BEFORE logging in on the website.** Without this, Telegram cannot send the login confirmation button.
2. User opens `https://<worker>.workers.dev/`, enters `OWNER_PHONE`, and confirms via the button in Telegram.
3. On the website, click **Connect Computer (Connection Code)** right on the empty welcome screen *(if the site already has photos, click **Phone** in the top bar on desktop)*, copy the **site URL** and **Connection Code** into the **Phone** window in the local app (Step 3), and click **Connect & sync to site**.

## 4. Strict DO NOTs
- **NEVER** propose or configure `api_id` / `api_hash`, MTProto, Telethon, or a local `telegram-bot-api` server (Bot Token only).
- **NEVER** create R2 buckets, KV namespaces, or ask the user to buy a domain.
- **NEVER** run manual D1 SQL migrations (`worker.js` initializes all tables automatically).
- **NEVER** call Telegram `setWebhook` manually via `curl` (`worker.js` registers it automatically on the first HTTPS request).
- **NEVER** edit `cloud/public/` directly (source of truth is `web/`, synced via `scripts/sync_cloud_public.py`).
- **NEVER** commit `data/`, `data/config.json`, `BOT_TOKEN`, or personal `database_id` values to Git.
