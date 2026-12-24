import hashlib
import json
import re
import secrets
import shutil
import sqlite3
import subprocess
import zipfile
from collections import defaultdict
from pathlib import Path
from fastapi import FastAPI, File, Form, Request, UploadFile, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

SITES_DIR = Path("/sites")
LOG_FILE = Path("/logs/kws_access.log")
DB_PATH = Path("/data/kws.db")
SITES_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

MAX_ZIP_BYTES = 50 * 1024 * 1024  # 50 MB
RATE_PER_GB_BANDWIDTH = 5.0
RATE_PER_MB_STORAGE = 0.10

PLANS = {
    "free": {"max_sites": 3, "max_bw_mb": 50.0, "label": "Free"},
    "pro": {"max_sites": 10, "max_bw_mb": 500.0, "label": "Pro"},
}

app = FastAPI(title="KShri Web Services (KWS)")

def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                session_token TEXT,
                plan TEXT DEFAULT 'free'
            )
        """)
        try:
            conn.execute("ALTER TABLE users ADD COLUMN plan TEXT DEFAULT 'free'")
        except sqlite3.OperationalError:
            pass
        conn.execute("""
            CREATE TABLE IF NOT EXISTS sites (
                subdomain TEXT PRIMARY KEY,
                owner_id INTEGER NOT NULL,
                source TEXT DEFAULT 'zip',
                paused INTEGER DEFAULT 0,
                FOREIGN KEY (owner_id) REFERENCES users(id)
            )
        """)
        try:
            conn.execute("ALTER TABLE sites ADD COLUMN paused INTEGER DEFAULT 0")
        except sqlite3.OperationalError:
            pass

init_db()

def hash_pw(password: str) -> str:
    salt = secrets.token_hex(8)
    digest = hashlib.sha256(f"{salt}:{password}".encode()).hexdigest()
    return f"{salt}${digest}"

def verify_pw(password: str, stored: str) -> bool:
    try:
        salt, digest = stored.split("$", 1)
        return hashlib.sha256(f"{salt}:{password}".encode()).hexdigest() == digest
    except ValueError:
        return False

def get_current_user(request: Request):
    token = request.cookies.get("kws_session")
    if not token:
        return None
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute("SELECT id, email, plan FROM users WHERE session_token = ?", (token,)).fetchone()
    if not row:
        return None
    plan = row[2] if row[2] in PLANS else "free"
    return {"id": row[0], "email": row[1], "plan": plan}

def dir_size_mb(path: Path) -> float:
    if not path.exists():
        return 0.0
    total = sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    return round(total / (1024 * 1024), 2)

def get_usage_stats():
    stats = defaultdict(lambda: {"requests": 0, "bytes": 0})
    if not LOG_FILE.exists():
        return stats
    try:
        with LOG_FILE.open("r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                    host = entry.get("host", "").split(":")[0]
                    subdomain = host.split(".")[0].lower()
                    if subdomain:
                        stats[subdomain]["requests"] += 1
                        stats[subdomain]["bytes"] += int(entry.get("bytes", 0))
                except (json.JSONDecodeError, ValueError):
                    continue
    except OSError:
        pass
    return stats

def pause_site_dir(subdomain: str):
    site_dir = SITES_DIR / subdomain
    paused_dir = SITES_DIR / f".paused_{subdomain}"
    if site_dir.exists() and not paused_dir.exists():
        site_dir.rename(paused_dir)

def resume_site_dir(subdomain: str):
    site_dir = SITES_DIR / subdomain
    paused_dir = SITES_DIR / f".paused_{subdomain}"
    if paused_dir.exists() and not site_dir.exists():
        paused_dir.rename(site_dir)

@app.get("/login", response_class=HTMLResponse)
def login_page(msg: str = ""):
    alert = f'<div class="mb-4 text-xs text-red-400 bg-red-950/50 border border-red-900 rounded-lg px-3 py-2">{msg}</div>' if msg else ""
    return f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Sign in — KShri Web Services</title>
        <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-black text-zinc-100 min-h-screen flex items-center justify-center p-6 font-sans">
        <div class="w-full max-w-sm border border-zinc-800 bg-zinc-950 rounded-xl p-6">
            <div class="flex items-center gap-2.5 mb-6">
                <div class="w-7 h-7 bg-white text-black font-bold flex items-center justify-center rounded-md text-sm">▲</div>
                <span class="font-semibold">KShri Web Services</span>
            </div>
            {alert}
            <form action="/auth/login" method="post" class="space-y-3 mb-5">
                <input type="email" name="email" required placeholder="you@example.com" class="w-full bg-black border border-zinc-800 rounded-lg px-3 py-2 text-sm">
                <input type="password" name="password" required placeholder="Password" class="w-full bg-black border border-zinc-800 rounded-lg px-3 py-2 text-sm">
                <button type="submit" class="w-full bg-white text-black font-semibold text-sm py-2 rounded-lg hover:bg-zinc-200 transition">Sign In</button>
            </form>
            <div class="border-t border-zinc-800 pt-4">
                <p class="text-xs text-zinc-500 mb-2">New to KWS? Create a free account (3 sites, 50 MB BW):</p>
                <form action="/auth/register" method="post" class="space-y-2">
                    <input type="email" name="email" required placeholder="new@example.com" class="w-full bg-black border border-zinc-800 rounded-lg px-3 py-1.5 text-sm">
                    <input type="password" name="password" required minlength="6" placeholder="Min 6 chars" class="w-full bg-black border border-zinc-800 rounded-lg px-3 py-1.5 text-sm">
                    <button type="submit" class="w-full bg-zinc-800 text-white text-xs font-medium py-2 rounded-lg hover:bg-zinc-700 transition">Create Free Account</button>
                </form>
            </div>
        </div>
    </body>
    </html>
    """

