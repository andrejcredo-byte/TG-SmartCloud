#!/bin/bash
set -euo pipefail

cd "$(dirname "$0")"
PROJECT_DIR="$(pwd)"

# Remove macOS Gatekeeper quarantine from the whole folder so future double-clicks work
xattr -cr "$PROJECT_DIR" 2>/dev/null || true

pause_and_exit() {
  local code="${1:-1}"
  echo ""
  read -r -n 1 -s -p "Press any key to close this window..." || true
  echo ""
  exit "$code"
}

on_error() {
  local line="$1"
  echo ""
  echo "============================================================"
  echo "  ERROR starting TG SmartCloud (line ${line})"
  echo "============================================================"
  echo "If the problem persists, check your internet/VPN and Python 3.10-3.14 from python.org."
  pause_and_exit 1
}
trap 'on_error $LINENO' ERR

clear 2>/dev/null || true
echo "============================================================"
echo "                  TG SmartCloud - macOS"
echo "============================================================"
echo ""

mkdir -p inbox uploaded heavy_files data/thumbs data/video_cache data/old_databases

case "$PROJECT_DIR" in
  */Downloads*|*/Загрузки*|*"Mobile Documents"*|*iCloud*|*OneDrive*|*YandexDisk*|*Yandex.Disk*|*Dropbox*)
    echo "[WARNING] TG SmartCloud was launched from Downloads or a cloud-synced folder!"
    echo "          Move the TG-SmartCloud folder to a permanent location (e.g. ~/TG-SmartCloud)"
    echo "          and keep it safe — it stores your database and preview cache (~2-4 GB per ~150 GB archive)."
    echo ""
    ;;
esac

# 1. Search for real Python 3.10+ (fallback 3.9) by absolute paths (Finder double-click omits Homebrew/python.org from PATH)
PYTHON_BIN=""
CANDIDATES=(
  "/Library/Frameworks/Python.framework/Versions/3.13/bin/python3"
  "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3"
  "/Library/Frameworks/Python.framework/Versions/3.14/bin/python3"
  "/Library/Frameworks/Python.framework/Versions/3.11/bin/python3"
  "/Library/Frameworks/Python.framework/Versions/3.10/bin/python3"
  "/opt/homebrew/bin/python3.13"
  "/opt/homebrew/bin/python3.12"
  "/opt/homebrew/bin/python3.14"
  "/opt/homebrew/bin/python3.11"
  "/opt/homebrew/bin/python3.10"
  "/opt/homebrew/bin/python3"
  "/usr/local/bin/python3.13"
  "/usr/local/bin/python3.12"
  "/usr/local/bin/python3.14"
  "/usr/local/bin/python3.11"
  "/usr/local/bin/python3.10"
  "/usr/local/bin/python3"
)

check_python_ver() {
  local bin="$1"
  local min_minor="${2:-10}"
  [ -x "$bin" ] || return 1
  "$bin" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, ${min_minor}) else 1)" >/dev/null 2>&1
}

# Prefer Python 3.10+ (full pillow-heif support)
for cand in "${CANDIDATES[@]}"; do
  if check_python_ver "$cand" 10; then
    PYTHON_BIN="$cand"
    break
  fi
done

if [ -z "$PYTHON_BIN" ]; then
  PATH_PY="$(command -v python3 2>/dev/null || true)"
  if [ -n "$PATH_PY" ] && [ "$PATH_PY" != "/usr/bin/python3" ] && check_python_ver "$PATH_PY" 10; then
    PYTHON_BIN="$PATH_PY"
  fi
fi

# 1.5. If no system Python 3.10+, reuse .venv Python if healthy, otherwise auto-install Python 3.12 via uv (no Xcode, no sudo!)
UV_BIN=""
find_uv() {
  local cand
  for cand in "$(command -v uv 2>/dev/null || true)" "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do
    if [ -n "$cand" ] && [ -x "$cand" ]; then
      echo "$cand"
      return 0
    fi
  done
  return 1
}

