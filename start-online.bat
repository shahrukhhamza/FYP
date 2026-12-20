@echo off
REM One double-click: start CamGuard AND get a free public https link (Cloudflare quick tunnel). No account, no card, no cost.
cd /d %~dp0
if not exist .tools mkdir .tools
if not exist .tools\cloudflared.exe (
  echo Downloading the tunnel tool, once...
  powershell -NoProfile -Command "Invoke-WebRequest -Uri https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe -OutFile .tools\cloudflared.exe"
)
if not exist .venv python -m venv .venv
call .venv\Scripts\activate
pip install -q -r requirements.txt
start "CamGuard app" /min cmd /c "python app.py > camguard.log 2>&1"
echo Starting CamGuard, the first start loads the AI models, wait about a minute...
timeout /t 45 /nobreak >nul
echo.
echo ===== Your public link appears below as https://....trycloudflare.com =====
.tools\cloudflared.exe tunnel --no-autoupdate --url http://127.0.0.1:8000
echo.
echo Closing the app...
taskkill /fi "WINDOWTITLE eq CamGuard app*" /f >nul 2>&1
