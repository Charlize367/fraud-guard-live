import re
import pymupdf
from datetime import datetime

# Reusable building blocks
CUR = r"(?:PHP|USD|EUR|GBP|₱|\$|€|£)?"
AMT = r"(-?\d[\d,]*\.\d{2})"                         # amounts must have decimals
SEP = r"[\s:#.\-]*"                                  # spaces/newlines/':' between label and value
ID = r"((?=[A-Z0-9/\-]*\d)[A-Z0-9][A-Z0-9/\-]*)"     # token containing at least one digit
DATE = (
    r"((?:\d{4}-\d{1,2}-\d{1,2})|"
    r"(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4})|"
    r"(?:\d{1,2}\s+[A-Za-z]{3,9}\.?\s+\d{4})|"
    r"(?:[A-Za-z]{3,9}\.?\s+\d{1,2},?\s+\d{4}))"
)

# Each pattern carries its own flags and has exactly one capture group.
PATTERNS = {
    # Invoice No., Invoice Number, Inv. No., Bill No.
    "invoice_number": (
        r"(?i)\b(?:invoice\s*(?:number|no\.?|num|#)|"
        r"inv\.?\s*(?:number|no\.?|#)|"
        r"bill\s*(?:number|no\.?|#))"
        + SEP + ID
    ),

    # Optional "Supplier:"-style label, otherwise the first line ending in a company suffix
    "supplier_name": (
        r"(?im)^[ \t]*(?:(?:supplier|vendor|from|sold\s+by|issued\s+by)\s*[:\-][ \t]*)?"
        r"([A-Z][^\n]{2,80}?\b(?:Corp(?:oration)?\.?|Inc\.?|LLC|L\.L\.C\.|Ltd\.?|Co\.?|"
        r"Company|Pte\.?(?:\s+Ltd\.?)?))"
        r"(?=[ \t]{2,}|[ \t]*$)"
    ),

    # Invoice Date, Issued, Bill Dt.
    "invoice_date": (
        r"(?i)\b(?:(?:invoice|inv\.?|billing|document)\s*date|issued(?:\s+on)?|"
        r"bill\s*(?:date|dt\.?))"
        + SEP + DATE
    ),

    # Due Date, Due, Pay By, Payment Due
    "due_date": (
        r"(?i)\b(?:due\s*date|payment\s*date|payable\s*date|pay\s*by|payment\s*due|due)(?![a-z])"
        + SEP + DATE
    ),

    # Purchase Order No., PO Reference, Customer PO No., P.O. Ref.
    "po_number": (
        r"(?i)\b(?:purchase\s*order|customer\s+PO|P\.\s?O\.|PO)(?![A-Za-z])"
        r"\s*(?:number|no\.?|num|reference|ref\.?|#)?"
        + SEP + ID
    ),

    # Subtotal, Subtotal after Line Discounts, Gross Charges, Net Amount/Sales
    "subtotal": (
        r"(?i)\b(?:sub\s*total(?:\s+after\s+(?:line\s+)?discounts?)?|gross\s+charges|"
        r"net\s+(?:amount|sales)(?:\s*[-(]\s*VATable(?:\s+Sales)?\)?)?|amount\s+before\s+tax)"
        r"\s*(?:\([^)]*\))?\s*[:\-]?\s*"
        r"(?:[^\n]*[A-Za-z][^\n]*\n\s*)??"       # tolerate one intervening label line
        + CUR + r"\s*" + AMT
    ),

    # Discount, Volume/Trade Discount, Rebate
    "discount_amount": (
        r"(?i)\b(?:less\s*:?\s*)?(?:volume\s+|trade\s+|early[- ]pay(?:ment)?\s+)?"
        r"(?:discount|rebate)"
        r"(?:\s*\(\s*\d+(?:\.\d+)?%\s*\)|\s*@\s*\d+(?:\.\d+)?%)?"
        r"\s*[:\-]?\s*\(?\s*" + CUR + r"\s*" + AMT
    ),

    # VAT, Sales tax, GST (takes the 2nd amount if two amounts follow the label)
    "tax_amount": (
        r"(?i)\b(?:VAT|value\s*added\s*tax|sales\s*tax|GST|tax)"
        r"(?:\s*(?:\([^)]*\)|@\s*\d+(?:\.\d+)?%))?"
        r"\s*[:\-]?\s*"
        r"(?:" + CUR + r"\s*-?\d[\d,]*\.\d{2}\s+(?=" + CUR + r"\s*-?\d))?"
        + CUR + r"\s*" + AMT
    ),

    # Total Amount Due, Amount Due, Net Payable, Grand Total
    "total_amount": (
        r"(?i)\b(?:total\s+amount\s+due|amount\s+due|net\s+payable|net\s+amount\s+payable|"
        r"total\s+payable|grand\s+total|invoice\s+total|balance\s+due|total)"
        r"\s*(?:\([^)]*\))?\s*[:\-]?\s*" + CUR + r"\s*" + AMT
    ),

    # Currency / Ccy followed by an ISO code
    "currency": (
        r"(?i)\b(?:currency|ccy)\b\s*[:\-]?\s*"
        r"(?:Philippine\s+Pesos?|US\s+Dollars?|Euros?|Pounds?)?\s*"
        r"\(?\s*(PHP|USD|EUR|GBP|JPY|CAD|AUD|SGD|INR)\b"
    ),
}


