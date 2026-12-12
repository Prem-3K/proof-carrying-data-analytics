"""Text normalisation, tokenising and fuzzy-similarity helpers."""
from __future__ import annotations

import difflib
import re

TOKEN_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*", re.I)

STOP = set("""what whats what's is are was were the a an of in on at for from to and or with me show give tell find get
did does do how much please can you i we want know about which who whose that this there any record records row rows
data value values info information details sold made earned generated had has have got sell sells bought buy it its
be been being as by_ some then than""".split())

AGG_WORDS = {
    "total": "sum", "sum": "sum", "overall": "sum", "combined": "sum",
    "average": "avg", "avg": "avg", "mean": "avg",
    "count": "count", "many": "count",
    "highest": "max", "max": "max", "maximum": "max", "largest": "max", "biggest": "max",
    "lowest": "min", "min": "min", "minimum": "min", "smallest": "min", "least": "min",
}
GROUP_BEFORE = {"by", "per", "each"}
GROUP_AFTER = {"wise"}

# Generic words -> words that may appear in real column names. Only ever used to
# match against the columns of the uploaded data, never to invent columns.
SYNONYMS = {
    "price": ["price", "cost", "rate"], "cost": ["cost", "price"], "rate": ["rate", "price"],
    "sales": ["revenue", "sales", "amount", "turnover"], "revenue": ["revenue", "sales", "amount", "income"],
    "income": ["revenue", "income"], "amount": ["amount", "revenue", "total"],
    "area": ["region", "area", "zone", "territory", "location"], "location": ["region", "location", "area"],
    "zone": ["region", "zone"], "territory": ["region", "territory"],
    "quantity": ["units", "quantity", "qty"], "qty": ["units", "quantity", "qty"], "quantities": ["units", "quantity"],
    "item": ["product", "item"], "items": ["product", "item"], "goods": ["product", "item"],
    "client": ["customer", "client"], "state": ["status"], "day": ["date"], "when": ["date"],
}


def compact(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def sing(w: str) -> str:
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def norm_text(s) -> str:
    return " ".join(str(s).lower().split())


def _osa(a: str, b: str) -> int:
    la, lb = len(a), len(b)
    d = [[0] * (lb + 1) for _ in range(la + 1)]
    for i in range(la + 1):
        d[i][0] = i
    for j in range(lb + 1):
        d[0][j] = j
    for i in range(1, la + 1):
        for j in range(1, lb + 1):
            c = 0 if a[i - 1] == b[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + c)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[la][lb]


def similarity(a: str, b: str) -> float:
    """0..1 similarity on compacted strings (best of edit-distance and block matching)."""
    a, b = compact(a), compact(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    osa = 1 - _osa(a, b) / max(len(a), len(b))
    sm = difflib.SequenceMatcher(None, a, b).ratio()
    return max(osa, sm)


def tokenize(text: str):
    """Return [(token_lower, start, end)] using the original string offsets."""
    return [(m.group(0).lower(), m.start(), m.end()) for m in TOKEN_RE.finditer(text)]
