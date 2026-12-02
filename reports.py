"""
التقارير والتحليلات. جميع الاستعلامات تمر عبر العروض الآمنة (v_entries / v_payments / v_users)،
فتُطبَّق الصلاحيات تلقائياً: المحاسب يرى الكاش والشبكة والمتبقي للجميع، ومدفوعاته هو فقط.

قواعد الاحتساب (بدون ازدواج):
  الإيرادات            = الكاش + الشبكة
  المتبقي من الكاش     = المبلغ الذي يُدخله المحاسب يدوياً (يُعرض كما هو)
  متبقي الكاش (محسوب) = الكاش − المدفوعات النقدية
  الصافي               = متبقي الكاش (محسوب) + الشبكة − المدفوعات المحوّلة
  المدفوعات بانتظار التحويل لا تُخصم من الصافي حتى يعتمدها المدير.
جميع المبالغ أعداد صحيحة بالهللة.
"""
import calendar
from datetime import date, timedelta

STATUS_LABELS = {"cash": "كاش", "pending": "بانتظار التحويل", "transferred": "تم التحويل"}
KIND_LABELS = {"cash": "كاش", "network": "شبكة"}
WEEKDAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
NET_LABEL = "الصافي بعد المدفوعات المحوّلة"
CASH_AFTER_LABEL = "متبقي الكاش بعد المدفوعات النقدية"


class ReportError(Exception):
    pass


def col(key, label, type="text"):
    return {"key": key, "label": label, "type": type}


def weekday_name(d):
    return WEEKDAYS[date.fromisoformat(d).weekday()]


def period_label(d1, d2):
    if d1 == d2:
        return f"{weekday_name(d1)} {d1}"
    return f"من {d1} إلى {d2}"


# ------------------------------------------------------------------ تجميعات أساسية
def entry_totals(conn, d1, d2, uid=None):
    sql = ("SELECT COALESCE(SUM(cash),0) AS cash, COALESCE(SUM(cash_remaining),0) AS remaining, "
           "COALESCE(SUM(network),0) AS network, SUM(kind = 'cash') AS cash_records, SUM(kind = 'network') AS network_records "
           "FROM v_entries WHERE op_date BETWEEN ? AND ?")
    args = [d1, d2]
    if uid:
        sql += " AND created_by = ?"
        args.append(uid)
    r = dict(conn.execute(sql, args).fetchone())
    r["cash_records"] = r["cash_records"] or 0
    r["network_records"] = r["network_records"] or 0
    r["revenue"] = r["cash"] + r["network"]
    return r


def pay_totals(conn, d1, d2, uid=None):
    sql = "SELECT status, COALESCE(SUM(amount),0) AS s, COUNT(*) AS n FROM v_payments WHERE op_date BETWEEN ? AND ?"
    args = [d1, d2]
    if uid:
        sql += " AND owner_id = ?"
        args.append(uid)
    sql += " GROUP BY status"
    out = {"pay_cash": 0, "pay_pending": 0, "pay_transferred": 0, "pay_count": 0, "pending_count": 0}
    for r in conn.execute(sql, args):
        out["pay_" + r["status"]] = r["s"]
        out["pay_count"] += r["n"]
        if r["status"] == "pending":
            out["pending_count"] = r["n"]
    out["payments"] = out["pay_cash"] + out["pay_pending"] + out["pay_transferred"]
    return out


def add_net(t):
    t["cash_after"] = t["cash"] - t["pay_cash"]
    t["net"] = t["cash_after"] + t["network"] - t["pay_transferred"]
    return t


def totals(conn, d1, d2, uid=None):
    t = entry_totals(conn, d1, d2, uid)
    t.update(pay_totals(conn, d1, d2, uid))
    return add_net(t)


