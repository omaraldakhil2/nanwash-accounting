"""
اختبار شامل للنظام (النسخة 2): مدير + محاسبان.
يتحقق من الصلاحيات (عبر الواجهة البرمجية ومباشرة على قاعدة البيانات)، ومنع تكرار الكاش/الشبكة في اليوم،
والبيان الإلزامي للمدفوعات، وحساب الصافي، والتقارير، والتصدير، والشعار، والرقابة، وترقية بيانات النسخة الأولى.
تشغيل:  python tests/test_system.py
"""
import io
import json
import os
import sqlite3
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="acc-test-")
os.environ["APP_DATA_DIR"] = TMP
os.environ["APP_DB"] = os.path.join(TMP, "test.db")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as appmod  # noqa: E402
import database as dbm  # noqa: E402

appmod.setup()
app = appmod.app
app.testing = True

PASSED, FAILED = [], []


def check(name, cond, detail=""):
    (PASSED if cond else FAILED).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"   ← {detail}"))


H = {"X-Requested-With": "fetch"}


class Client:
    def __init__(self, username, password):
        self.c = app.test_client()
        r = self.post("/api/login", {"username": username, "password": password})
        assert r.status_code == 200, (username, r.get_json())
        self.login_json = r.get_json()

    def get(self, url):
        return self.c.get(url)

    def post(self, url, data=None):
        return self.c.post(url, json=data or {}, headers=H)

    def put(self, url, data):
        return self.c.put(url, json=data, headers=H)

    def delete(self, url):
        return self.c.delete(url, headers=H)

    def j(self, url):
        r = self.get(url)
        assert r.status_code == 200, (url, r.status_code, r.get_json())
        return r.get_json()


TODAY = dbm.today_str()
FIRST = TODAY[:8] + "01"
SECOND = TODAY[:8] + "02"
MONTH_Q = f"year={TODAY[:4]}&month={int(TODAY[5:7])}"
assert TODAY[8:] >= "04", "شغّل الاختبار بعد اليوم الرابع من الشهر"

print("\n== 1) الدخول وتغيير كلمة المرور الإجباري")
admin = Client("admin", "admin123")
check("المدير الأول مطالب بتغيير كلمة المرور", admin.login_json["must_change_password"] is True)
check("لا وصول للبيانات قبل تغيير كلمة المرور", admin.get("/api/dashboard").status_code == 403)
check("تغيير كلمة مرور المدير", admin.post("/api/change-password", {"current": "admin123", "new": "Admin#2026"}).status_code == 200)
check("طلب كتابة بدون ترويسة الحماية يُرفض (CSRF)", admin.c.post("/api/users", json={}).status_code == 403)

print("\n== 2) المدير ينشئ محاسبين")
for u, n in (("ahmad", "أحمد المحاسب"), ("sara", "سارة المحاسبة")):
    check(f"إنشاء حساب {n}", admin.post("/api/users", {"username": u, "full_name": n, "role": "accountant", "password": "temp123"}).status_code == 201)
acc1 = Client("ahmad", "temp123")
acc1.post("/api/change-password", {"current": "temp123", "new": "ahmad#1"})
acc2 = Client("sara", "temp123")
acc2.post("/api/change-password", {"current": "temp123", "new": "sara#1"})
check("المحاسبان دخلا وغيّرا كلمة المرور", acc1.get("/api/dashboard").status_code == 200 and acc2.get("/api/dashboard").status_code == 200)
ids = {u["username"]: u["id"] for u in admin.j("/api/users")["rows"]}

print("\n== 3) الكاش والشبكة: سجل واحد في اليوم للمنشأة كلها")


def rec(cl, kind, day=TODAY, **kw):
    return cl.post("/api/entries", dict(kind=kind, op_date=day, **kw))


