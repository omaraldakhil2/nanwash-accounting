"""تصدير التقارير: صفحة طباعة HTML، ملف Excel، ملف PDF — من نفس بنية التقرير."""
import html
import io
import os
import re

from reports import STATUS_LABELS

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def money(v):
    if v is None:
        return "—"
    s = f"{abs(v) / 100:,.2f}"
    return "-" + s if v < 0 else s


def fmt(v, t):
    if v is None or v == "":
        return "—" if t in ("money", "status") else ""
    if t == "money":
        return money(v)
    if t == "int":
        return f"{int(v):,}"
    if t == "pct":
        return f"{v}%"
    if t == "status":
        return STATUS_LABELS.get(v, str(v))
    return str(v)


# =================================================================== HTML (طباعة)
def _svg_chart(sec, width=760, height=260):
    vals = sec["values"]
    labels = sec["labels"]
    if not vals:
        return ""
    mx = max(vals) or 1
    n = len(vals)
    pad_l, pad_r, pad_t, pad_b = 70, 10, 15, 40
    w = width - pad_l - pad_r
    h = height - pad_t - pad_b
    bw = w / n
    parts = [f'<svg viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg" style="width:100%;height:auto;direction:ltr">']
    for i in range(5):
        y = pad_t + h - h * i / 4
        parts.append(f'<line x1="{pad_l}" x2="{width - pad_r}" y1="{y:.1f}" y2="{y:.1f}" stroke="#e3e8ef"/>')
        parts.append(f'<text x="{pad_l - 6}" y="{y + 4:.1f}" font-size="10" text-anchor="end" fill="#667">{money(mx * i / 4).split(".")[0]}</text>')
    # الأعمدة من اليمين لليسار (اليوم الأول على اليمين)
    for i, v in enumerate(vals):
        x = pad_l + w - (i + 1) * bw
        bh = h * v / mx
        parts.append(f'<rect x="{x + bw * 0.15:.1f}" y="{pad_t + h - bh:.1f}" width="{bw * 0.7:.1f}" height="{bh:.1f}" rx="2" fill="#2a7f8f"><title>{html.escape(labels[i])}: {money(v)}</title></rect>')
        if n <= 31 or i % 2 == 0:
            parts.append(f'<text x="{x + bw / 2:.1f}" y="{height - pad_b + 14}" font-size="{9 if n > 15 else 11}" text-anchor="middle" fill="#445">{html.escape(labels[i][:12])}</text>')
    avg = sec.get("average") or 0
    if avg:
        y = pad_t + h - h * avg / mx
        parts.append(f'<line x1="{pad_l}" x2="{width - pad_r}" y1="{y:.1f}" y2="{y:.1f}" stroke="#d98a1f" stroke-dasharray="5 4"/>')
        parts.append(f'<text x="{pad_l + 4}" y="{y - 5:.1f}" font-size="11" font-weight="bold" fill="#b0700f" stroke="#fff" stroke-width="4" paint-order="stroke">المتوسط {money(avg)}</text>')
    parts.append("</svg>")
    return "".join(parts)


_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?|\d{2}:\d{2}(?::\d{2})?)")