def extract_pdf_text(pdf_bytes: bytes) -> str:
    """Extract raw text from uploaded PDF bytes (all pages).

    The text is produced twice and concatenated:
      1. reading order  - keeps "label\nvalue" pairs together (boxed/grid headers)
      2. sort=True      - keeps "label   value" on one line (table-style layouts)
    re.search() returns the first match, so layout 1 wins when it works and
    layout 2 acts as a fallback.
    """
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        reading = "\n".join(page.get_text("text") for page in doc)
        sorted_ = "\n".join(page.get_text("text", sort=True) for page in doc)
    return reading + "\n\n" + sorted_


def extract_invoice_fields(text: str) -> dict:
    """Extract basic invoice information from raw PDF text."""
    extracted = {}
    for field, pattern in PATTERNS.items():
        match = re.search(pattern, text)  # flags are inline in each pattern
        extracted[field] = match.group(1).strip() if match else None
    return extracted


# =====================================================================
#  v2: position-based extraction (works regardless of PDF text order)
# =====================================================================
import json, sys
from collections import namedtuple

Span = namedtuple("Span", "page text x0 y0 x1 y1 size font")

def _spans(doc):
    out, heights = [], {}
    for pno, page in enumerate(doc):
        heights[pno] = page.rect.height
        for b in page.get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                for sp in ln["spans"]:
                    t = sp["text"].replace("\u00a0", " ").strip()
                    if t:
                        x0, y0, x1, y1 = sp["bbox"]
                        out.append(Span(pno, t, x0, y0, x1, y1, sp["size"], sp["font"]))
    return out, heights

# ---------- dates ----------
_MON = r"[A-Za-z]{3,9}\.?"
DATE_RE = (r"(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}|"
           r"\d{1,2}[\s\-]" + _MON + r"[\s\-,]*\d{4}|" + _MON + r"\s+\d{1,2},?\s+\d{4})")

def _mk(y, mo, d):
    try: return datetime(y, mo, d).date().isoformat()
    except ValueError: return None

def normalize_date(raw, day_first=True):
    """-> (iso_string | None, is_ambiguous). Numeric d/m/y dates are read day-first unless day_first=False."""
    s = raw.strip().rstrip(".")
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s)
    if m: return _mk(int(m[1]), int(m[2]), int(m[3])), False
    m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})", s)
    if m:
        a, b, y = int(m[1]), int(m[2]), int(m[3]); y += 2000 if y < 100 else 0
        if a > 12: d, mo = a, b
        elif b > 12: mo, d = a, b
        else: d, mo = (a, b) if day_first else (b, a)
        return _mk(y, mo, d), (a <= 12 and b <= 12 and a != b)
    t = re.sub(r"[\s\-]+", " ", re.sub(r"[,.]", " ", s)).strip()
    for f in ("%d %b %Y", "%d %B %Y", "%b %d %Y", "%B %d %Y"):
        try: return datetime.strptime(t, f).date().isoformat(), False
        except ValueError: pass
    return None, False

