"""
طبقة قاعدة البيانات — نظام الإيرادات اليومية
=============================================
SQLite مع:
  * محفّزات (Triggers) تفرض الصلاحيات داخل قاعدة البيانات نفسها، فلا تُقبل أي كتابة
    مخالفة حتى لو تجاوز أحد واجهة البرنامج.
  * محفّزات رقابية تسجّل كل إضافة/تعديل/حذف/اعتماد في سجل غير قابل للتعديل أو الحذف.
  * عروض (Views) آمنة تُرجع لكل مستخدم ما يحق له رؤيته فقط (المحاسب لا يرى مدفوعات غيره).

هوية المستخدم الحالي تُمرَّر لقاعدة البيانات عبر الدالة app_user() المسجّلة على كل اتصال،
ودوره يُقرأ من جدول المستخدمين نفسه (وليس من الواجهة).
"""
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

_ctx = threading.local()

# ---------------------------------------------------------------- الوقت
_TZ = None


def _tz():
    global _TZ
    if _TZ is None:
        name = os.environ.get("APP_TZ", "Asia/Riyadh")
        try:
            from zoneinfo import ZoneInfo
            _TZ = ZoneInfo(name)
        except Exception:  # ويندوز بدون tzdata: السعودية +3 بلا توقيت صيفي
            _TZ = timezone(timedelta(hours=float(os.environ.get("APP_TZ_OFFSET", "3"))))
    return _TZ


def now():
    return datetime.now(_tz())


def now_str():
    return now().strftime("%Y-%m-%d %H:%M:%S")


def today_str():
    return now().strftime("%Y-%m-%d")


# ---------------------------------------------------------------- سياق المستخدم
def set_user(user_id):
    _ctx.user_id = user_id
    _ctx.system = 0


def set_system():
    _ctx.user_id = None
    _ctx.system = 1


def clear_context():
    _ctx.user_id = None
    _ctx.system = 0