def to_html(rep, autoprint=False):
    def e(s):
        """تهريب + عزل التواريخ حتى لا تنقلب داخل النص العربي."""
        return _DATE_RE.sub(r'<bdi dir="ltr">\1</bdi>', html.escape(str(s)))
    logo_html = f'<img src="{html.escape(rep["_logo_url"])}" alt="" style="max-height:64px;max-width:150px">' if rep.get("_logo_url") else ""
    out = [f"""<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(rep['title'])} — {e(rep['org'])}</title>
<style>
@page {{ size: A4; margin: 12mm; }}
body {{ font-family: Tahoma, 'Segoe UI', 'Noto Sans Arabic', Arial, sans-serif; color:#1d2b36; margin:0; padding:18px; font-size:12px; }}
.head {{ display:flex; justify-content:space-between; align-items:flex-end; border-bottom:3px solid #2a7f8f; padding-bottom:10px; margin-bottom:14px; }}
.org {{ font-size:20px; font-weight:bold; color:#1f5f6b; }}
.title {{ font-size:16px; font-weight:bold; margin-top:4px; }}
.meta {{ font-size:11px; color:#556; text-align:left; line-height:1.7; }}
.kpis {{ display:grid; grid-template-columns:repeat(4,1fr); gap:6px; margin-bottom:14px; }}
.kpi {{ border:1px solid #d5dde5; border-radius:6px; padding:6px 8px; }}
.kpi .l {{ font-size:10px; color:#556; }} .kpi .v {{ font-size:14px; font-weight:bold; margin-top:2px; }}
h3 {{ font-size:13px; margin:16px 0 6px; color:#1f5f6b; }}
table {{ width:100%; border-collapse:collapse; font-size:11px; }}
th {{ background:#e7f1f3; color:#1f5f6b; padding:5px 4px; border:1px solid #c9d6dc; }}
td {{ padding:4px; border:1px solid #dde4e8; text-align:center; white-space:nowrap; }}
td.t {{ white-space:normal; }}
td.t {{ text-align:right; }}
tr.tot td {{ background:#f3f6f8; font-weight:bold; }}
.s-pending {{ color:#a15c00; font-weight:bold; }} .s-transferred {{ color:#1d7a46; font-weight:bold; }}
.note {{ font-size:10px; color:#667; margin-top:4px; }}
.foot {{ margin-top:18px; font-size:10px; color:#889; border-top:1px solid #dde; padding-top:6px; }}
.noprint {{ margin-bottom:12px; }}
.noprint button {{ font-family:inherit; font-size:14px; padding:8px 18px; border-radius:6px; border:0; background:#2a7f8f; color:#fff; cursor:pointer; }}
@media print {{ .noprint {{ display:none; }} body {{ padding:0; }} table {{ page-break-inside:auto; }} tr {{ page-break-inside:avoid; }} }}
</style></head><body>
<div class="noprint"><button onclick="window.print()">طباعة / حفظ PDF</button></div>
<div class="head"><div style="display:flex;gap:12px;align-items:center">{logo_html}<div><div class="org">{e(rep['org'])}</div>
{f'<div style="font-size:11px;color:#556">{e(rep["org_subtitle"])}</div>' if rep.get('org_subtitle') else ''}
<div class="title">{e(rep['title'])}</div></div></div>
<div class="meta">الفترة: {e(rep['subtitle'])}<br>تاريخ الإصدار: {e(rep.get('generated_at', ''))}<br>أصدره: {e(rep['generated_by'])}<br>العملة: {e(rep['currency'])}</div></div>"""]
    if rep["kpis"]:
        out.append('<div class="kpis">')
        for k in rep["kpis"]:
            out.append(f'<div class="kpi"><div class="l">{e(k["label"])}</div><div class="v">{e(fmt(k["value"], k["type"]))}</div></div>')
        out.append("</div>")
    for sec in rep["sections"]:
        out.append(f"<h3>{e(sec['title'])}</h3>")
        if sec["kind"] == "chart":
            out.append(_svg_chart(sec))
            continue
        cols = sec["columns"]
        out.append("<table><thead><tr>" + "".join(f"<th>{e(c['label'])}</th>" for c in cols) + "</tr></thead><tbody>")
        if not sec["rows"]:
            out.append(f'<tr><td colspan="{len(cols)}">لا توجد بيانات</td></tr>')
        for r in sec["rows"]:
            cells = []
            for c in cols:
                v = r.get(c["key"])
                cls = "t" if c["type"] == "text" else ""
                if c["type"] == "status" and v:
                    cls += f" s-{v}"
                cells.append(f'<td class="{cls}">{e(fmt(v, c["type"]))}</td>')
            out.append(('<tr class="tot">' if r.get("_strong") else "<tr>") + "".join(cells) + "</tr>")
        if sec.get("totals"):
            cells = []
            for i, c in enumerate(cols):
                if c["key"] in sec["totals"]:
                    cells.append(f"<td>{e(fmt(sec['totals'][c['key']], c['type']))}</td>")
                else:
                    cells.append("<td>الإجمالي</td>" if i == 0 else "<td></td>")
            out.append('<tr class="tot">' + "".join(cells) + "</tr>")
        out.append("</tbody></table>")
        if sec.get("note"):
            out.append(f'<div class="note">{e(sec["note"])}</div>')
    out.append(f'<div class="foot">الإيرادات = الكاش + الشبكة. المتبقي من الكاش والمدفوعات تُعرض مستقلة ولا تُحتسب مرتين. — {e(rep["org"])}</div>')
    if autoprint:
        out.append("<script>window.addEventListener('load',()=>setTimeout(()=>window.print(),300));</script>")
    out.append("</body></html>")
    return "".join(out)