# ---------- generic "label -> value" engine ----------
_ID_FULL = re.compile(r"(?=[A-Za-z0-9/\-]*\d)[A-Za-z0-9][A-Za-z0-9/\-]*")
_LABELISH = re.compile(r"^(?:invoice|bill|billing|due|issued|pay\b|p\.?\s?o\b|purchase|payment|terms?|currency|ccy|delivery|b/l|vessel|"
                       r"date|customer|order|ref|reference|project|sold|ship|attn|tin\b|net due|incoterms|s\.i\.)", re.I)
_CODES = ("PHP", "USD", "EUR", "GBP", "JPY", "CAD", "AUD", "SGD", "INR")
_CUR_NAMES = {"philippine peso": "PHP", "peso": "PHP", "us dollar": "USD", "dollar": "USD", "euro": "EUR", "pound": "GBP"}

def acc_id(t):
    t = t.strip()
    if re.fullmatch(DATE_RE, t) or not _ID_FULL.fullmatch(t): return None
    return t
def acc_date(t):
    t = t.strip().rstrip(".")
    return t if re.fullmatch(DATE_RE, t) else None
def acc_text(t):
    t = t.strip()
    return t if len(t) >= 2 and not _LABELISH.match(t) else None
def acc_currency(t):
    for code in _CODES:
        if re.search(rf"\b{code}\b", t): return code
    for k, v in _CUR_NAMES.items():
        if k in t.lower(): return v
    return None

def find_value(spans, label_re, accept, allow_below=True):
    """Find a label span, then the nearest accepted value to its right on the same line, else directly below."""
    lab_full = re.compile(rf"^(?:{label_re})(?![A-Za-z])\s*(?:\([^)]*\))?\s*:?$", re.I)
    lab_merged = re.compile(rf"^(?:{label_re})(?![A-Za-z])\s*(?:\([^)]*\))?\s*[:\-]?\s*(.+)$", re.I)
    for allow in ((False, True) if allow_below else (False,)):
        for sp in spans:
            mm = lab_merged.match(sp.text)
            if mm:
                v = accept(mm.group(1).strip().lstrip(":").strip())
                if v is not None: return v, sp.text
            if not lab_full.match(sp.text): continue
            h1 = max(sp.y1 - sp.y0, 1); best = None
            for s2 in spans:
                if s2.page != sp.page or s2 is sp: continue
                t2 = s2.text.lstrip(":").strip()
                v = accept(t2) if t2 else None
                if v is None: continue
                h2 = max(s2.y1 - s2.y0, 1); ov = min(sp.y1, s2.y1) - max(sp.y0, s2.y0)
                same = ov > 0.3 * min(h1, h2) and s2.x0 >= sp.x1 - 2
                below = (allow and s2.y0 > sp.y0 + 0.5 * h1 and s2.y0 - sp.y1 < 2.5 * h1 and
                         (abs(s2.x0 - sp.x0) < 45 or abs(s2.x1 - sp.x1) < 45))
                score = (s2.x0 - sp.x1) if same else (1000 + s2.y0 - sp.y1) if below else None
                if score is not None and (best is None or score < best[0]): best = (score, v, s2.text)
            if best: return best[1], f"{sp.text} -> {best[2]}"
    return None, None