r = rec(acc1, "cash", cash="1,000.50", cash_remaining="100", notes="ملاحظة أحمد على الكاش", client_token="tok-c1")
check("أحمد يسجل كاش اليوم", r.status_code == 201, r.get_json())
cash_id = r.get_json()["id"]
r = rec(acc1, "cash", cash="1,000.50", cash_remaining="100", client_token="tok-c1")
check("إعادة إرسال نفس النموذج لا تكرر التسجيل", r.status_code == 200 and r.get_json().get("already_saved"))
r = rec(acc2, "cash", cash="500")
check("سارة لا تستطيع تسجيل كاش ثانٍ لنفس اليوم", r.status_code == 409 and r.get_json().get("day_taken") and "أحمد المحاسب" in r.get_json()["error"], r.get_json())
r = rec(acc1, "cash", cash="10")
check("ولا أحمد نفسه يكرر الكاش في نفس اليوم", r.status_code == 409)
r = rec(admin, "cash", cash="10")
check("ولا المدير يكرر الكاش في نفس اليوم", r.status_code == 409)
r = rec(acc2, "network", network="700", notes="ملاحظة سارة على الشبكة")
check("سارة تسجل الشبكة لليوم", r.status_code == 201)
net_id = r.get_json()["id"]
check("لا يمكن تكرار الشبكة في نفس اليوم", rec(acc1, "network", network="5").status_code == 409)
st = acc1.j(f"/api/day-status?date={TODAY}")
check("حالة اليوم: الكاش والشبكة مسجلان ومن سجلهما", st["cash"]["accountant_name"] == "أحمد المحاسب" and st["network"]["accountant_name"] == "سارة المحاسبة")
check("أرقام عربية مقبولة (٣٥٠٫٢٥) ليوم آخر", rec(acc2, "cash", day=FIRST, cash="٣٥٠٫٢٥").status_code == 201)
check("رفض مبلغ سالب", rec(acc1, "network", day=SECOND, network="-5").status_code == 400)
check("رفض أكثر من منزلتين عشريتين", rec(acc1, "network", day=SECOND, network="1.005").status_code == 400)
check("رفض سجل بدون مبلغ", rec(acc1, "network", day=SECOND).status_code == 400)
check("رفض نوع غير معروف", rec(acc1, "other", day=SECOND, network="5").status_code == 400)
check("رفض تاريخ مستقبلي", rec(acc1, "network", day="2099-01-01", network="5").status_code == 400)
r = rec(acc1, "cash", day="2026-01-05", cash="10", network="999")
check("سجل الكاش يتجاهل أي مبلغ شبكة مرسل معه", r.status_code == 201 and admin.j(f"/api/entries/{r.get_json()['id']}")["entry"]["network"] == 0)

print("\n== 4) المدفوعات: عدة دفعات يومياً والبيان إلزامي")


def pay(cl, amount, desc, method="cash", day=TODAY, **kw):
    return cl.post("/api/payments", dict(op_date=day, amount=amount, description=desc, payment_method=method, **kw))


check("رفض دفعة بدون بيان", pay(acc1, "10", "").status_code == 400)
check("رفض بيان من مسافات فقط", pay(acc1, "10", "   ").status_code == 400)
check("رفض حالة (تم التحويل) عند الإدخال", pay(acc1, "10", "x", "transferred").status_code == 400)
r = pay(acc1, "200", "فاتورة كهرباء", "pending")
check("أحمد: دفعة بانتظار التحويل", r.status_code == 201)
p_a1 = r.get_json()["id"]
check("أحمد: دفعة ثانية نقدية في نفس اليوم", pay(acc1, "50", "أكياس", "cash").status_code == 201)
r = pay(acc1, "50", "أكياس", "cash", client_token="dupx")
check("دفعة مطابقة خلال دقائق تتطلب تأكيداً (409)", r.status_code == 409 and r.get_json().get("duplicate"))
check("بعد التأكيد تُسجل", pay(acc1, "50", "أكياس", "cash", client_token="dupx", confirm_duplicate=True).status_code == 201)
r = pay(acc2, "400", "مورد الخضار - سارة", "pending")
p_s1 = r.get_json()["id"]
check("سارة: دفعة بانتظار التحويل", r.status_code == 201)
check("سارة: دفعة نقدية", pay(acc2, "99", "نظافة - سارة", "cash").status_code == 201)

print("\n== 5) ما يراه المحاسب")
rows = {x["id"]: x for x in acc1.j(f"/api/entries?from={TODAY}&to={TODAY}")["rows"]}
check("أحمد يرى سجل الشبكة الذي سجّلته سارة", net_id in rows and rows[net_id]["network"] == 70000)
check("أحمد لا يرى ملاحظات سارة", rows[net_id]["notes"] is None)
check("أحمد لا يملك صلاحية تعديل سجل سارة", rows[net_id]["can_edit"] == 0)
pays = acc1.j(f"/api/payments?from={TODAY}&to={TODAY}")
check("شاشة المدفوعات: أحمد يرى مدفوعاته فقط (3)", {p["owner_id"] for p in pays["rows"]} == {ids["ahmad"]} and len(pays["rows"]) == 3)
check("إجمالي المعلق لأحمد = 200 فقط", pays["all_pending"]["amount"] == 20000)
check("فتح دفعة سارة مباشرة → غير موجودة", acc1.get(f"/api/payments/{p_s1}").status_code == 404)
d = acc1.j(f"/api/dashboard?from={TODAY}&to={TODAY}")
t = d["totals"]
check("لوحة أحمد: الكاش والشبكة والمتبقي للجميع", t["cash"] == 100050 and t["network"] == 70000 and t["remaining"] == 10000, t)
check("لوحة أحمد: الإيرادات = كاش + شبكة", t["revenue"] == 170050)
check("لوحة أحمد: المدفوعات = مدفوعاته فقط (300)", t["payments"] == 30000 and t["pay_pending"] == 20000, t)
check("لوحة أحمد: الصافي ومتبقي الكاش المحسوب غير ظاهرين (يكشفان مدفوعات الآخرين)",
      "net" not in t and "cash_after" not in t and "breakdown" not in d and not any("الصافي" in k["label"] for k in d["kpis"]))