if [ -z "$PYTHON_BIN" ] && [ -x ".venv/bin/python" ] && check_python_ver ".venv/bin/python" 10 && ".venv/bin/python" -m pip --version >/dev/null 2>&1; then
  PYTHON_BIN="${PROJECT_DIR}/.venv/bin/python"
fi

if [ -z "$PYTHON_BIN" ]; then
  echo "Python 3.10+ not found — setting up Python 3.12 automatically (no password or Xcode needed)..."
  echo ""
  UV_BIN="$(find_uv || true)"
  if [ -z "$UV_BIN" ]; then
    echo "Downloading helper tool (uv)..."
    TMP_UV_SCRIPT="$(mktemp "${TMPDIR:-/tmp}/tgsc_uv_install.XXXXXX")"
    if curl -fL --progress-bar --connect-timeout 15 --max-time 90 https://astral.sh/uv/install.sh -o "$TMP_UV_SCRIPT"; then
      if env UV_NO_MODIFY_PATH=1 sh "$TMP_UV_SCRIPT"; then
        UV_BIN="$(find_uv || true)"
      fi
    else
      echo "Could not download uv installer (network timeout or blocked)."
    fi
    rm -f "$TMP_UV_SCRIPT"
  fi
  if [ -n "$UV_BIN" ]; then
    echo "Downloading portable Python 3.12 and preparing .venv..."
    "$UV_BIN" venv --python 3.12 --seed --allow-existing .venv
    if [ -x ".venv/bin/python" ] && check_python_ver ".venv/bin/python" 10; then
      PYTHON_BIN="${PROJECT_DIR}/.venv/bin/python"
      echo "Python 3.12 is ready!"
      echo ""
    fi
  fi
fi

# Fallback to Python 3.9 (including Xcode CLT /usr/bin/python3 if already installed — never triggers popup!)
if [ -z "$PYTHON_BIN" ]; then
  if check_python_ver "/Library/Frameworks/Python.framework/Versions/3.9/bin/python3" 9; then
    PYTHON_BIN="/Library/Frameworks/Python.framework/Versions/3.9/bin/python3"
  elif [ -n "${PATH_PY:-}" ] && [ "$PATH_PY" != "/usr/bin/python3" ] && check_python_ver "$PATH_PY" 9; then
    PYTHON_BIN="$PATH_PY"
  elif xcode-select -p >/dev/null 2>&1 && check_python_ver "/usr/bin/python3" 9; then
    PYTHON_BIN="/usr/bin/python3"
  fi
fi

if [ -z "$PYTHON_BIN" ]; then
  echo "Could not set up Python automatically (check your internet/VPN connection)."
  echo ""
  echo "Manual fallback: install Python 3.12–3.14 from:"
  echo "  https://www.python.org/downloads/macos/"
  echo ""
  echo "After installing, run Start-Mac.command again."
  pause_and_exit 1
fi

# 2. Read PORT from data/config.json (default 8765)
PORT="$("$PYTHON_BIN" -c '
import json, pathlib
p = pathlib.Path("data/config.json")
port = 8765
if p.exists():
    try:
        port = int(json.loads(p.read_text(encoding="utf-8")).get("port", 8765))
    except Exception:
        pass
print(port)
' 2>/dev/null || echo 8765)"

# 3. Check if TG SmartCloud is already running via lightweight /api/ping (bypassing VPN/proxy!)
PING_JSON="$(curl --noproxy "*" -sf --max-time 2 "http://127.0.0.1:${PORT}/api/ping" 2>/dev/null || true)"
if echo "$PING_JSON" | grep -q '"TG SmartCloud"'; then
  echo "TG SmartCloud is already running on port ${PORT}! Opening browser..."
  open "http://localhost:${PORT}"
  exit 0
fi

