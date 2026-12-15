# KKH-25 Deployment Guide

## 1. Windows Bare-Metal Development (`dgpu-core`)
- **Setup**: `setup_all.bat`
- **Start API + Frontend**: `start_all.bat` (FastAPI on `:8000`, Angular 22 + React 19 on `:3000`)
- **LAN / Mobile QR**: Access via `http://<LAN-IP>:3000` (frontend dynamically resolves `http://${window.location.hostname}:8000`).

## 2. Linux / TN SDC Sovereign Production
- **Systemd Service**: `backend/deploy/tn_sdc_systemd.service` (`MemoryMax=400M`, zero Docker).
- **Nginx Reverse Proxy**: `backend/deploy/nginx.conf` (serves `apps/angular-shell/dist/angular-shell/browser` + proxies `/api/` to `127.0.0.1:8000`).
- **Cloud Free Tier**: Render (`render.yaml`) + Neon/Supabase PostgreSQL 16 PostGIS + Cloudflare Pages + Cloudflare R2.
