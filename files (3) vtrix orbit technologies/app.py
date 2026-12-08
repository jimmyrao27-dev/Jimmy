"""VtrixOrbit Technologies - website backend (Flask + SQLite).

Run (dev):   python app.py
Run (prod):  gunicorn -w 2 -b 0.0.0.0:8000 app:app
"""
import csv
import hmac
import io
import logging
import os
import re
import smtplib
import sqlite3
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from email.message import EmailMessage

from flask import Flask, Response, abort, jsonify, render_template, request

app = Flask(vtrixorbittechnologies)
if os.getenv("BEHIND_PROXY") == "1":  # set when behind nginx / a load balancer
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("vtrixorbit")

DB_PATH = os.getenv("DB_PATH", os.path.join(app.instance_path, "vtrixorbit.db"))
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")

# ---------------------------------------------------------------- site content
COMPANY = {
    "name": "VtrixOrbit Technologies",
    "tagline": "Your Trusted ERP Consulting Partner",
    "steps": ["CONSULT", "IMPLEMENT", "INTEGRATE", "OPTIMIZE"],
    "slogan": "Free your business from manual work through smart automation.",
    "phone": "+91 8140633796",
    "email": "info.vtrixorbittechnologies@gmail.com",
    "reach": "India",
    "partner": "Aasaan ERP",
}

SERVICES = [
    {"title": "ERP Consulting", "icon": "01",
     "items": ["Business Process Analysis", "ERP Strategy & Planning", "ERP Selection & Roadmap", "Digital Transformation"]},
    {"title": "ERP Implementation", "icon": "02",
     "items": ["End-to-End Deployment", "System Configuration", "Data Migration", "User Acceptance Testing", "Go-Live Support"]},
    {"title": "ERP Customization", "icon": "03",
     "items": ["Custom Modules", "Workflow Automation", "Business-Specific Enhancements", "Custom Reports & Dashboards"]},
    {"title": "Integration & Support", "icon": "04",
     "items": ["CRM, Accounting, HRMS & APIs", "End-user Training", "Maintenance & Optimization", "AMC System"]},
]
INDUSTRIES = ["Manufacturing", "Trading & Distribution", "Retail", "Healthcare", "Education",
              "Construction", "Logistics & Supply", "Professional Services", "SMEs"]
PROCESS = ["Business Requirement Analysis", "Solution Design", "ERP Implementation",
           "Customization & Integration", "Testing & Quality Assurance", "User Training",
           "Go-Live Support", "Ongoing Maintenance & Optimization"]
WHY = ["Experienced ERP consultants", "Tailor-made business solutions", "Cost-effective implementation",
       "Fast deployment methodology", "Reliable technical support", "Client-focused approach",
       "Scalable, future-ready solutions", "Commitment to quality and excellence"]
CATEGORIES = ["ERP Implementation", "AMC System", "Maintenance", "Data Migration", "Software Analysis", "Aasaan ERP", "Other"]

