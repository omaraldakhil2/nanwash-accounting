"""
تشكيل الحروف العربية وترتيبها من اليمين لليسار لاستخدامها في ملفات PDF (ReportLab لا يشكّل العربية).
تنفيذ مستقل بدون مكتبات خارجية: يحوّل الحروف إلى أشكالها المتصلة (أول/وسط/آخر/منفصل)
ثم يرتب النص بصرياً مع الحفاظ على الأرقام والنصوص اللاتينية من اليسار لليمين.
"""
import re

# الحرف: (منفصل، آخر، أول، وسط) — None يعني أن الحرف لا يتصل بما بعده
_FORMS = {
    "ء": ("ﺀ", None, None, None),
    "آ": ("ﺁ", "ﺂ", None, None),
    "أ": ("ﺃ", "ﺄ", None, None),
    "ؤ": ("ﺅ", "ﺆ", None, None),
    "إ": ("ﺇ", "ﺈ", None, None),
    "ئ": ("ﺉ", "ﺊ", "ﺋ", "ﺌ"),
    "ا": ("ﺍ", "ﺎ", None, None),
    "ب": ("ﺏ", "ﺐ", "ﺑ", "ﺒ"),
    "ة": ("ﺓ", "ﺔ", None, None),
    "ت": ("ﺕ", "ﺖ", "ﺗ", "ﺘ"),
    "ث": ("ﺙ", "ﺚ", "ﺛ", "ﺜ"),
    "ج": ("ﺝ", "ﺞ", "ﺟ", "ﺠ"),
    "ح": ("ﺡ", "ﺢ", "ﺣ", "ﺤ"),
    "خ": ("ﺥ", "ﺦ", "ﺧ", "ﺨ"),
    "د": ("ﺩ", "ﺪ", None, None),
    "ذ": ("ﺫ", "ﺬ", None, None),
    "ر": ("ﺭ", "ﺮ", None, None),
    "ز": ("ﺯ", "ﺰ", None, None),
    "س": ("ﺱ", "ﺲ", "ﺳ", "ﺴ"),
    "ش": ("ﺵ", "ﺶ", "ﺷ", "ﺸ"),
    "ص": ("ﺹ", "ﺺ", "ﺻ", "ﺼ"),
    "ض": ("ﺽ", "ﺾ", "ﺿ", "ﻀ"),
    "ط": ("ﻁ", "ﻂ", "ﻃ", "ﻄ"),
    "ظ": ("ﻅ", "ﻆ", "ﻇ", "ﻈ"),
    "ع": ("ﻉ", "ﻊ", "ﻋ", "ﻌ"),
    "غ": ("ﻍ", "ﻎ", "ﻏ", "ﻐ"),
    "ف": ("ﻑ", "ﻒ", "ﻓ", "ﻔ"),
    "ق": ("ﻕ", "ﻖ", "ﻗ", "ﻘ"),
    "ك": ("ﻙ", "ﻚ", "ﻛ", "ﻜ"),
    "ل": ("ﻝ", "ﻞ", "ﻟ", "ﻠ"),
    "م": ("ﻡ", "ﻢ", "ﻣ", "ﻤ"),
    "ن": ("ﻥ", "ﻦ", "ﻧ", "ﻨ"),
    "ه": ("ﻩ", "ﻪ", "ﻫ", "ﻬ"),
    "و": ("ﻭ", "ﻮ", None, None),
    "ى": ("ﻯ", "ﻰ", None, None),
    "ي": ("ﻱ", "ﻲ", "ﻳ", "ﻴ"),
    "ـ": ("ـ", "ـ", "ـ", "ـ"),
}
# لام + ألف → (منفصل، آخر)
_LAM_ALEF = {
    "آ": ("ﻵ", "ﻶ"),
    "أ": ("ﻷ", "ﻸ"),
    "إ": ("ﻹ", "ﻺ"),
    "ا": ("ﻻ", "ﻼ"),
}
_HARAKAT = re.compile("[ً-ْٰ]")
_MIRROR = {"(": ")", ")": "(", "[": "]", "]": "[", "{": "}", "}": "{", "<": ">", ">": "<", "«": "»", "»": "«"}
_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def _joins_next(ch):
    f = _FORMS.get(ch)
    return bool(f and f[2] is not None)


def _is_joiner(ch):
    return ch in _FORMS


def shape(text):
    """تحويل الحروف إلى أشكالها المتصلة (الترتيب المنطقي محفوظ)."""
    text = _HARAKAT.sub("", text)
    # دمج لام-ألف
    tokens = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "ل" and i + 1 < len(text) and text[i + 1] in _LAM_ALEF:
            tokens.append(("LA", text[i + 1]))
            i += 2
        else:
            tokens.append(("C", ch))
            i += 1

    def joins_next(tok):
        return tok[0] == "C" and _joins_next(tok[1])

    def is_joiner(tok):
        return tok[0] == "LA" or _is_joiner(tok[1])

    out = []
    for idx, tok in enumerate(tokens):
        prev = tokens[idx - 1] if idx > 0 else None
        nxt = tokens[idx + 1] if idx + 1 < len(tokens) else None
        connect_prev = prev is not None and joins_next(prev) and is_joiner(tok)
        if tok[0] == "LA":
            iso, fin = _LAM_ALEF[tok[1]]
            out.append(fin if connect_prev else iso)
            continue
        ch = tok[1]
        forms = _FORMS.get(ch)
        if not forms:
            out.append(ch)
            continue
        connect_next = nxt is not None and _joins_next(ch) and is_joiner(nxt)
        iso, fin, ini, med = forms
        if connect_prev and connect_next:
            out.append(med)
        elif connect_prev:
            out.append(fin or iso)
        elif connect_next:
            out.append(ini)
        else:
            out.append(iso)
    return "".join(out)


def _cls(ch):
    o = ord(ch)
    if 0x0600 <= o <= 0x06FF or 0xFB50 <= o <= 0xFDFF or 0xFE70 <= o <= 0xFEFF:
        return "R"
    if ch.isalnum():
        return "L"
    return "N"


def visual(text):
    """تشكيل + ترتيب بصري لسطر داخل فقرة اتجاهها من اليمين لليسار."""
    if text is None:
        return ""
    text = str(text).translate(_AR_DIGITS)
    if not any(_cls(c) == "R" for c in text):
        return text  # نص لاتيني/أرقام فقط
    s = shape(text)
    classes = [_cls(c) for c in s]
    # حسم الرموز المحايدة: بين حرفين لاتينيين/رقمين تبقى من اليسار لليمين، وإلا تتبع اتجاه الفقرة (يمين)
    n = len(s)
    i = 0
    while i < n:
        if classes[i] == "N":
            j = i
            while j < n and classes[j] == "N":
                j += 1
            left = classes[i - 1] if i > 0 else "R"
            right = classes[j] if j < n else "R"
            res = "L" if (left == "L" and right == "L") else "R"
            for k in range(i, j):
                classes[k] = res
            i = j
        else:
            i += 1
    runs = []
    for ch, c in zip(s, classes):
        if runs and runs[-1][0] == c:
            runs[-1][1].append(ch)
        else:
            runs.append([c, [ch]])
    out = []
    for c, chars in reversed(runs):
        if c == "R":
            out.append("".join(_MIRROR.get(x, x) for x in reversed(chars)))
        else:
            out.append("".join(chars))
    return "".join(out)