def standard_kpis(t, is_admin, own_payments_label=False):
    p = "مدفوعاتي" if own_payments_label else "المدفوعات"
    k = [
        {"label": "إجمالي الإيرادات (كاش + شبكة)", "value": t["revenue"], "type": "money", "tone": "primary"},
        {"label": "إجمالي الكاش", "value": t["cash"], "type": "money"},
        {"label": "إجمالي الشبكة (نقاط البيع)", "value": t["network"], "type": "money"},
        {"label": "المتبقي من الكاش (المُدخل)", "value": t["remaining"], "type": "money", "tone": "warn"},
        {"label": f"إجمالي {p}", "value": t["payments"], "type": "money"},
        {"label": f"{p} النقدية", "value": t["pay_cash"], "type": "money"},
        {"label": f"{p} بانتظار التحويل", "value": t["pay_pending"], "type": "money", "tone": "pending"},
        {"label": f"{p} المحوّلة", "value": t["pay_transferred"], "type": "money", "tone": "done"},
    ]
    if is_admin:
        k.append({"label": CASH_AFTER_LABEL, "value": t["cash_after"], "type": "money"})
        k.append({"label": NET_LABEL, "value": t["net"], "type": "money", "tone": "primary"})
    k.append({"label": "عدد المدفوعات" if is_admin else "عدد مدفوعاتي", "value": t["pay_count"], "type": "int"})
    return k


def net_breakdown(t, title="توضيح الصافي"):
    """جدول يوضح خطوات احتساب الصافي (للمدير)."""
    rows = [
        {"item": "إجمالي الكاش", "sign": "", "amount": t["cash"]},
        {"item": "يُخصم: المدفوعات النقدية", "sign": "−", "amount": t["pay_cash"]},
        {"item": "= متبقي الكاش المحسوب", "sign": "=", "amount": t["cash_after"], "_strong": True},
        {"item": "يُضاف: الشبكة (نقاط البيع)", "sign": "+", "amount": t["network"]},
        {"item": "يُخصم: المدفوعات المحوّلة", "sign": "−", "amount": t["pay_transferred"]},
        {"item": "= الصافي", "sign": "=", "amount": t["net"], "_strong": True},
    ]
    return {
        "kind": "table", "title": title,
        "columns": [col("item", "البند"), col("amount", "المبلغ", "money")],
        "rows": rows, "totals": None,
        "note": (f"للمقارنة: المتبقي من الكاش كما أدخله المحاسب = {t['remaining'] / 100:,.2f}. "
                 f"المدفوعات بانتظار التحويل ({t['pay_pending'] / 100:,.2f}) لا تُخصم حتى تُعتمد."),
    }


def _records(conn, d1, d2, uid=None):
    sql = ("SELECT id, kind, op_date, substr(created_at, 12, 5) AS time, accountant_name, created_by, cash, cash_remaining, "
           "network, notes FROM v_entries WHERE op_date BETWEEN ? AND ?")
    args = [d1, d2]
    if uid:
        sql += " AND created_by = ?"
        args.append(uid)
    sql += " ORDER BY op_date, kind, id"
    out = []
    for r in conn.execute(sql, args):
        d = dict(r)
        d["kind_label"] = KIND_LABELS[d["kind"]]
        d["amount"] = d["cash"] if d["kind"] == "cash" else d["network"]
        if d["kind"] != "cash":
            d["cash_remaining"] = None
        out.append(d)
    return out


def _payments(conn, d1, d2, uid=None, status=None):
    sql = ("SELECT id, op_date, substr(created_at, 12, 5) AS time, accountant_name, owner_id, description, amount, status, "
           "approved_by_name, approved_at FROM v_payments WHERE op_date BETWEEN ? AND ?")
    args = [d1, d2]
    if uid:
        sql += " AND owner_id = ?"
        args.append(uid)
    if status:
        sql += " AND status = ?"
        args.append(status)
    sql += " ORDER BY op_date, id"
    return [dict(r) for r in conn.execute(sql, args)]


RECORD_COLUMNS = [col("op_date", "التاريخ", "date"), col("kind_label", "النوع"), col("amount", "المبلغ", "money"),
                  col("cash_remaining", "المتبقي من الكاش", "money"), col("accountant_name", "سجّله"),
                  col("time", "الوقت"), col("notes", "ملاحظات")]
PAYMENT_COLUMNS = [col("op_date", "التاريخ", "date"), col("time", "الوقت"), col("accountant_name", "المحاسب"),
                   col("description", "البيان"), col("amount", "المبلغ", "money"), col("status", "الحالة", "status"),
                   col("approved_by_name", "اعتمد التحويل")]