def connect(path):
    conn = sqlite3.connect(path, timeout=20, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=20000")
    conn.execute("PRAGMA trusted_schema=ON")
    conn.create_function("app_user", 0, lambda: getattr(_ctx, "user_id", None))
    conn.create_function("app_system", 0, lambda: getattr(_ctx, "system", 0))
    conn.create_function("app_now", 0, now_str)
    return conn


@contextmanager
def transaction(conn):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise




# ---------------------------------------------------------------- المخطط
SCHEMA_VERSION = "2"
# الدور الفعلي للمستخدم الحالي يُقرأ من قاعدة البيانات (الحساب يجب أن يكون نشطاً)
ROLE = "(SELECT role FROM users WHERE id = app_user() AND active = 1)"
DENY = "SELECT RAISE(ABORT, 'PERM:{msg}') WHERE {cond};"


def deny(msg, cond):
    return DENY.format(msg=msg, cond=cond)


ENTRY_JSON = """json_object('kind', {p}.kind, 'op_date', {p}.op_date, 'cash', {p}.cash, 'cash_remaining', {p}.cash_remaining,
    'network', {p}.network, 'notes', {p}.notes, 'created_by', {p}.created_by)"""
PAY_JSON = """json_object('op_date', {p}.op_date, 'owner_id', {p}.owner_id, 'amount', {p}.amount, 'description', {p}.description,
    'status', {p}.status, 'approved_by', {p}.approved_by, 'approved_at', {p}.approved_at)"""
USER_JSON = """json_object('username', {p}.username, 'full_name', {p}.full_name, 'role', {p}.role,
    'active', {p}.active)"""

TABLES = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
INSERT OR IGNORE INTO meta(key, value) VALUES ('rev', '0');

CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS users (
    id                    INTEGER PRIMARY KEY,
    username              TEXT NOT NULL UNIQUE COLLATE NOCASE,
    full_name             TEXT NOT NULL,
    password_hash         TEXT NOT NULL,
    role                  TEXT NOT NULL CHECK (role IN ('admin', 'accountant')),
    active                INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    must_change_password  INTEGER NOT NULL DEFAULT 1,
    session_version       INTEGER NOT NULL DEFAULT 1,
    created_at            TEXT NOT NULL,
    created_by            INTEGER,
    updated_at            TEXT,
    updated_by            INTEGER
);

-- سجلات اليوم: سجل كاش واحد وسجل شبكة واحد لكل يوم للمنشأة كلها (المبالغ بالهللة)
CREATE TABLE IF NOT EXISTS entries (
    id              INTEGER PRIMARY KEY,
    kind            TEXT NOT NULL CHECK (kind IN ('cash', 'network')),
    op_date         TEXT NOT NULL CHECK (date(op_date) = op_date),
    cash            INTEGER NOT NULL DEFAULT 0 CHECK (cash >= 0),
    cash_remaining  INTEGER NOT NULL DEFAULT 0 CHECK (cash_remaining >= 0),
    network         INTEGER NOT NULL DEFAULT 0 CHECK (network >= 0),
    notes           TEXT,
    client_token    TEXT UNIQUE,
    version         INTEGER NOT NULL DEFAULT 1,
    created_by      INTEGER NOT NULL REFERENCES users(id),
    created_at      TEXT NOT NULL,
    updated_by      INTEGER REFERENCES users(id),
    updated_at      TEXT,
    deleted_by      INTEGER REFERENCES users(id),
    deleted_at      TEXT,
    CHECK ((kind = 'cash' AND network = 0) OR (kind = 'network' AND cash = 0 AND cash_remaining = 0))
);
-- لا يمكن تسجيل الكاش أو الشبكة مرتين في نفس اليوم
CREATE UNIQUE INDEX IF NOT EXISTS ux_entries_day ON entries(op_date, kind) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS ix_entries_date ON entries(op_date);

-- المدفوعات: مستقلة، عدة دفعات في اليوم، ولكل دفعة بيان إلزامي. مالكها من سجّلها.
CREATE TABLE IF NOT EXISTS payments (
    id           INTEGER PRIMARY KEY,
    op_date      TEXT NOT NULL CHECK (date(op_date) = op_date),
    owner_id     INTEGER NOT NULL REFERENCES users(id),
    amount       INTEGER NOT NULL CHECK (amount > 0),
    description  TEXT NOT NULL CHECK (length(trim(description)) > 0),
    status       TEXT NOT NULL CHECK (status IN ('cash', 'pending', 'transferred')),
    approved_by  INTEGER REFERENCES users(id),
    approved_at  TEXT,
    client_token TEXT UNIQUE,
    version      INTEGER NOT NULL DEFAULT 1,
    created_by   INTEGER NOT NULL REFERENCES users(id),
    created_at   TEXT NOT NULL,
    updated_by   INTEGER REFERENCES users(id),
    updated_at   TEXT,
    deleted_by   INTEGER REFERENCES users(id),
    deleted_at   TEXT,
    CHECK ((status = 'transferred') = (approved_by IS NOT NULL AND approved_at IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS ix_payments_date ON payments(op_date);
CREATE INDEX IF NOT EXISTS ix_payments_owner ON payments(owner_id);

CREATE TABLE IF NOT EXISTS audit_log (
    id         INTEGER PRIMARY KEY,
    at         TEXT NOT NULL,
    user_id    INTEGER,
    action     TEXT NOT NULL,
    entity     TEXT NOT NULL,
    entity_id  INTEGER,
    old_json   TEXT,
    new_json   TEXT,
    note       TEXT
);
CREATE INDEX IF NOT EXISTS ix_audit_at ON audit_log(at);

CREATE TABLE IF NOT EXISTS login_attempts (
    id INTEGER PRIMARY KEY, username TEXT, at TEXT NOT NULL, ok INTEGER NOT NULL, ip TEXT
);
CREATE INDEX IF NOT EXISTS ix_login_attempts ON login_attempts(username, at);
"""

# المحفّزات والعروض تُحذف وتُعاد عند كل تشغيل لتكون دائماً بآخر تعريف
LOGIC = f"""
-- ======================================================= صلاحيات: سجلات الكاش والشبكة
CREATE TRIGGER entries_bi BEFORE INSERT ON entries BEGIN
    {deny('لا توجد جلسة مستخدم صالحة أو الحساب موقوف', f"{ROLE} IS NULL")}
    {deny('لا يمكن التسجيل باسم مستخدم آخر', "NEW.created_by IS NOT app_user()")}
    {deny('بيانات إدخال غير صالحة', "NEW.deleted_at IS NOT NULL OR NEW.version <> 1")}
END;

CREATE TRIGGER entries_bu BEFORE UPDATE ON entries BEGIN
    {deny('لا توجد جلسة مستخدم صالحة أو الحساب موقوف', f"{ROLE} IS NULL")}
    {deny('لا يحق لك تعديل أو حذف سجل أدخله محاسب آخر', f"{ROLE} <> 'admin' AND OLD.created_by <> app_user()")}
    {deny('لا يمكن تغيير نوع السجل أو صاحبه أو وقت إدخاله',
          "NEW.kind <> OLD.kind OR NEW.created_by <> OLD.created_by OR NEW.created_at IS NOT OLD.created_at OR NEW.client_token IS NOT OLD.client_token")}
    {deny('هذا السجل محذوف', f"OLD.deleted_at IS NOT NULL AND NOT ({ROLE} = 'admin' AND NEW.deleted_at IS NULL)")}
    {deny('يجب تسجيل اسم المستخدم المعدِّل', "NEW.updated_by IS NOT app_user() OR NEW.version <> OLD.version + 1")}
    {deny('يجب تسجيل اسم المستخدم الذي حذف', "NEW.deleted_at IS NOT NULL AND NEW.deleted_by IS NOT app_user()")}
END;

CREATE TRIGGER entries_bd BEFORE DELETE ON entries BEGIN
    SELECT RAISE(ABORT, 'PERM:الحذف النهائي ممنوع؛ يتم الحذف مع تسجيل أثره في سجل الرقابة');
END;

-- ======================================================= صلاحيات: المدفوعات
CREATE TRIGGER payments_bi BEFORE INSERT ON payments BEGIN
    {deny('لا توجد جلسة مستخدم صالحة أو الحساب موقوف', f"{ROLE} IS NULL")}
    {deny('لا يمكن تسجيل مدفوعات باسم مستخدم آخر', "NEW.owner_id IS NOT app_user() OR NEW.created_by IS NOT app_user()")}
    {deny('بيانات إدخال غير صالحة', "NEW.deleted_at IS NOT NULL OR NEW.version <> 1")}
    {deny('اعتماد التحويلات من صلاحية المدير فقط',
          f"NEW.status = 'transferred' AND ({ROLE} <> 'admin' OR NEW.approved_by IS NOT app_user())")}
END;

CREATE TRIGGER payments_bu BEFORE UPDATE ON payments BEGIN
    {deny('لا توجد جلسة مستخدم صالحة أو الحساب موقوف', f"{ROLE} IS NULL")}
    {deny('لا يحق لك تعديل مدفوعات محاسب آخر', f"{ROLE} <> 'admin' AND OLD.owner_id <> app_user()")}
    {deny('لا يمكن نقل الدفعة لمحاسب آخر',
          "NEW.owner_id <> OLD.owner_id OR NEW.created_by <> OLD.created_by OR NEW.created_at IS NOT OLD.created_at OR NEW.client_token IS NOT OLD.client_token")}
    {deny('هذه الدفعة محذوفة', f"OLD.deleted_at IS NOT NULL AND NOT ({ROLE} = 'admin' AND NEW.deleted_at IS NULL)")}
    {deny('الدفعة معتمدة (تم التحويل) ولا يعدّلها إلا المدير', f"{ROLE} <> 'admin' AND OLD.status = 'transferred'")}
    {deny('اعتماد التحويلات من صلاحية المدير فقط', f"{ROLE} <> 'admin' AND NEW.status = 'transferred'")}
    {deny('يجب تسجيل اسم المدير الذي اعتمد التحويل',
          "NEW.status = 'transferred' AND OLD.status <> 'transferred' AND NEW.approved_by IS NOT app_user()")}
    {deny('لا يمكن تغيير اسم من اعتمد التحويل',
          "NEW.status = 'transferred' AND OLD.status = 'transferred' AND (NEW.approved_by IS NOT OLD.approved_by OR NEW.approved_at IS NOT OLD.approved_at)")}
    {deny('يجب تسجيل اسم المستخدم المعدِّل', "NEW.updated_by IS NOT app_user() OR NEW.version <> OLD.version + 1")}
    {deny('يجب تسجيل اسم المستخدم الذي حذف', "NEW.deleted_at IS NOT NULL AND NEW.deleted_by IS NOT app_user()")}
END;

CREATE TRIGGER payments_bd BEFORE DELETE ON payments BEGIN
    SELECT RAISE(ABORT, 'PERM:الحذف النهائي ممنوع؛ يتم الحذف مع تسجيل أثره في سجل الرقابة');
END;

-- ======================================================= صلاحيات: المستخدمون
CREATE TRIGGER users_bi BEFORE INSERT ON users BEGIN
    {deny('إدارة المستخدمين من صلاحية المدير فقط', f"NOT (app_system() = 1 OR {ROLE} = 'admin')")}
END;

CREATE TRIGGER users_bu BEFORE UPDATE ON users BEGIN
    {deny('إدارة المستخدمين من صلاحية المدير فقط',
          f"""NOT (app_system() = 1 OR {ROLE} = 'admin'
               OR (OLD.id = app_user() AND OLD.active = 1 AND NEW.username = OLD.username AND NEW.full_name = OLD.full_name
                   AND NEW.role = OLD.role AND NEW.active = OLD.active AND NEW.created_at = OLD.created_at))""")}
    {deny('لا يمكن إيقاف أو تغيير صلاحية آخر مدير نشط',
          "OLD.role = 'admin' AND OLD.active = 1 AND (NEW.active = 0 OR NEW.role <> 'admin') AND (SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1 AND id <> OLD.id) = 0")}
    {deny('لا يمكنك إيقاف حسابك أو تغيير صلاحيتك بنفسك', "OLD.id = app_user() AND (NEW.active <> OLD.active OR NEW.role <> OLD.role)")}
END;

CREATE TRIGGER users_bd BEFORE DELETE ON users BEGIN
    SELECT RAISE(ABORT, 'PERM:لا يمكن حذف المستخدمين؛ استخدم الإيقاف بدلاً من ذلك');
END;

-- ======================================================= صلاحيات: الإعدادات
CREATE TRIGGER settings_bi BEFORE INSERT ON settings BEGIN
    {deny('الإعدادات من صلاحية المدير فقط', f"NOT (app_system() = 1 OR {ROLE} = 'admin')")}
END;
CREATE TRIGGER settings_bu BEFORE UPDATE ON settings BEGIN
    {deny('الإعدادات من صلاحية المدير فقط', f"NOT (app_system() = 1 OR {ROLE} = 'admin')")}
END;

-- ======================================================= سجل الرقابة: غير قابل للتعديل أو الحذف
CREATE TRIGGER audit_bi BEFORE INSERT ON audit_log BEGIN
    {deny('لا يمكن الكتابة في سجل الرقابة باسم مستخدم آخر', "NOT (app_system() = 1 OR NEW.user_id IS app_user())")}
END;
CREATE TRIGGER audit_bu BEFORE UPDATE ON audit_log BEGIN
    SELECT RAISE(ABORT, 'PERM:سجل الرقابة غير قابل للتعديل');
END;
CREATE TRIGGER audit_bd BEFORE DELETE ON audit_log BEGIN
    SELECT RAISE(ABORT, 'PERM:سجل الرقابة غير قابل للحذف');
END;
-- أي حركة مسجّلة ترفع رقم المراجعة ليتم تحديث شاشات جميع المستخدمين مباشرة
CREATE TRIGGER audit_ai AFTER INSERT ON audit_log BEGIN
    UPDATE meta SET value = CAST(value AS INTEGER) + 1 WHERE key = 'rev';
END;

-- ======================================================= التسجيل الرقابي التلقائي
CREATE TRIGGER entries_ai AFTER INSERT ON entries BEGIN
    INSERT INTO audit_log(at, user_id, action, entity, entity_id, new_json)
    VALUES (app_now(), app_user(), 'create', NEW.kind, NEW.id, {ENTRY_JSON.format(p='NEW')});
END;
CREATE TRIGGER entries_au AFTER UPDATE ON entries BEGIN
    INSERT INTO audit_log(at, user_id, action, entity, entity_id, old_json, new_json)
    SELECT app_now(), app_user(),
           CASE WHEN OLD.deleted_at IS NULL AND NEW.deleted_at IS NOT NULL THEN 'delete'
                WHEN OLD.deleted_at IS NOT NULL AND NEW.deleted_at IS NULL THEN 'restore'
                ELSE 'update' END,
           NEW.kind, NEW.id, {ENTRY_JSON.format(p='OLD')}, {ENTRY_JSON.format(p='NEW')};
END;

CREATE TRIGGER payments_ai AFTER INSERT ON payments BEGIN
    INSERT INTO audit_log(at, user_id, action, entity, entity_id, new_json)
    VALUES (app_now(), app_user(), 'create', 'payment', NEW.id, {PAY_JSON.format(p='NEW')});
END;
CREATE TRIGGER payments_au AFTER UPDATE ON payments BEGIN
    INSERT INTO audit_log(at, user_id, action, entity, entity_id, old_json, new_json)
    SELECT app_now(), app_user(),
           CASE WHEN OLD.deleted_at IS NULL AND NEW.deleted_at IS NOT NULL THEN 'delete'
                WHEN OLD.deleted_at IS NOT NULL AND NEW.deleted_at IS NULL THEN 'restore'
                WHEN NEW.status = 'transferred' AND OLD.status <> 'transferred' THEN 'approve'
                WHEN OLD.status = 'transferred' AND NEW.status <> 'transferred' THEN 'unapprove'
                ELSE 'update' END,
           'payment', NEW.id, {PAY_JSON.format(p='OLD')}, {PAY_JSON.format(p='NEW')};
END;

CREATE TRIGGER users_ai AFTER INSERT ON users BEGIN
    INSERT INTO audit_log(at, user_id, action, entity, entity_id, new_json)
    VALUES (app_now(), app_user(), 'create', 'user', NEW.id, {USER_JSON.format(p='NEW')});
END;
CREATE TRIGGER users_au AFTER UPDATE ON users
WHEN NEW.username IS NOT OLD.username OR NEW.full_name IS NOT OLD.full_name OR NEW.role IS NOT OLD.role
     OR NEW.active IS NOT OLD.active OR NEW.password_hash IS NOT OLD.password_hash BEGIN
    INSERT INTO audit_log(at, user_id, action, entity, entity_id, old_json, new_json, note)
    SELECT app_now(), app_user(),
           CASE WHEN OLD.active = 1 AND NEW.active = 0 THEN 'deactivate'
                WHEN OLD.active = 0 AND NEW.active = 1 THEN 'activate'
                WHEN NEW.password_hash IS NOT OLD.password_hash AND NEW.full_name IS OLD.full_name
                     AND NEW.role IS OLD.role AND NEW.username IS OLD.username THEN 'password'
                ELSE 'update' END,
           'user', NEW.id, {USER_JSON.format(p='OLD')}, {USER_JSON.format(p='NEW')},
           CASE WHEN NEW.password_hash IS NOT OLD.password_hash THEN 'تم تغيير كلمة المرور' END;
END;

CREATE TRIGGER settings_au AFTER UPDATE ON settings WHEN NEW.value IS NOT OLD.value BEGIN
    INSERT INTO audit_log(at, user_id, action, entity, entity_id, old_json, new_json)
    VALUES (app_now(), app_user(), 'update', 'settings', NULL,
            json_object(OLD.key, OLD.value), json_object(NEW.key, NEW.value));
END;

-- ======================================================= عروض القراءة الآمنة
CREATE VIEW v_me AS
    SELECT id, role FROM users WHERE id = app_user() AND active = 1;

-- سجلات الكاش والشبكة: يراها الجميع. الملاحظات تظهر لمن أدخل السجل وللمدير فقط.
CREATE VIEW v_entries AS
    SELECT e.id, e.kind, e.op_date, e.cash, e.cash_remaining, e.network, (e.cash + e.network) AS revenue,
           e.created_by, u.full_name AS accountant_name, e.created_at, e.updated_at, e.version,
           CASE WHEN r.role = 'admin' OR e.created_by = r.id THEN e.notes END AS notes,
           CASE WHEN r.role = 'admin' OR e.created_by = r.id THEN 1 ELSE 0 END AS is_owner_view,
           ub.full_name AS updated_by_name
    FROM entries e
    JOIN v_me r
    JOIN users u ON u.id = e.created_by
    LEFT JOIN users ub ON ub.id = e.updated_by
    WHERE e.deleted_at IS NULL;

-- المدفوعات: المدير يرى الكل، والمحاسب يرى مدفوعاته فقط
CREATE VIEW v_payments AS
    SELECT p.id, p.op_date, p.owner_id, u.full_name AS accountant_name, p.amount, p.description, p.status,
           p.approved_by, a.full_name AS approved_by_name, p.approved_at, p.created_at, p.updated_at, p.version,
           ub.full_name AS updated_by_name
    FROM payments p
    JOIN v_me r
    JOIN users u ON u.id = p.owner_id
    LEFT JOIN users a ON a.id = p.approved_by
    LEFT JOIN users ub ON ub.id = p.updated_by
    WHERE p.deleted_at IS NULL
      AND (r.role = 'admin' OR p.owner_id = r.id);

CREATE VIEW v_users AS
    SELECT u.id, u.full_name, u.role, u.active,
           CASE WHEN r.role = 'admin' OR u.id = r.id THEN u.username END AS username,
           CASE WHEN r.role = 'admin' THEN u.created_at END AS created_at,
           CASE WHEN r.role = 'admin' THEN u.must_change_password END AS must_change_password
    FROM users u JOIN v_me r
    WHERE r.role = 'admin' OR u.role = 'accountant' OR u.id = r.id;

CREATE VIEW v_audit AS
    SELECT l.*, u.full_name AS user_name
    FROM audit_log l JOIN v_me r LEFT JOIN users u ON u.id = l.user_id
    WHERE r.role = 'admin';
"""

DEFAULT_SETTINGS = {
    "org_name": "اسم المنشأة",
    "currency": "ر.س",
    "org_subtitle": "",
    "logo": "",
}


def _run_script(conn, script):
    """تنفيذ نص SQL جملةً جملة داخل المعاملة الحالية (executescript ينهي المعاملة)."""
    buf = ""
    for line in script.splitlines(keepends=True):
        buf += line
        if sqlite3.complete_statement(buf):
            if buf.strip():
                conn.execute(buf)
            buf = ""
    if buf.strip():
        raise ValueError("SQL غير مكتمل")


def _columns(conn, table):
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]


def _drop_logic(conn):
    for kind, name in conn.execute("SELECT type, name FROM sqlite_master WHERE type IN ('trigger', 'view')").fetchall():
        conn.execute(f'DROP {kind.upper()} IF EXISTS "{name}"')


def _migrate_v1(conn):
    """ترقية قاعدة بيانات النسخة الأولى (عملية واحدة تجمع الكاش والشبكة والدفعة) إلى النسخة الثانية.
    عمليات نفس اليوم تُدمج في سجل كاش واحد وسجل شبكة واحد، وتصبح كل دفعة مستقلة وبيانها ملاحظة العملية."""
    conn.execute("ALTER TABLE entries RENAME TO entries_v1")
    conn.execute("ALTER TABLE payments RENAME TO payments_v1")
    for ix in ("ix_entries_date", "ix_entries_user", "ux_payments_entry", "ix_payments_owner"):
        conn.execute(f"DROP INDEX IF EXISTS {ix}")
    _run_script(conn, TABLES)
    rows = [dict(r) for r in conn.execute("SELECT * FROM entries_v1 ORDER BY op_date, created_at, id")]
    merged = 0
    by_day = {}
    for r in rows:
        if r["deleted_at"]:
            continue
        by_day.setdefault(r["op_date"], []).append(r)
    for day, items in by_day.items():
        notes = " | ".join(x["notes"] for x in items if x["notes"]) or None
        cash_items = [x for x in items if x["cash"] or x["cash_remaining"]]
        net_items = [x for x in items if x["network"]]
        merged += max(0, len(cash_items) - 1) + max(0, len(net_items) - 1)
        if cash_items:
            f = cash_items[0]
            conn.execute(
                "INSERT INTO entries(kind, op_date, cash, cash_remaining, notes, created_by, created_at, updated_by, updated_at) "
                "VALUES ('cash', ?, ?, ?, ?, ?, ?, ?, ?)",
                (day, sum(x["cash"] for x in cash_items), sum(x["cash_remaining"] for x in cash_items), notes,
                 f["created_by"], f["created_at"], f["updated_by"], f["updated_at"]))
        if net_items:
            f = net_items[0]
            conn.execute(
                "INSERT INTO entries(kind, op_date, network, notes, created_by, created_at, updated_by, updated_at) "
                "VALUES ('network', ?, ?, ?, ?, ?, ?, ?)",
                (day, sum(x["network"] for x in net_items), None if cash_items else notes,
                 f["created_by"], f["created_at"], f["updated_by"], f["updated_at"]))
    for p in conn.execute("""SELECT p.*, e.op_date, e.notes AS entry_notes, e.deleted_at AS entry_deleted
                             FROM payments_v1 p JOIN entries_v1 e ON e.id = p.entry_id""").fetchall():
        desc = (p["entry_notes"] or "").strip() or "دفعة مرحّلة من النسخة السابقة"
        deleted_at = p["deleted_at"] or p["entry_deleted"]
        conn.execute(
            "INSERT INTO payments(id, op_date, owner_id, amount, description, status, approved_by, approved_at, version, "
            "created_by, created_at, updated_by, updated_at, deleted_by, deleted_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (p["id"], p["op_date"], p["owner_id"], p["amount"], desc, p["status"], p["approved_by"], p["approved_at"],
             p["version"], p["owner_id"], p["created_at"], p["updated_by"], p["updated_at"],
             p["deleted_by"] or p["owner_id"] if deleted_at else None, deleted_at))
    conn.execute("DROP TABLE payments_v1")
    conn.execute("DROP TABLE entries_v1")
    conn.execute("INSERT INTO audit_log(at, user_id, action, entity, note) VALUES (?, NULL, 'migrate', 'system', ?)",
                 (now_str(), f"ترقية النظام: فصل الكاش والشبكة والمدفوعات. سجلات أيام مدمجة: {merged}"))


def init_db(path, admin_password_hash):
    """إنشاء قاعدة البيانات (أو ترقيتها) وحساب المدير الأول عند التشغيل لأول مرة."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = connect(path)
    conn.execute("PRAGMA journal_mode=WAL")
    set_system()
    created = False
    try:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute("BEGIN IMMEDIATE")
        try:
            _drop_logic(conn)
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            needs_v1_migration = "entries" in tables and "kind" not in _columns(conn, "entries")
            if needs_v1_migration:
                _migrate_v1(conn)
            else:
                _run_script(conn, TABLES)
            _run_script(conn, LOGIC)
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', ?)", (SCHEMA_VERSION,))
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        conn.execute("PRAGMA foreign_keys=ON")
        with transaction(conn):
            for k, v in DEFAULT_SETTINGS.items():
                conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (k, v))
            if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
                conn.execute(
                    "INSERT INTO users(username, full_name, password_hash, role, must_change_password, created_at) "
                    "VALUES ('admin', 'المدير', ?, 'admin', 1, ?)",
                    (admin_password_hash, now_str()),
                )
                created = True
    finally:
        clear_context()
        conn.close()
    return created


def backup_db(path, dest):
    src = sqlite3.connect(path, timeout=20)
    dst = sqlite3.connect(dest)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