LABELS = {
    "invoice_number": r"(?:invoice|inv\.?|bill(?:ing)?|S\.?\s?I\.?|sales\s+invoice|tax\s+invoice)\s*(?:number|no\.?|num|#)",
    "invoice_date": r"(?:(?:invoice|inv\.?|billing|document|bill)\s*(?:date|dt\.?)|issued(?:\s+on)?|date)",
    "due_date": r"(?:due\s*date|payment\s*due(?:\s*date)?|payable\s*date|payment\s*date|pay\s*by|net\s*due|due\s*(?:on|by)|due)",
    "po_number": r"(?:purchase\s*order|(?:[A-Za-z]+\s+)?P\.?\s?O\.?|order\s*ref(?:erence)?\.?)\s*(?:number|no\.?|num|reference|ref\.?|#)?",
    "payment_terms": r"(?:payment\s*terms?|terms(?:\s+of\s+payment)?)",
    "currency": r"(?:currency|ccy|curr\.?)",
}
ACCEPT = {"invoice_number": acc_id, "invoice_date": acc_date, "due_date": acc_date, "po_number": acc_id,
          "payment_terms": acc_text, "currency": acc_currency}

# ---------- amounts ----------
_C = r"(?:PHP|USD|EUR|GBP|₱|\$|€|£)"
_VALUE = re.compile(rf"^[:\s]*(?P<c1>{_C})?\s*(?P<neg>[\(\-])?\s*(?P<c2>{_C})?\s*(?P<num>\d[\d,]*\.\d{{2}})\s*\)?[\s.]*$", re.I)
_PAREN = r"\s*(?:\([^)]*\))?\s*:?"
_PCT = r"(?:\s*\(\s*\d+(?:\.\d+)?%\s*\)|\s*@\s*\d+(?:\.\d+)?%)?"
# (label regex alternatives in PRIORITY order, allow "value below label")
AMOUNT_LABELS = {
    "total_amount": ([r"total\s+amount\s+due", r"amount\s+due", r"net\s+(?:amount\s+)?payable", r"total\s+(?:payable|due)", r"amount\s+payable",
                      r"grand\s+total", r"invoice\s+total", r"balance\s+due", r"total"], True),
    "subtotal": ([r"sub\s*total(?:\s+after\s+(?:line\s+)?discounts?)?", r"gross\s+charges", r"merchandise\s+total|goods\s+total",
                  r"total\s+(?:billing|sales|before\s+tax)(?:\s*\([^)]*\))?", r"net\s+(?:amount|sales)(?:\s*[-(]\s*VATable(?:\s+Sales)?\)?)?",
                  r"amount\s+before\s+tax"], False),
    "discount_amount": ([r"(?:less\s*:?\s*)?(?:[A-Za-z][A-Za-z\-]*\s+){0,2}?(?:discount|rebate)" + _PCT], False),
    "other_charges": ([r"(?:add\s*:\s*)?(?:freight(?:\s*(?:&|and)\s*(?:handling|insurance))?|shipping(?:\s*(?:&|and)\s*handling)?|"
                       r"delivery\s+(?:fee|charges?)|handling(?:\s+fee)?)"], False),
    "tax_amount": ([r"(?:add\s*:\s*)?(?:VAT|value\s*added\s*tax|sales\s*tax|GST|tax)" + _PCT], False),
    "withholding_tax": ([r"less\s*:?\s*(?:EWT|WHT|(?:expanded\s+|creditable\s+)?withholding\s+tax)" + _PCT], False),
    "vatable_sales": ([r"vatable\s+sales"], False),
    "vat_exempt_sales": ([r"vat[- ]exempt\s+sales"], False),
    "zero_rated_sales": ([r"zero[- ]rated\s+sales"], False),
}
_SYM = {"\u20b1": "PHP", "$": "USD", "\u20ac": "EUR", "\u00a3": "GBP"}