check("لوحة أحمد: آخر المدفوعات له فقط", all(p["owner_id"] == ids["ahmad"] for p in d["recent_payments"]))
check("لوحة أحمد: حالة اليوم ظاهرة", d["today_status"]["cash"] and d["today_status"]["network"])


def leaks(obj):
    s = json.dumps(obj, ensure_ascii=False)
    return any(x in s for x in ("سارة السرية", "ملاحظة سارة", "مورد الخضار - سارة", "نظافة - سارة")) or \
        any(f'"{k}": {v}' in s or f'"{k}":{v}' in s for k in ("amount", "payments", "pay_pending", "pay_cash") for v in (40000, 9900, 49900))


for kind, q in (("daily", f"date={TODAY}"), ("monthly", MONTH_Q), ("remaining", f"from={TODAY}&to={TODAY}"),
                ("summary", f"from={TODAY}&to={TODAY}"), ("accountant", f"from={TODAY}&to={TODAY}")):
    rep = acc1.j(f"/api/reports/{kind}?{q}")
    check(f"تقرير ({kind}) لأحمد لا يكشف مدفوعات أو ملاحظات سارة ولا الصافي",
          not leaks(rep) and not any("الصافي" in k["label"] for k in rep["kpis"]))
check("لوحة أحمد لا تكشف شيئاً عن مدفوعات سارة", not leaks(d))

print("\n== 6) ما لا يستطيعه المحاسب")
v = admin.j(f"/api/entries/{net_id}")["entry"]["version"]
r = acc1.put(f"/api/entries/{net_id}", {"op_date": TODAY, "network": "1", "version": v})
check("أحمد لا يعدّل سجل شبكة سارة (رفض من قاعدة البيانات)", r.status_code == 403 and r.get_json().get("denied"), r.get_json())
check("أحمد لا يحذف سجل سارة", acc1.delete(f"/api/entries/{net_id}?version={v}").status_code == 403)
r = acc1.post("/api/payments/approve", {"ids": [p_a1]})
check("أحمد لا يعتمد تحويله (رفض من قاعدة البيانات)", r.status_code == 403 and "المدير" in r.get_json()["error"])
check("أحمد لا يعتمد تحويل سارة", acc1.post("/api/payments/approve", {"ids": [p_s1]}).status_code == 403)
vp = acc2.j(f"/api/payments/{p_s1}")["payment"]["version"]
check("أحمد لا يعدّل دفعة سارة", acc1.put(f"/api/payments/{p_s1}", {"op_date": TODAY, "amount": "1", "description": "x", "version": vp}).status_code in (403, 404))
check("أحمد لا يحذف دفعة سارة", acc1.delete(f"/api/payments/{p_s1}?version={vp}").status_code in (403, 404))
va = acc1.j(f"/api/payments/{p_a1}")["payment"]["version"]
r = acc1.put(f"/api/payments/{p_a1}", {"op_date": TODAY, "amount": "200", "description": "فاتورة كهرباء", "payment_method": "transferred", "version": va})
check("أحمد لا يغيّر الحالة إلى (تم التحويل) بالتعديل", r.status_code in (400, 403))
for url in ("/api/users", "/api/audit", "/api/backups", f"/api/reports/performance?from={TODAY}&to={TODAY}",
            f"/api/reports/accountant?user_id={ids['sara']}&from={TODAY}&to={TODAY}"):
    check(f"أحمد ممنوع من {url.split('?')[0]}", acc1.get(url).status_code == 403)
check("أحمد لا يغيّر الإعدادات", acc1.put("/api/settings", {"org_name": "x"}).status_code == 403)
check("أحمد لا يرفع شعاراً", acc1.c.post("/api/settings/logo", data={}, headers=H).status_code == 403)