def _by_accountant(conn, user, d1, d2):
    rows = {}

    def blank(uid, name):
        return {"uid": uid, "name": name, "cash_records": 0, "network_records": 0, "cash": 0, "network": 0,
                "remaining": 0, "revenue": 0, "payments": 0, "pay_count": 0, "pay_pending": 0,
                "pay_transferred": 0, "pay_cash": 0}

    for r in conn.execute(
        """SELECT created_by AS uid, accountant_name AS name, SUM(kind='cash') AS cr, SUM(kind='network') AS nr,
                  SUM(cash) AS cash, SUM(network) AS network, SUM(cash_remaining) AS remaining
           FROM v_entries WHERE op_date BETWEEN ? AND ? GROUP BY created_by""", (d1, d2)):
        d = rows.setdefault(r["uid"], blank(r["uid"], r["name"]))
        d.update(cash_records=r["cr"], network_records=r["nr"], cash=r["cash"], network=r["network"], remaining=r["remaining"])
        d["revenue"] = d["cash"] + d["network"]
    for r in conn.execute(
        "SELECT owner_id AS uid, accountant_name AS name, status, SUM(amount) AS s, COUNT(*) AS n FROM v_payments "
        "WHERE op_date BETWEEN ? AND ? GROUP BY owner_id, status", (d1, d2)):
        d = rows.setdefault(r["uid"], blank(r["uid"], r["name"]))
        d["pay_" + r["status"]] = r["s"]
        d["payments"] += r["s"]
        d["pay_count"] += r["n"]
    out = sorted(rows.values(), key=lambda d: (-d["revenue"], -d["payments"]))
    if user["role"] != "admin":  # إخفاء أعمدة المدفوعات لغير المستخدم الحالي
        for d in out:
            if d["uid"] != user["id"]:
                for k in ("payments", "pay_count", "pay_pending", "pay_transferred", "pay_cash"):
                    d[k] = None
    return out


def _sum_rows(rows, keys):
    return {k: sum((r.get(k) or 0) for r in rows) for k in keys}


def _base(title, user, settings, subtitle):
    return {
        "title": title,
        "subtitle": subtitle,
        "org": settings.get("org_name", ""),
        "org_subtitle": settings.get("org_subtitle", ""),
        "currency": settings.get("currency", ""),
        "has_logo": bool(settings.get("logo")),
        "generated_by": user["full_name"],
        "viewer_role": user["role"],
        "kpis": [],
        "sections": [],
    }


def _records_section(title, rows):
    return {"kind": "table", "title": title, "columns": RECORD_COLUMNS, "rows": rows,
            "totals": _sum_rows(rows, ["amount", "cash_remaining"]) if rows else None}


def _payments_section(title, rows, is_admin):
    return {"kind": "table", "title": title, "columns": PAYMENT_COLUMNS, "rows": rows,
            "totals": _sum_rows(rows, ["amount"]) if rows else None,
            "note": None if is_admin else "تظهر هنا مدفوعاتك فقط."}


# ------------------------------------------------------------------ 1) التقرير اليومي
def daily_report(conn, user, settings, day):
    is_admin = user["role"] == "admin"
    t = totals(conn, day, day)
    rep = _base("التقرير اليومي", user, settings, period_label(day, day))
    rep["kpis"] = standard_kpis(t, is_admin, own_payments_label=not is_admin)
    if is_admin:
        rep["sections"].append(net_breakdown(t))
    rep["sections"].append(_records_section("سجل الكاش والشبكة لليوم", _records(conn, day, day)))
    rep["sections"].append(_payments_section("مدفوعات اليوم", _payments(conn, day, day), is_admin))
    return rep


# ------------------------------------------------------------------ 2) التقرير الشهري + 3) تحليل الأيام
def _daily_series(conn, d1, d2):
    days = {}

    def blank(k):
        return {"op_date": k, "cash": 0, "network": 0, "remaining": 0, "revenue": 0,
                "pay_cash": 0, "pay_pending": 0, "pay_transferred": 0, "pay_count": 0}

    for r in conn.execute(
        "SELECT op_date, SUM(cash) AS cash, SUM(network) AS network, SUM(cash_remaining) AS remaining "
        "FROM v_entries WHERE op_date BETWEEN ? AND ? GROUP BY op_date", (d1, d2)):
        d = days.setdefault(r["op_date"], blank(r["op_date"]))
        d.update(cash=r["cash"], network=r["network"], remaining=r["remaining"])
    for r in conn.execute(
        "SELECT op_date, status, SUM(amount) AS s, COUNT(*) AS n FROM v_payments WHERE op_date BETWEEN ? AND ? "
        "GROUP BY op_date, status", (d1, d2)):
        d = days.setdefault(r["op_date"], blank(r["op_date"]))
        d["pay_" + r["status"]] = r["s"]
        d["pay_count"] += r["n"]
    for d in days.values():
        d["revenue"] = d["cash"] + d["network"]
        d["payments"] = d["pay_cash"] + d["pay_pending"] + d["pay_transferred"]
        add_net(d)
        d["weekday"] = weekday_name(d["op_date"])
    return days


