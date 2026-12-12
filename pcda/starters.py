"""Starter questions generated from the uploaded data's own columns and values.
Every suggestion is test-run through the real engine first and only kept if it produces an
answer, so a suggested question can never end in 'not found'."""
from __future__ import annotations

import pandas as pd

from .engine import analyze
from .loader import Dataset

AVERAGE_HINT = ("price", "rate", "temp", "score", "ratio", "percent", "pct", "age", "avg", "speed", "level")


def _sparse(ds: Dataset, c: str) -> bool:
    return c in ds.sparse_cols


def _cats(ds: Dataset):
    out = []
    for c in ds.df.columns:
        s = ds.df[c]
        if c in ds.id_cols or c in ds.date_cols or _sparse(ds, c):
            continue
        if pd.api.types.is_numeric_dtype(s) and c not in ds.id_cols:
            continue
        n = s.nunique(dropna=True)
        if 2 <= n <= 15 and n < 0.6 * max(len(s), 1):
            out.append(c)
    # real categories first, clock-time labels last
    return sorted(out, key=lambda c: c in ds.time_cols)


def _word(col: str) -> str:
    """'average' for rate-like columns (price, temperature...), 'total' for additive ones (revenue, units...)."""
    return "average" if any(h in col.lower() for h in AVERAGE_HINT) else "total"


def _nums(ds: Dataset):
    cols = [c for c in ds.numeric_cols() if not _sparse(ds, c)]
    additive = ("revenue", "sales", "amount", "total", "count", "units", "qty", "quantity")
    return sorted(cols, key=lambda c: (0 if any(w in c.lower() for w in additive) and _word(c) == "total" else 1))


def _candidates(ds: Dataset):
    cats, nums = _cats(ds), _nums(ds)
    q = []
    if nums and cats:
        n0, c0 = nums[0], cats[0]
        q.append(f"{_word(n0)} {n0} by {c0}")
        top = ds.df[c0].dropna().astype(str).value_counts().index[0]
        q.append(f"{_word(n0)} {n0} {top}")
        if len(nums) > 1:
            q.append(f"{_word(nums[1])} {nums[1]} by {cats[min(1, len(cats) - 1)]}")
        if len(cats) > 1:
            row = ds.df.dropna(subset=[cats[0], cats[1]]).iloc[0]
            q.append(f"{_word(n0)} {n0} {row[cats[0]]} {row[cats[1]]}")
    for n in nums[:2]:
        q.append(f"highest {n}")
        q.append(f"{_word(n)} {n}")
    if cats:
        v = ds.df[cats[0]].dropna().astype(str).value_counts().index[-1]
        q.append(f"count {v}")
    ids = [c for c in ds.id_cols if ds.df[c].dropna().is_unique and len(ds.df[c].dropna())]
    if ids:
        q.append(str(ds.df[ids[0]].dropna().iloc[0]))
    if ds.date_cols and nums:
        dc = next(iter(ds.date_cols))
        d = pd.to_datetime(ds.date_cols[dc].parsed, errors="coerce").dropna()
        if len(d):
            q.append(f"{_word(nums[0])} {nums[0]} on {d.iloc[0]:%Y-%m-%d}")
    seen, out = set(), []
    for x in q:
        if x.lower() not in seen:
            seen.add(x.lower())
            out.append(x)
    return out


def starter_questions(datasets: list[Dataset], limit: int = 6, currency: str = "₹") -> list[str]:
    per_ds = [_candidates(ds) for ds in datasets]
    good, tried = [], 0
    # round-robin across datasets so every file contributes
    for rank in range(max((len(c) for c in per_ds), default=0)):
        for cands in per_ds:
            if rank >= len(cands) or len(good) >= limit or tried >= 24:
                continue
            tried += 1
            q = cands[rank]
            try:
                r = analyze(q, datasets, currency)
            except Exception:  # noqa: BLE001
                continue
            is_record_id = len(q.split()) == 1 and r.kind == "ask_target" and bool(r.source_records)
            ok = (r.kind == "answer" and bool(r.verification_passed)) or is_record_id
            if ok and q not in good:
                good.append(q)
    return good[:limit]