print("\n== 7) المدير: الاعتماد وحساب الصافي")
check("المدير يرى مدفوعات الجميع (5)", len(admin.j(f"/api/payments?from={TODAY}&to={TODAY}")["rows"]) == 5)
check("المدير يرى ملاحظات الجميع", admin.j(f"/api/entries/{net_id}")["entry"]["notes"] == "ملاحظة سارة على الشبكة")
check("المدير يعتمد تحويل أحمد", admin.post("/api/payments/approve", {"ids": [p_a1]}).get_json()["approved"] == 1)
pa = admin.j(f"/api/payments/{p_a1}")["payment"]
check("تسجيل اسم المدير ووقت الاعتماد", pa["status"] == "transferred" and pa["approved_by_name"] == "المدير" and pa["approved_at"])
t = admin.j(f"/api/dashboard?from={TODAY}&to={TODAY}")["totals"]
# كاش 1000.50 − نقدية (50+50+99) = 801.50 ؛ الصافي = 801.50 + 700 − 200 (المحوّل) = 1301.50 ؛ معلّق سارة 400 لا يُخصم
check("متبقي الكاش المحسوب = الكاش − المدفوعات النقدية", t["cash_after"] == 100050 - 19900, t)
check("الصافي = متبقي الكاش + الشبكة − المحوّلة", t["net"] == 80150 + 70000 - 20000, t)
check("المدفوعات المعلّقة لا تُخصم من الصافي", t["pay_pending"] == 40000 and t["net"] == 130150)
rep = admin.j(f"/api/reports/daily?date={TODAY}")
bd = {r["item"]: r["amount"] for r in rep["sections"][0]["rows"]}
check("التقرير اليومي: جدول توضيح الصافي صحيح", bd["= متبقي الكاش المحسوب"] == 80150 and bd["= الصافي"] == 130150)
check("المتبقي اليدوي يبقى ظاهراً بجانب المحسوب", any(k["label"].startswith("المتبقي من الكاش") and k["value"] == 10000 for k in rep["kpis"]))
va = acc1.j(f"/api/payments/{p_a1}")["payment"]["version"]
check("أحمد لا يعدّل دفعة معتمدة", acc1.put(f"/api/payments/{p_a1}", {"op_date": TODAY, "amount": "250", "description": "x",
                                                                     "payment_method": "transferred", "version": va}).status_code == 403)
check("أحمد لا يحذف دفعة معتمدة", acc1.delete(f"/api/payments/{p_a1}?version={va}").status_code == 403)
check("المدير يعدّل مبلغ دفعة معتمدة وتبقى معتمدة",
      admin.put(f"/api/payments/{p_a1}", {"op_date": TODAY, "amount": "210", "description": "فاتورة كهرباء", "payment_method": "transferred", "version": va}).status_code == 200
      and admin.j(f"/api/payments/{p_a1}")["payment"]["status"] == "transferred")
check("المدير يلغي الاعتماد", admin.post(f"/api/payments/{p_a1}/unapprove").status_code == 200)
admin.post("/api/payments/approve", {"ids": [p_a1]})

print("\n== 8) تعديل وحذف ذاتي + سجل الرقابة")
v = acc2.j(f"/api/entries/{net_id}")["entry"]["version"]
check("سارة تعدّل سجل الشبكة", acc2.put(f"/api/entries/{net_id}", {"op_date": TODAY, "network": "750", "notes": "ملاحظة سارة على الشبكة", "version": v}).status_code == 200)
check("تعارض النسخ: تعديل بنسخة قديمة يُرفض (409)", acc2.put(f"/api/entries/{net_id}", {"op_date": TODAY, "network": "1", "version": v}).status_code == 409)
c2 = rec(acc2, "cash", day=SECOND, cash="20")
cid2 = c2.get_json()["id"]
v2 = acc2.j(f"/api/entries/{cid2}")["entry"]["version"]
r = acc2.put(f"/api/entries/{cid2}", {"op_date": TODAY, "cash": "20", "version": v2})
check("تغيير تاريخ سجل إلى يوم مسجل مسبقاً يُرفض", r.status_code == 409 and r.get_json().get("day_taken"))
check("سارة تحذف سجلها", acc2.delete(f"/api/entries/{cid2}?version={v2}").status_code == 200)
check("بعد الحذف يمكن تسجيل كاش ذلك اليوم من جديد", rec(acc1, "cash", day=SECOND, cash="30").status_code == 201)
r = admin.post(f"/api/entries/{cid2}/restore")
check("الاسترجاع يُرفض إن وُجد سجل آخر لنفس اليوم", r.status_code == 409)
vs = acc2.j(f"/api/payments/{p_s1}")["payment"]["version"]
check("سارة تحذف دفعتها", acc2.delete(f"/api/payments/{p_s1}?version={vs}").status_code == 200)
check("المدير يسترجع الدفعة", admin.post(f"/api/payments/{p_s1}/restore").status_code == 200)
audit = admin.j(f"/api/audit?from={TODAY}&to={TODAY}")["rows"]
upd = [a for a in audit if a["entity"] == "network" and a["entity_id"] == net_id and a["action"] == "update"]
check("السجل: تعديل الشبكة باسم سارة مع القديم والجديد",
      upd and upd[0]["user_name"] == "سارة المحاسبة" and json.loads(upd[0]["old_json"])["network"] == 70000 and json.loads(upd[0]["new_json"])["network"] == 75000)
