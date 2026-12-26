@echo off
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

cd /d "%~dp0"

echo ============================================================
echo                  TG SmartCloud - Windows
echo ============================================================
echo.

if not exist "inbox" mkdir "inbox"
if not exist "uploaded" mkdir "uploaded"
if not exist "heavy_files" mkdir "heavy_files"
if not exist "data\thumbs" mkdir "data\thumbs"
if not exist "data\video_cache" mkdir "data\video_cache"
if not exist "data\old_databases" mkdir "data\old_databases"

echo "%CD%" | findstr /I "Downloads Загрузки OneDrive YandexDisk iCloud Dropbox" >nul
if not errorlevel 1 (
    echo [WARNING] TG SmartCloud was launched from Downloads or a cloud-synced folder!
    echo Move the TG-SmartCloud folder to a permanent location ^(e.g. C:\TG-SmartCloud^)
    echo and keep it safe - it stores your database and preview cache ^(~2-4 GB per ~150 GB archive^).
    echo.
)

REM 1. Find real Python 3.10+ (fallback 3.9): py launcher -> where python -> LocalAppData / Program Files / C:\Python3*
set "PYTHON_CMD="
set "PYTHON_FALLBACK="

py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 (
    set "PYTHON_CMD=py -3"
    goto :found_python
)
py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>&1
if not errorlevel 1 if not defined PYTHON_FALLBACK set "PYTHON_FALLBACK=py -3"

for /f "delims=" %%P in ('where python 2^>nul') do (
    echo "%%P" | findstr /I "WindowsApps" >nul
    if errorlevel 1 (
        "%%P" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
        if not errorlevel 1 (
            set "PYTHON_CMD="%%P""
            goto :found_python
        )
        "%%P" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>&1
        if not errorlevel 1 if not defined PYTHON_FALLBACK set "PYTHON_FALLBACK="%%P""
    )
)

for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
    if exist "%%D\python.exe" (
        "%%D\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
        if not errorlevel 1 (
            set "PYTHON_CMD="%%D\python.exe""
            goto :found_python
        )
        "%%D\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>&1
        if not errorlevel 1 if not defined PYTHON_FALLBACK set "PYTHON_FALLBACK="%%D\python.exe""
    )
)

for /d %%D in ("%ProgramFiles%\Python3*") do (
    if exist "%%D\python.exe" (
        "%%D\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
        if not errorlevel 1 (
            set "PYTHON_CMD="%%D\python.exe""
            goto :found_python
        )
        "%%D\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>&1
        if not errorlevel 1 if not defined PYTHON_FALLBACK set "PYTHON_FALLBACK="%%D\python.exe""
    )
)

for /d %%D in ("C:\Python3*") do (
    if exist "%%D\python.exe" (
        "%%D\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
        if not errorlevel 1 (
            set "PYTHON_CMD="%%D\python.exe""
            goto :found_python
        )
        "%%D\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>&1
        if not errorlevel 1 if not defined PYTHON_FALLBACK set "PYTHON_FALLBACK="%%D\python.exe""
    )
)

if defined PYTHON_FALLBACK (
    set "PYTHON_CMD=%PYTHON_FALLBACK%"
    goto :found_python
)

echo [ERROR] Python 3.10+ was not found on this computer!
echo.
echo Download official Python 3.12-3.14 from:
echo   https://www.python.org/downloads/windows/
echo.
echo IMPORTANT: Check "Add python.exe to PATH" at the bottom of the installer!
echo After installing, run Start-Windows.bat again.
echo.
pause
exit /b 1

:found_python
REM Warn if folder path contains Cyrillic/non-ASCII characters
%PYTHON_CMD% -c "import os, sys; p=os.getcwd(); sys.exit(0 if p.isascii() else 1)" >nul 2>&1
if errorlevel 1 (
    echo [WARNING] The folder path contains non-ASCII characters:
    echo   "%CD%"
    echo Moving the folder to C:\TG-SmartCloud is recommended for best stability.
    echo.
)

REM 2. Read PORT from data\config.json (default 8765) without cmd /c quote-stripping
set "PORT=8765"
%PYTHON_CMD% -c "import json, pathlib; p=pathlib.Path('data/config.json'); print(int(json.loads(p.read_text(encoding='utf-8')).get('port', 8765)) if p.exists() else 8765)" > "data\.launcher_port.tmp" 2>nul
if exist "data\.launcher_port.tmp" (
    for /f "usebackq delims=" %%P in ("data\.launcher_port.tmp") do set "PORT=%%P"
    del /q "data\.launcher_port.tmp" >nul 2>&1
)

REM 3. Check if TG SmartCloud is already running via lightweight /api/ping (bypassing VPN/proxy!)
set "ALREADY_RUNNING=0"
where curl.exe >nul 2>&1
if not errorlevel 1 (
    curl.exe --noproxy "*" -sf --max-time 2 "http://127.0.0.1:%PORT%/api/ping" 2>nul | findstr /C:"TG SmartCloud" >nul
    if not errorlevel 1 set "ALREADY_RUNNING=1"
) else (
    %PYTHON_CMD% -c "import urllib.request; op=urllib.request.build_opener(urllib.request.ProxyHandler({})); data=op.open('http://127.0.0.1:%PORT%/api/ping', timeout=2).read().decode('utf-8','ignore'); raise SystemExit(0 if 'TG SmartCloud' in data else 1)" >nul 2>&1
    if not errorlevel 1 set "ALREADY_RUNNING=1"
)