def _amount_for(spans, label_re, allow_below):
    lab_full = re.compile(rf"^(?:{label_re}){_PAREN}$", re.I)
    lab_merged = re.compile(rf"^(?:{label_re})\s*(?:\([^)]*\))?\s*[:\-]?\s*(.+)$", re.I)
    for allow in ((False, True) if allow_below else (False,)):
        for sp in spans:
            mm = lab_merged.match(sp.text)
            if mm and _VALUE.match(mm.group(1)): return _VALUE.match(mm.group(1)), sp.text
            if not lab_full.match(sp.text): continue
            best = None
            for s2 in spans:
                if s2.page != sp.page: continue
                v = _VALUE.match(s2.text)
                if not v: continue
                h1, h2 = max(sp.y1 - sp.y0, 1), max(s2.y1 - s2.y0, 1)
                ov = min(sp.y1, s2.y1) - max(sp.y0, s2.y0)
                same = ov > 0.3 * min(h1, h2) and s2.x0 >= sp.x1 - 2
                below = allow and s2.y0 > sp.y0 + 0.5 * h1 and s2.y0 - sp.y1 < 2 * h1 and (abs(s2.x0 - sp.x0) < 45 or abs(s2.x1 - sp.x1) < 45)
                score = (s2.x0 - sp.x1) if same else (1000 + s2.y0 - sp.y1) if below else None
                if score is not None and (best is None or score < best[0]): best = (score, v, s2.text)
            if best: return best[1], f"{sp.text} -> {best[2]}"
    return None, None

def _pct(label_text):
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", label_text or "")
    return float(m.group(1)) if m else None

def _amounts(spans):
    res = {}
    for field, (labels, below) in AMOUNT_LABELS.items():
        res[field] = {"raw": None, "value": None, "currency": None, "matched": None, "pct": None}
        for lab in labels:
            v, why = _amount_for(spans, lab, below)
            if v:
                raw = v.group("num"); cur = v.group("c1") or v.group("c2")
                res[field] = {"raw": raw, "value": float(raw.replace(",", "")), "matched": why, "pct": _pct(why),
                              "currency": _SYM.get(cur, cur.upper()) if cur else None}
                break
    return res

# ---------- parties ----------
_TITLE = re.compile(r"^(?:(?:tax|sales|commercial|proforma|official)\s+)?invoice$|^progress\s+billing$|^billing\s+statement$|^statement(?:\s+of\s+account)?$|"
                    r"^b\s*i\s*l\s*l\s+o\s*f\s+c\s*h\s*a\s*r\s*g\s*e\s*s$|^credit\s+note$|^official\s+receipt$", re.I)
_SUFFIX = re.compile(r"\b(?:Corp(?:oration)?\.?|Inc\.?|LLC|L\.L\.C\.|Ltd\.?|Pte\.?|Co\.?|Company|GmbH|S\.A\.|PLC|LLP)(?=\W|$)", re.I)
_CONTACT = re.compile(r"(?:\btel\b|\bphone\b|\bfax\b|\bmobile\b|e-?mail|@|www\.|\bvat\b|\btin\b|\bein\b|\bgst\b|\buen\b|tax\s*id|\breg\b|\+\d)", re.I)
_TAXID = re.compile(r"\b(?:VAT\s*Reg\.?\s*TIN|VAT\s*TIN|VAT\s*Reg\.?\s*No\.?|TIN|EIN|Fed(?:eral)?\.?\s*Tax\s*ID|Tax\s*ID|GST\s*Reg\.?\s*No\.?|UEN|Tax\s*Reg\.?\s*No\.?)"
                    r"\s*[:#]?\s*((?=[A-Z0-9\-]*\d)[A-Z0-9][A-Z0-9\-]{5,22})", re.I)
_BUYER_LABEL = re.compile(r"^(?:bill(?:ed)?\s*to|sold\s*to|invoice\s*to|customer|client|buyer)\s*:?$", re.I)
_BUYER_SKIP = re.compile(r"^(?::|project|ship\s*to|delivered\s*to|deliver\s*to)$", re.I)
_BUYER_STOP = re.compile(r"^(?:TIN\b|Tax\s*ID|VAT\b|Attn|Deliver|Receiving|Currency|Project|Ship|Contact|Item\b|No\.?$|#|Description)", re.I)