check("السجل: حذف الدفعة مسجل", any(a["entity"] == "payment" and a["entity_id"] == p_s1 and a["action"] == "delete" for a in audit))
check("السجل: اعتماد التحويل باسم المدير", any(a["action"] == "approve" and a["user_name"] == "المدير" for a in audit))
check("السجل: البيان محفوظ في أثر الدفعة", any(a["entity"] == "payment" and "فاتورة كهرباء" in (a["new_json"] or "") for a in audit))

print("\n== 9) الحماية على مستوى قاعدة البيانات (تجاوز الواجهة تماماً)")
conn = dbm.connect(os.environ["APP_DB"])
dbm.set_user(ids["ahmad"])


def db_denied(sql, args=()):
    try:
        conn.execute(sql, args)
        return False
    except sqlite3.DatabaseError as ex:
        return "PERM:" in str(ex) or "UNIQUE" in str(ex) or "CHECK" in str(ex)


check("SQL: أحمد يعتمد دفعة سارة → مرفوض", db_denied(
    "UPDATE payments SET status='transferred', approved_by=?, approved_at='x', version=version+1, updated_by=? WHERE id=?", (ids["ahmad"], ids["ahmad"], p_s1)))
check("SQL: أحمد يسجل دفعة باسم سارة → مرفوض", db_denied(
    "INSERT INTO payments(op_date, owner_id, amount, description, status, created_by, created_at) VALUES (?, ?, 1, 'x', 'cash', ?, 'x')", (TODAY, ids["sara"], ids["ahmad"])))
check("SQL: دفعة بدون بيان → مرفوض", db_denied(
    "INSERT INTO payments(op_date, owner_id, amount, description, status, created_by, created_at) VALUES (?, ?, 1, ' ', 'cash', ?, 'x')", (TODAY, ids["ahmad"], ids["ahmad"])))
check("SQL: كاش ثانٍ لنفس اليوم → مرفوض", db_denied(
    "INSERT INTO entries(kind, op_date, cash, created_by, created_at) VALUES ('cash', ?, 1, ?, 'x')", (TODAY, ids["ahmad"])))
check("SQL: أحمد يعدّل سجل سارة → مرفوض", db_denied("UPDATE entries SET network=1, version=version+1, updated_by=? WHERE id=?", (ids["ahmad"], net_id)))
check("SQL: حذف نهائي → مرفوض", db_denied("DELETE FROM payments WHERE id=?", (p_a1,)))
check("SQL: حذف سجل الرقابة → مرفوض", db_denied("DELETE FROM audit_log"))
check("SQL: أحمد يرقّي نفسه مديراً → مرفوض", db_denied("UPDATE users SET role='admin' WHERE id=?", (ids["ahmad"],)))
check("عرض المدفوعات الآمن لأحمد = مدفوعاته فقط", {r["owner_id"] for r in conn.execute("SELECT owner_id FROM v_payments")} == {ids["ahmad"]})
check("عرض سجل الرقابة لأحمد = فارغ", conn.execute("SELECT COUNT(*) FROM v_audit").fetchone()[0] == 0)
dbm.set_user(None)
check("بدون مستخدم: العروض لا تُرجع شيئاً", conn.execute("SELECT COUNT(*) FROM v_entries").fetchone()[0] == 0)
raw = sqlite3.connect(os.environ["APP_DB"])
try:
    raw.execute("UPDATE payments SET amount = 1")
    ok_raw = False
except sqlite3.DatabaseError:
    ok_raw = True
