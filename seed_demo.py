"""
إنشاء بيانات تجريبية للتجربة فقط (لا تستخدمه على قاعدة بيانات حقيقية).
الاستخدام:
    APP_DATA_DIR=demo_data python tools/seed_demo.py
ثم:  APP_DATA_DIR=demo_data python app.py
الحسابات: admin / Admin#2026 — ahmad / ahmad#1 — sara / sara#1
"""
import os
import random
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as appmod  # noqa: E402
import database as dbm  # noqa: E402

appmod.setup()
app = appmod.app
H = {"X-Requested-With": "fetch"}


def client(u, p):
    c = app.test_client()
    r = c.post("/api/login", json={"username": u, "password": p}, headers=H)
    assert r.status_code == 200, r.get_json()
    return c


conn = dbm.connect(appmod.DB_PATH)
if conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]:
    sys.exit("قاعدة البيانات تحتوي عمليات بالفعل — لن يتم إضافة بيانات تجريبية.")
conn.close()

admin = app.test_client()
r = admin.post("/api/login", json={"username": "admin", "password": "admin123"}, headers=H)
if r.status_code == 200:
    admin.post("/api/change-password", json={"current": "admin123", "new": "Admin#2026"}, headers=H)
else:
    admin = client("admin", "Admin#2026")
admin.put("/api/settings", json={"org_name": "مؤسسة النخبة التجارية", "org_subtitle": "الفرع الرئيسي — الرياض", "currency": "ر.س"}, headers=H)
accs = {}
for u, n, p in (("ahmad", "أحمد العتيبي", "ahmad#1"), ("sara", "سارة القحطاني", "sara#1")):
    admin.post("/api/users", json={"username": u, "full_name": n, "role": "accountant", "password": "temp123"}, headers=H)
    c = client(u, "temp123")
    c.post("/api/change-password", json={"current": "temp123", "new": p}, headers=H)
    accs[u] = c

random.seed(7)
today = date.fromisoformat(dbm.today_str())
start = today.replace(day=1) - timedelta(days=20)
d = start
descs = ["فاتورة كهرباء", "مورد الخضار", "مصروفات نظافة", "صيانة المكيف", "أكياس وتغليف", "مورد اللحوم", "نقل بضاعة"]
names = list(accs)
while d <= today:
    if d.weekday() != 4 or random.random() < .3:  # الجمعة أقل نشاطاً
        who = random.choice(names)
        accs[who].post("/api/entries", json={"kind": "cash", "op_date": d.isoformat(), "cash": random.randint(1500, 7000),
                                             "cash_remaining": random.choice([0, random.randint(50, 600)])}, headers=H)
        accs[random.choice(names)].post("/api/entries", json={"kind": "network", "op_date": d.isoformat(),
                                                              "network": random.randint(3000, 12000)}, headers=H)
        for c in accs.values():
            for _ in range(random.choice([0, 0, 1, 2])):
                c.post("/api/payments", json={"op_date": d.isoformat(), "amount": random.randint(80, 900),
                                              "description": random.choice(descs),
                                              "payment_method": random.choice(["cash", "pending"]), "confirm_duplicate": True}, headers=H)
    d += timedelta(days=1)

pend = admin.get(f"/api/payments?from={start}&to={today}", headers=H).get_json()["rows"]
old = [p["id"] for p in pend if p["status"] == "pending" and p["op_date"] < (today - timedelta(days=4)).isoformat()]
admin.post("/api/payments/approve", json={"ids": old}, headers=H)
print("تم إنشاء البيانات التجريبية:", appmod.DB_PATH)
print("admin / Admin#2026   —   ahmad / ahmad#1   —   sara / sara#1")