def _supplier(spans, heights):
    p0 = [s for s in spans if s.page == 0]
    if not p0: return {}
    bi0 = next((k for k, s in enumerate(p0) if _BUYER_LABEL.match(s.text)), None)
    buyer_block = set(range(bi0, bi0 + 8)) if bi0 is not None else set()      # never pick the buyer's name as supplier
    top = [s for k, s in enumerate(p0) if k not in buyer_block and s.y0 < 0.30 * heights[0] and len(re.findall(r"[A-Za-z]", s.text)) >= 3 and not _TITLE.match(s.text)
           and "@" not in s.text and not re.match(r"^(?:tel|phone|fax|bill|sold|invoice|date|due)\b", s.text, re.I) and not re.search(r"\d{3,}", s.text)]
    if not top: return {}
    best = max(top, key=lambda s: s.size + (6 if _SUFFIX.search(s.text) else 0))
    i = p0.index(best); addr = []
    for s in p0[i + 1:i + 12]:
        t = s.text
        if _CONTACT.search(t): break
        if re.search(r"\d", t): addr.append(t.replace(" \u00b7 ", ", "))
        elif addr and "," in t: addr.append(t)
        elif addr: break
    bi = next((k for k, s in enumerate(p0) if _BUYER_LABEL.match(s.text)), len(p0))
    head = p0[:bi]; blob = "\n".join(s.text for s in head)
    tid = _TAXID.search(blob); em = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", blob)
    ph = re.search(r"(?:tel|phone|mobile)\.?\s*[:.]?\s*(\+?[\d()][\d\s()\-/+]*\d)", blob, re.I) or re.search(r"(\+\d[\d\s()\-]{7,}\d)", blob)
    return {"supplier_name": best.text, "supplier_address": ", ".join(addr) or None, "supplier_tax_id": tid.group(1) if tid else None,
            "supplier_email": em.group(0) if em else None, "supplier_phone": ph.group(1).strip() if ph else None}

def _buyer(spans):
    p = [s for s in spans if s.page == 0]
    i = next((k for k, s in enumerate(p) if _BUYER_LABEL.match(s.text)), None)
    if i is None: return {}
    rest = p[i + 1:i + 14]; name = None; addr = []; started = False
    for s in rest:
        t = s.text
        if not started:
            if _BUYER_SKIP.match(t): continue
            name = t; started = True; continue
        if _BUYER_STOP.match(t) or len(addr) >= 4: break
        if re.search(r"\d", t) or "," in t: addr.append(t)
        else: break
    tid = next((m.group(1) for m in (_TAXID.search(s.text) for s in rest) if m), None)
    return {"buyer_name": name, "buyer_address": ", ".join(addr) or None, "buyer_tax_id": tid}

# ---------- line items ----------
_HDR = [("unit_price", r"unit\s*(?:price|cost|rate)|rate|price"), ("qty", r"qty\.?|quantity|qnty|hrs|hours"), ("disc", r"disc\.?\s*%?|discount(?:\s*%)?"),
        ("code", r"item\s*(?:no\.?|code|#)|sku|code|part\s*(?:no\.?|number|#)|material"),
        ("amount", r"amount|line\s*(?:total|amount)|net\s*amount|total|ext\.?\s*(?:price|amount)|extended(?:\s+amount)?"),
        ("desc", r"description(?:\s+of\s+(?:goods|services|work)(?:\s*/\s*(?:goods|services|work))?)?|particulars|item\s+description|details|articles(?:\s*/\s*description)?|service|product|item"),
        ("uom", r"uom|unit|u/m|units"), ("line_no", r"#|no\.?|line|ln|pos\.?|sr\.?")]
_STOP = re.compile(r"^(?:sub\s*total\b.*|gross\s+(?:amount|charges)\b.*|merchandise\s+total.*|goods\s+total.*|net\s+(?:amount|sales|charges)\b.*|total\b.*|less\s*:.*|add\s*:.*|"
                   r"vat(?:able|-exempt|\s*\().*|zero-rated.*|balance\s+due.*|grand\s+total.*|amount\s+in\s+words.*|amount\s+due.*|payment\s+(?:terms|instructions|due).*|"
                   r"bank\s+details.*|remit.*|remarks.*|received\s+by.*|prepared\s+by.*)$", re.I)