# --------------------------------------------------------------------- storage
def db():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS enquiries(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            name TEXT NOT NULL, company TEXT, email TEXT NOT NULL, phone TEXT NOT NULL,
            category TEXT, message TEXT NOT NULL, ip TEXT)""")


init_db()

# ------------------------------------------------------------------ rate limit
_hits = defaultdict(deque)
_lock = threading.Lock()
LIMIT, WINDOW = 5, 3600  # 5 enquiries per IP per hour


def rate_limited(ip):
    now = time.time()
    with _lock:
        q = _hits[ip]
        while q and now - q[0] > WINDOW:
            q.popleft()
        if len(q) >= LIMIT:
            return True
        q.append(now)
        return False

# ------------------------------------------------------------------ validation
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def validate(d):
    errs = {}
    name = (d.get("name") or "").strip()
    company = (d.get("company") or "").strip()
    email = (d.get("email") or "").strip()
    phone = (d.get("phone") or "").strip()
    cat = (d.get("category") or "").strip()
    msg = (d.get("message") or "").strip()
    if not 2 <= len(name) <= 80: errs["name"] = "Please enter your name."
    if len(company) > 120: errs["company"] = "Company name is too long."
    if not EMAIL_RE.match(email) or len(email) > 120: errs["email"] = "Please enter a valid email ID."
    digits = re.sub(r"\D", "", phone)
    if not re.fullmatch(r"[+()\-\s\d]{7,20}", phone) or not 7 <= len(digits) <= 15:
        errs["phone"] = "Please enter a valid phone number."
    if cat and cat not in CATEGORIES: errs["category"] = "Please choose a listed category."
    if not 10 <= len(msg) <= 2000: errs["message"] = "Message must be 10 to 2000 characters."
    return errs, dict(name=name, company=company, email=email, phone=phone, category=cat, message=msg)

# ----------------------------------------------------------------------- email
def send_mail(row):
    host, user, pwd = os.getenv("SMTP_HOST"), os.getenv("SMTP_USER"), os.getenv("SMTP_PASS")
    to = os.getenv("MAIL_TO", COMPANY["email"])
    if not (host and user and pwd):
        return  # email is optional; enquiries are always saved in the database
    m = EmailMessage()
    m["Subject"] = f"New website enquiry from {row['name']}"
    m["From"], m["To"], m["Reply-To"] = user, to, row["email"]
    m.set_content("\n".join(f"{k.title()}: {row[k] or '-'}" for k in
                            ("name", "company", "email", "phone", "category", "message")))
    try:
        with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=15) as s:
            s.starttls()
            s.login(user, pwd)
            s.send_message(m)
    except Exception:
        log.exception("Could not send enquiry email")

# ---------------------------------------------------------------------- routes
@app.after_request
def headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "SAMEORIGIN"
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return resp


@app.get("/")
def home():
    return render_template("index.html", c=COMPANY, services=SERVICES, industries=INDUSTRIES,
                           process=PROCESS, why=WHY, categories=CATEGORIES, year=datetime.now().year)


@app.get("/api/services")
def api_services():
    return jsonify(services=SERVICES, industries=INDUSTRIES, process=PROCESS)


@app.post("/api/contact")
def api_contact():
    data = request.get_json(silent=True) or {}
    if data.get("website"):  # honeypot field: real visitors leave it empty
        return jsonify(ok=True, message="Thank you! We will contact you shortly.")
    errs, row = validate(data)
    if errs:
        return jsonify(ok=False, errors=errs, message="Please fix the highlighted fields."), 400
    ip = request.remote_addr or "?"
    if rate_limited(ip):
        return jsonify(ok=False, message="Too many enquiries from your network. Please try again later "
                                         f"or email {COMPANY['email']}."), 429
    row["ip"] = ip
    with db() as con:
        con.execute("""INSERT INTO enquiries(created_at,name,company,email,phone,category,message,ip)
                       VALUES(?,?,?,?,?,?,?,?)""",
                    (datetime.now(timezone.utc).isoformat(timespec="seconds"), row["name"], row["company"],
                     row["email"], row["phone"], row["category"], row["message"], ip))
    threading.Thread(target=send_mail, args=(row,), daemon=True).start()
    return jsonify(ok=True, message="Thank you! Your enquiry has been received. We will contact you shortly.")


def require_admin():
    token = request.headers.get("X-Admin-Token") or request.args.get("token", "")
    if not ADMIN_TOKEN or not hmac.compare_digest(token, ADMIN_TOKEN):
        abort(404)  # hide the admin area from everyone without the token


@app.get("/admin/enquiries")
def admin_enquiries():
    require_admin()
    with db() as con:
        rows = [dict(r) for r in con.execute("SELECT * FROM enquiries ORDER BY id DESC LIMIT 500")]
    if request.args.get("format") == "csv":
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()) if rows else ["id"])
        w.writeheader()
        w.writerows(rows)
        return Response(buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=enquiries.csv"})
    return jsonify(count=len(rows), enquiries=rows)


@app.get("/healthz")
def healthz():
    return jsonify(status="ok")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")), debug=os.getenv("FLASK_DEBUG") == "1")
