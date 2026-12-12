"""Agent trace: a plain-language Understand -> Plan -> Act -> Verify -> Decide record of what the
engine actually did for one question. Nothing here is invented: every line is derived from the
parsed question and the executed Result."""
from __future__ import annotations

from .parser import parse_query

AGG_VERB = {"sum": "add up", "avg": "average", "count": "count", "max": "find the highest", "min": "find the lowest"}


def _step(name: str, lines: list) -> dict:
    return {"step": name, "lines": [x for x in lines if x]}


def build_trace(res, datasets) -> list:
    ds = next((d for d in datasets if d.name == res.dataset), None)
    if ds is None:
        return [_step("1 · Understand", [f"Question: “{res.query}”"]),
                _step("2 · Decide", ["No dataset available, so nothing could be analysed."])]
    p = parse_query(res.query, ds)

    # ---- 1. understand
    u = [f"Read the question: “{res.query}”", f"Chose dataset: {ds.name} ({len(ds.df)} rows, {len(ds.df.columns)} columns)"]
    for (col, canon), (a, b) in zip(p.conds, p.cond_spans):
        u.append(f"“{res.query[a:b]}” → value **{canon}** in column **{col}**")
    for t in p.targets:
        u.append(f"Target field: **{t}**")
    for c in p.bare_columns:
        u.append(f"Mentioned column: **{c}**")
    for dc in p.date_conds:
        u.append(f"Date filter: **{dc.label()}** on column **{next(iter(ds.date_cols), '?')}**")
    if p.agg:
        u.append(f"Operation: **{p.agg}**")
    if p.group:
        u.append(f"Group by: **{p.group}**")
    for f in p.fuzzy:
        u.append(f"“{f['span_text']}” is not in the data; closest match is **{f['candidates'][0]['value']}** (not applied without your confirmation)")
    for t in p.unmatched:
        u.append(f"No match anywhere in the data for “{t}”")
    for a in p.assumptions:
        u.append(f"Assumption: {a}")

    # ---- 2. plan
    plan = []
    filt = [f"{c} = {v}" for c, v in p.conds] + [d.label() for d in p.date_conds]
    if res.kind == "answer":
        if filt:
            plan.append("Keep only rows where " + " AND ".join(filt) + " (all conditions on the same row)")
        if p.group:
            plan.append(f"Group the remaining rows by {p.group} and {AGG_VERB.get(p.agg or 'sum')} {', '.join(p.targets)}")
        elif p.agg:
            plan.append(f"Then {AGG_VERB[p.agg]} {', '.join(p.targets) or 'the matching rows'}")
        elif p.targets:
            plan.append(f"Then read {', '.join(p.targets)} from the matching row(s)")
    else:
        plan.append("No calculation planned: the question could not be turned into a safe, unambiguous plan")

    # ---- 3. act
    if res.code_executed:
        act = [f"Generated Pandas code from a template and ran it on the original file data → {res.n_matches} matching row(s)"]
    else:
        act = ["No code was run, so no number was produced"]

    # ---- 4. verify
    if res.verification_checks:
        good = sum(1 for c in res.verification_checks if c.startswith("✓"))
        ver = [f"Re-computed the result with separate plain-Python loops: {good} of {len(res.verification_checks)} checks agreed"]
    else:
        ver = ["Nothing to verify because no calculation was performed"]
    for w in res.warnings[:3]:
        ver.append(f"Warning carried into the report: {w}")

    # ---- 5. decide
    if res.kind == "answer" and res.verification_passed:
        dec = ["Answered, because the code ran AND the independent check agreed → **VERIFIED**"]
    elif res.kind == "suggest":
        dec = ["Possible typo. I did not guess; waiting for you to confirm the correction"]
    elif res.kind in ("clarify", "ask_target"):
        dec = ["The question can mean more than one thing, so I asked instead of choosing for you"]
    elif res.kind == "not_found":
        dec = ["Refused to answer: " + (res.reasons[0] if res.reasons else "the data does not contain what was asked")]
    else:
        dec = ["Refused to give a number: " + (res.message or "the data cannot support a reliable answer")]
    return [_step("1 · Understand", u), _step("2 · Plan", plan), _step("3 · Act", act),
            _step("4 · Verify", ver), _step("5 · Decide", dec)]
