#!/usr/bin/env bash
# Start CamGuard on this computer. Works offline: without DATABASE_URL everything is kept in the data/ folder.
# ./run-local.sh check   measures this computer and picks the models that fit it.
# Optional: copy .env.example to .env and fill DATABASE_URL to use Supabase instead.
set -e
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
pip install -q -r requirements.txt
[ -f .env ] && set -a && . ./.env && set +a
[ "$1" = check ] && shift && exec python tools/speed_check.py "$@"
echo
echo "CamGuard is starting. On this computer open http://localhost:8000"
echo "On a phone on the same Wi-Fi open http://$( (hostname -I 2>/dev/null || ipconfig getifaddr en0 2>/dev/null) | awk '{print $1}'):8000"
python app.py