if "%ALREADY_RUNNING%"=="1" (
    echo TG SmartCloud is already running on port %PORT%! Opening browser...
    start "" "http://127.0.0.1:%PORT%"
    exit /b 0
)

REM Check if port is occupied by another program
%PYTHON_CMD% -c "import socket; s=socket.socket(); s.settimeout(0.5); r=s.connect_ex(('127.0.0.1', %PORT%)); s.close(); raise SystemExit(0 if r==0 else 1)" >nul 2>&1
if not errorlevel 1 (
    if not exist "data\config.json" (
        %PYTHON_CMD% -c "import json, pathlib; pathlib.Path('data/config.json').write_text(json.dumps({'port': %PORT%}, indent=2) + '\n', encoding='utf-8')" >nul 2>&1
    )
    echo [ERROR] Port %PORT% is already in use by another app!
    echo.
    echo How to fix:
    echo   1. Close the app using port %PORT%, OR
    echo   2. Open data\config.json and change "port": %PORT% to "port": 8766
    echo.
    pause
    exit /b 1
)

REM 4. Create or self-heal .venv (NEVER call activate.bat / pip.exe / uvicorn.exe!)
set "VENV_OK=0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m pip --version >nul 2>&1
    if not errorlevel 1 set "VENV_OK=1"
)
if "%VENV_OK%"=="0" (
    if exist ".venv" (
        echo [WARNING] Broken .venv environment detected - recreating...
        rmdir /s /q ".venv" >nul 2>&1
    )
    echo Creating Python virtual environment ^(.venv^)...
    %PYTHON_CMD% -m venv ".venv"
    if errorlevel 1 (
        echo [ERROR] Failed to create Python virtual environment .venv.
        pause
        exit /b 1
    )
)

REM 5. Check .venv\.req_stamp and key imports
set "NEED_INSTALL=0"
".venv\Scripts\python.exe" -c "import hashlib, pathlib, sys; h=hashlib.sha256(pathlib.Path('requirements.txt').read_bytes()).hexdigest(); st=pathlib.Path('.venv/.req_stamp'); sys.exit(0 if st.exists() and st.read_text(encoding='utf-8').strip()==h else 1)" >nul 2>&1
if errorlevel 1 set "NEED_INSTALL=1"

if "%NEED_INSTALL%"=="0" (
    ".venv\Scripts\python.exe" -c "import fastapi, uvicorn, httpx, socksio, certifi, PIL, qrcode, imageio_ffmpeg" >nul 2>&1
    if errorlevel 1 set "NEED_INSTALL=1"
)

if "%NEED_INSTALL%"=="1" (
    echo First launch: installing Python packages ^(1-2 minutes^), please keep this window open...
    echo.
    ".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet >nul 2>&1
    ".venv\Scripts\python.exe" -m pip install --prefer-binary -r requirements.txt
    if errorlevel 1 (
        echo.
        echo [ERROR] Failed to install Python packages.
        echo Check your internet / VPN connection and try again.
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -c "import hashlib, pathlib; h=hashlib.sha256(pathlib.Path('requirements.txt').read_bytes()).hexdigest(); pathlib.Path('.venv/.req_stamp').write_text(h, encoding='utf-8')"
    echo.
    echo Packages installed!
    echo.
)

REM 6. Detect real Wi-Fi LAN IP using backend.config (without cmd /c quote-stripping)
set "LAN_IP=127.0.0.1"
".venv\Scripts\python.exe" -c "from backend.config import get_local_ip; print(get_local_ip())" > "data\.launcher_ip.tmp" 2>nul
if exist "data\.launcher_ip.tmp" (
    for /f "usebackq delims=" %%I in ("data\.launcher_ip.tmp") do set "LAN_IP=%%I"
    del /q "data\.launcher_ip.tmp" >nul 2>&1
)

echo This computer:         http://127.0.0.1:%PORT%
echo Phone ^(Wi-Fi^):         http://%LAN_IP%:%PORT%
echo.
echo Tip: in the gallery, click "Upload" -^> "Choose folder" ^(originals stay untouched^).
echo.
echo If Windows Firewall asks for access, allow Private networks.
echo.
echo ============================================================
echo   IMPORTANT: Keep this window open while using the gallery
echo   ^(just minimize it^). Press Ctrl+C to stop.
echo ============================================================
echo.

REM Wait until /api/ping responds before opening browser (avoids ERR_CONNECTION_REFUSED)
start "" /b ".venv\Scripts\python.exe" -c "import time, urllib.request, webbrowser; op=urllib.request.build_opener(urllib.request.ProxyHandler({})); url='http://127.0.0.1:%PORT%'; exec('for _ in range(50):\n try:\n  op.open(url+\"/api/ping\", timeout=1).read()\n  webbrowser.open(url)\n  break\n except Exception:\n  time.sleep(0.3)')"

".venv\Scripts\python.exe" -m uvicorn backend.server:app --host 0.0.0.0 --port %PORT%
if errorlevel 1 (
    echo.
    echo Server exited with an error.
    pause
)