check("اتصال خارجي بدون هوية: الكتابة على المدفوعات مرفوضة", ok_raw)
raw.close()
conn.close()

print("\n== 10) دقة الحسابات والتقارير")
rec(acc2, "network", day=FIRST, network="5000")
rec(acc1, "network", day=SECOND, network="50.75")
pay(acc2, "100", "مصروف يوم 1", "cash", day=FIRST)
rep = admin.j(f"/api/reports/monthly?{MONTH_Q}")
days = rep["sections"][1]["rows"]
tot = rep["sections"][1]["totals"]
check("الشهري: الإيرادات = الكاش + الشبكة", tot["revenue"] == tot["cash"] + tot["network"])
check("الشهري: مجموع الأيام = الإجمالي", sum(d["revenue"] for d in days) == tot["revenue"])
check("الشهري: الصافي لكل يوم صحيح", all(d["net"] == d["cash"] - d["pay_cash"] + d["network"] - d["pay_transferred"] for d in days))
mt = admin.j(f"/api/dashboard?from={FIRST}&to={TODAY}")["totals"]
check("الشهري يطابق لوحة التحكم", mt["revenue"] == tot["revenue"] and mt["net"] == tot["net"] and mt["payments"] == tot["payments"])
ranked = rep["sections"][3]["rows"]
check("تحليل الأيام: الترتيب تنازلي", all(ranked[i]["revenue"] >= ranked[i + 1]["revenue"] for i in range(len(ranked) - 1)))
check("تحليل الأيام: أعلى يوم = يوم 1 (5350.25)", ranked[0]["op_date"] == FIRST and ranked[0]["revenue"] == 535025)
avg = [k for k in rep["kpis"] if k["label"].startswith("متوسط")][0]
check("تحليل الأيام: المتوسط صحيح", avg["value"] == round(sum(d["revenue"] for d in ranked) / len(ranked)))
chart = rep["sections"][2]
check("الرسم البياني يغطي أيام الشهر", len(chart["values"]) == int(TODAY[8:]) and sum(chart["values"]) == tot["revenue"])
perf = admin.j(f"/api/reports/performance?from={FIRST}&to={TODAY}")
check("أداء المحاسبين: مجموع المدفوعات = الإجمالي", perf["sections"][0]["totals"]["payments"] == mt["payments"])
st_ = admin.j(f"/api/reports/accountant?user_id={ids['ahmad']}&from={FIRST}&to={TODAY}")
check("كشف أحمد: سجلاته ومدفوعاته فقط", all(r["accountant_name"] == "أحمد المحاسب" for s in st_["sections"] for r in s["rows"]))

print("\n== 11) الشعار والطباعة والتصدير")
from PIL import Image  # noqa: E402
buf = io.BytesIO()
Image.new("RGB", (240, 120), (31, 95, 107)).save(buf, "PNG")
buf.seek(0)
r = admin.c.post("/api/settings/logo", data={"logo": (buf, "logo.png")}, headers=H, content_type="multipart/form-data")
check("المدير يرفع شعاراً", r.status_code == 200 and r.get_json()["settings"]["logo"])
r = admin.c.post("/api/settings/logo", data={"logo": (io.BytesIO(b"not an image"), "x.png")}, headers=H, content_type="multipart/form-data")
check("رفض ملف ليس صورة", r.status_code == 400)
check("الشعار متاح لصفحة الدخول", app.test_client().get("/logo").status_code == 200)
check("اسم المنشأة والشعار في /api/me قبل الدخول", app.test_client().get("/api/me").get_json()["settings"]["logo"])
from openpyxl import load_workbook  # noqa: E402
for kind, q in (("daily", f"date={TODAY}"), ("monthly", MONTH_Q), ("remaining", f"from={FIRST}&to={TODAY}"),
                ("summary", f"from={FIRST}&to={TODAY}"), ("performance", f"from={FIRST}&to={TODAY}"),
                ("accountant", f"user_id={ids['ahmad']}&from={FIRST}&to={TODAY}")):
    x = admin.get(f"/api/reports/{kind}?{q}&format=xlsx")
    wb = load_workbook(io.BytesIO(x.data))
    ok_x = x.status_code == 200 and wb.active.sheet_view.rightToLeft and len(wb.active._images) == 1
    p = admin.get(f"/api/reports/{kind}?{q}&format=pdf")
    hm = admin.get(f"/api/reports/{kind}?{q}&format=html&print=1").get_data(as_text=True)
    check(f"تصدير ({kind}): Excel + PDF + طباعة مع الشعار", ok_x and p.data[:4] == b"%PDF" and "/logo?v=" in hm and "window.print" in hm)
