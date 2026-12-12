"""Schema-aware understanding of short keyword queries."""
from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field

import pandas as pd

from .loader import Dataset
from .text import (AGG_WORDS, GROUP_AFTER, GROUP_BEFORE, STOP, SYNONYMS, compact, norm_text,
                   similarity, sing, tokenize)

FUZZY_MIN = 0.78
MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})
MONTHS["sept"] = 9
MONTH_RE = "|".join(sorted(MONTHS, key=len, reverse=True))
ISO_RE = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")
MD_RE = re.compile(rf"\b({MONTH_RE})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?\b", re.I)
DM_RE = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({MONTH_RE})\.?(?:,?\s+(\d{{4}}))?\b", re.I)
MONTH_ONLY_RE = re.compile(rf"\b({MONTH_RE})\b(?:\s+(\d{{4}}))?", re.I)


@dataclass
class DateCond:
    kind: str                  # day | month | year
    y: int | None = None
    m: int | None = None
    d: int | None = None
    text: str = ""

    def label(self):
        if self.kind == "day":
            return f"{self.y:04d}-{self.m:02d}-{self.d:02d}" if self.y else f"{calendar.month_name[self.m]} {self.d}"
        if self.kind == "month":
            return f"{calendar.month_name[self.m]}" + (f" {self.y}" if self.y else "")
        return str(self.y)


@dataclass
class Parsed:
    dataset: Dataset
    conds: list = field(default_factory=list)       # (col, canonical value)
    cond_spans: list = field(default_factory=list)
    date_conds: list = field(default_factory=list)
    invalid_dates: list = field(default_factory=list)
    targets: list = field(default_factory=list)
    agg: str | None = None
    group: str | None = None
    fuzzy: list = field(default_factory=list)       # {span_text,start,end,candidates}
    unmatched: list = field(default_factory=list)
    ambiguous: list = field(default_factory=list)   # [(span_text, [(col, value)])]
    assumptions: list = field(default_factory=list)
    score: float = 0.0
    bare_columns: list = field(default_factory=list)  # columns named that equal a condition column


class Index:
    def __init__(self, ds: Dataset):
        self.ds = ds
        self.values = {}      # compact(sing) -> {(col, canonical)}
        self.raw_values = {}  # (col, canonical) -> compact
        self.id_digits = {}   # digits -> {(col, canonical)}
        df = ds.df
        for col in df.columns:
            s = df[col]
            is_id = col in ds.id_cols
            if col in ds.date_cols:
                continue
            if pd.api.types.is_numeric_dtype(s) and not is_id:
                continue
            seen = {}
            for v in s.dropna().unique():
                if isinstance(v, float) and v.is_integer():
                    v = int(v)
                txt = " ".join(str(v).split())
                if txt and txt.lower() not in seen:
                    seen[txt.lower()] = txt
            if len(seen) > 5000:
                continue
            for canon in seen.values():
                c = compact(canon)
                if not c:
                    continue
                self.values.setdefault(sing(c), set()).add((col, canon))
                self.raw_values[(col, canon)] = c
                if is_id and re.search(r"[A-Za-z]", canon) and re.search(r"\d", canon):
                    self.id_digits.setdefault(re.sub(r"\D", "", canon), set()).add((col, canon))
        self.col_compact = {c: compact(c) for c in df.columns}
        self.col_tokens = {c: {sing(t) for t in re.findall(r"[a-z0-9]+", str(c).lower())} for c in df.columns}

    # --- matching -------------------------------------------------------
    def match_value(self, comp: str):
        hits = self.values.get(sing(comp))
        if hits:
            return sorted(hits)
        if comp.isdigit():
            hits = self.id_digits.get(comp)
            if hits:
                return sorted(hits)
        return []

    def match_col_exact(self, comp: str):
        return [c for c, cc in self.col_compact.items() if cc == comp or sing(cc) == sing(comp)]

    def match_col_loose(self, token: str):
        t = sing(token)
        part = [c for c, toks in self.col_tokens.items() if t in toks]
        if part:
            return part, "partial"
        words = set()
        for key in (token, t):
            words.update(SYNONYMS.get(key, []))
        syn = [c for c, toks in self.col_tokens.items() if any(sing(w) in toks for w in words)]
        return syn, "synonym"


def parse_dates(query: str, ds: Dataset):
    """Pull dates out of the query. Returns (masked_query, date_conds, invalid_texts)."""
    chars = list(query)
    conds, invalid = [], []

    def blank(m):
        for i in range(m.start(), m.end()):
            chars[i] = " "

    def cur():
        return "".join(chars)

    for m in ISO_RE.finditer(cur()):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        blank(m)
        if 1 <= mo <= 12 and 1 <= d <= calendar.monthrange(y, mo)[1]:
            conds.append(DateCond("day", y, mo, d, m.group(0)))
        else:
            invalid.append(m.group(0))
    for rx, order in ((MD_RE, "md"), (DM_RE, "dm")):
        for m in rx.finditer(cur()):
            if order == "md":
                mo, d, y = MONTHS[m.group(1).lower()], int(m.group(2)), m.group(3)
            else:
                d, mo, y = int(m.group(1)), MONTHS[m.group(2).lower()], m.group(3)
            blank(m)
            y = int(y) if y else None
            maxd = calendar.monthrange(y if y else 2024, mo)[1]
            if 1 <= d <= maxd:
                conds.append(DateCond("day", y, mo, d, m.group(0).strip()))
            else:
                invalid.append(m.group(0).strip())
    for m in MONTH_ONLY_RE.finditer(cur()):
        blank(m)
        conds.append(DateCond("month", int(m.group(2)) if m.group(2) else None, MONTHS[m.group(1).lower()], None,
                              m.group(0).strip()))
    if ds.date_cols:
        for m in re.finditer(r"(?<![\w-])(19\d{2}|20\d{2})(?![\w-])", cur()):
            if not any(c.y == int(m.group(1)) for c in conds):
                blank(m)
                conds.append(DateCond("year", int(m.group(1)), None, None, m.group(0)))
    return "".join(chars), conds, invalid


