# Running CamGuard: free options

**How the pieces fit.** The app is one Python server (screens, login, live video, AI models, alerts). Supabase is only the database it can use. The server must run somewhere that stays on: your laptop, or a free Oracle Cloud server.

| Where | Cost | Needs internet | Best for |
|---|---|---|---|
| Laptop, local files | Free | No | The defence day (cannot be broken by venue Wi-Fi) |
| Laptop + free tunnel | Free | Yes | Letting someone remote open it for a while |
| Oracle Cloud Always Free server | Free (card needed for identity check) | Yes | "It's live" 24/7, later with your own domain |

## 1. Laptop (offline, safest for the demo)
- Mac or Linux: `./run-local.sh`. Windows: double-click `run-local.bat`. Needs Python 3.10 to 3.12.
- On a new computer run the speed check once before a demo: `./run-local.sh check`, or `run-local.bat check` on Windows. It picks the models that fit that computer.
- Open http://localhost:8000. On a phone on the same Wi-Fi or hotspot, open `http://<laptop IP>:8000`. Allow Python through the firewall if asked.
- First screen creates the administrator. Keep the laptop plugged in and stop it sleeping.
- Everything is saved in the `data/` folder. To use Supabase instead, copy `.env.example` to `.env` and fill `DATABASE_URL`.

### Free public link from the laptop (no account, no card)
Double-click `start-online.bat` (Windows) or run `./start-online.sh` (Mac/Linux). It downloads Cloudflare's tunnel tool once, starts the app, and prints a public `https://....trycloudflare.com` link you can open from any phone or send to the panel. The link changes each time you start it and works only while this window and the computer stay on. A permanent address on your own domain needs a free Cloudflare account and a named tunnel (later).

## 2. Oracle Cloud Always Free server (24/7, free)
Oracle's free tier includes an Ampere A1 machine (up to 4 CPUs and 24 GB RAM). It needs a card for identity checks and is sometimes out of stock; try another time of day if creation fails. You choose your region once and cannot change it later.

1. Create an account at oracle.com/cloud/free. Pick a large region.
2. Compute, Instances, Create instance: image **Ubuntu 22.04**, shape **VM.Standard.A1.Flex** with 4 OCPU and 24 GB, add your SSH key, and keep the public IP.
3. Networking, your VCN, Security List: add Ingress rules for TCP **80** and **443** from `0.0.0.0/0`.
4. Connect: `ssh ubuntu@<public IP>`. Then open the same ports inside the machine and install Docker:
   ```
   sudo iptables -I INPUT -p tcp --dport 80 -j ACCEPT
   sudo iptables -I INPUT -p tcp --dport 443 -j ACCEPT
   sudo apt-get update && sudo apt-get install -y docker.io docker-compose-v2 git
   sudo usermod -aG docker $USER && newgrp docker
   ```
5. Get the app and its settings:
   ```
   git clone https://github.com/shahrukhhamza/FYP && cd FYP
   cp .env.example .env && nano .env
   ```
   Fill `DATABASE_URL` (Supabase, Project Settings, Database, Connection string, Session pooler), `SECRET_KEY` (any long random text), and `DOMAIN`. Until you own a domain, use your IP with dashes plus `.sslip.io`, for example `129-146-1-2.sslip.io`.
6. Start: `docker compose up -d --build`. The first build takes 10 to 20 minutes. Then open `https://<your DOMAIN>`.
7. Your own domain later: add an **A record** from the domain (or a subdomain) to the server's public IP, set `DOMAIN` in `.env` to it, and run `docker compose up -d`. https renews itself.
8. Update later: `git pull && docker compose up -d --build`.

## Supabase
You do not create tables. On first start the app creates `kv`, `users` and `vault` and turns on row level security for them. Photos and clip frames are kept in the `/data` volume.

## Things to know
- **Cameras must be reachable from the server.** A cloud server cannot see an `rtsp://192.168...` camera on your local network. For demos, upload recorded clips or use the laptop webcam locally.
- **Never put the Supabase password, `SECRET_KEY` or the `.env` file in the repo or in chat.** `.env` is already ignored by git.
- SMS, phone calls and the police step are simulated. Alerts in the CamGuard app are real.
- The ARM server and Docker build were not run by the author of these files. If the first build fails, send the log (without passwords) and it will be fixed.