x = acc1.get(f"/api/reports/daily?date={TODAY}&format=xlsx")
vals = [c.value for row in load_workbook(io.BytesIO(x.data)).active.iter_rows() for c in row]
check("Excel الخاص بأحمد لا يحتوي مدفوعات سارة", 400.0 not in vals and "مورد الخضار - سارة" not in vals)
with open(os.path.join(TMP, "sample-daily.pdf"), "wb") as f:
    f.write(admin.get(f"/api/reports/daily?date={TODAY}&format=pdf").data)
with open(os.path.join(TMP, "sample-monthly.pdf"), "wb") as f:
    f.write(admin.get(f"/api/reports/monthly?{MONTH_Q}&format=pdf").data)
check("إزالة الشعار", admin.delete("/api/settings/logo").status_code == 200 and app.test_client().get("/logo").status_code == 404)

print("\n== 12) إدارة الحسابات والجلسات")
check("المدير لا يستطيع إيقاف نفسه", admin.put(f"/api/users/{ids['admin']}", {"active": 0}).status_code == 403)
check("المدير يوقف سارة", admin.put(f"/api/users/{ids['sara']}", {"active": 0}).status_code == 200)
check("جلسة سارة تنتهي فوراً", acc2.get("/api/dashboard").status_code == 401)
bad = app.test_client()
check("سارة لا تدخل وهي موقوفة", bad.post("/api/login", json={"username": "sara", "password": "sara#1"}, headers=H).status_code == 403)
admin.put(f"/api/users/{ids['sara']}", {"active": 1})
admin.post(f"/api/users/{ids['ahmad']}/password", {"password": "reset1"})
check("إعادة تعيين كلمة مرور أحمد تنهي جلسته", acc1.get("/api/dashboard").status_code == 401)
for _ in range(5):
    bad.post("/api/login", json={"username": "ahmad", "password": "wrong"}, headers=H)
check("قفل مؤقت بعد 5 محاولات خاطئة", bad.post("/api/login", json={"username": "ahmad", "password": "reset1"}, headers=H).status_code == 429)

print("\n== 13) النسخ الاحتياطي وحفظ البيانات")
r = admin.post("/api/backups")
check("إنشاء نسخة احتياطية", r.status_code == 200)
bk = sqlite3.connect(os.path.join(TMP, "backups", r.get_json()["name"]))
check("النسخة تحتوي البيانات", bk.execute("SELECT COUNT(*) FROM payments").fetchone()[0] >= 6)
bk.close()
check("منع تنزيل ملفات خارج مجلد النسخ", admin.get("/api/backups/..%2Fsecret.key").status_code in (404, 400))
appmod.setup()
admin2 = Client("admin", "Admin#2026")
check("البيانات محفوظة بعد إعادة التشغيل", len(admin2.j(f"/api/entries?from={FIRST}&to={TODAY}")["rows"]) >= 5)