def day_analysis(days_rows):
    """أعلى/أقل يوم، المتوسط، والترتيب — على الأيام التي سُجّلت فيها إيرادات."""
    active = [d for d in days_rows if d["revenue"] > 0]
    if not active:
        return None
    ranked = sorted(active, key=lambda d: (-d["revenue"], d["op_date"]))
    total = sum(d["revenue"] for d in active)
    return {"best": ranked[0], "worst": ranked[-1], "average": round(total / len(active)),
            "days": len(active), "ranked": ranked}


def _day_columns(is_admin, with_weekday=True):
    p = "المدفوعات" if is_admin else "مدفوعاتي"
    cols = [col("op_date", "التاريخ", "date")]
    if with_weekday:
        cols.append(col("weekday", "اليوم"))
    cols += [col("cash", "الكاش", "money"), col("network", "الشبكة", "money"), col("revenue", "الإيرادات", "money"),
             col("remaining", "المتبقي (المُدخل)", "money"), col("payments", p, "money"),
             col("pay_cash", "نقدية", "money"), col("pay_pending", "بانتظار التحويل", "money"),
             col("pay_transferred", "محوّلة", "money")]
    if is_admin:
        cols += [col("cash_after", "متبقي الكاش المحسوب", "money"), col("net", "الصافي", "money")]
    return cols


DAY_SUM_KEYS = ["cash", "network", "revenue", "remaining", "payments", "pay_cash", "pay_pending", "pay_transferred",
                "cash_after", "net"]


def monthly_report(conn, user, settings, year, month, today):
    is_admin = user["role"] == "admin"
    if not (1 <= month <= 12 and 2000 <= year <= 2100):
        raise ReportError("الشهر أو السنة غير صحيحة")
    last = calendar.monthrange(year, month)[1]
    d1, d2 = f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-{last:02d}"
    t = totals(conn, d1, d2)
    days = _daily_series(conn, d1, d2)
    rows = [days[k] for k in sorted(days)]
    an = day_analysis(rows)
    rep = _base("التقرير الشهري", user, settings, f"شهر {MONTHS[month - 1]} {year} — من {d1} إلى {d2}")
    rep["kpis"] = standard_kpis(t, is_admin, own_payments_label=not is_admin)
    if an:
        rep["kpis"] += [
            {"label": f"أعلى يوم إيراداً: {an['best']['weekday']} {an['best']['op_date']}", "value": an["best"]["revenue"], "type": "money", "tone": "done"},
            {"label": f"أقل يوم إيراداً: {an['worst']['weekday']} {an['worst']['op_date']}", "value": an["worst"]["revenue"], "type": "money", "tone": "warn"},
            {"label": f"متوسط الإيراد اليومي ({an['days']} يوم عمل)", "value": an["average"], "type": "money"},
        ]
    if is_admin:
        rep["sections"].append(net_breakdown(t, "توضيح الصافي للشهر"))
    rep["sections"].append({
        "kind": "table", "title": "الإيرادات اليومية", "columns": _day_columns(is_admin), "rows": rows,
        "totals": _sum_rows(rows, DAY_SUM_KEYS) if rows else None,
    })
    end = int(today[8:10]) if today[:7] == d1[:7] else last
    labels, values = [], []
    for dd in range(1, end + 1):
        k = f"{year:04d}-{month:02d}-{dd:02d}"
        labels.append(str(dd))
        values.append(days.get(k, {}).get("revenue", 0))
    rep["sections"].append({"kind": "chart", "title": "حركة الإيرادات خلال الشهر", "labels": labels, "values": values,
                            "average": an["average"] if an else 0})
    if an:
        ranked = [dict(d, rank=i + 1) for i, d in enumerate(an["ranked"])]
        rep["sections"].append({
            "kind": "table", "title": "ترتيب الأيام من الأعلى دخلاً إلى الأقل",
            "columns": [col("rank", "الترتيب", "int"), col("op_date", "التاريخ", "date"), col("weekday", "اليوم"),
                        col("revenue", "الإيرادات", "money"), col("cash", "الكاش", "money"), col("network", "الشبكة", "money")],
            "rows": ranked, "totals": None,
            "note": "المتوسط والترتيب محسوبان على الأيام التي سُجّلت فيها إيرادات.",
        })
    return rep