@app.post("/auth/register")
def register(email: str = Form(...), password: str = Form(...)):
    email = email.strip().lower()
    token = secrets.token_urlsafe(24)
    try:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute("INSERT INTO users (email, password_hash, session_token, plan) VALUES (?, ?, ?, 'free')", (email, hash_pw(password), token))
    except sqlite3.IntegrityError:
        return RedirectResponse(url="/login?msg=Email+already+exists", status_code=303)
    resp = RedirectResponse(url="/", status_code=303)
    resp.set_cookie("kws_session", token, httponly=True, samesite="lax")
    return resp

@app.post("/auth/login")
def login(email: str = Form(...), password: str = Form(...)):
    email = email.strip().lower()
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute("SELECT id, password_hash FROM users WHERE email = ?", (email,)).fetchone()
        if not row or not verify_pw(password, row[1]):
            return RedirectResponse(url="/login?msg=Invalid+credentials", status_code=303)
        token = secrets.token_urlsafe(24)
        conn.execute("UPDATE users SET session_token = ? WHERE id = ?", (token, row[0]))
    resp = RedirectResponse(url="/", status_code=303)
    resp.set_cookie("kws_session", token, httponly=True, samesite="lax")
    return resp

@app.post("/auth/logout")
def logout():
    resp = RedirectResponse(url="/login", status_code=303)
    resp.delete_cookie("kws_session")
    return resp

@app.post("/plan/switch")
def switch_plan(request: Request, plan: str = Form(...)):
    user = get_current_user(request)
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    if plan not in PLANS:
        raise HTTPException(status_code=400, detail="Invalid plan.")
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("UPDATE users SET plan = ? WHERE id = ?", (plan, user["id"]))
        if plan == "pro":
            rows = conn.execute("SELECT subdomain FROM sites WHERE owner_id = ? AND paused = 1", (user["id"],)).fetchall()
            for (sub,) in rows:
                resume_site_dir(sub)
            conn.execute("UPDATE sites SET paused = 0 WHERE owner_id = ?", (user["id"],))
    return RedirectResponse(url="/", status_code=303)