print("\n== 14) ترقية بيانات النسخة الأولى")
V1 = os.path.join(TMP, "v1.db")
c = sqlite3.connect(V1)
c.executescript("""
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL); INSERT INTO meta VALUES ('rev','5'),('schema_version','1');
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE, full_name TEXT NOT NULL, password_hash TEXT NOT NULL,
  role TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, must_change_password INTEGER NOT NULL DEFAULT 1, session_version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, created_by INTEGER, updated_at TEXT, updated_by INTEGER);
CREATE TABLE entries (id INTEGER PRIMARY KEY, op_date TEXT NOT NULL, cash INTEGER NOT NULL DEFAULT 0, cash_remaining INTEGER NOT NULL DEFAULT 0,
  network INTEGER NOT NULL DEFAULT 0, notes TEXT, client_token TEXT UNIQUE, version INTEGER NOT NULL DEFAULT 1, created_by INTEGER NOT NULL,
  created_at TEXT NOT NULL, updated_by INTEGER, updated_at TEXT, deleted_by INTEGER, deleted_at TEXT);
CREATE INDEX ix_entries_date ON entries(op_date);
CREATE TABLE payments (id INTEGER PRIMARY KEY, entry_id INTEGER NOT NULL, owner_id INTEGER NOT NULL, amount INTEGER NOT NULL, status TEXT NOT NULL,
  approved_by INTEGER, approved_at TEXT, version INTEGER NOT NULL DEFAULT 1, created_by INTEGER NOT NULL, created_at TEXT NOT NULL,
  updated_by INTEGER, updated_at TEXT, deleted_by INTEGER, deleted_at TEXT);
CREATE UNIQUE INDEX ux_payments_entry ON payments(entry_id) WHERE deleted_at IS NULL;
CREATE TABLE audit_log (id INTEGER PRIMARY KEY, at TEXT NOT NULL, user_id INTEGER, action TEXT NOT NULL, entity TEXT NOT NULL, entity_id INTEGER,
  old_json TEXT, new_json TEXT, note TEXT);
CREATE TABLE login_attempts (id INTEGER PRIMARY KEY, username TEXT, at TEXT NOT NULL, ok INTEGER NOT NULL, ip TEXT);
CREATE TRIGGER old_trigger BEFORE DELETE ON audit_log BEGIN SELECT RAISE(ABORT, 'old'); END;
INSERT INTO users VALUES (1,'admin','المدير','x','admin',1,0,1,'2026-11-01',NULL,NULL,NULL),(2,'a','أحمد','x','accountant',1,0,1,'2026-11-01',1,NULL,NULL);
INSERT INTO entries(id, op_date, cash, cash_remaining, network, notes, created_by, created_at) VALUES
  (1,'2026-11-10',1000,100,500,'فاتورة ماء',2,'2026-11-10 10:00:00'),
  (2,'2026-11-10',300,0,0,NULL,2,'2026-11-10 12:00:00'),
  (3,'2026-11-10',0,0,0,'دفعة فقط',1,'2026-11-10 13:00:00'),
  (4,'2026-11-11',0,0,800,NULL,2,'2026-11-11 10:00:00');
INSERT INTO entries(id, op_date, cash, created_by, created_at, deleted_by, deleted_at) VALUES (5,'2026-11-11',999,2,'x',2,'2026-11-11 11:00:00');
INSERT INTO payments(id, entry_id, owner_id, amount, status, approved_by, approved_at, created_by, created_at) VALUES
  (1,1,2,200,'transferred',1,'2026-11-10 15:00:00',2,'2026-11-10 10:00:00'), (2,3,1,50,'cash',NULL,NULL,1,'2026-11-10 13:00:00'),
  (3,2,2,70,'pending',NULL,NULL,2,'2026-11-10 12:00:00');
""")
c.commit()
c.close()
dbm.init_db(V1, "x")
c = sqlite3.connect(V1)
c.row_factory = sqlite3.Row
e = {(r["op_date"], r["kind"]): dict(r) for r in c.execute("SELECT * FROM entries WHERE deleted_at IS NULL")}
check("ترقية: عمليات يوم 10 دُمجت في سجل كاش واحد (1300، متبقي 100)", e[("2026-11-10", "cash")]["cash"] == 1300 and e[("2026-11-10", "cash")]["cash_remaining"] == 100)
check("ترقية: شبكة يوم 10 = 500 ويوم 11 = 800", e[("2026-11-10", "network")]["network"] == 500 and e[("2026-11-11", "network")]["network"] == 800)
check("ترقية: العملية المحذوفة لم تُحتسب", ("2026-11-11", "cash") not in e)
ps = {r["id"]: dict(r) for r in c.execute("SELECT * FROM payments")}
check("ترقية: المدفوعات مستقلة بتاريخها وحالتها واعتمادها", ps[1]["op_date"] == "2026-11-10" and ps[1]["status"] == "transferred" and ps[1]["approved_by"] == 1)
check("ترقية: بيان الدفعة من ملاحظة العملية أو نص افتراضي", ps[1]["description"] == "فاتورة ماء" and ps[3]["description"] == "دفعة مرحّلة من النسخة السابقة")
check("ترقية: رقم النسخة 2 والمحفزات الجديدة مفعّلة", c.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == "2"
      and c.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='trigger' AND name='old_trigger'").fetchone()[0] == 0
      and c.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='trigger'").fetchone()[0] >= 20)
check("ترقية: مسجلة في سجل الرقابة", c.execute("SELECT COUNT(*) FROM audit_log WHERE action='migrate'").fetchone()[0] == 1)
c.close()
dbm.init_db(V1, "x")
check("إعادة التشغيل بعد الترقية لا تكرر الترقية", sqlite3.connect(V1).execute("SELECT COUNT(*) FROM audit_log WHERE action='migrate'").fetchone()[0] == 1)

print(f"\nالنتيجة: {len(PASSED)} نجح، {len(FAILED)} فشل")
print("مجلد الاختبار:", TMP)
if FAILED:
    print("الفاشلة:", *FAILED, sep="\n - ")
    sys.exit(1)