_SKIP = re.compile(r"^(?:continued\b.*|page\s+\d+\s*(?:of|/)\s*\d+)$", re.I)

def _classify(t):
    s = re.sub(r"\s+", " ", re.sub(r"\([^)]*\)", "", t)).strip().lower().rstrip(":").strip()
    for key, rx in _HDR:
        if re.fullmatch(rx, s): return key
    return None

def _num(t):
    if t is None: return None
    t = t.strip()
    if t in ("", "-", "\u2014", "\u2013"): return 0.0
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", t)
    return float(m.group().replace(",", "")) if m else None

def _rows(sp, tol=3.5):
    rows = []
    for s in sorted(sp, key=lambda s: ((s.y0 + s.y1) / 2, s.x0)):
        cy = (s.y0 + s.y1) / 2
        if rows and abs(cy - rows[-1]["cy"]) <= tol:
            r = rows[-1]; r["spans"].append(s); r["cy"] = (r["cy"] * (len(r["spans"]) - 1) + cy) / len(r["spans"])
        else: rows.append({"cy": cy, "spans": [s]})
    for r in rows:
        r["spans"].sort(key=lambda s: s.x0); r["y0"] = min(s.y0 for s in r["spans"]); r["y1"] = max(s.y1 for s in r["spans"])
    return rows

def _line_items(spans):
    items = []
    for pno in sorted({s.page for s in spans}):
        rows = _rows([s for s in spans if s.page == pno]); hdr = None
        for r in rows:
            keys = {k for k in (_classify(s.text) for s in r["spans"]) if k}
            if "desc" in keys and "amount" in keys and len(keys) >= 3: hdr = r; break
        if not hdr: continue
        cls = [(s, _classify(s.text)) for s in hdr["spans"]]
        known = [s for s, k in cls if k]; xr0 = min(s.x0 for s in known) - 6; xr1 = max(s.x1 for s in known) + 6
        cols = [(k or "other", s) for s, k in cls if k or (xr0 <= s.x0 and s.x1 <= xr1)]
        last = None; main_size = None
        for r in rows[rows.index(hdr) + 1:]:
            texts = [s.text for s in r["spans"]]
            if any(_SKIP.match(t) for t in texts): continue
            if any(_STOP.match(t) for t in texts): break
            cells = {}
            for s in r["spans"]:
                if not (xr0 <= s.x0 and s.x1 <= xr1 + 6): continue
                cx = (s.x0 + s.x1) / 2
                d, key = min(((min(abs(s.x0 - h.x0), abs(s.x1 - h.x1), abs(cx - (h.x0 + h.x1) / 2)), k) for k, h in cols), key=lambda z: z[0])
                if d < 60: cells.setdefault(key, []).append(s)
            txt = {k: " ".join(x.text for x in v) for k, v in cells.items()}
            amount, qty, up = _num(txt.get("amount")), _num(txt.get("qty")), _num(txt.get("unit_price"))
            if amount is not None or (qty is not None and up is not None):
                it = {"line_no": txt.get("line_no"), "code": txt.get("code"), "description": txt.get("desc", ""), "description_detail": None,
                      "qty": qty, "uom": txt.get("uom"), "unit_price": up, "discount_pct": _num(txt["disc"]) if "disc" in txt else None,
                      "amount": amount, "page": pno + 1}
                if txt.get("other"): it["extra"] = txt["other"]
                items.append(it); last = (it, r); main_size = max((s.size for s in cells.get("desc", [])), default=None)
            elif last and set(txt) <= {"desc"} and txt.get("desc") and r["y0"] - last[1]["y1"] < 2.0 * max(s.y1 - s.y0 for s in r["spans"]):
                it = last[0]; sz = max(s.size for s in cells["desc"])
                if main_size and sz < main_size - 0.4:
                    it["description_detail"] = ((it["description_detail"] + " ") if it["description_detail"] else "") + txt["desc"]
                else: it["description"] = (it["description"] + " " + txt["desc"]).strip()
                last = (it, r)
    for it in items:
        if it["qty"] is not None and it["unit_price"] is not None and it["amount"] is not None:
            exp = it["qty"] * it["unit_price"] * (1 - (it["discount_pct"] or 0) / 100)
            it["line_ok"] = abs(round(exp, 2) - it["amount"]) < 0.011
        else: it["line_ok"] = None
    return items

