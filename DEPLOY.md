# Putting CamGuard online

## What runs where
- **The app** (this repo, a Python server that also runs the AI models) runs on a host that can run Docker: Render, Railway, Fly.io, or any VPS.
- **Supabase** stores the data: accounts, incidents, cases, guards, playbooks, settings and the evidence log (a Postgres database). Supabase cannot run the app itself.
- **Photos and clip frames** are written to `DATA_DIR` (`/data`). Mount a persistent volume there, or they are lost when the host restarts. (They are small; moving them to Supabase Storage is a possible next step.)

## Steps
1. **Supabase:** open your project, Project Settings, Database, Connection string. Copy the *Session pooler* string and put your database password in it. You do not create any tables: the app creates `kv`, `users` and `vault` on first start and turns on row level security for them.
2. **Host:** create a new web service from this GitHub repo using the `Dockerfile`. Set these environment variables in the host's settings (not in the code):
   - `DATABASE_URL` the string from step 1
   - `SECRET_KEY` any long random string
   - `DATA_DIR` `/data`, and attach a volume mounted at `/data`
   - Use at least 2 GB of memory; the AI models need it. Without a GPU, expect a handful of cameras per core.
3. Open the service URL. The first screen creates the administrator. Open `/staff` on guards' phones and `/owner` for the owner.
4. Telegram alerts: Setup, Alert delivery, paste the bot token and chat id.

## Things to know
- **Cameras must be reachable from the host.** A cloud server cannot see an `rtsp://192.168...` camera on your local network. Options: upload recorded clips (good for demos), use a camera with a public RTSP address, or run the app on a machine inside the site and put only the Supabase database in the cloud (the same `DATABASE_URL` works).
- **Use HTTPS.** Hosts above give it by default. The login cookie is not encrypted over plain http.
- **Never share the Supabase service key or database password in chat or in the repo.**
- SMS, phone calls and the police step are simulated. Telegram is real once set up.