@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    user = get_current_user(request)
    if not user:
        return RedirectResponse(url="/login", status_code=303)

    plan_cfg = PLANS[user["plan"]]
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute("SELECT subdomain, source, paused FROM sites WHERE owner_id = ? ORDER BY subdomain", (user["id"],)).fetchall()

    usage = get_usage_stats()
    cards_html = ""
    total_mb = 0.0
    total_reqs = 0
    total_bw_bytes = 0

    for sub, src, paused in rows:
        site_path = SITES_DIR / (f".paused_{sub}" if paused else sub)
        size = dir_size_mb(site_path)
        u = usage.get(sub, {"requests": 0, "bytes": 0})
        bw_mb = round(u["bytes"] / (1024 * 1024), 3)

        # Auto-pause if bandwidth exceeds plan cap
        if bw_mb > plan_cfg["max_bw_mb"] and not paused:
            pause_site_dir(sub)
            with sqlite3.connect(DB_PATH) as conn:
                conn.execute("UPDATE sites SET paused = 1 WHERE subdomain = ?", (sub,))
            paused = 1

        est_cost = round((bw_mb / 1024) * RATE_PER_GB_BANDWIDTH + (size * RATE_PER_MB_STORAGE), 4)
        url = f"http://{sub}.localhost:8090"

        total_mb += size
        total_reqs += u["requests"]
        total_bw_bytes += u["bytes"]

        dot_class = "bg-amber-400" if paused else "bg-emerald-400"
        status_badge = '<span class="text-[10px] px-1.5 py-0.5 rounded bg-amber-950 text-amber-300 border border-amber-800">PAUSED</span>' if paused else ""

        cards_html += f"""
        <div class="border border-zinc-800 bg-zinc-950/70 rounded-xl p-5 hover:border-zinc-600 transition flex flex-col justify-between">
            <div>
                <div class="flex items-center justify-between mb-2">
                    <div class="flex items-center gap-2">
                        <span class="w-2.5 h-2.5 rounded-full {dot_class}"></span>
                        <h3 class="font-semibold text-zinc-100">{sub}</h3>
                        {status_badge}
                    </div>
                    <span class="text-xs px-2 py-0.5 rounded-full bg-zinc-900 border border-zinc-800 text-zinc-400">{src} • {size} MB</span>
                </div>
                <a href="{url}" target="_blank" class="text-sm text-zinc-400 hover:text-white transition break-all">{sub}.localhost:8090 ↗</a>
                <div class="grid grid-cols-3 gap-2 mt-4 pt-3 border-t border-zinc-900 text-center">
                    <div class="bg-black/60 rounded-lg py-2 px-1"><div class="text-xs text-zinc-500">Requests</div><div class="text-sm font-semibold">{u["requests"]}</div></div>
                    <div class="bg-black/60 rounded-lg py-2 px-1"><div class="text-xs text-zinc-500">Bandwidth</div><div class="text-sm font-semibold">{bw_mb} MB</div></div>
                    <div class="bg-black/60 rounded-lg py-2 px-1"><div class="text-xs text-zinc-500">Est. Bill</div><div class="text-sm font-semibold text-emerald-400">₹{est_cost}</div></div>
                </div>
            </div>
            <div class="flex items-center justify-between mt-4 pt-3 border-t border-zinc-900">
                <a href="{url}" target="_blank" class="text-xs font-medium text-white bg-zinc-800 hover:bg-zinc-700 px-3 py-1.5 rounded-md transition">Visit Site</a>
                <form action="/delete/{sub}" method="post" onsubmit="return confirm('Delete {sub}?');">
                    <button type="submit" class="text-xs text-red-400 hover:text-red-300 px-2 py-1.5 transition">Delete</button>
                </form>
            </div>
        </div>
        """

    if not cards_html:
        cards_html = '<div class="col-span-full border border-dashed border-zinc-800 rounded-xl p-10 text-center text-zinc-500">No sites yet. Deploy from GitHub (static or React/Vite) or upload a ZIP above.</div>'

    total_bw_mb = round(total_bw_bytes / (1024 * 1024), 3)
    next_plan = "pro" if user["plan"] == "free" else "free"
    plan_btn_text = "Upgrade to Pro (Demo)" if user["plan"] == "free" else "Switch to Free"

    return f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>KWS — KShri Web Services</title>
        <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-black text-zinc-100 min-h-screen font-sans antialiased">
        <nav class="border-b border-zinc-800 bg-black/80 backdrop-blur sticky top-0 z-10">
            <div class="max-w-6xl mx-auto px-6 h-16 flex items-center justify-between">
                <div class="flex items-center gap-3">
                    <div class="w-7 h-7 bg-white text-black font-bold flex items-center justify-center rounded-md text-sm">▲</div>
                    <span class="font-semibold tracking-tight">KShri Web Services</span>
                    <span class="text-xs px-2 py-0.5 rounded-full bg-zinc-900 border border-zinc-800 text-zinc-300">{plan_cfg["label"]} • {len(rows)}/{plan_cfg["max_sites"]} Sites</span>
                </div>
                <div class="flex items-center gap-3 text-xs text-zinc-400">
                    <span>Req: <strong class="text-white">{total_reqs}</strong></span>
                    <span>BW: <strong class="text-white">{total_bw_mb}/{plan_cfg["max_bw_mb"]} MB</strong></span>
                    <form action="/plan/switch" method="post">
                        <input type="hidden" name="plan" value="{next_plan}">
                        <button type="submit" class="bg-emerald-500/10 text-emerald-400 border border-emerald-800 px-2.5 py-1 rounded hover:bg-emerald-500/20 transition">{plan_btn_text}</button>
                    </form>
                    <form action="/auth/logout" method="post"><button type="submit" class="text-zinc-300 hover:text-white border border-zinc-800 px-2.5 py-1 rounded">Logout</button></form>
                </div>
            </div>
        </nav>

        <main class="max-w-6xl mx-auto px-6 py-8 space-y-8">
            <div class="grid grid-cols-1 md:grid-cols-2 gap-6">
                <section class="border border-zinc-800 bg-zinc-950 rounded-xl p-6">
                    <h2 class="text-base font-semibold mb-1">Deploy from GitHub</h2>
                    <p class="text-xs text-zinc-400 mb-4">Static HTML or <strong>React/Vite</strong> repo (auto-runs <code>npm run build</code> if <code>package.json</code> exists).</p>
                    <form action="/deploy/github" method="post" class="space-y-3">
                        <input type="text" name="subdomain" pattern="[a-z0-9-]+" required placeholder="Subdomain (e.g. portfolio)" class="w-full bg-black border border-zinc-800 rounded-lg px-3 py-2 text-sm">
                        <input type="url" name="repo_url" required placeholder="https://github.com/user/repo.git" class="w-full bg-black border border-zinc-800 rounded-lg px-3 py-2 text-sm">
                        <button type="submit" class="w-full bg-white text-black font-semibold text-sm py-2 rounded-lg hover:bg-zinc-200 transition">Clone, Build & Deploy</button>
                    </form>
                </section>

                <section class="border border-zinc-800 bg-zinc-950 rounded-xl p-6">
                    <h2 class="text-base font-semibold mb-1">Deploy from ZIP</h2>
                    <p class="text-xs text-zinc-400 mb-4">HTML/CSS/JS or Vite/React <code>dist</code> (max 50 MB).</p>
                    <form action="/deploy" method="post" enctype="multipart/form-data" class="space-y-3">
                        <input type="text" name="subdomain" pattern="[a-z0-9-]+" required placeholder="Subdomain (e.g. my-site)" class="w-full bg-black border border-zinc-800 rounded-lg px-3 py-2 text-sm">
                        <input type="file" name="file" accept=".zip" required class="w-full bg-black border border-zinc-800 rounded-lg px-3 py-1.5 text-sm text-zinc-300">
                        <button type="submit" class="w-full bg-zinc-800 text-white font-semibold text-sm py-2 rounded-lg hover:bg-zinc-700 transition">Upload & Deploy</button>
                    </form>
                </section>
            </div>

            <section>
                <h2 class="text-lg font-semibold mb-4">Your Projects & Live Metering</h2>
                <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">{cards_html}</div>
            </section>
        </main>
    </body>
    </html>
    """

def check_quota(user: dict, subdomain: str):
    max_sites = PLANS[user["plan"]]["max_sites"]
    with sqlite3.connect(DB_PATH) as conn:
        existing = conn.execute("SELECT owner_id FROM sites WHERE subdomain = ?", (subdomain,)).fetchone()
        if existing and existing[0] != user["id"]:
            raise HTTPException(status_code=403, detail="Subdomain already taken by another user.")
        if not existing:
            count = conn.execute("SELECT COUNT(*) FROM sites WHERE owner_id = ?", (user["id"],)).fetchone()[0]
            if count >= max_sites:
                raise HTTPException(status_code=403, detail=f"Plan limit reached ({max_sites} sites). Upgrade to Pro or delete a site.")

@app.post("/deploy/github")
def deploy_github(request: Request, subdomain: str = Form(...), repo_url: str = Form(...)):
    user = get_current_user(request)
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    subdomain = subdomain.strip().lower()
    if not re.fullmatch(r"[a-z0-9-]+", subdomain):
        raise HTTPException(status_code=400, detail="Invalid subdomain.")
    check_quota(user, subdomain)

    tmp_dir = SITES_DIR / f".build_{subdomain}"
    target_dir = SITES_DIR / subdomain
    paused_dir = SITES_DIR / f".paused_{subdomain}"
    for d in (tmp_dir, target_dir, paused_dir):
        if d.exists():
            shutil.rmtree(d)

    res = subprocess.run(["git", "clone", "--depth", "1", repo_url.strip(), str(tmp_dir)], capture_output=True, text=True, timeout=60)
    if res.returncode != 0:
        raise HTTPException(status_code=400, detail=f"Git clone failed: {res.stderr[:200]}")

    source_label = "github"
    if (tmp_dir / "package.json").exists():
        source_label = "vite/react"
        inst = subprocess.run(["npm", "install", "--no-audit", "--no-fund"], cwd=str(tmp_dir), capture_output=True, text=True, timeout=180)
        if inst.returncode != 0:
            shutil.rmtree(tmp_dir)
            raise HTTPException(status_code=400, detail=f"npm install failed: {inst.stderr[:200]}")
        bld = subprocess.run(["npm", "run", "build"], cwd=str(tmp_dir), capture_output=True, text=True, timeout=180)
        if bld.returncode != 0:
            shutil.rmtree(tmp_dir)
            raise HTTPException(status_code=400, detail=f"npm run build failed: {bld.stderr[:200]}")

        out_dir = None
        for candidate in ("dist", "build", "out", "public"):
            c = tmp_dir / candidate
            if c.exists() and (c / "index.html").exists():
                out_dir = c
                break
        if out_dir:
            shutil.move(str(out_dir), str(target_dir))
            shutil.rmtree(tmp_dir)
        elif (tmp_dir / "index.html").exists():
            # Plain static repo with a package.json (e.g., Tailwind/tools)
            if (tmp_dir / "node_modules").exists():
                shutil.rmtree(tmp_dir / "node_modules")
            tmp_dir.rename(target_dir)
        else:
            shutil.rmtree(tmp_dir)
            raise HTTPException(status_code=400, detail="Build succeeded, but no index.html found in dist/, build/, out/, public/, or root.")
    else:
        tmp_dir.rename(target_dir)

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("INSERT OR REPLACE INTO sites (subdomain, owner_id, source, paused) VALUES (?, ?, ?, 0)", (subdomain, user["id"], source_label))
    return RedirectResponse(url="/", status_code=303)

@app.post("/deploy")
async def deploy_site(request: Request, subdomain: str = Form(...), file: UploadFile = File(...)):
    user = get_current_user(request)
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    subdomain = subdomain.strip().lower()
    if not re.fullmatch(r"[a-z0-9-]+", subdomain):
        raise HTTPException(status_code=400, detail="Invalid subdomain.")
    check_quota(user, subdomain)

    data = await file.read()
    if len(data) > MAX_ZIP_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds 50 MB limit.")

    target_dir = SITES_DIR / subdomain
    paused_dir = SITES_DIR / f".paused_{subdomain}"
    for d in (target_dir, paused_dir):
        if d.exists():
            shutil.rmtree(d)
    target_dir.mkdir(parents=True, exist_ok=True)

    zip_path = target_dir / "upload.zip"
    zip_path.write_bytes(data)
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(target_dir)
    except zipfile.BadZipFile:
        shutil.rmtree(target_dir)
        raise HTTPException(status_code=400, detail="Invalid ZIP file.")
    finally:
        if zip_path.exists():
            zip_path.unlink()

    items = list(target_dir.iterdir())
    if len(items) == 1 and items[0].is_dir() and not (target_dir / "index.html").exists():
        nested = items[0]
        for child in nested.iterdir():
            shutil.move(str(child), str(target_dir / child.name))
        nested.rmdir()

    if not (target_dir / "index.html").exists():
        raise HTTPException(status_code=400, detail="ZIP must contain index.html.")

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("INSERT OR REPLACE INTO sites (subdomain, owner_id, source, paused) VALUES (?, ?, 'zip', 0)", (subdomain, user["id"]))
    return RedirectResponse(url="/", status_code=303)

@app.post("/delete/{subdomain}")
def delete_site(request: Request, subdomain: str):
    user = get_current_user(request)
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute("SELECT owner_id FROM sites WHERE subdomain = ?", (subdomain,)).fetchone()
        if row and row[0] == user["id"]:
            conn.execute("DELETE FROM sites WHERE subdomain = ?", (subdomain,))
            for d in (SITES_DIR / subdomain, SITES_DIR / f".paused_{subdomain}"):
                if d.exists() and d.is_dir():
                    shutil.rmtree(d)
    return RedirectResponse(url="/", status_code=303)
