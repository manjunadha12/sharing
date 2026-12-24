# Cloud Deployment Guide

## 1. Backend Deployment (Render or Railway)

### Option A: Render (Blueprint)
1. Push this repository to GitHub (ensure `.env` and `dist/*.exe` are NOT committed).
2. In Render Dashboard, click **New → Blueprint** and select your repo.
3. Render automatically reads `render.yaml` to provision:
   - `remote-coding-teaching-studio-api` (Docker FastAPI service)
   - `teaching-studio-db` (Managed PostgreSQL)
4. Set the remaining environment variables:
   - `CORS_ORIGINS=https://your-site.vercel.app`
   - `TURN_URLS=turn:turn.yourdomain.com:3478?transport=udp,turns:turn.yourdomain.com:5349?transport=tcp`
   - `TURN_SHARED_SECRET=<same-secret-as-coturn>`
5. Verify health check: `https://<your-api-url>/health`.

### Option B: Railway
1. Connect your GitHub repo on Railway (`railway.json` uses `backend/Dockerfile`).
2. Add a PostgreSQL database plugin.
3. Set `APP_ENV=production`, `SECRET_KEY`, `DATABASE_URL`, `CORS_ORIGINS`, and TURN variables.

## 2. TURN Server Setup (Coturn or Managed Provider)

Direct peer-to-peer WebRTC works on most networks, **but a TURN relay is required for restrictive NATs/firewalls and mobile hotspots**.

- **Managed option (easiest):** Sign up for Metered TURN, Cloudflare Calls TURN, or Twilio Network Traversal, then set `TURN_URLS`, `TURN_USERNAME`, and `TURN_CREDENTIAL`.
- **Self-hosted Coturn:** Use `coturn/turnserver.conf.example` on a VPS with a public IP, TLS cert (Let's Encrypt), and open ports `3478/udp`, `3478/tcp`, `5349/tcp`, and `49152-49200/udp`. Set the identical `static-auth-secret` as `TURN_SHARED_SECRET` on FastAPI so credentials expire every hour automatically.

## 3. Website Deployment (Vercel or Netlify)

- **Vercel:** Import the repo, set **Root Directory** to `website`. `vercel.json` handles build & SPA rewrites.
- **Netlify:** Set **Base Directory** to `website`. `netlify.toml` handles build & SPA redirects.

## 4. Connecting Desktop Apps to Your Cloud Backend

Open **Settings** in `TeacherStudio.exe` and `StudentStudio.exe`, paste your deployed HTTPS backend URL (e.g., `https://api.yourdomain.com`), click **Save Settings**, and test with **Test Server Connection**.