def parse_query(query: str, ds: Dataset) -> Parsed:
    idx = Index(ds)
    p = Parsed(dataset=ds)
    masked, p.date_conds, p.invalid_dates = parse_dates(query, ds)
    toks = tokenize(masked)
    n = len(toks)
    used = [False] * n
    kind_at = {}        # position -> ("col", col, how) | ("val", col, canon)
    markers = []        # (pos, word)

    # 1. stop words, aggregation words, grouping markers
    for i, (t, _, _) in enumerate(toks):
        if t in GROUP_BEFORE or t in GROUP_AFTER:
            used[i] = True
            markers.append((i, t))
        elif t in AGG_WORDS and not idx.match_value(compact(t)) and not idx.match_col_exact(compact(t)):
            used[i] = True
            p.agg = p.agg or AGG_WORDS[t]
        elif t in STOP:
            used[i] = True

    ambiguous_cols = []

    def record_val(i, L, hits):
        for j in range(i, i + L):
            used[j] = True
        text = masked[toks[i][1]:toks[i + L - 1][2]]
        if len({c for c, _ in hits}) > 1 or len(hits) > 1:
            p.ambiguous.append((text, hits))
        else:
            col, canon = hits[0]
            if (col, canon) not in p.conds:
                p.conds.append((col, canon))
            p.cond_spans.append((toks[i][1], toks[i + L - 1][2]))
        p.score += 2 * L

    def record_col(i, L, col):
        for j in range(i, i + L):
            used[j] = True
        kind_at[i] = ("col", col)
        p.score += 2 * L

    # 2. exact / normalised matches, longest span first
    for L in (4, 3, 2, 1):
        for i in range(n - L + 1):
            if any(used[i:i + L]):
                continue
            comp = compact("".join(t for t, _, _ in toks[i:i + L]))
            hits = idx.match_value(comp)
            cols = idx.match_col_exact(comp)
            if hits:
                record_val(i, L, hits)
            elif cols:
                record_col(i, L, cols[0])

    # 3. partial / synonym column mentions (single tokens only)
    for i in range(n):
        if used[i]:
            continue
        cols, how = idx.match_col_loose(toks[i][0])
        if len(cols) == 1:
            record_col(i, 1, cols[0])
            p.assumptions.append(f"'{toks[i][0]}' interpreted as column '{cols[0]}'")
            p.score -= 0.5
        elif len(cols) > 1:
            used[i] = True
            p.ambiguous.append((toks[i][0], [(c, None) for c in cols]))

    # 4. fuzzy matching of what is left
    def fuzzy_candidates(text):
        comp = compact(text)
        if len(comp) < 4:
            return []
        found = {}
        for (col, canon), vc in idx.raw_values.items():
            sc = max(similarity(comp, vc), similarity(sing(comp), sing(vc)))
            if sc >= FUZZY_MIN:
                found[("val", col, canon)] = sc
        for col, cc in idx.col_compact.items():
            sc = similarity(comp, cc)
            if sc >= FUZZY_MIN:
                found[("col", col, col)] = sc
        return sorted(((k, s) for k, s in found.items()), key=lambda kv: -kv[1])

    i = 0
    while i < n:
        if used[i]:
            i += 1
            continue
        cands, L = [], 1
        if i + 1 < n and not used[i + 1]:
            cands = fuzzy_candidates(toks[i][0] + toks[i + 1][0])
            if cands:
                L = 2
        if not cands:
            cands = fuzzy_candidates(toks[i][0])
        if cands:
            for j in range(i, i + L):
                used[j] = True
            top = cands[0][1]
            close = [c for c in cands if top - c[1] < 0.05]
            p.fuzzy.append({
                "span_text": masked[toks[i][1]:toks[i + L - 1][2]],
                "start": toks[i][1], "end": toks[i + L - 1][2],
                "candidates": [{"kind": k[0], "col": k[1], "value": k[2], "score": round(s, 3)} for k, s in close],
            })
            p.score += 1
            i += L
        else:
            p.unmatched.append(toks[i][0])
            used[i] = True
            p.score -= 5
            i += 1

    # 5. grouping markers and targets
    group_positions = set()
    for pos, w in markers:
        tgt = None
        if w in GROUP_BEFORE and pos + 1 < n and (pos + 1) in kind_at:
            tgt = pos + 1
        elif w in GROUP_AFTER and pos - 1 >= 0 and (pos - 1) in kind_at:
            tgt = pos - 1
        if tgt is not None:
            p.group = kind_at[tgt][1]
            group_positions.add(tgt)
    cond_cols = {c for c, _ in p.conds}
    for pos in sorted(kind_at):
        if pos in group_positions:
            continue
        col = kind_at[pos][1]
        if col in cond_cols:
            p.bare_columns.append(col)
        elif col not in p.targets:
            p.targets.append(col)
    return p
