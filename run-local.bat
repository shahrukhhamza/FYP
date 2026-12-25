@echo off
REM Start CamGuard on this computer (Windows). Works offline: without DATABASE_URL everything is kept in the data folder.
cd /d %~dp0
if not exist .venv python -m venv .venv
call .venv\Scripts\activate
pip install -q -r requirements.txt
if /i "%~1"=="check" (
  python tools\speed_check.py
  pause
  exit /b
)
echo.
echo CamGuard is starting. Open http://localhost:8000
echo On a phone on the same Wi-Fi open http://YOUR-PC-IP:8000  (find it with: ipconfig)
python app.py
