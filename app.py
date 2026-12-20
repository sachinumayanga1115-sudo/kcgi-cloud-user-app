"""
app.py
Containerized Flask + SQLite User Service Web App (Lecture 11: Deployment).
Features:
- SQLite permanent storage (no sidecar container required)
- Standard stdout cloud logging configurable via LOG_LEVEL env var (Slides 15-17, 20)
- Production-safe defaults (debug=False, binds 0.0.0.0:$PORT)
- Interactive web dashboard + REST endpoints (/health, /api/users)
"""

import os
import sys
import socket
import sqlite3
import logging
from datetime import datetime, timezone
from flask import Flask, request, jsonify, render_template_string

# ==============================================================================
# CLOUD LOGGING CONFIGURATION (Logs to stdout for Azure Monitor / Docker logs)
# ==============================================================================
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    stream=sys.stdout,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.getenv("SQLITE_DB_PATH", os.path.join(BASE_DIR, "cloud_users.db"))

app = Flask(__name__)
app.logger.info("Initializing Cloud User Service (LOG_LEVEL=%s)", LOG_LEVEL)


# ==============================================================================
# SQLITE DATABASE LAYER
# ==============================================================================
def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        full_name TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'user',
        created_at TEXT NOT NULL
    )
    """)
    conn.commit()

    cur.execute("SELECT COUNT(*) AS cnt FROM users")
    if cur.fetchone()["cnt"] == 0:
        now = datetime.now(timezone.utc).isoformat()
        seed = [
            ("admin", "System Administrator", "admin", now),
            ("manager_jane", "Jane Doe", "manager", now),
            ("sachin_j", "Sachin Umayanga Jayasinghe", "user", now),
        ]
        cur.executemany(
            "INSERT INTO users (username, full_name, role, created_at) VALUES (?, ?, ?, ?)",
            seed,
        )
        conn.commit()
        app.logger.info("Seeded %d initial users into SQLite (%s)", len(seed), DB_PATH)
    conn.close()


init_db()


# ==============================================================================
# REQUEST LOGGING & CENTRALIZED ERROR HANDLERS (Slide 16)
# ==============================================================================
@app.before_request
def log_request():
    # Log request metadata only — never log secrets, passwords, or full bodies (Slide 17 & 20)
    app.logger.info(
        "Request: method=%s path=%s remote=%s",
        request.method,
        request.path,
        request.headers.get("X-Forwarded-For", request.remote_addr),
    )


@app.errorhandler(404)
def not_found(err):
    app.logger.warning("404 Not Found: %s", request.path)
    return jsonify({"error": "Not found", "path": request.path, "status": 404}), 404


# ==============================================================================
# API ENDPOINTS
# ==============================================================================
@app.route("/health", methods=["GET"])
def health_check():
    """Health probe endpoint for Docker and Azure App Service."""
    return jsonify({
        "status": "UP",
        "service": "KCGI Cloud User Service",
        "database": "SQLite",
        "hostname": socket.gethostname(),
        "log_level": LOG_LEVEL,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }), 200


@app.route("/api/users", methods=["GET"])
def list_users():
    conn = get_db()
    rows = conn.execute(
        "SELECT id, username, full_name, role, created_at FROM users ORDER BY id ASC"
    ).fetchall()
    conn.close()
    return jsonify({"status": "success", "count": len(rows), "users": [dict(r) for r in rows]}), 200


@app.route("/api/users", methods=["POST"])
def create_user():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip().lower()
    full_name = (data.get("full_name") or "").strip()
    role = (data.get("role") or "user").strip().lower()

    if not username or not full_name:
        return jsonify({"error": "Fields 'username' and 'full_name' are required."}), 400
    if role not in ("admin", "manager", "user"):
        return jsonify({"error": "Role must be one of: admin, manager, user"}), 400

    now = datetime.now(timezone.utc).isoformat()
    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO users (username, full_name, role, created_at) VALUES (?, ?, ?, ?)",
            (username, full_name, role, now),
        )
        conn.commit()
        uid = cur.lastrowid
        app.logger.info("Registered new user id=%s role=%s", uid, role)
        return jsonify({
            "status": "created",
            "user": {"id": uid, "username": username, "full_name": full_name, "role": role, "created_at": now},
        }), 201
    except sqlite3.IntegrityError:
        return jsonify({"error": f"Username '{username}' already exists."}), 409
    finally:
        conn.close()


@app.route("/api/users/<int:user_id>", methods=["DELETE"])
def delete_user(user_id: int):
    conn = get_db()
    cur = conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    conn.commit()
    deleted = cur.rowcount > 0
    conn.close()
    if not deleted:
        return jsonify({"error": f"User id={user_id} not found."}), 404
    app.logger.info("Deleted user id=%s", user_id)
    return jsonify({"status": "deleted", "deleted_id": user_id}), 200


# ==============================================================================
# WEB FRONTEND DASHBOARD
# ==============================================================================
HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Cloud User Service — Azure & Docker Deployment</title>
<style>
  :root { --bg:#0b1120; --card:#111827; --border:#1f2937; --accent:#38bdf8; --green:#10b981; --text:#f8fafc; --muted:#94a3b8; }
  * { box-sizing:border-box; margin:0; padding:0; }
  body { font-family:system-ui,-apple-system,sans-serif; background:var(--bg); color:var(--text); padding:24px; line-height:1.5; }
  .wrap { max-width:1050px; margin:0 auto; }
  .hero { background:linear-gradient(135deg,#0f172a,#1d4ed8); padding:22px 26px; border-radius:12px; margin-bottom:20px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; }
  .pill { background:rgba(16,185,129,.2); border:1px solid var(--green); color:#6ee7b7; padding:4px 12px; border-radius:999px; font-size:12px; font-weight:700; }
  .grid { display:grid; grid-template-columns:1fr 1.3fr; gap:18px; }
  @media(max-width:800px){ .grid{ grid-template-columns:1fr; } }
  .card { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:20px; }
  h2 { font-size:16px; color:var(--accent); margin-bottom:12px; }
  .meta { font-size:13px; color:var(--muted); margin-bottom:8px; }
  .meta strong { color:#fff; }
  label { display:block; font-size:12px; color:var(--muted); margin:8px 0 4px; }
  input, select { width:100%; background:#020617; border:1px solid #334155; color:#fff; padding:8px 10px; border-radius:6px; font-size:13px; }
  button { background:#2563eb; color:#fff; border:none; padding:9px 14px; border-radius:6px; font-weight:600; cursor:pointer; margin-top:12px; font-size:13px; }
  button.del { background:#dc2626; padding:4px 9px; margin:0; font-size:11.5px; }
  table { width:100%; border-collapse:collapse; font-size:13px; }
  th, td { border-bottom:1px solid #1f2937; padding:9px 6px; text-align:left; }
  th { color:var(--muted); font-size:12px; text-transform:uppercase; }
  .role { padding:2px 8px; border-radius:4px; font-size:11px; font-weight:700; text-transform:uppercase; background:rgba(56,189,248,.15); color:#7dd3fc; }
  #msg { margin-top:10px; font-size:12.5px; color:#6ee7b7; }
</style>
</head>
<body>
<div class="wrap">
  <div class="hero">
    <div>
      <h1 style="font-size:20px;">🐳 KCGI Cloud User Service (Docker + Azure)</h1>
      <p style="font-size:13px;color:#cbd5e1;">Web Services Development (126N5216) • Lecture 11 Deployment App • Student: Sachin Umayanga Jayasinghe</p>
    </div>
    <span class="pill">● CONTAINER RUNNING ({{ scheme|upper }})</span>
  </div>

  <div class="grid">
    <div class="card">
      <h2>1. Container &amp; Runtime Info</h2>
      <p class="meta">Container Hostname: <strong>{{ hostname }}</strong></p>
      <p class="meta">Database Engine: <strong>SQLite (Single-Container)</strong></p>
      <p class="meta">Configured Log Level: <strong>{{ log_level }} (stdout)</strong></p>
      <p class="meta">Health Endpoint: <a href="/health" target="_blank" style="color:var(--accent);"><code>GET /health</code></a></p>

      <h2 style="margin-top:20px;">2. Register New User (SQLite)</h2>
      <label>Username</label>
      <input id="uname" placeholder="e.g. azure_tester">
      <label>Full Name</label>
      <input id="fname" placeholder="e.g. Azure Cloud Tester">
      <label>Role</label>
      <select id="urole">
        <option value="user">user</option>
        <option value="manager">manager</option>
        <option value="admin">admin</option>
      </select>
      <button onclick="addUser()">Add User to SQLite →</button>
      <div id="msg"></div>
    </div>

    <div class="card">
      <h2>3. Registered Users Directory (Live SQLite Query)</h2>
      <table>
        <thead><tr><th>ID</th><th>Username</th><th>Full Name</th><th>Role</th><th>Action</th></tr></thead>
        <tbody id="tbody"></tbody>
      </table>
    </div>
  </div>
</div>

<script>
async function loadUsers() {
  const res = await fetch('/api/users');
  const data = await res.json();
  const tb = document.getElementById('tbody');
  tb.innerHTML = data.users.map(u => `
    <tr>
      <td>${u.id}</td>
      <td><code>${u.username}</code></td>
      <td>${u.full_name}</td>
      <td><span class="role">${u.role}</span></td>
      <td><button class="del" onclick="delUser(${u.id})">Delete</button></td>
    </tr>
  `).join('');
}
async function addUser() {
  const username = document.getElementById('uname').value.trim();
  const full_name = document.getElementById('fname').value.trim();
  const role = document.getElementById('urole').value;
  const res = await fetch('/api/users', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({username, full_name, role})
  });
  const data = await res.json();
  const msg = document.getElementById('msg');
  if (res.ok) {
    msg.style.color = '#6ee7b7';
    msg.textContent = 'Added user: ' + data.user.username;
    document.getElementById('uname').value = '';
    document.getElementById('fname').value = '';
    loadUsers();
  } else {
    msg.style.color = '#fda4af';
    msg.textContent = 'Error: ' + (data.error || res.statusText);
  }
}
async function delUser(id) {
  await fetch('/api/users/' + id, {method: 'DELETE'});
  loadUsers();
}
loadUsers();
</script>
</body>
</html>"""


@app.route("/", methods=["GET"])
def index():
    scheme = request.headers.get("X-Forwarded-Proto", request.scheme)
    return render_template_string(
        HTML_TEMPLATE,
        hostname=socket.gethostname(),
        log_level=LOG_LEVEL,
        scheme=scheme,
    )


if __name__ == "__main__":
    port = int(os.getenv("PORT", "2025"))
    debug_mode = os.getenv("FLASK_DEBUG", "false").lower() in ("true", "1", "yes")
    app.logger.info("Starting Flask Cloud User Service on 0.0.0.0:%d (debug=%s)", port, debug_mode)
    app.run(host="0.0.0.0", port=port, debug=debug_mode)
