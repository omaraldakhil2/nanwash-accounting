"""
نظام إدارة الإيرادات اليومية — الخادم
تشغيل:  python app.py      ثم افتح  http://localhost:5000
"""
import io
import json
import os
import re
import secrets
import socket
import sqlite3
import sys
import threading
import time
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps

from flask import Flask, Response, g, jsonify, request, send_file, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash

import database as dbm
import exporters
import reports as R

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("APP_DATA_DIR", os.path.join(BASE_DIR, "data"))
DB_PATH = os.environ.get("APP_DB", os.path.join(DATA_DIR, "accounting.db"))
BACKUP_DIR = os.path.join(DATA_DIR, "backups")
LOGO_FILE = os.path.join(DATA_DIR, "logo.png")
BACKUP_HOURS = float(os.environ.get("BACKUP_HOURS", "6"))
BACKUP_KEEP = int(os.environ.get("BACKUP_KEEP", "60"))
DEFAULT_ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")
MAX_AMOUNT = 10_000_000_000  # 100 مليون ريال بالهللة
DUPLICATE_WINDOW_MIN = 3

app = Flask(__name__, static_folder=os.path.join(BASE_DIR, "static"), static_url_path="/static")


class ApiError(Exception):
    def __init__(self, message, status=400, **extra):
        super().__init__(message)
        self.message, self.status, self.extra = message, status, extra


# ======================================================================= الإعداد
def _secret_key():
    os.makedirs(DATA_DIR, exist_ok=True)
    p = os.path.join(DATA_DIR, "secret.key")
    if not os.path.exists(p):
        with open(p, "w") as f:
            f.write(secrets.token_hex(32))
    with open(p) as f:
        return f.read().strip()


def setup():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    created = dbm.init_db(DB_PATH, generate_password_hash(DEFAULT_ADMIN_PASSWORD))
    app.config.update(
        SECRET_KEY=_secret_key(),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_NAME="acc_session",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
        JSON_AS_ASCII=False,
        MAX_CONTENT_LENGTH=4 * 1024 * 1024,
    )
    app.json.ensure_ascii = False
    return created


# ======================================================================= الطلب والسياق
@app.before_request
def open_request():
    g.user = None
    g.conn = None
    if not request.path.startswith("/api/"):
        return
    if request.method in ("POST", "PUT", "DELETE") and request.headers.get("X-Requested-With") != "fetch":
        return jsonify(error="طلب غير مسموح"), 403
    g.conn = dbm.connect(DB_PATH)
    uid = session.get("uid")
    dbm.clear_context()
    if uid:
        row = g.conn.execute(
            "SELECT id, username, full_name, role, must_change_password, session_version FROM users WHERE id = ? AND active = 1",
            (uid,)).fetchone()
        if row and row["session_version"] == session.get("sv"):
            g.user = dict(row)
            dbm.set_user(row["id"])
        else:
            session.clear()


@app.teardown_request
def close_request(exc):
    conn = getattr(g, "conn", None)
    if conn is not None:
        conn.close()
    dbm.clear_context()


@app.errorhandler(ApiError)
def handle_api_error(e):
    return jsonify(error=e.message, **e.extra), e.status


@app.errorhandler(sqlite3.DatabaseError)
def handle_db_error(e):
    msg = str(e)
    if "PERM:" in msg:
        return jsonify(error=msg.split("PERM:", 1)[1], denied=True), 403
    if "UNIQUE constraint failed: users.username" in msg:
        return jsonify(error="اسم المستخدم مستخدم مسبقاً"), 409
    if "CHECK constraint failed" in msg:
        return jsonify(error="بيانات غير صالحة"), 400
    if "database is locked" in msg:
        return jsonify(error="النظام مشغول حالياً، أعد المحاولة"), 503
    app.logger.exception(e)
    return jsonify(error="خطأ في قاعدة البيانات"), 500


def login_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not g.user:
            raise ApiError("انتهت الجلسة، يرجى تسجيل الدخول", 401, auth=False)
        if g.user["must_change_password"]:
            raise ApiError("يجب تغيير كلمة المرور أولاً", 403, must_change_password=True)
        return fn(*a, **kw)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    @login_required
    def wrapper(*a, **kw):
        if g.user["role"] != "admin":
            raise ApiError("هذه العملية من صلاحية المدير فقط", 403, denied=True)
        return fn(*a, **kw)
    return wrapper


def body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError("بيانات الطلب غير صالحة")
    return data


# ======================================================================= أدوات التحقق
_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬", "0123456789.,")


def parse_money(v, label):
    if v is None or str(v).strip() == "":
        return 0
    s = str(v).strip().translate(_AR_DIGITS).replace(",", "").replace(" ", "")
    try:
        d = Decimal(s)
    except InvalidOperation:
        raise ApiError(f"قيمة غير صحيحة في حقل {label}")
    if not d.is_finite() or d < 0:
        raise ApiError(f"قيمة {label} يجب أن تكون رقماً موجباً")
    if d.as_tuple().exponent < -2:
        raise ApiError(f"قيمة {label} تقبل منزلتين عشريتين فقط")
    cents = int(d * 100)
    if cents > MAX_AMOUNT:
        raise ApiError(f"قيمة {label} كبيرة جداً")
    return cents