# ------------------------------------------------------------------ 4) تحليل المبالغ المتبقية
def remaining_report(conn, user, settings, d1, d2):
    is_admin = user["role"] == "admin"
    t = totals(conn, d1, d2)
    rep = _base("تحليل المبالغ المتبقية والتحويلات", user, settings, period_label(d1, d2))
    p = "" if is_admin else " (مدفوعاتي)"
    rep["kpis"] = [
        {"label": "المتبقي من الكاش (المُدخل)", "value": t["remaining"], "type": "money", "tone": "warn"},
        {"label": "إجمالي المبالغ التي لم يتم تحويلها" + p, "value": t["pay_pending"], "type": "money", "tone": "pending"},
        {"label": "إجمالي المبالغ التي تم تحويلها" + p, "value": t["pay_transferred"], "type": "money", "tone": "done"},
        {"label": "عدد التحويلات المعلقة" + p, "value": t["pending_count"], "type": "int"},
    ]
    if is_admin:
        rep["kpis"] += [{"label": CASH_AFTER_LABEL, "value": t["cash_after"], "type": "money"},
                        {"label": NET_LABEL, "value": t["net"], "type": "money", "tone": "primary"}]
        rep["sections"].append(net_breakdown(t))
    days = _daily_series(conn, d1, d2)
    rows = [days[k] for k in sorted(days)]
    cols = [col("op_date", "التاريخ", "date"), col("weekday", "اليوم"), col("remaining", "المتبقي (المُدخل)", "money"),
            col("pay_pending", "لم يتم تحويله", "money"), col("pay_transferred", "تم تحويله", "money")]
    if is_admin:
        cols += [col("cash_after", "متبقي الكاش المحسوب", "money"), col("net", "الصافي", "money")]
    rep["sections"].append({
        "kind": "table", "title": "كشف المبالغ المتبقية حسب التاريخ", "columns": cols, "rows": rows,
        "totals": _sum_rows(rows, ["remaining", "pay_pending", "pay_transferred", "cash_after", "net"]) if rows else None,
        "note": None if is_admin else "مبالغ التحويل في هذا الكشف هي مدفوعاتك فقط.",
    })
    acc = _by_accountant(conn, user, d1, d2)
    sec = {
        "kind": "table", "title": "كشف المبالغ المتبقية حسب المحاسب",
        "columns": [col("name", "المحاسب"), col("remaining", "المتبقي من الكاش (سجّله)", "money"),
                    col("pay_pending", "لم يتم تحويله", "money"), col("pay_transferred", "تم تحويله", "money")],
        "rows": acc,
        "totals": _sum_rows(acc, ["remaining"] + (["pay_pending", "pay_transferred"] if is_admin else [])) if acc else None,
    }
    if not is_admin:
        sec["note"] = "مبالغ التحويل تظهر لك فقط ولا تظهر لبقية المحاسبين."
    rep["sections"].append(sec)
    rep["sections"].append(_payments_section("تفاصيل المدفوعات بانتظار التحويل", _payments(conn, d1, d2, status="pending"), is_admin))
    return rep