# ---------- public API ----------
def extract_invoice(pdf_bytes: bytes, day_first: bool = True) -> dict:
    """Extract all invoice data from PDF bytes. Fields carry *_source = 'position' or 'regex-fallback'."""
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        spans, heights = _spans(doc)
        legacy = extract_invoice_fields("\n".join(s.text for s in spans))
    out = {}
    out.update(_supplier(spans, heights)); out.update(_buyer(spans))
    for f, lab in LABELS.items():
        v, why = find_value(spans, lab, ACCEPT[f], allow_below=True)
        if v is None and f in legacy and legacy.get(f) and f in ("invoice_number", "po_number", "invoice_date", "due_date"):
            v, src = legacy[f], "regex-fallback"
        else: src = "position" if v is not None else None
        out[f], out[f + "_source"] = v, src
    for k in ("invoice_date", "due_date"):
        iso, amb = normalize_date(out[k], day_first) if out[k] else (None, False)
        out[k + "_iso"], out[k + "_ambiguous"] = iso, amb
    am = _amounts(spans)
    for f, a in am.items():
        out[f] = a["raw"]; out[f + "_value"] = a["value"]; out[f + "_source"] = "position" if a["raw"] else None
    out["tax_rate"] = am["tax_amount"]["pct"]; out["discount_pct"] = am["discount_amount"]["pct"]; out["withholding_pct"] = am["withholding_tax"]["pct"]
    out["amount"] = out["total_amount_value"]
    if not out.get("currency"):
        cur = am["total_amount"]["currency"] or next((a["currency"] for a in am.values() if a["currency"]), None)
        if not cur:
            for s in spans:
                m = re.search(r"\((" + "|".join(_CODES) + r")\)", s.text)
                if m: cur = m.group(1); break
        out["currency"], out["currency_source"] = cur, ("inferred" if cur else None)
    else: out["currency_source"] = "position"
    items = _line_items(spans); out["line_items"] = items; out["line_item_count"] = len(items)
    g = lambda k: out.get(k + "_value") or 0.0
    sub, tot = out.get("subtotal_value"), out.get("total_amount_value")
    out["amounts_consistent"] = (abs(round(sub - g("discount_amount") + g("other_charges") + g("tax_amount") - g("withholding_tax"), 2) - tot) < 0.005) if sub is not None and tot is not None else None
    isum = round(sum(i["amount"] or 0 for i in items), 2) if items else None
    out["line_items_sum"] = isum
    out["line_items_match_subtotal"] = (abs(isum - sub) < 0.005) if isum is not None and sub is not None else None
    out["warnings"] = [w for w in [
        "invoice_number not found" if not out.get("invoice_number") else None,
        "total amount not found" if tot is None else None,
        "amounts do not add up" if out["amounts_consistent"] is False else None,
        "line items do not add up to subtotal" if out["line_items_match_subtotal"] is False else None,
        "no line items found" if not items else None,
        "some line items fail qty x price check" if any(i["line_ok"] is False for i in items) else None,
        "date is ambiguous (day/month order assumed)" if out.get("invoice_date_ambiguous") or out.get("due_date_ambiguous") else None] if w]
    return out

if __name__ == "__main__":
    for path in sys.argv[1:]:
        print(json.dumps({"file": path, **extract_invoice(open(path, "rb").read())}, indent=2, ensure_ascii=False, default=str))