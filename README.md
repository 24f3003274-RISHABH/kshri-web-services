# ▲ KShri Web Services (KWS)

A self-hosted, Vercel-like static and React/Vite web hosting platform running on Docker Compose. Deploy sites via GitHub URL or ZIP upload, monitor live traffic and container health, enforce user quotas, and expose everything globally over HTTPS with Cloudflare Tunnels.

---

## Features

- **Multi-Tenant Subdomain Hosting** — Nginx dynamically routes `<subdomain>.localhost:8090` (or `*.<your-domain>`) to each project directory.
- **GitHub Auto-Deploy & Build Pipeline** — Clone any public repository with `git clone --depth 1`. If a `package.json` is detected, KWS automatically runs `npm install && npm run build` and serves `dist/`, `build/`, `out/`, `public/`, or root `index.html`.
- **ZIP Upload Deployments** — Upload static HTML/CSS/JS or pre-built Vite/React archives (up to 50 MB).
- **User Accounts & Tiered Quotas** — SQLite-backed authentication (salted SHA-256 + HttpOnly session cookies) with **Free** (`3 sites / 50 MB BW`) and **Pro** (`10 sites / 500 MB BW`) plans.
- **Live Metering & Auto-Pause** — Parses Nginx JSON access logs in real time to calculate **Requests**, **Bandwidth (MB)**, and **Estimated Bill (₹)** per site, automatically pausing sites that exceed their plan's bandwidth cap.
- **Observability Stack** — Integrated **cAdvisor** (container metrics) and **Uptime Kuma** (uptime/health monitoring).
- **Global HTTPS** — Routed through **Cloudflare Zero Trust Tunnels** (`cloudflared` systemd service).

---

## Architecture

| Service | Container | Port | Purpose |
| :--- | :--- | :--- | :--- |
| **Nginx** | `kws_nginx` | `8090` | Multi-tenant static server & JSON access logging |
| **FastAPI** | `kws_api` | `8000` | Dashboard, auth, GitHub/ZIP deploys, metering & quotas |
| **cAdvisor** | `kws_cadvisor` | `8085` | Live container CPU/memory/network metrics |
| **Uptime Kuma** | `kws_uptime_kuma` | `3001` | Service health & uptime monitoring |

---

## Quick Start

### 1. Clone the repository
```bash
git clone https://github.com/24f3003274-RISHABH/kshri-web-services.git
cd kshri-web-services
```

### 2. Start the stack
```bash
mkdir -p data logs sites uptime-data
docker compose up -d --build
```

### 3. Access locally
- **KWS Dashboard:** `http://localhost:8000`
- **Deployed Sites:** `http://<subdomain>.localhost:8090`
- **cAdvisor Metrics:** `http://localhost:8085`
- **Uptime Kuma:** `http://localhost:3001`

---

## Global HTTPS with Cloudflare Tunnel

1. Create a tunnel in **Cloudflare Zero Trust → Networks → Tunnels**.
2. Install the `cloudflared` service on your host using the provided Linux token command:
```bash
sudo cloudflared service install <YOUR_TUNNEL_TOKEN>
```
3. Add two **Public Hostnames** (using plain `http://` for local origins):
   - `kws.<your-domain>` → `http://localhost:8000`
   - `*.<your-domain>` → `http://localhost:8090`

---

## Project Structure

```text
.
├── api/
│   ├── Dockerfile        # Python 3.12 + Git + Node.js/npm
│   ├── main.py           # FastAPI app (auth, deploys, metering, plans)
│   └── requirements.txt
├── nginx/
│   └── nginx.conf        # Wildcard subdomain routing & JSON logging
├── docker-compose.yml
└── .gitignore            # Excludes .env, data/, logs/, sites/, uptime-data/
```

---

## Tech Stack

- **Backend:** Python, FastAPI, SQLite, Uvicorn
- **Web Server / Proxy:** Nginx (Alpine)
- **Builds:** Git, Node.js, npm
- **Monitoring:** cAdvisor, Uptime Kuma
- **Infrastructure:** Docker Compose, Cloudflare Tunnels, Ubuntu Linux