# =================================================================== Excel
def to_xlsx(rep):
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, Reference
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "التقرير"
    ws.sheet_view.rightToLeft = True
    thin = Side(style="thin", color="C9D6DC")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    head_fill = PatternFill("solid", fgColor="E7F1F3")
    tot_fill = PatternFill("solid", fgColor="F3F6F8")
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    right = Alignment(horizontal="right", vertical="center", wrap_text=True)
    MONEY_FMT = "#,##0.00"

    max_cols = max([len(s["columns"]) for s in rep["sections"] if s["kind"] == "table"] + [4])
    row = 1
    tc = 1  # عمود بداية العناوين (يُزاح إذا وُجد شعار)
    if rep.get("_logo_path"):
        try:
            from openpyxl.drawing.image import Image as XLImage
            img = XLImage(rep["_logo_path"])
            ratio = 60 / max(img.height, 1)
            img.height, img.width = 60, int(img.width * ratio)
            ws.add_image(img, "A1")
            tc = 3
        except Exception:
            tc = 1
    ws.cell(row, tc, rep["org"]).font = Font(size=16, bold=True, color="1F5F6B")
    row += 1
    if rep.get("org_subtitle"):
        ws.cell(row, tc, rep["org_subtitle"]).font = Font(size=10, color="556677")
        row += 1
    ws.cell(row, tc, rep["title"]).font = Font(size=13, bold=True)
    row += 1
    ws.cell(row, tc, f"الفترة: {rep['subtitle']}")
    row += 1
    ws.cell(row, tc, f"تاريخ الإصدار: {rep.get('generated_at', '')} — أصدره: {rep['generated_by']} — العملة: {rep['currency']}").font = Font(size=9, color="667788")
    row += 2

    def setv(r, c, v, t):
        cell = ws.cell(r, c)
        if t == "money" and v is not None:
            cell.value = round(v / 100, 2)
            cell.number_format = MONEY_FMT
        elif t == "status":
            cell.value = STATUS_LABELS.get(v, v) if v else "—"
        elif t in ("int", "pct") and v is not None:
            cell.value = v
        elif v is None:
            cell.value = "—" if t == "money" else ""
        else:
            cell.value = v
        cell.alignment = right if t == "text" else center
        cell.border = border
        return cell

    if rep["kpis"]:
        ws.cell(row, 1, "المؤشرات").font = Font(bold=True, color="1F5F6B", size=12)
        row += 1
        for k in rep["kpis"]:
            c1 = ws.cell(row, 1, k["label"])
            c1.alignment = right
            c1.border = border
            c1.fill = head_fill
            ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=3)
            setv(row, 4, k["value"], k["type"]).font = Font(bold=True)
            row += 1
        row += 1

    chart_n = 0
    for sec in rep["sections"]:
        ws.cell(row, 1, sec["title"]).font = Font(bold=True, color="1F5F6B", size=12)
        row += 1
        if sec["kind"] == "chart":
            start = row
            ws.cell(row, 1, "البند").font = Font(bold=True)
            ws.cell(row, 2, "الإيرادات").font = Font(bold=True)
            for lab, v in zip(sec["labels"], sec["values"]):
                row += 1
                ws.cell(row, 1, lab)
                c = ws.cell(row, 2, round(v / 100, 2))
                c.number_format = MONEY_FMT
            ch = BarChart()
            ch.title = sec["title"]
            ch.y_axis.title = rep["currency"]
            ch.height, ch.width = 8, 22
            ch.add_data(Reference(ws, min_col=2, min_row=start, max_row=row), titles_from_data=True)
            ch.set_categories(Reference(ws, min_col=1, min_row=start + 1, max_row=row))
            ch.legend = None
            ws.add_chart(ch, f"D{start}")
            chart_n += 1
            row = max(row, start + 16) + 2
            continue
        cols = sec["columns"]
        for i, c in enumerate(cols, 1):
            cell = ws.cell(row, i, c["label"])
            cell.font = Font(bold=True, color="1F5F6B")
            cell.fill = head_fill
            cell.alignment = center
            cell.border = border
        row += 1
        if not sec["rows"]:
            ws.cell(row, 1, "لا توجد بيانات")
            row += 1
        for r in sec["rows"]:
            for i, c in enumerate(cols, 1):
                cell = setv(row, i, r.get(c["key"]), c["type"])
                if r.get("_strong"):
                    cell.font = Font(bold=True)
                    cell.fill = tot_fill
            row += 1
        if sec.get("totals"):
            for i, c in enumerate(cols, 1):
                if c["key"] in sec["totals"]:
                    cell = setv(row, i, sec["totals"][c["key"]], c["type"])
                else:
                    cell = setv(row, i, "الإجمالي" if i == 1 else "", "text")
                cell.font = Font(bold=True)
                cell.fill = tot_fill
            row += 1
        if sec.get("note"):
            ws.cell(row, 1, sec["note"]).font = Font(size=9, italic=True, color="667788")
            row += 1
        row += 1

    for i in range(1, max_cols + 1):
        ws.column_dimensions[get_column_letter(i)].width = 16
    ws.column_dimensions["A"].width = 22
    ws.page_setup.orientation = "landscape" if max_cols > 7 else "portrait"
    ws.page_setup.fitToWidth = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToHeight = 0
    ws.oddFooter.center.text = "صفحة &P من &N"
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


