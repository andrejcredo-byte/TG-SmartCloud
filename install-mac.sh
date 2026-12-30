#!/bin/bash
set -euo pipefail

ZIP_URL="https://github.com/andrejcredo-byte/TG-SmartCloud/releases/latest/download/TG-SmartCloud.zip"
TARGET_DIR="$HOME/TG-SmartCloud"
TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/tgsc_install.XXXXXX")"
TMP_ZIP="$TMP_DIR/TG-SmartCloud.zip"

cleanup() {
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

echo "============================================================"
echo "             TG SmartCloud - macOS Installer"
echo "============================================================"
echo ""

if [ -f "$TARGET_DIR/Start-Mac.command" ]; then
  echo "Found existing installation in: $TARGET_DIR"
  echo "Keeping your data and starting TG SmartCloud..."
  echo ""
  xattr -cr "$TARGET_DIR" 2>/dev/null || true
  exec bash "$TARGET_DIR/Start-Mac.command"
fi

echo "Downloading latest TG-SmartCloud.zip..."
curl -fL --progress-bar --connect-timeout 15 --max-time 180 "$ZIP_URL" -o "$TMP_ZIP"

echo ""
echo "Extracting to $TARGET_DIR..."
mkdir -p "$TMP_DIR/extracted"
unzip -q "$TMP_ZIP" -d "$TMP_DIR/extracted"

# Support ZIPs with a single top-level folder (TG-SmartCloud/)
if [ -d "$TMP_DIR/extracted/TG-SmartCloud" ]; then
  SRC_DIR="$TMP_DIR/extracted/TG-SmartCloud"
else
  SRC_DIR="$TMP_DIR/extracted"
fi

mkdir -p "$TARGET_DIR"
cp -R "$SRC_DIR"/. "$TARGET_DIR"/

# Remove macOS Gatekeeper quarantine so future double-clicks work
xattr -cr "$TARGET_DIR" 2>/dev/null || true

echo "Installed to: $TARGET_DIR"
echo "Starting TG SmartCloud..."
echo ""

exec bash "$TARGET_DIR/Start-Mac.command"