# ------------------------------------------------------------------ كشف تفصيلي لمحاسب
def accountant_statement(conn, user, settings, uid, d1, d2):
    is_admin = user["role"] == "admin"
    if not is_admin and uid != user["id"]:
        raise ReportError("لا يحق لك عرض كشف محاسب آخر")
    u = conn.execute("SELECT id, full_name FROM v_users WHERE id = ?", (uid,)).fetchone()
    if not u:
        raise ReportError("المحاسب غير موجود")
    t = totals(conn, d1, d2, uid)
    rep = _base(f"كشف تفصيلي للمحاسب: {u['full_name']}", user, settings, period_label(d1, d2))
    rep["kpis"] = [
        {"label": "الكاش الذي سجّله", "value": t["cash"], "type": "money"},
        {"label": "الشبكة التي سجّلها", "value": t["network"], "type": "money"},
        {"label": "المتبقي من الكاش (المُدخل)", "value": t["remaining"], "type": "money", "tone": "warn"},
        {"label": "إجمالي المدفوعات", "value": t["payments"], "type": "money"},
        {"label": "المدفوعات النقدية", "value": t["pay_cash"], "type": "money"},
        {"label": "بانتظار التحويل", "value": t["pay_pending"], "type": "money", "tone": "pending"},
        {"label": "تم تحويلها", "value": t["pay_transferred"], "type": "money", "tone": "done"},
        {"label": "عدد المدفوعات", "value": t["pay_count"], "type": "int"},
    ]
    rep["sections"].append(_records_section("سجلات الكاش والشبكة التي أدخلها", _records(conn, d1, d2, uid)))
    pays = _payments(conn, d1, d2, uid)
    rep["sections"].append({"kind": "table", "title": "المدفوعات", "columns": PAYMENT_COLUMNS, "rows": pays,
                            "totals": _sum_rows(pays, ["amount"]) if pays else None})
    return rep


# ------------------------------------------------------------------ ملخص الإيرادات والمتبقي
def summary_report(conn, user, settings, d1, d2):
    is_admin = user["role"] == "admin"
    t = totals(conn, d1, d2)
    rep = _base("ملخص الإيرادات والمبالغ المتبقية", user, settings, period_label(d1, d2))
    rep["kpis"] = standard_kpis(t, is_admin, own_payments_label=not is_admin)
    if is_admin:
        rep["sections"].append(net_breakdown(t))
    days = _daily_series(conn, d1, d2)
    rows = [days[k] for k in sorted(days)]
    rep["sections"].append({
        "kind": "table", "title": "الملخص حسب التاريخ", "columns": _day_columns(is_admin), "rows": rows,
        "totals": _sum_rows(rows, DAY_SUM_KEYS) if rows else None,
    })
    return rep


# ------------------------------------------------------------------ أداء المحاسبين (للمدير)
def performance_report(conn, user, settings, d1, d2):
    if user["role"] != "admin":
        raise ReportError("تقرير الأداء متاح للمدير فقط")
    acc = _by_accountant(conn, user, d1, d2)
    known = {a["uid"] for a in acc}
    for u in conn.execute("SELECT id, full_name FROM v_users WHERE role = 'accountant' AND active = 1"):
        if u["id"] not in known:
            acc.append({"uid": u["id"], "name": u["full_name"], "cash_records": 0, "network_records": 0, "cash": 0,
                        "network": 0, "revenue": 0, "remaining": 0, "payments": 0, "pay_count": 0, "pay_pending": 0,
                        "pay_transferred": 0, "pay_cash": 0})
    rep = _base("أداء المحاسبين", user, settings, period_label(d1, d2))
    rep["kpis"] = standard_kpis(totals(conn, d1, d2), True)
    rep["sections"].append({
        "kind": "table", "title": "مقارنة أداء المحاسبين",
        "columns": [col("name", "المحاسب"), col("cash_records", "أيام الكاش", "int"), col("network_records", "أيام الشبكة", "int"),
                    col("cash", "الكاش المسجل", "money"), col("network", "الشبكة المسجلة", "money"),
                    col("remaining", "المتبقي", "money"), col("pay_count", "عدد المدفوعات", "int"),
                    col("payments", "المدفوعات", "money"), col("pay_pending", "بانتظار التحويل", "money"),
                    col("pay_transferred", "محوّلة", "money")],
        "rows": acc,
        "totals": _sum_rows(acc, ["cash_records", "network_records", "cash", "network", "remaining", "pay_count",
                                  "payments", "pay_pending", "pay_transferred"]) if acc else None,
    })
    rep["sections"].append({"kind": "chart", "title": "المدفوعات حسب المحاسب",
                            "labels": [a["name"] for a in acc], "values": [a["payments"] for a in acc], "average": 0})
    return rep


def week_bounds(day):
    """الأسبوع يبدأ يوم الأحد."""
    d = date.fromisoformat(day)
    start = d - timedelta(days=(d.weekday() + 1) % 7)
    return start.isoformat(), (start + timedelta(days=6)).isoformat()