# Check if port is occupied by another program
if "$PYTHON_BIN" -c "import socket, sys; s=socket.socket(); s.settimeout(0.5); r=s.connect_ex(('127.0.0.1', int(sys.argv[1]))); s.close(); raise SystemExit(0 if r==0 else 1)" "$PORT" 2>/dev/null; then
  if [ ! -f "data/config.json" ]; then
    printf '{\n  "port": %s\n}\n' "$PORT" > data/config.json
  fi
  echo "Port ${PORT} is already in use by another app!"
  echo ""
  echo "How to fix:"
  echo "  1. Close the app using port ${PORT}, OR"
  echo "  2. Open data/config.json and change \"port\": ${PORT} to \"port\": 8766"
  pause_and_exit 1
fi

# 4. Create or self-heal .venv (handles broken symlinks after Python upgrades or interrupted setup)
VENV_OK=0
if [ -x ".venv/bin/python" ] && ".venv/bin/python" -m pip --version >/dev/null 2>&1; then
  VENV_OK=1
fi

if [ "$VENV_OK" -eq 0 ]; then
  if [ -e ".venv" ] || [ -L ".venv" ]; then
    echo "Broken .venv environment detected — recreating..."
    rm -rf .venv
  fi
  echo "Creating Python virtual environment (.venv)..."
  "$PYTHON_BIN" -m venv .venv
fi

VENV_PY="${PROJECT_DIR}/.venv/bin/python"

# 5. Install / verify dependencies using .venv/.req_stamp
REQ_HASH="$(shasum -a 256 requirements.txt | awk '{print $1}')"
STAMP_FILE=".venv/.req_stamp"
NEED_INSTALL=0

if [ ! -f "$STAMP_FILE" ] || [ "$(cat "$STAMP_FILE" 2>/dev/null || true)" != "$REQ_HASH" ]; then
  NEED_INSTALL=1
elif ! "$VENV_PY" -c "import fastapi, uvicorn, httpx, socksio, certifi, PIL, qrcode, imageio_ffmpeg" >/dev/null 2>&1; then
  NEED_INSTALL=1
fi

if [ "$NEED_INSTALL" -eq 1 ]; then
  echo "First launch: installing Python packages (1-2 minutes), please keep this window open..."
  echo ""
  "$VENV_PY" -m pip install --upgrade pip --quiet 2>/dev/null || true
  "$VENV_PY" -m pip install --prefer-binary -r requirements.txt
  printf "%s\n" "$REQ_HASH" > "$STAMP_FILE"
  echo ""
  echo "Packages installed!"
  echo ""
fi

# 6. Detect real Wi-Fi LAN IP (filtering VPN / 169.254.x.x APIPA)
LAN_IP="$("$VENV_PY" -c 'from backend.config import get_local_ip; print(get_local_ip())' 2>/dev/null || true)"
if [ -z "$LAN_IP" ]; then
  for iface in en0 en1 en2 en3 en4 en5 en6; do
    CAND_IP="$(ipconfig getifaddr "$iface" 2>/dev/null || true)"
    case "$CAND_IP" in
      ""|127.*|169.254.*|198.18.*|198.19.*) continue ;;
      *) LAN_IP="$CAND_IP"; break ;;
    esac
  done
fi
[ -n "$LAN_IP" ] || LAN_IP="127.0.0.1"

echo "This computer:         http://localhost:${PORT}"
echo "Phone (Wi-Fi):         http://${LAN_IP}:${PORT}"
echo ""
echo "Tip: in the gallery, click \"Upload\" -> \"Choose folder\" (originals stay untouched)."
echo ""
echo "============================================================"
echo "  IMPORTANT: Keep this window open while using the gallery"
echo "  (just minimize it). Press Ctrl+C to stop."
echo "============================================================"
echo "Your Mac will stay awake while this window is open."
echo ""

(
  for _ in $(seq 1 40); do
    if curl --noproxy "*" -sf --max-time 1 "http://127.0.0.1:${PORT}/api/ping" >/dev/null 2>&1; then
      open "http://localhost:${PORT}"
      break
    fi
    sleep 0.3
  done
) &

caffeinate -i "$VENV_PY" -m uvicorn backend.server:app --host 0.0.0.0 --port "$PORT"