# =================================================================== PDF
_FONTS_READY = False


def _fonts():
    global _FONTS_READY
    if _FONTS_READY:
        return
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    pdfmetrics.registerFont(TTFont("AR", os.path.join(BASE_DIR, "fonts", "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("AR-B", os.path.join(BASE_DIR, "fonts", "DejaVuSans-Bold.ttf")))
    _FONTS_READY = True


def to_pdf(rep):
    from reportlab.graphics.charts.barcharts import VerticalBarChart
    from reportlab.graphics.shapes import Drawing
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Spacer, Table, TableStyle, KeepTogether
    from reportlab.platypus.flowables import Flowable

    from arabic_text import visual as V

    _fonts()
    max_cols = max([len(s["columns"]) for s in rep["sections"] if s["kind"] == "table"] + [4])
    pagesize = landscape(A4) if max_cols > 7 else A4
    W, H = pagesize
    margin = 12 * mm
    avail = W - 2 * margin
    TEAL = colors.HexColor("#1f5f6b")
    HEAD = colors.HexColor("#e7f1f3")
    GRID = colors.HexColor("#c9d6dc")

    class RText(Flowable):
        def __init__(self, text, size=11, bold=False, color=colors.black, space=4):
            super().__init__()
            self.text, self.size, self.bold, self.color, self.space = text, size, bold, color, space

        def wrap(self, aw, ah):
            self.aw = aw
            return aw, self.size + self.space

        def draw(self):
            self.canv.setFont("AR-B" if self.bold else "AR", self.size)
            self.canv.setFillColor(self.color)
            self.canv.drawRightString(self.aw, self.space / 2, V(self.text))

    from reportlab.pdfbase.pdfmetrics import stringWidth

    def fit(txt, font, size, width, min_size=5.5):
        """أكبر حجم خط يجعل النص يتسع في العرض المتاح."""
        while size > min_size and stringWidth(txt, font, size) > width:
            size -= 0.25
        return size

    def clip(s, n):
        s = str(s)
        return s if len(s) <= n else s[: n - 1] + "…"

    story = []
    if rep.get("_logo_path"):
        try:
            from reportlab.lib.utils import ImageReader
            from reportlab.platypus import Image as RLImage
            iw, ih = ImageReader(rep["_logo_path"]).getSize()
            lh = 48
            lw = min(iw * lh / max(ih, 1), 160)
            logo = RLImage(rep["_logo_path"], width=lw, height=lw * ih / max(iw, 1))
            logo.hAlign = "RIGHT"
            story.append(logo)
            story.append(Spacer(1, 4))
        except Exception:
            pass
    story.append(RText(rep["org"], 17, True, TEAL, 6))
    if rep.get("org_subtitle"):
        story.append(RText(rep["org_subtitle"], 9, False, colors.grey))
    story.append(RText(rep["title"], 14, True))
    story.append(RText(f"الفترة: {rep['subtitle']}", 10))
    story.append(RText(f"تاريخ الإصدار: {rep.get('generated_at', '')}  —  أصدره: {rep['generated_by']}  —  العملة: {rep['currency']}", 8.5, False, colors.grey))
    story.append(Spacer(1, 8))

    base_style = [
        ("FONT", (0, 0), (-1, -1), "AR", 8),
        ("GRID", (0, 0), (-1, -1), 0.4, GRID),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]

    if rep["kpis"]:
        per = 4 if pagesize == A4 else 5
        kdata = []
        for r_i in range(0, len(rep["kpis"]), per):
            chunk = rep["kpis"][r_i:r_i + per]
            row_cells = []
            for k in chunk:
                lab = V(clip(k["label"], 60))
                inner = Table([[lab], [fmt(k["value"], k["type"])]], colWidths=[avail / per - 6])
                inner.setStyle(TableStyle([("FONT", (0, 0), (0, 0), "AR", fit(lab, "AR", 7.5, avail / per - 14)), ("FONT", (0, 1), (0, 1), "AR-B", 11),
                                           ("TEXTCOLOR", (0, 0), (0, 0), colors.HexColor("#556677")),
                                           ("ALIGN", (0, 0), (-1, -1), "RIGHT"), ("TOPPADDING", (0, 0), (-1, -1), 1),
                                           ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
                row_cells.append(inner)
            row_cells += [""] * (per - len(row_cells))
            kdata.append(list(reversed(row_cells)))
        kt = Table(kdata, colWidths=[avail / per] * per)
        kt.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.4, GRID), ("INNERGRID", (0, 0), (-1, -1), 0.4, GRID),
                                ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story.append(kt)
        story.append(Spacer(1, 8))

    for sec in rep["sections"]:
        title = RText(sec["title"], 11.5, True, TEAL, 8)
        if sec["kind"] == "chart":
            vals = [v / 100 for v in sec["values"]]
            if not vals:
                continue
            dw, dh = avail, 190
            d = Drawing(dw, dh)
            bc = VerticalBarChart()
            bc.x, bc.y, bc.width, bc.height = 55, 30, dw - 70, dh - 45
            bc.data = [list(reversed(vals))]  # اليوم الأول على اليمين
            bc.categoryAxis.categoryNames = [V(clip(l, 12)) for l in reversed(sec["labels"])]
            bc.categoryAxis.labels.fontName = "AR"
            bc.categoryAxis.labels.fontSize = 6.5 if len(vals) > 15 else 8
            bc.valueAxis.labels.fontName = "AR"
            bc.valueAxis.labels.fontSize = 7
            bc.valueAxis.valueMin = 0
            bc.valueAxis.labelTextFormat = lambda v: f"{v:,.0f}"
            bc.bars[0].fillColor = colors.HexColor("#2a7f8f")
            bc.bars[0].strokeColor = None
            d.add(bc)
            story.append(KeepTogether([title, d]))
            story.append(Spacer(1, 6))
            continue
        cols = sec["columns"]
        rcols = list(reversed(cols))  # أول عمود على اليمين
        header = [V(c["label"]) for c in rcols]
        data = [header]
        for r in sec["rows"]:
            row = []
            for c in rcols:
                v = fmt(r.get(c["key"]), c["type"])
                if c["type"] == "text":
                    v = V(clip(v, 34))
                elif c["type"] == "status":
                    v = V(v)
                row.append(v)
            data.append(row)
        if not sec["rows"]:
            data.append([V("لا توجد بيانات")] + [""] * (len(cols) - 1))
        has_tot = bool(sec.get("totals"))
        if has_tot:
            row = []
            for c in rcols:
                if c["key"] in sec["totals"]:
                    row.append(fmt(sec["totals"][c["key"]], c["type"]))
                elif c is cols[0]:
                    row.append(V("الإجمالي"))
                else:
                    row.append("")
            data.append(row)
        # عرض الأعمدة: النصية أعرض
        weights = [2.2 if c["type"] == "text" else 1.0 for c in rcols]
        tw = sum(weights)
        widths = [avail * w / tw for w in weights]
        t = Table(data, colWidths=widths, repeatRows=1)
        fit_cmds = []
        for ri, row_ in enumerate(data):
            for ci, txt in enumerate(row_):
                if isinstance(txt, str) and txt:
                    font = "AR-B" if ri == 0 or (has_tot and ri == len(data) - 1) else "AR"
                    sz = fit(txt, font, 8, widths[ci] - 6)
                    if sz < 8:
                        fit_cmds.append(("FONTSIZE", (ci, ri), (ci, ri), sz))
        st = list(base_style) + [
            ("FONT", (0, 0), (-1, 0), "AR-B", 8),
            ("BACKGROUND", (0, 0), (-1, 0), HEAD),
            ("TEXTCOLOR", (0, 0), (-1, 0), TEAL),
        ]
        for i, c in enumerate(rcols):
            if c["type"] == "text":
                st.append(("ALIGN", (i, 1), (i, -1), "RIGHT"))
        for ri, r in enumerate(sec["rows"], 1):
            if r.get("_strong"):
                st += [("FONT", (0, ri), (-1, ri), "AR-B", 8.5), ("BACKGROUND", (0, ri), (-1, ri), colors.HexColor("#e7f1f3"))]
            elif ri % 2 == 0:
                st.append(("BACKGROUND", (0, ri), (-1, ri), colors.HexColor("#fafcfd")))
            for i, c in enumerate(rcols):
                if c["type"] == "status":
                    if r.get(c["key"]) == "pending":
                        st.append(("TEXTCOLOR", (i, ri), (i, ri), colors.HexColor("#a15c00")))
                    elif r.get(c["key"]) == "transferred":
                        st.append(("TEXTCOLOR", (i, ri), (i, ri), colors.HexColor("#1d7a46")))
        if has_tot:
            st += [("FONT", (0, -1), (-1, -1), "AR-B", 8), ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#f3f6f8"))]
        t.setStyle(TableStyle(st + fit_cmds))
        story.append(title)
        story.append(t)
        if sec.get("note"):
            story.append(RText(sec["note"], 7.5, False, colors.grey, 6))
        story.append(Spacer(1, 6))

    story.append(Spacer(1, 6))
    story.append(RText("الإيرادات = الكاش + الشبكة. المتبقي من الكاش والمدفوعات تُعرض مستقلة ولا تُحتسب مرتين.", 7.5, False, colors.grey))

    def on_page(canv, doc):
        canv.saveState()
        canv.setFont("AR", 7.5)
        canv.setFillColor(colors.grey)
        canv.drawRightString(W - margin, 7 * mm, V(f"{rep['org']} — {rep['title']}"))
        canv.drawString(margin, 7 * mm, V(f"صفحة {doc.page}"))
        canv.setStrokeColor(GRID)
        canv.line(margin, 10 * mm, W - margin, 10 * mm)
        canv.restoreState()

    bio = io.BytesIO()
    doc = SimpleDocTemplate(bio, pagesize=pagesize, leftMargin=margin, rightMargin=margin,
                            topMargin=margin, bottomMargin=14 * mm, title=rep["title"], author=rep["org"])
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return bio.getvalue()