def parse_date(v, label="التاريخ", required=True):
    if not v:
        if required:
            raise ApiError(f"{label} مطلوب")
        return None
    try:
        return date.fromisoformat(str(v)[:10]).isoformat()
    except ValueError:
        raise ApiError(f"{label} غير صحيح")


def parse_range():
    d1 = parse_date(request.args.get("from"), "تاريخ البداية", False) or dbm.today_str()
    d2 = parse_date(request.args.get("to"), "تاريخ النهاية", False) or d1
    if d1 > d2:
        d1, d2 = d2, d1
    if (date.fromisoformat(d2) - date.fromisoformat(d1)).days > 3660:
        raise ApiError("الفترة طويلة جداً")
    return d1, d2


def settings_dict(conn):
    return {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM settings")}


def current_rev(conn):
    return int(conn.execute("SELECT value FROM meta WHERE key = 'rev'").fetchone()[0])


def client_ip():
    return request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0].strip()


# ======================================================================= الصفحة
@app.get("/")
def index():
    resp = send_from_directory(app.static_folder, "index.html")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.get("/favicon.ico")
def favicon():
    return send_from_directory(app.static_folder, "favicon.svg", mimetype="image/svg+xml")


@app.after_request
def security_headers(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    if request.path.startswith("/api/") and resp.mimetype == "application/json":
        resp.headers["Cache-Control"] = "no-store"
    return resp


# ======================================================================= الدخول
@app.post("/api/login")
def login():
    data = body()
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    if not username or not password:
        raise ApiError("أدخل اسم المستخدم وكلمة المرور")
    conn = g.conn
    dbm.set_system()
    since = (dbm.now() - timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M:%S")
    fails = conn.execute("SELECT COUNT(*) FROM login_attempts WHERE username = ? COLLATE NOCASE AND ok = 0 AND at > ?",
                         (username, since)).fetchone()[0]
    if fails >= 5:
        raise ApiError("تم إيقاف المحاولة مؤقتاً بسبب تكرار الأخطاء، حاول بعد 15 دقيقة", 429)
    row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    ok = bool(row and check_password_hash(row["password_hash"], password))
    if ok and not row["active"]:
        with dbm.transaction(conn):
            conn.execute("INSERT INTO login_attempts(username, at, ok, ip) VALUES (?, ?, 0, ?)", (username, dbm.now_str(), client_ip()))
        raise ApiError("هذا الحساب موقوف، راجع المدير", 403)
    with dbm.transaction(conn):
        conn.execute("INSERT INTO login_attempts(username, at, ok, ip) VALUES (?, ?, ?, ?)",
                     (username, dbm.now_str(), int(ok), client_ip()))
        if not ok:
            conn.execute("INSERT INTO audit_log(at, user_id, action, entity, note) VALUES (?, NULL, 'login_failed', 'session', ?)",
                         (dbm.now_str(), f"محاولة دخول فاشلة باسم: {username[:40]} من {client_ip()}"))
    if not ok:
        raise ApiError("اسم المستخدم أو كلمة المرور غير صحيحة", 401)
    session.clear()
    session.permanent = True
    session["uid"] = row["id"]
    session["sv"] = row["session_version"]
    dbm.set_user(row["id"])
    with dbm.transaction(conn):
        conn.execute("INSERT INTO audit_log(at, user_id, action, entity, entity_id, note) VALUES (?, ?, 'login', 'session', ?, ?)",
                     (dbm.now_str(), row["id"], row["id"], f"من {client_ip()}"))
    return jsonify(ok=True, must_change_password=bool(row["must_change_password"]))


@app.post("/api/logout")
def logout():
    if g.user:
        with dbm.transaction(g.conn):
            g.conn.execute("INSERT INTO audit_log(at, user_id, action, entity, entity_id) VALUES (?, ?, 'logout', 'session', ?)",
                           (dbm.now_str(), g.user["id"], g.user["id"]))
    session.clear()
    return jsonify(ok=True)


@app.get("/api/me")
def me():
    conn = g.conn
    s = settings_dict(conn)
    if not g.user:
        return jsonify(user=None, settings={"org_name": s.get("org_name"), "logo": s.get("logo")})
    u = g.user
    return jsonify(user={"id": u["id"], "username": u["username"], "full_name": u["full_name"], "role": u["role"],
                         "must_change_password": bool(u["must_change_password"])},
                   settings=s, rev=current_rev(conn), today=dbm.today_str())


@app.post("/api/change-password")
def change_password():
    if not g.user:
        raise ApiError("انتهت الجلسة", 401, auth=False)
    data = body()
    cur, new = str(data.get("current", "")), str(data.get("new", ""))
    row = g.conn.execute("SELECT password_hash, session_version FROM users WHERE id = ?", (g.user["id"],)).fetchone()
    if not check_password_hash(row["password_hash"], cur):
        raise ApiError("كلمة المرور الحالية غير صحيحة")
    validate_password(new)
    if new == cur:
        raise ApiError("اختر كلمة مرور مختلفة عن الحالية")
    with dbm.transaction(g.conn):
        g.conn.execute("UPDATE users SET password_hash = ?, must_change_password = 0, session_version = session_version + 1, "
                       "updated_at = ?, updated_by = ? WHERE id = ?",
                       (generate_password_hash(new), dbm.now_str(), g.user["id"], g.user["id"]))
    session["sv"] = row["session_version"] + 1
    return jsonify(ok=True)


def validate_password(p):
    if len(p) < 6:
        raise ApiError("كلمة المرور يجب ألا تقل عن 6 خانات")
    if len(p) > 128:
        raise ApiError("كلمة المرور طويلة جداً")


@app.get("/api/rev")
def rev():
    if not g.user:
        raise ApiError("انتهت الجلسة", 401, auth=False)
    return jsonify(rev=current_rev(g.conn))


# ======================================================================= سجلات الكاش والشبكة
KIND_NAMES = {"cash": "الكاش", "network": "الشبكة"}
ENTRY_SELECT = """
SELECT e.id, e.kind, e.op_date, e.cash, e.cash_remaining, e.network, e.revenue, e.notes, e.created_by, e.accountant_name,
       e.created_at, e.updated_at, e.updated_by_name, e.version, e.is_owner_view AS can_edit
FROM v_entries e
"""


def parse_kind(v):
    if v not in ("cash", "network"):
        raise ApiError("نوع السجل غير صحيح")
    return v


def check_not_future(d):
    if d > (dbm.now() + timedelta(days=1)).strftime("%Y-%m-%d"):
        raise ApiError("لا يمكن التسجيل بتاريخ مستقبلي")


@app.get("/api/entries")
@login_required
def list_entries():
    d1, d2 = parse_range()
    sql = ENTRY_SELECT + " WHERE e.op_date BETWEEN ? AND ?"
    args = [d1, d2]
    if request.args.get("kind") in ("cash", "network"):
        sql += " AND e.kind = ?"
        args.append(request.args["kind"])
    acc = request.args.get("accountant")
    if acc and acc.isdigit():
        sql += " AND e.created_by = ?"
        args.append(int(acc))
    sql += " ORDER BY e.op_date DESC, e.kind, e.id DESC LIMIT 5000"
    return jsonify(rows=[dict(r) for r in g.conn.execute(sql, args)], rev=current_rev(g.conn))


@app.get("/api/entries/<int:eid>")
@login_required
def get_entry(eid):
    row = g.conn.execute(ENTRY_SELECT + " WHERE e.id = ?", (eid,)).fetchone()
    if not row:
        raise ApiError("السجل غير موجود", 404)
    return jsonify(entry=dict(row))


@app.get("/api/day-status")
@login_required
def day_status():
    """هل سُجّل الكاش / الشبكة لهذا اليوم؟ ومن سجّله؟"""
    day = parse_date(request.args.get("date") or dbm.today_str())
    out = {"date": day, "cash": None, "network": None}
    for r in g.conn.execute(ENTRY_SELECT + " WHERE e.op_date = ?", (day,)):
        out[r["kind"]] = dict(r)
    return jsonify(out)


def read_entry_payload(data, kind):
    v = {"op_date": parse_date(data.get("op_date")), "notes": (str(data.get("notes") or "").strip()[:1000]) or None,
         "cash": 0, "cash_remaining": 0, "network": 0}
    if kind == "cash":
        v["cash"] = parse_money(data.get("cash"), "مبلغ الكاش")
        v["cash_remaining"] = parse_money(data.get("cash_remaining"), "المتبقي من الكاش")
        if v["cash"] + v["cash_remaining"] == 0:
            raise ApiError("أدخل مبلغ الكاش")
    else:
        v["network"] = parse_money(data.get("network"), "مبلغ الشبكة")
        if v["network"] == 0:
            raise ApiError("أدخل مبلغ الشبكة")
    check_not_future(v["op_date"])
    return v


def day_taken_error(conn, kind, day):
    ex = conn.execute(ENTRY_SELECT + " WHERE e.op_date = ? AND e.kind = ?", (day, kind)).fetchone()
    who = f" بواسطة {ex['accountant_name']} الساعة {ex['created_at'][11:16]}" if ex else ""
    return ApiError(f"تم تسجيل {KIND_NAMES[kind]} ليوم {day} مسبقاً{who}. لا يمكن تسجيله مرتين في نفس اليوم؛ "
                    f"يمكن تعديل السجل الموجود من صاحبه أو المدير.", 409, day_taken=True, existing_id=ex["id"] if ex else None)


@app.post("/api/entries")
@login_required
def create_entry():
    data = body()
    kind = parse_kind(data.get("kind"))
    v = read_entry_payload(data, kind)
    token = str(data.get("client_token") or "")[:64] or None
    conn, uid, now = g.conn, g.user["id"], dbm.now_str()
    try:
        with dbm.transaction(conn):
            if token:
                ex = conn.execute("SELECT id FROM entries WHERE client_token = ?", (token,)).fetchone()
                if ex:  # نفس النموذج أُرسل مرتين — لا يتكرر التسجيل
                    return jsonify(ok=True, id=ex["id"], already_saved=True)
            cur = conn.execute(
                "INSERT INTO entries(kind, op_date, cash, cash_remaining, network, notes, client_token, created_by, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (kind, v["op_date"], v["cash"], v["cash_remaining"], v["network"], v["notes"], token, uid, now))
    except sqlite3.IntegrityError as e:
        if "entries.op_date" in str(e):
            raise day_taken_error(conn, kind, v["op_date"])
        raise
    return jsonify(ok=True, id=cur.lastrowid), 201


@app.put("/api/entries/<int:eid>")
@login_required
def update_entry(eid):
    data = body()
    conn, uid, now = g.conn, g.user["id"], dbm.now_str()
    row = conn.execute("SELECT kind FROM v_entries WHERE id = ?", (eid,)).fetchone()
    if not row:
        raise ApiError("السجل غير موجود أو محذوف", 404)
    v = read_entry_payload(data, row["kind"])
    try:
        with dbm.transaction(conn):
            cur = conn.execute(
                "UPDATE entries SET op_date = ?, cash = ?, cash_remaining = ?, network = ?, notes = ?, version = version + 1, "
                "updated_by = ?, updated_at = ? WHERE id = ? AND deleted_at IS NULL AND version = ?",
                (v["op_date"], v["cash"], v["cash_remaining"], v["network"], v["notes"], uid, now, eid, data.get("version")))
            if cur.rowcount == 0:
                raise ApiError("تم تعديل هذا السجل من مستخدم آخر، أعد فتحه لرؤية آخر نسخة", 409, conflict=True)
    except sqlite3.IntegrityError as e:
        if "entries.op_date" in str(e):
            raise day_taken_error(conn, row["kind"], v["op_date"])
        raise
    return jsonify(ok=True)


@app.delete("/api/entries/<int:eid>")
@login_required
def delete_entry(eid):
    version = request.args.get("version", type=int)
    conn, uid, now = g.conn, g.user["id"], dbm.now_str()
    with dbm.transaction(conn):
        cur = conn.execute(
            "UPDATE entries SET deleted_at = ?, deleted_by = ?, version = version + 1, updated_by = ?, updated_at = ? "
            "WHERE id = ? AND deleted_at IS NULL AND version = ?", (now, uid, uid, now, eid, version))
        if cur.rowcount == 0:
            if not conn.execute("SELECT 1 FROM v_entries WHERE id = ?", (eid,)).fetchone():
                raise ApiError("السجل غير موجود أو محذوف", 404)
            raise ApiError("تم تعديل هذا السجل من مستخدم آخر، حدّث الصفحة", 409, conflict=True)
    return jsonify(ok=True)


@app.post("/api/entries/<int:eid>/restore")
@admin_required
def restore_entry(eid):
    conn, uid, now = g.conn, g.user["id"], dbm.now_str()
    row = conn.execute("SELECT kind, op_date, deleted_at FROM entries WHERE id = ?", (eid,)).fetchone()
    if not row or not row["deleted_at"]:
        raise ApiError("السجل غير محذوف")
    try:
        with dbm.transaction(conn):
            conn.execute("UPDATE entries SET deleted_at = NULL, deleted_by = NULL, version = version + 1, updated_by = ?, "
                         "updated_at = ? WHERE id = ?", (uid, now, eid))
    except sqlite3.IntegrityError:
        raise ApiError(f"لا يمكن الاسترجاع: يوجد سجل {KIND_NAMES[row['kind']]} آخر ليوم {row['op_date']}", 409)
    return jsonify(ok=True)


# ======================================================================= المدفوعات والتحويلات
PAY_SELECT = "SELECT p.* FROM v_payments p"


def read_payment_payload(data):
    v = {
        "op_date": parse_date(data.get("op_date")),
        "amount": parse_money(data.get("amount"), "المبلغ"),
        "method": data.get("payment_method") or "cash",
        "description": str(data.get("description") or "").strip()[:300],
    }
    if v["amount"] <= 0:
        raise ApiError("أدخل مبلغ الدفعة")
    if not v["description"]:
        raise ApiError("البيان إلزامي: اكتب وصف الدفعة (مثال: فاتورة كهرباء، مورد خضار)")
    if v["method"] not in ("cash", "pending", "transferred"):
        raise ApiError("طريقة الدفع غير صحيحة")
    check_not_future(v["op_date"])
    return v


@app.get("/api/payments")
@login_required
def list_payments():
    d1, d2 = parse_range()
    sql = PAY_SELECT + " WHERE p.op_date BETWEEN ? AND ?"
    args = [d1, d2]
    acc = request.args.get("accountant")
    if acc and acc.isdigit():
        sql += " AND p.owner_id = ?"
        args.append(int(acc))
    if request.args.get("mine") == "1":
        sql += " AND p.owner_id = ?"
        args.append(g.user["id"])
    sql += " ORDER BY p.op_date DESC, p.id DESC LIMIT 5000"
    rows = [dict(r) for r in g.conn.execute(sql, args)]
    for r in rows:
        r["can_edit"] = 1 if (g.user["role"] == "admin" or (r["owner_id"] == g.user["id"] and r["status"] != "transferred")) else 0
    summary = {"cash": 0, "pending": 0, "transferred": 0}
    for r in rows:
        summary[r["status"]] += r["amount"]
    all_pending = g.conn.execute("SELECT COALESCE(SUM(amount),0), COUNT(*) FROM v_payments WHERE status = 'pending'").fetchone()
    return jsonify(rows=rows, summary=summary, all_pending={"amount": all_pending[0], "count": all_pending[1]})


@app.get("/api/payments/<int:pid>")
@login_required
def get_payment(pid):
    row = g.conn.execute(PAY_SELECT + " WHERE p.id = ?", (pid,)).fetchone()
    if not row:
        raise ApiError("الدفعة غير موجودة", 404)
    return jsonify(payment=dict(row))


@app.post("/api/payments")
@login_required
def create_payment():
    data = body()
    v = read_payment_payload(data)
    if v["method"] == "transferred":
        raise ApiError("اختر (كاش) أو (بانتظار التحويل)؛ الاعتماد يتم لاحقاً من المدير")
    token = str(data.get("client_token") or "")[:64] or None
    conn, uid, now = g.conn, g.user["id"], dbm.now_str()
    with dbm.transaction(conn):
        if token:
            ex = conn.execute("SELECT id FROM payments WHERE client_token = ?", (token,)).fetchone()
            if ex:
                return jsonify(ok=True, id=ex["id"], already_saved=True)
        if not data.get("confirm_duplicate"):
            since = (dbm.now() - timedelta(minutes=DUPLICATE_WINDOW_MIN)).strftime("%Y-%m-%d %H:%M:%S")
            dup = conn.execute(
                "SELECT id FROM payments WHERE owner_id = ? AND deleted_at IS NULL AND op_date = ? AND amount = ? "
                "AND description = ? AND created_at >= ?", (uid, v["op_date"], v["amount"], v["description"], since)).fetchone()
            if dup:
                raise ApiError("هذه الدفعة سُجّلت قبل قليل بنفس المبلغ والبيان. هل تريد تسجيلها مرة أخرى؟", 409,
                               duplicate=True, duplicate_id=dup["id"])
        cur = conn.execute(
            "INSERT INTO payments(op_date, owner_id, amount, description, status, client_token, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (v["op_date"], uid, v["amount"], v["description"], v["method"], token, uid, now))
    return jsonify(ok=True, id=cur.lastrowid), 201


@app.put("/api/payments/<int:pid>")
@login_required
def update_payment(pid):
    data = body()
    v = read_payment_payload(data)
    conn, uid, now = g.conn, g.user["id"], dbm.now_str()
    p = conn.execute("SELECT * FROM v_payments WHERE id = ?", (pid,)).fetchone()
    if not p:
        raise ApiError("الدفعة غير موجودة", 404)
    status = v["method"]
    if status == "transferred" and p["status"] != "transferred":
        raise ApiError("استخدم زر الاعتماد لتغيير الحالة إلى (تم التحويل)")
    keep = status == "transferred"
    with dbm.transaction(conn):
        cur = conn.execute(
            "UPDATE payments SET op_date = ?, amount = ?, description = ?, status = ?, approved_by = ?, approved_at = ?, "
            "version = version + 1, updated_by = ?, updated_at = ? WHERE id = ? AND deleted_at IS NULL AND version = ?",
            (v["op_date"], v["amount"], v["description"], status, p["approved_by"] if keep else None,
             p["approved_at"] if keep else None, uid, now, pid, data.get("version")))
        if cur.rowcount == 0:
            raise ApiError("تم تعديل هذه الدفعة من مستخدم آخر، أعد فتحها لرؤية آخر نسخة", 409, conflict=True)
    return jsonify(ok=True)


@app.delete("/api/payments/<int:pid>")
@login_required
def delete_payment(pid):
    version = request.args.get("version", type=int)
    conn, uid, now = g.conn, g.user["id"], dbm.now_str()
    with dbm.transaction(conn):
        cur = conn.execute(
            "UPDATE payments SET deleted_at = ?, deleted_by = ?, version = version + 1, updated_by = ?, updated_at = ? "
            "WHERE id = ? AND deleted_at IS NULL AND version = ?", (now, uid, uid, now, pid, version))
        if cur.rowcount == 0:
            if not conn.execute("SELECT 1 FROM v_payments WHERE id = ?", (pid,)).fetchone():
                raise ApiError("الدفعة غير موجودة أو محذوفة", 404)
            raise ApiError("تم تعديل هذه الدفعة من مستخدم آخر، حدّث الصفحة", 409, conflict=True)
    return jsonify(ok=True)


@app.post("/api/payments/<int:pid>/restore")
@admin_required
def restore_payment(pid):
    conn, uid, now = g.conn, g.user["id"], dbm.now_str()
    with dbm.transaction(conn):
        cur = conn.execute("UPDATE payments SET deleted_at = NULL, deleted_by = NULL, version = version + 1, updated_by = ?, "
                           "updated_at = ? WHERE id = ? AND deleted_at IS NOT NULL", (uid, now, pid))
        if not cur.rowcount:
            raise ApiError("الدفعة غير محذوفة")
    return jsonify(ok=True)


@app.post("/api/payments/approve")
@login_required
def approve_payments():
    """اعتماد التحويل — يُرفض من قاعدة البيانات لأي مستخدم غير المدير."""
    data = body()
    ids = [int(i) for i in data.get("ids", []) if str(i).isdigit()][:500]
    if not ids:
        raise ApiError("لم يتم اختيار أي دفعة")
    conn, uid, now = g.conn, g.user["id"], dbm.now_str()
    done = 0
    with dbm.transaction(conn):
        for pid in ids:
            cur = conn.execute(
                "UPDATE payments SET status = 'transferred', approved_by = ?, approved_at = ?, version = version + 1, "
                "updated_by = ?, updated_at = ? WHERE id = ? AND status = 'pending' AND deleted_at IS NULL",
                (uid, now, uid, now, pid))
            done += cur.rowcount
    return jsonify(ok=True, approved=done)


@app.post("/api/payments/<int:pid>/unapprove")
@admin_required
def unapprove_payment(pid):
    conn, uid, now = g.conn, g.user["id"], dbm.now_str()
    with dbm.transaction(conn):
        cur = conn.execute(
            "UPDATE payments SET status = 'pending', approved_by = NULL, approved_at = NULL, version = version + 1, "
            "updated_by = ?, updated_at = ? WHERE id = ? AND status = 'transferred' AND deleted_at IS NULL",
            (uid, now, pid))
        if not cur.rowcount:
            raise ApiError("الدفعة غير معتمدة أو غير موجودة")
    return jsonify(ok=True)


# ======================================================================= لوحة التحكم
@app.get("/api/dashboard")
@login_required
def dashboard():
    d1, d2 = parse_range()
    conn, u = g.conn, g.user
    is_admin = u["role"] == "admin"
    t = R.totals(conn, d1, d2)
    today = dbm.today_str()
    status = {"cash": None, "network": None}
    for r in conn.execute(ENTRY_SELECT + " WHERE e.op_date = ?", (today,)):
        status[r["kind"]] = dict(r)
    recent_records = [dict(r) for r in conn.execute(ENTRY_SELECT + " ORDER BY e.op_date DESC, e.kind LIMIT 8")]
    recent_payments = [dict(r) for r in conn.execute(PAY_SELECT + " ORDER BY p.created_at DESC, p.id DESC LIMIT 8")]
    pending = [dict(r) for r in conn.execute(
        "SELECT id, op_date, accountant_name, amount, description, created_at, version FROM v_payments "
        "WHERE status = 'pending' ORDER BY op_date, id LIMIT 50")]
    days = R._daily_series(conn, d1, d2)
    series = {"labels": [], "values": []}
    if d1 != d2:
        dd = date.fromisoformat(d1)
        end = min(date.fromisoformat(d2), date.fromisoformat(today))
        while dd <= end and len(series["labels"]) < 400:
            k = dd.isoformat()
            series["labels"].append(k)
            series["values"].append(days.get(k, {}).get("revenue", 0))
            dd += timedelta(days=1)
    out = dict(totals=t if is_admin else {k: t[k] for k in t if k not in ("net", "cash_after")},
               kpis=R.standard_kpis(t, is_admin, own_payments_label=not is_admin),
               today_status=status, recent_records=recent_records, recent_payments=recent_payments,
               pending=pending, series=series, rev=current_rev(conn), period=R.period_label(d1, d2))
    if is_admin:
        out["breakdown"] = R.net_breakdown(t)
        out["by_accountant"] = R._by_accountant(conn, u, d1, d2)
    return jsonify(out)


# ======================================================================= التقارير
REPORT_FILE_NAMES = {"daily": "daily", "monthly": "monthly", "remaining": "remaining", "accountant": "statement",
                     "summary": "summary", "performance": "performance"}


@app.get("/api/reports/<kind>")
@login_required
def report(kind):
    conn, u = g.conn, g.user
    s = settings_dict(conn)
    today = dbm.today_str()
    try:
        if kind == "daily":
            day = parse_date(request.args.get("date") or today)
            rep, tag = R.daily_report(conn, u, s, day), day
        elif kind == "monthly":
            y = request.args.get("year", type=int) or int(today[:4])
            m = request.args.get("month", type=int) or int(today[5:7])
            rep, tag = R.monthly_report(conn, u, s, y, m, today), f"{y}-{m:02d}"
        elif kind in ("remaining", "summary", "performance", "accountant"):
            d1, d2 = parse_range()
            tag = f"{d1}_{d2}"
            if kind == "remaining":
                rep = R.remaining_report(conn, u, s, d1, d2)
            elif kind == "summary":
                rep = R.summary_report(conn, u, s, d1, d2)
            elif kind == "performance":
                rep = R.performance_report(conn, u, s, d1, d2)
            else:
                uid = request.args.get("user_id", type=int) or u["id"]
                rep = R.accountant_statement(conn, u, s, uid, d1, d2)
                tag = f"{uid}_{tag}"
        else:
            raise ApiError("تقرير غير معروف", 404)
    except R.ReportError as e:
        raise ApiError(str(e), 403)
    _n = dbm.now_str()
    rep["generated_at"] = f"{_n[:10]} الساعة {_n[11:16]}"
    fmt = request.args.get("format", "json")
    if fmt != "json" and s.get("logo") and os.path.exists(LOGO_FILE):
        rep["_logo_path"] = LOGO_FILE
        rep["_logo_url"] = "/logo?v=" + s["logo"]
    fname = f"report-{REPORT_FILE_NAMES[kind]}-{tag}"
    if fmt == "json":
        return jsonify(rep)
    if fmt == "html":
        return Response(exporters.to_html(rep, autoprint=request.args.get("print") == "1"), mimetype="text/html")
    if fmt == "xlsx":
        data = exporters.to_xlsx(rep)
        return Response(data, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{fname}.xlsx"'})
    if fmt == "pdf":
        data = exporters.to_pdf(rep)
        disp = "inline" if request.args.get("inline") == "1" else "attachment"
        return Response(data, mimetype="application/pdf", headers={"Content-Disposition": f'{disp}; filename="{fname}.pdf"'})
    raise ApiError("صيغة غير معروفة")


# ======================================================================= المستخدمون
@app.get("/api/accountants")
@login_required
def accountants():
    rows = [dict(r) for r in g.conn.execute("SELECT id, full_name, role, active FROM v_users ORDER BY role DESC, full_name")]
    return jsonify(rows=rows)


@app.get("/api/users")
@admin_required
def list_users():
    rows = [dict(r) for r in g.conn.execute(
        """SELECT u.*, (SELECT MAX(at) FROM login_attempts la WHERE la.username = u.username COLLATE NOCASE AND la.ok = 1) AS last_login,
                  (SELECT COUNT(*) FROM v_entries e WHERE e.created_by = u.id) AS entries_count
           FROM v_users u ORDER BY u.active DESC, u.role, u.full_name""")]
    return jsonify(rows=rows)


USERNAME_RE = re.compile(r"^[\w.\-]{3,32}$", re.UNICODE)


@app.post("/api/users")
@admin_required
def create_user():
    data = body()
    username = str(data.get("username", "")).strip()
    full_name = str(data.get("full_name", "")).strip()[:80]
    role = data.get("role", "accountant")
    password = str(data.get("password", ""))
    if not USERNAME_RE.match(username):
        raise ApiError("اسم المستخدم من 3 إلى 32 خانة بدون مسافات")
    if not full_name:
        raise ApiError("الاسم الكامل مطلوب")
    if role not in ("admin", "accountant"):
        raise ApiError("الصلاحية غير صحيحة")
    validate_password(password)
    with dbm.transaction(g.conn):
        cur = g.conn.execute(
            "INSERT INTO users(username, full_name, password_hash, role, must_change_password, created_at, created_by) "
            "VALUES (?, ?, ?, ?, 1, ?, ?)",
            (username, full_name, generate_password_hash(password), role, dbm.now_str(), g.user["id"]))
    return jsonify(ok=True, id=cur.lastrowid), 201


@app.put("/api/users/<int:uid>")
@admin_required
def update_user(uid):
    data = body()
    row = g.conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    if not row:
        raise ApiError("المستخدم غير موجود", 404)
    full_name = str(data.get("full_name", row["full_name"])).strip()[:80] or row["full_name"]
    role = data.get("role", row["role"])
    active = 1 if data.get("active", row["active"]) in (1, True, "1", "true") else 0
    if role not in ("admin", "accountant"):
        raise ApiError("الصلاحية غير صحيحة")
    bump = 1 if (active == 0 or role != row["role"]) else 0
    with dbm.transaction(g.conn):
        g.conn.execute("UPDATE users SET full_name = ?, role = ?, active = ?, session_version = session_version + ?, "
                       "updated_at = ?, updated_by = ? WHERE id = ?",
                       (full_name, role, active, bump, dbm.now_str(), g.user["id"], uid))
    return jsonify(ok=True)


@app.post("/api/users/<int:uid>/password")
@admin_required
def reset_password(uid):
    data = body()
    password = str(data.get("password", ""))
    validate_password(password)
    with dbm.transaction(g.conn):
        cur = g.conn.execute("UPDATE users SET password_hash = ?, must_change_password = 1, session_version = session_version + 1, "
                             "updated_at = ?, updated_by = ? WHERE id = ?",
                             (generate_password_hash(password), dbm.now_str(), g.user["id"], uid))
        if not cur.rowcount:
            raise ApiError("المستخدم غير موجود", 404)
    if uid == g.user["id"]:
        session.clear()
    return jsonify(ok=True)


# ======================================================================= سجل الرقابة
@app.get("/api/audit")
@admin_required
def audit():
    d1, d2 = parse_range()
    sql = "SELECT * FROM v_audit WHERE substr(at, 1, 10) BETWEEN ? AND ?"
    args = [d1, d2]
    for key, colname in (("user", "user_id"), ("entity_id", "entity_id")):
        v = request.args.get(key)
        if v and v.isdigit():
            sql += f" AND {colname} = ?"
            args.append(int(v))
    for key in ("entity", "action"):
        v = request.args.get(key)
        if v and re.match(r"^[a-z_]+$", v):
            sql += f" AND {key} = ?"
            args.append(v)
    if request.args.get("hide_sessions") == "1":
        sql += " AND entity <> 'session'"
    sql += " ORDER BY id DESC LIMIT 3000"
    rows = [dict(r) for r in g.conn.execute(sql, args)]
    names = {r["id"]: r["full_name"] for r in g.conn.execute("SELECT id, full_name FROM v_users")}
    return jsonify(rows=rows, names=names)


# ======================================================================= الإعدادات والنسخ الاحتياطي
@app.put("/api/settings")
@admin_required
def update_settings():
    data = body()
    with dbm.transaction(g.conn):
        for k in ("org_name", "currency", "org_subtitle"):
            if k in data:
                val = str(data[k]).strip()[:120]
                if k == "org_name" and not val:
                    raise ApiError("اسم المنشأة مطلوب")
                g.conn.execute("UPDATE settings SET value = ? WHERE key = ?", (val, k))
    return jsonify(ok=True, settings=settings_dict(g.conn))


@app.get("/logo")
def logo():
    if not os.path.exists(LOGO_FILE):
        return Response(status=404)
    resp = send_file(LOGO_FILE, mimetype="image/png", max_age=0)
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.post("/api/settings/logo")
@admin_required
def upload_logo():
    f = request.files.get("logo")
    if not f:
        raise ApiError("اختر صورة الشعار")
    try:
        from PIL import Image
        raw = f.read()
        im = Image.open(io.BytesIO(raw))
        im.verify()
        im = Image.open(io.BytesIO(raw))
        im = im.convert("RGBA")
        im.thumbnail((600, 600))
    except Exception:
        raise ApiError("الملف ليس صورة صالحة (PNG أو JPG)")
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = LOGO_FILE + ".tmp"
    im.save(tmp, "PNG")
    os.replace(tmp, LOGO_FILE)
    stamp = dbm.now().strftime("%Y%m%d%H%M%S")
    with dbm.transaction(g.conn):
        g.conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES ('logo', '')")
        g.conn.execute("UPDATE settings SET value = ? WHERE key = 'logo'", (stamp,))
    return jsonify(ok=True, settings=settings_dict(g.conn))


@app.delete("/api/settings/logo")
@admin_required
def delete_logo():
    with dbm.transaction(g.conn):
        g.conn.execute("UPDATE settings SET value = '' WHERE key = 'logo'")
    try:
        os.remove(LOGO_FILE)
    except OSError:
        pass
    return jsonify(ok=True, settings=settings_dict(g.conn))


def make_backup(reason="auto"):
    os.makedirs(BACKUP_DIR, exist_ok=True)
    name = f"accounting-{dbm.now().strftime('%Y%m%d-%H%M%S')}-{reason}.db"
    dbm.backup_db(DB_PATH, os.path.join(BACKUP_DIR, name))
    files = sorted(f for f in os.listdir(BACKUP_DIR) if f.endswith(".db"))
    for old in files[:-BACKUP_KEEP]:
        try:
            os.remove(os.path.join(BACKUP_DIR, old))
        except OSError:
            pass
    return name


def backup_loop():
    while True:
        try:
            make_backup("auto")
        except Exception as e:  # pragma: no cover
            print("تعذر إنشاء نسخة احتياطية:", e, file=sys.stderr)
        time.sleep(max(BACKUP_HOURS, 0.1) * 3600)


@app.get("/api/backups")
@admin_required
def list_backups():
    files = []
    for f in sorted(os.listdir(BACKUP_DIR), reverse=True):
        if f.endswith(".db"):
            st = os.stat(os.path.join(BACKUP_DIR, f))
            files.append({"name": f, "size": st.st_size,
                          "at": datetime.fromtimestamp(st.st_mtime, dbm._tz()).strftime("%Y-%m-%d %H:%M")})
    return jsonify(rows=files, every_hours=BACKUP_HOURS, keep=BACKUP_KEEP, folder=BACKUP_DIR)


@app.post("/api/backups")
@admin_required
def create_backup():
    name = make_backup("manual")
    with dbm.transaction(g.conn):
        g.conn.execute("INSERT INTO audit_log(at, user_id, action, entity, note) VALUES (?, ?, 'backup', 'system', ?)",
                       (dbm.now_str(), g.user["id"], name))
    return jsonify(ok=True, name=name)


@app.get("/api/backups/<name>")
@admin_required
def download_backup(name):
    if not re.match(r"^accounting-[\w\-]+\.db$", name):
        raise ApiError("اسم ملف غير صالح", 404)
    path = os.path.join(BACKUP_DIR, name)
    if not os.path.exists(path):
        raise ApiError("الملف غير موجود", 404)
    return send_file(path, as_attachment=True, download_name=name)


# ======================================================================= التشغيل
def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def main():
    created = setup()
    threading.Thread(target=backup_loop, daemon=True).start()
    port = int(os.environ.get("PORT", "5000"))
    host = os.environ.get("HOST", "0.0.0.0")
    print("=" * 60)
    print(" نظام إدارة الإيرادات اليومية يعمل الآن")
    print(f"  على هذا الجهاز:      http://localhost:{port}")
    print(f"  من الجوال/الآيباد:   http://{lan_ip()}:{port}   (نفس شبكة الواي فاي)")
    if created:
        print(f"  حساب المدير الأول:  admin  /  {DEFAULT_ADMIN_PASSWORD}   (سيُطلب تغييرها عند أول دخول)")
    print(f"  قاعدة البيانات: {DB_PATH}")
    print(f"  النسخ الاحتياطية: {BACKUP_DIR} (كل {BACKUP_HOURS:g} ساعات)")
    print("=" * 60)
    try:
        from waitress import serve
        serve(app, host=host, port=port, threads=16)
    except ImportError:
        app.run(host=host, port=port, threaded=True, debug=False)


if __name__ == "__main__":
    main()
