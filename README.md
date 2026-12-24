# ▲ KShri Web Services (KWS)

A self-hosted, Vercel-like cloud hosting platform running on Docker Compose. Deploy static sites, React/Vite apps, and Next.js static exports via GitHub URL or ZIP upload, inspect live traffic with IST runtime logs, manage multi-tenant user quotas on PostgreSQL, and expose everything globally over HTTPS with Cloudflare Tunnels.

---

## Features

- **Multi-Tenant Subdomain Hosting** — Nginx dynamically routes `<subdomain>.spotpicx.me` (or `<subdomain>.localhost:8090`) to each project directory.
- **GitHub Auto-Deploy & Build Pipeline** — Clone any public repository with `git clone --depth 1`. If a `package.json` is detected, KWS automatically runs `npm install && npm run build` and serves `dist/`, `build/`, `out/` (Next.js static export), `public/`, or root `index.html`.
- **ZIP Upload Deployments** — Upload static HTML/CSS/JS or pre-built Vite/React archives (up to 50 MB).
- **PostgreSQL-Backed Auth & Quotas** — Migrated from SQLite to **PostgreSQL 15** for reliable concurrent writes. Supports salted SHA-256 authentication, `HttpOnly` session cookies, and tiered **Free** (`3 sites / 50 MB BW`) and **Pro** (`10 sites / 500 MB BW`) plans.
- **Live Metering (Auto-Refresh)** — Dashboard polls `/api/metrics` every 3 seconds to update **Requests**, **Bandwidth (MB)**, and **Estimated Bill (₹)** in real time, and automatically pauses sites that exceed their plan's bandwidth cap.
- **Project Details & IST Runtime Logs** — Vercel-style `/project/<subdomain>` view with a file explorer, pause/resume toggle, and recent Nginx access logs converted to **IST (UTC+5:30)** with color-coded HTTP status badges.
- **Isolated Full-Stack Deployment Hook (Dokploy API)** — Includes an authenticated `POST /api/dokploy/deploy/{application_id}` integration endpoint to trigger isolated container builds via Dokploy.
- **Observability Stack** — Integrated **cAdvisor** (container CPU/RAM/disk metrics) and **Uptime Kuma** (service uptime monitoring).
- **Global HTTPS** — Routed through **Cloudflare Zero Trust Tunnels** (`cloudflared` systemd service) with proxied `CNAME` records.

---

## Architecture

| Service | Container | Port | Purpose |
| :--- | :--- | :--- | :--- |
| **PostgreSQL** | `kws_postgres` | `5432` (internal) | Persistent multi-tenant DB for users, sessions & sites |
| **FastAPI** | `kws_api` | `8000` | Dashboard, auth, GitHub/ZIP deploys, live metering, IST logs & Dokploy hook |
| **Nginx** | `kws_nginx` | `8090` | Multi-tenant static server & JSON access logging |
| **cAdvisor** | `kws_cadvisor` | `8085` | Live container CPU/memory/network metrics |
| **Uptime Kuma** | `kws_uptime_kuma` | `3001` | Service health & uptime monitoring |

---

## Currently Supported Deployments

- **Plain Static Sites:** HTML, CSS, vanilla JS, images, PDFs, fonts, JSON.
- **Frontend Frameworks:** React / Vite, Next.js (`output: 'export'`), Vue, Svelte, Astro (static mode), Tailwind CSS.
- **Full-Stack Roadmap:** Node.js, Python (FastAPI/Flask/Django), Next.js SSR, and databases are planned via the Dokploy API container runner.

---

## Quick Start

### 1. Clone the repository
```bash
git clone https://github.com/24f3003274-RISHABH/kshri-web-services.git
cd kshri-web-services
```

### 2. Configure environment variables
Create a `.env` file in the project root:
```env
POSTGRES_DB=kws_db
POSTGRES_USER=kws_admin
POSTGRES_PASSWORD=YOUR_STRONG_PASSWORD
DATABASE_URL=postgresql://kws_admin:YOUR_STRONG_PASSWORD@kws-db:5432/kws_db

# Optional: Dokploy API for isolated container builds
DOKPLOY_BASE_URL=http://host.docker.internal:3000/api
DOKPLOY_API_KEY=YOUR_DOKPLOY_API_KEY
```

### 3. Start the stack
```bash
mkdir -p data logs sites uptime-data
docker compose up -d --build
```

### 4. Access locally
- **KWS Dashboard:** `http://localhost:8000`
- **Deployed Sites:** `http://<subdomain>.localhost:8090`
- **cAdvisor Metrics:** `http://localhost:8085`
- **Uptime Kuma:** `http://localhost:3001`

---

## Global HTTPS with Cloudflare Tunnel

1. Create a tunnel in **Cloudflare Zero Trust → Networking → Tunnels**.
2. Install the `cloudflared` service on your host using the provided Linux token command:
```bash
sudo cloudflared service install <YOUR_TUNNEL_TOKEN>
```
3. Add two **Public Hostnames** (using plain `http://` for local origins):
   - `kws.<your-domain>` → `http://localhost:8000`
   - `*.<your-domain>` → `http://localhost:8090`
4. Ensure both proxied `CNAME` records (`kws` and `*`) exist in **DNS → Records** pointing to `<TUNNEL_ID>.cfargotunnel.com`.

---

## Project Structure

```text
.
├── api/
│   ├── Dockerfile        # Python 3.12 + Git + Node.js/npm
│   ├── main.py           # FastAPI app (PostgreSQL adapter, auth, deploys, metering, IST logs, Dokploy hook)
│   └── requirements.txt
├── nginx/
│   └── nginx.conf        # Wildcard subdomain routing & JSON logging
├── docker-compose.yml    # Full 5-service stack (Postgres, FastAPI, Nginx, cAdvisor, Uptime Kuma)
└── .gitignore            # Excludes .env, data/, logs/, sites/, uptime-data/
```

---

## Tech Stack

- **Backend:** Python, FastAPI, Uvicorn, `psycopg2-binary`, `httpx`
- **Database:** PostgreSQL 15 (Alpine)
- **Web Server / Proxy:** Nginx (Alpine)
- **Builds:** Git, Node.js, npm
- **Monitoring:** cAdvisor, Uptime Kuma
- **Infrastructure:** Docker Compose, Cloudflare Tunnels, Ubuntu Linux