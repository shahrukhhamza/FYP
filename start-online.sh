#!/usr/bin/env bash
# One command: start CamGuard on this computer AND give it a free public https link (Cloudflare quick tunnel).
# No account, no card, no cost. The link works while this computer and this window stay on.
set -e
cd "$(dirname "$0")"
OS=$(uname -s); ARCH=$(uname -m)
case "$OS-$ARCH" in
  Linux-x86_64) F=cloudflared-linux-amd64;;
  Linux-aarch64|Linux-arm64) F=cloudflared-linux-arm64;;
  Darwin-arm64) F=cloudflared-darwin-arm64.tgz;;
  Darwin-x86_64) F=cloudflared-darwin-amd64.tgz;;
  *) echo "Unsupported system $OS-$ARCH. Run ./run-local.sh instead."; exit 1;;
esac
mkdir -p .tools
if [ ! -x .tools/cloudflared ]; then
  echo "Downloading the tunnel tool (once)..."
  if [[ "$F" == *.tgz ]]; then curl -fsSL "https://github.com/cloudflare/cloudflared/releases/latest/download/$F" | tar -xz -C .tools cloudflared
  else curl -fsSL -o .tools/cloudflared "https://github.com/cloudflare/cloudflared/releases/latest/download/$F"; fi
  chmod +x .tools/cloudflared
fi
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
pip install -q -r requirements.txt
[ -f .env ] && set -a && . ./.env && set +a
python app.py > camguard.log 2>&1 &
APP=$!
trap 'kill $APP 2>/dev/null' EXIT
echo "Starting CamGuard (the first start loads the AI models, give it up to a minute)..."
for i in $(seq 1 90); do curl -s -m 2 -o /dev/null http://127.0.0.1:8000/api/me && break; sleep 1; done
echo
echo "================ Your public link appears below as https://....trycloudflare.com ================"
.tools/cloudflared tunnel --no-autoupdate --url http://127.0.0.1:8000
