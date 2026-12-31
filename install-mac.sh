#!/bin/bash
set -euo pipefail

ZIP_URL="https://github.com/andrejcredo-byte/Telegram-Gallery/releases/latest/download/Telegram-Gallery.zip"
TARGET_DIR="$HOME/Telegram-Gallery"
TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/telegram_gallery_install.XXXXXX")"
TMP_ZIP="$TMP_DIR/Telegram-Gallery.zip"

cleanup() {
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

echo "============================================================"
echo "             Telegram Gallery - macOS Installer"
echo "============================================================"
echo ""

if [ -f "$TARGET_DIR/Start-Mac.command" ]; then
  echo "Found existing installation in: $TARGET_DIR"
  echo "Keeping your data and starting Telegram Gallery..."
  echo ""
  xattr -cr "$TARGET_DIR" 2>/dev/null || true
  exec bash "$TARGET_DIR/Start-Mac.command"
fi

echo "Downloading latest Telegram-Gallery.zip..."
curl -fL --progress-bar --connect-timeout 15 --max-time 180 "$ZIP_URL" -o "$TMP_ZIP"

echo ""
echo "Extracting to $TARGET_DIR..."
mkdir -p "$TMP_DIR/extracted"
unzip -q "$TMP_ZIP" -d "$TMP_DIR/extracted"

# Support ZIPs with a single top-level folder (Telegram-Gallery/)
if [ -d "$TMP_DIR/extracted/Telegram-Gallery" ]; then
  SRC_DIR="$TMP_DIR/extracted/Telegram-Gallery"
else
  SRC_DIR="$TMP_DIR/extracted"
fi

mkdir -p "$TARGET_DIR"
cp -R "$SRC_DIR"/. "$TARGET_DIR"/

# Remove macOS Gatekeeper quarantine so future double-clicks work
xattr -cr "$TARGET_DIR" 2>/dev/null || true

echo "Installed to: $TARGET_DIR"
echo "Starting Telegram Gallery..."
echo ""

exec bash "$TARGET_DIR/Start-Mac.command"
