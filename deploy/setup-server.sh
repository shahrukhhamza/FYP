#!/usr/bin/env bash
# Sets up CamGuard on a new Ubuntu server, once:
#   curl -fsSL https://raw.githubusercontent.com/shahrukhhamza/FYP/main/deploy/setup-server.sh | sudo bash
# Afterwards the server takes every change pushed to the main branch by itself, within about 5 minutes.
# A different address: put DOMAIN=your.domain before "bash". Open ports 80 and 443 at the hosting company first.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run this with sudo."; exit 1; }
DIR=/opt/camguard; REPO=https://github.com/shahrukhhamza/FYP
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -yq git curl docker.io docker-compose-v2
systemctl enable --now docker
for p in 80 443; do iptables -C INPUT -p tcp --dport $p -j ACCEPT 2>/dev/null || iptables -I INPUT -p tcp --dport $p -j ACCEPT; done
# the AI models need about 4 GB of memory: small servers get some disk as spare memory
if [ "$(awk '/MemTotal/{print $2}' /proc/meminfo)" -lt 6000000 ] && [ ! -f /swapfile ]; then
  fallocate -l 4G /swapfile; chmod 600 /swapfile; mkswap /swapfile; swapon /swapfile; echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
[ -d $DIR/.git ] || git clone --depth 1 --branch main $REPO $DIR
cd $DIR
if [ ! -f .env ]; then
  IP=$(curl -fsS -4 https://ifconfig.me); umask 077
  { echo "DOMAIN=${DOMAIN:-${IP//./-}.sslip.io}"; echo "SECRET_KEY=$(head -c 32 /dev/urandom | base64 | tr -d '/+=')"; } > .env
fi
cat > /usr/local/bin/camguard-update <<'U'
#!/usr/bin/env bash
# Takes the newest version from GitHub. If it does not build, the running version stays.
set -euo pipefail
cd /opt/camguard
git fetch -q --depth 1 origin main
[ "$(git rev-parse FETCH_HEAD)" = "$(cat .deployed 2>/dev/null || true)" ] && exit 0
git reset -q --hard FETCH_HEAD
docker compose up -d --build
git rev-parse HEAD > .deployed
docker image prune -f > /dev/null
U
chmod 755 /usr/local/bin/camguard-update
printf '[Unit]\nDescription=Update CamGuard from GitHub\n[Service]\nType=oneshot\nExecStart=/usr/local/bin/camguard-update\n' > /etc/systemd/system/camguard-update.service
printf '[Unit]\nDescription=Check for a new CamGuard every 5 minutes\n[Timer]\nOnBootSec=2min\nOnUnitInactiveSec=5min\n[Install]\nWantedBy=timers.target\n' > /etc/systemd/system/camguard-update.timer
echo "Building CamGuard. The first time takes 10 to 20 minutes..."
/usr/local/bin/camguard-update
systemctl daemon-reload; systemctl enable --now camguard-update.timer
D=$(sed -n 's/^DOMAIN=//p' .env)
for _ in $(seq 60); do curl -fsS -m 5 "https://$D/api/me" > /dev/null 2>&1 && break; sleep 5; done
curl -fsS -m 10 "https://$D/api/me" > /dev/null && echo "READY: open https://$D now and create the administrator account." || { echo "CamGuard started but https://$D does not answer yet. Check that ports 80 and 443 are open, then see: docker compose -f $DIR/docker-compose.yml logs"; exit 1; }
