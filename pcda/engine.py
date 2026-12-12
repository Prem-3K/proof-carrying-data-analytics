"""Planning, code generation, execution, independent verification and trust reporting."""
from __future__ import annotations

import contextlib
import io
import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime

import pandas as pd

from .loader import Dataset, cross_dataset_checks
from .parser import DateCond, Parsed, parse_query
from .text import compact, norm_text, similarity, sing

NOT_FOUND = "DATA NOT FOUND IN THE PROVIDED DOCUMENT"
NOT_FOUND_SUB = "I couldn't find the information required to answer this question in the uploaded dataset."
CANNOT = "CANNOT RELIABLY DETERMINE FROM THE PROVIDED DATA"
VERIFIED = "VERIFIED"
CANNOT_SHORT = "CANNOT RELIABLY DETERMINE"
PENDING = "AWAITING USER INPUT"
MONEY_WORDS = {"price", "revenue", "amount", "cost", "sales", "fee", "salary", "profit", "income", "total"}
AGG_NAMES = {"sum": "Total", "avg": "Average", "count": "Count of", "max": "Highest", "min": "Lowest"}


@dataclass
class Result:
    kind: str                       # answer | suggest | clarify | ask_target | not_found | cannot
    query: str
    dataset: str = ""
    headline: str = ""
    message: str = ""
    answer_lines: list = field(default_factory=list)   # [(label, text)]
    group_table: list = field(default_factory=list)    # [{group, value}]
    source_records: list = field(default_factory=list)
    n_matches: int = 0
    code: str = ""
    code_executed: bool = False
    exec_error: str | None = None
    verification_passed: bool | None = None
    verification_checks: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    assumptions: list = field(default_factory=list)
    reasons: list = field(default_factory=list)
    options: list = field(default_factory=list)        # [{label, query}]
    preview: "Result | None" = None
    data_quality: str = "n/a"
    overall: str = PENDING
    steps: list = field(default_factory=list)
    interpretation: dict = field(default_factory=dict)
    trace: list = field(default_factory=list)          # agent reasoning: [{step, lines}]

    @property
    def has_numeric_answer(self):
        return self.kind == "answer"


# ---------------------------------------------------------------- formatting
def _is_money(ds: Dataset, col: str) -> bool:
    if col in ds.currency_cols:
        return True
    return bool(set(re.findall(r"[a-z]+", col.lower())) & MONEY_WORDS) and col in ds.numeric_cols()


def fmt_value(ds: Dataset, col: str, v, sym: str = "₹", raw_text=None) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "(missing)"
    if raw_text is not None and col in ds.currency_cols:
        return str(raw_text)
    if isinstance(v, (pd.Timestamp, datetime, date)):
        return pd.Timestamp(v).strftime("%Y-%m-%d")
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if _is_money(ds, col):
            syms = ds.currency_cols.get(col)
            s = next(iter(syms)) if syms and len(syms) == 1 else ("" if syms else sym)
            return f"{s}{v:,.2f}"
        if float(v).is_integer():
            return f"{int(v):,}" if abs(v) >= 10000 else str(int(v))
        return f"{v:,.4f}".rstrip("0").rstrip(".")
    return str(v)


def source_record(ds: Dataset, idx, sym="₹") -> dict:
    out = {}
    for c in ds.df.columns:
        v = ds.df.at[idx, c]
        if c in ds.date_cols and pd.notna(v):
            v = pd.Timestamp(v).strftime("%Y-%m-%d") if not isinstance(v, str) else v
        raw = ds.raw.at[idx, c] if c in ds.currency_cols else None
        out[c] = fmt_value(ds, c, v.item() if hasattr(v, "item") else v, sym, raw)
    return out


# ------------------------------------------------------------------ planning
def _date_col(ds: Dataset):
    return next(iter(ds.date_cols), None)


def _cond_text(plan) -> str:
    parts = [v for _, v in plan["conds"]] + [d.label() for d in plan["date_conds"]]
    return " ".join(parts)


def _mask_df(ds: Dataset, plan):
    df = ds.df
    mask = pd.Series(True, index=df.index)
    for col, canon in plan["conds"]:
        mask &= df[col].map(norm_text) == norm_text(canon)
    for dc in plan["date_conds"]:
        p = pd.to_datetime(ds.date_cols[plan["date_col"]].parsed, errors="coerce")
        mask &= _date_mask(p, dc)
    return mask


def _date_mask(p: pd.Series, dc: DateCond):
    if dc.kind == "day":
        m = (p.dt.month == dc.m) & (p.dt.day == dc.d)
        return m & (p.dt.year == dc.y) if dc.y else m
    if dc.kind == "month":
        m = p.dt.month == dc.m
        return m & (p.dt.year == dc.y) if dc.y else m
    return p.dt.year == dc.y


# --------------------------------------------------------------- code generation
def _iso_kw(ds: Dataset, col: str) -> str:
    """Timestamp columns (2026-09-01 10:30:00) must be parsed as ISO8601 or pandas drops mixed spellings."""
    info = ds.date_cols.get(col)
    return ', format="ISO8601"' if info is not None and info.has_time else ""


def build_code(ds: Dataset, plan) -> tuple[str, str]:
    """Returns (analysis_code, full_display_code). analysis_code runs with `df` and `pd` predefined."""
    L = []
    if ds.cleaned_cols:
        L.append("# 1) Clean text-formatted numbers (currency symbols / thousands separators)")
        L.append(f"for _c in {ds.cleaned_cols!r}:")
        L.append("    df[_c] = pd.to_numeric(df[_c].astype(str).str.replace(r\"[^0-9.\\-]\", \"\", regex=True), errors=\"coerce\")")
        L.append("")
    L.append("# 2) Row-level filter: every condition must hold on the SAME row")
    L.append("def norm(s):")
    L.append("    return \" \".join(str(s).lower().split())")
    L.append("")
    L.append("mask = pd.Series(True, index=df.index)")
    for col, canon in plan["conds"]:
        L.append(f"mask &= df[{col!r}].map(norm) == {norm_text(canon)!r}")
    if plan["date_conds"]:
        dcol = plan["date_col"]
        L.append(f"_dates = pd.to_datetime(df[{dcol!r}], errors=\"coerce\"{_iso_kw(ds, dcol)})")
        for dc in plan["date_conds"]:
            if dc.kind == "day":
                e = f"(_dates.dt.month == {dc.m}) & (_dates.dt.day == {dc.d})" + (f" & (_dates.dt.year == {dc.y})" if dc.y else "")
            elif dc.kind == "month":
                e = f"(_dates.dt.month == {dc.m})" + (f" & (_dates.dt.year == {dc.y})" if dc.y else "")
            else:
                e = f"(_dates.dt.year == {dc.y})"
            L.append(f"mask &= {e}")
    L.append("rows = df[mask]")
    L.append("")
    L.append("# 3) Compute the answer from the matching rows")
    mode, T, agg = plan["mode"], plan["targets"], plan["agg"]
    fn = {"sum": "sum", "avg": "mean", "max": "max", "min": "min"}.get(agg)

    def tl(c):
        if c in plan["ds"].date_cols:
            return f"pd.to_datetime(rows[{c!r}], errors=\"coerce\"{_iso_kw(plan['ds'], c)}).dt.strftime(\"%Y-%m-%d\").tolist()"
        return f"rows[{c!r}].tolist()"

    if mode == "lookup":
        vals = ", ".join(f"{c!r}: {tl(c)}" for c in T)
        L.append(f"result = {{\"n_rows\": int(len(rows)), \"row_index\": rows.index.tolist(), \"values\": {{{vals}}}}}")
    elif mode == "agg":
        if agg == "count" and not T:
            L.append("result = {\"n_rows\": int(len(rows)), \"row_index\": rows.index.tolist(), \"values\": {\"count\": int(len(rows))}}")
        elif agg == "count":
            vals = ", ".join(f"{c!r}: int(rows[{c!r}].count())" for c in T)
            L.append(f"result = {{\"n_rows\": int(len(rows)), \"row_index\": rows.index.tolist(), \"values\": {{{vals}}}}}")
        else:
            vals = ", ".join(f"{c!r}: float(rows[{c!r}].{fn}())" for c in T)
            L.append(f"result = {{\"n_rows\": int(len(rows)), \"row_index\": rows.index.tolist(), \"values\": {{{vals}}}}}")
            if agg in ("max", "min"):
                c0 = T[0]
                L.append(f"result[\"row_index\"] = rows.index[rows[{c0!r}] == rows[{c0!r}].{fn}()].tolist()")
    elif mode == "group":
        g = plan["group"]
        f2 = {"sum": "sum", "avg": "mean", "max": "max", "min": "min", "count": "count"}[agg or "sum"]
        vals = ", ".join(f"{c!r}: rows.groupby({g!r})[{c!r}].{f2}().to_dict()" for c in T)
        L.append(f"result = {{\"n_rows\": int(len(rows)), \"row_index\": rows.index.tolist(), \"groups\": {{{vals}}}}}")
    elif mode == "distinct":
        vals = ", ".join(f"{c!r}: sorted(rows[{c!r}].dropna().astype(str).unique().tolist())" for c in T)
        L.append(f"result = {{\"n_rows\": int(len(rows)), \"row_index\": rows.index.tolist(), \"values\": {{{vals}}}}}")
    else:  # records
        L.append("result = {\"n_rows\": int(len(rows)), \"row_index\": rows.index.tolist()}")
    L.append("print(result)")
    analysis = "\n".join(L)
    full = "import pandas as pd\n\n" + ds.read_line + "\n\n" + analysis + "\n"
    return analysis, full


def execute(ds: Dataset, analysis: str):
    ns = {"pd": pd, "df": ds.raw.copy()}
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            exec(compile(analysis, "<proof-code>", "exec"), ns)  # code is generated from templates only
        return ns["result"], None
    except Exception as e:  # noqa: BLE001
        return None, f"{type(e).__name__}: {e}"


# ------------------------------------------------------- independent verification
def _py_num(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return None if (isinstance(v, float) and math.isnan(v)) else float(v)
    if hasattr(v, "item"):
        return _py_num(v.item())
    m = re.sub(r"[^0-9.\-]", "", str(v))
    try:
        return float(m) if m not in ("", "-", ".") else None
    except ValueError:
        return None


def _py_date(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    if isinstance(v, (pd.Timestamp, datetime)):
        return None if pd.isna(v) else v.date()
    if isinstance(v, date):
        return v
    try:
        return datetime.strptime(str(v).strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def verify(ds: Dataset, plan, result) -> tuple[bool, list]:
    """Recompute with plain-Python loops (no pandas filtering) and compare to the executed result."""
    checks, ok = [], True
    dcol = plan.get("date_col")
    parsed = ds.date_cols[dcol].parsed if dcol else None
    recs = ds.df.to_dict("index")
    hit = []
    for i, rec in recs.items():
        good = all(str(rec[c]).casefold().split() == str(v).casefold().split() for c, v in plan["conds"])
        if good and plan["date_conds"]:
            d = _py_date(parsed[i])
            for dc in plan["date_conds"]:
                if d is None or (dc.m and d.month != dc.m) or (dc.d and d.day != dc.d) or (dc.y and d.year != dc.y):
                    good = False
        if good:
            hit.append(i)
    same_rows = hit == list(result.get("row_index", [])) if plan["mode"] not in ("agg",) or plan["agg"] not in ("max", "min") else True
    if plan["mode"] == "agg" and plan["agg"] in ("max", "min"):
        same_rows = set(result["row_index"]) <= set(hit)
    checks.append(("✓" if same_rows and len(hit) == result["n_rows"] else "✗") +
                  f" Independent row scan found {len(hit)} matching row(s); executed code matched {result['n_rows']}")
    ok &= same_rows and len(hit) == result["n_rows"]

    def close(a, b):
        return (a is None and b is None) or (a is not None and b is not None and math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9))

    mode, agg = plan["mode"], plan["agg"]
    if mode in ("lookup", "distinct", "agg"):
        for c, got in result["values"].items():
            if mode == "lookup":
                exp = []
                for i in hit:
                    v = recs[i][c]
                    if c in ds.date_cols:
                        d = _py_date(parsed[i] if c == dcol else v)
                        exp.append(d.isoformat() if d else None)
                    else:
                        exp.append(v)
                same = len(exp) == len(got) and all(
                    (e is None or (isinstance(e, float) and math.isnan(e))) and (g is None or (isinstance(g, float) and math.isnan(g)))
                    or e == g for e, g in zip(exp, got))
            elif mode == "distinct":
                same = sorted({str(recs[i][c]) for i in hit if pd.notna(recs[i][c])}) == list(got)
            elif c == "count":
                same = got == len(hit)
            elif agg == "count":
                same = got == sum(1 for i in hit if pd.notna(recs[i][c]))
            else:
                nums = [x for x in (_py_num(recs[i][c]) for i in hit) if x is not None]
                if not nums:
                    exp = None
                elif agg == "sum":
                    exp = math.fsum(nums)
                elif agg == "avg":
                    exp = math.fsum(nums) / len(nums)
                elif agg == "max":
                    exp = max(nums)
                else:
                    exp = min(nums)
                same = close(exp, got if got is None or not (isinstance(got, float) and math.isnan(got)) else None)
            checks.append(("✓" if same else "✗") + f" '{c}' recomputed independently and compared")
            ok &= bool(same)
    elif mode == "group":
        g = plan["group"]
        for c, got in result["groups"].items():
            exp = {}
            for i in hit:
                k = recs[i][g]
                x = _py_num(recs[i][c])
                if pd.isna(k):
                    continue
                if x is not None or (plan["agg"] == "count"):
                    exp.setdefault(k, []).append(x)
            fn = {"sum": math.fsum, "avg": lambda v: math.fsum(v) / len(v), "max": max, "min": min,
                  "count": lambda v: len(v)}[agg or "sum"]
            exp = {k: fn([x for x in v if x is not None]) for k, v in exp.items() if [x for x in v if x is not None] or agg == "count"}
            same = set(exp) == set(got) and all(close(float(exp[k]), float(got[k])) for k in exp)
            checks.append(("✓" if same else "✗") + f" Grouped '{c}' by '{g}' recomputed independently")
            ok &= same
    # every source row really satisfies every condition
    cond_ok = all(all(norm_text(recs[i][c]) == norm_text(v) for c, v in plan["conds"]) for i in result.get("row_index", []))
    checks.append(("✓" if cond_ok else "✗") + " All returned source rows satisfy ALL conditions")
    ok &= cond_ok
    return bool(ok), checks


# ------------------------------------------------------------------- analysis
def _finish(r: Result, ds_list):
    if r.kind == "answer":
        r.overall = VERIFIED if (r.code_executed and r.verification_passed) else CANNOT_SHORT
    elif r.kind == "not_found":
        r.overall = NOT_FOUND
    elif r.kind == "cannot":
        r.overall = CANNOT_SHORT
    else:
        r.overall = PENDING
    return r


def _not_found(q, ds_name, reasons, quality="n/a", warnings=None, steps=None):
    return Result("not_found", q, dataset=ds_name, headline=NOT_FOUND, message=NOT_FOUND_SUB,
                  reasons=reasons, data_quality=quality, warnings=warnings or [], steps=steps or [])


def _replace_spans(query: str, repl):
    out = query
    for start, end, text in sorted(repl, reverse=True):
        out = out[:start] + text + out[end:]
    return out


def _tidy_options(options):
    seen, out = set(), []
    for o in options:
        if o["query"] not in seen:
            seen.add(o["query"])
            out.append(o)
    return out


def analyze(query: str, datasets: list[Dataset], currency_symbol: str = "₹", _allow_preview=True) -> Result:
    """Answer one question. The agent trace is attached afterwards and never changes the answer."""
    r = _analyze(query, datasets, currency_symbol, _allow_preview)
    try:
        from .agent import build_trace
        r.trace = build_trace(r, datasets)
    except Exception:  # noqa: BLE001 - the trace is explanatory only
        r.trace = []
    return r


def _analyze(query: str, datasets: list[Dataset], currency_symbol: str = "₹", _allow_preview=True) -> Result:
    q = (query or "").strip()
    steps = ["Inspecting uploaded datasets"]
    if not datasets:
        return _not_found(q, "", ["No dataset has been uploaded."])
    if not q:
        return Result("clarify", q, message="Type a question or a few keywords to search your data.", overall=PENDING)

    # choose the dataset that explains the query best
    parsed = [parse_query(q, ds) for ds in datasets]
    best = max(parsed, key=lambda p: (p.score, -len(p.unmatched)))
    ds = best.dataset
    steps.append(f"Relevant dataset: {ds.name}")
    ds_warns = list(ds.warnings)
    cross_w, conflicts = cross_dataset_checks(datasets) if len(datasets) > 1 else ([], [])
    ds_warns += [w for w in cross_w if ds.name in w]
    ties = [p.dataset.name for p in parsed if p is not best and p.score == best.score and not p.unmatched]
    if ties and not best.unmatched:
        ds_warns.append(f"The question also fits {', '.join(ties)}; results come from {ds.name}. Name a column or value unique to one file to be explicit.")
    for c in dict.fromkeys(list(best.targets) + ([best.group] if best.group else [])):
        if c in ds.sparse_cols:
            m_, n_ = ds.sparse_cols[c]
            ds_warns.append(f"'{c}' is mostly empty ({m_} of {n_} rows); this answer uses only the {n_ - m_} filled row(s).")
    interp = {"dataset": ds.name, "conditions": {c: v for c, v in best.conds},
              "target_fields": best.targets, "aggregation": best.agg, "group_by": best.group}
    base = dict(dataset=ds.name, data_quality=ds.quality, steps=steps, interpretation=interp)
    avail = ", ".join(ds.df.columns)

    # ---- dates that are invalid / unavailable
    if best.invalid_dates:
        return _finish(_not_found(q, ds.name, [f"Requested date is not valid: '{', '.join(best.invalid_dates)}' does not exist in the calendar.",
                                               "Requested date is not present in the uploaded dataset."], ds.quality, ds_warns, steps), datasets)
    date_col = None
    if best.date_conds:
        if not ds.date_cols:
            return _finish(_not_found(q, ds.name, ["Required column does not exist: the dataset has no date column.",
                                                   f"Available columns: {avail}"], ds.quality, ds_warns, steps), datasets)
        date_col = next(iter(ds.date_cols))
        info = ds.date_cols[date_col]
        if info.ambiguous:
            r = Result("cannot", q, headline=CANNOT, message="The date column contains ambiguous dates (DD/MM vs MM/DD), so a date filter cannot be trusted.",
                       reasons=[f"{info.ambiguous} ambiguous date value(s) in '{date_col}'"], warnings=ds_warns, **base)
            return _finish(r, datasets)
        pser = pd.to_datetime(info.parsed, errors="coerce")
        for dc in best.date_conds:
            if not _date_mask(pser, dc).any():
                rng = f" (dates in data: {pser.min():%Y-%m-%d} to {pser.max():%Y-%m-%d})" if pser.notna().any() else ""
                return _finish(_not_found(q, ds.name, [f"Requested date is not present: {dc.label()}{rng}"], ds.quality, ds_warns, steps), datasets)

    # ---- nothing understood / unknown terms
    if best.unmatched:
        recognised = bool(best.conds or best.targets or best.date_conds)
        reasons = []
        if recognised:
            reasons.append("Requested value/category does not exist: " + ", ".join(f"'{t}'" for t in best.unmatched))
        else:
            reasons.append("Required column does not exist: nothing in the dataset matches " + ", ".join(f"'{t}'" for t in best.unmatched))
        reasons.append(f"Searched exact, normalised, case-insensitive and fuzzy matches across all columns: {avail}")
        if best.fuzzy:
            reasons.append("Closest guesses for other words: " + "; ".join(
                f"'{f['span_text']}' → {f['candidates'][0]['value']}" for f in best.fuzzy))
        return _finish(_not_found(q, ds.name, reasons, ds.quality, ds_warns, steps), datasets)

    # ---- typos: suggest rather than guess
    if best.fuzzy:
        multi = [f for f in best.fuzzy if len(f["candidates"]) > 1]
        if multi:
            f = multi[0]
            opts = []
            for c in f["candidates"]:
                opts.append({"label": c["value"], "query": _replace_spans(q, [(f["start"], f["end"], c["value"])])})
            r = Result("clarify", q, headline="Which one did you mean?",
                       message=f"'{f['span_text']}' was not found, but several values are similar.",
                       options=opts, warnings=ds_warns, **base)
            return _finish(r, datasets)
        repl = [(f["start"], f["end"], f["candidates"][0]["value"]) for f in best.fuzzy]
        fixed = _replace_spans(q, repl)
        shown = [f"⚠ '{f['span_text']}' was not found." for f in best.fuzzy]
        r = Result("suggest", q, headline="Did you mean: " + ", ".join(f"'{f['candidates'][0]['value']}'" for f in best.fuzzy) + "?",
                   message="\n".join(shown), warnings=ds_warns,
                   options=[{"label": f"Use {', '.join(f['candidates'][0]['value'] for f in best.fuzzy)}", "query": fixed}], **base)
        if _allow_preview:
            r.preview = _analyze(fixed, datasets, currency_symbol, _allow_preview=False)
        return _finish(r, datasets)

    if best.ambiguous:
        text, hits = best.ambiguous[0]
        opts = []
        for col, val in hits:
            lab = f"{col} = {val}" if val else f"Column: {col}"
            opts.append({"label": lab, "query": q.replace(text, val if val else col, 1)})
        r = Result("clarify", q, headline="Which one did you mean?",
                   message=f"'{text}' could refer to more than one thing in the data.", options=opts, warnings=ds_warns, **base)
        return _finish(r, datasets)

    # ---- build the plan
    targets, agg = list(best.targets), best.agg
    if agg == "count" and targets and all(t in ds.id_cols for t in targets):
        targets = []          # "how many orders" = count rows, not count a column
    if best.group:
        mode = "group"
        if not targets:
            r = Result("clarify", q, headline="What should be grouped?",
                       message=f"Grouping by {best.group} needs a numeric field.",
                       options=[{"label": c, "query": f"{c} by {best.group}"} for c in ds.numeric_cols()], warnings=ds_warns, **base)
            return _finish(r, datasets)
        if agg is None:
            agg = "sum"
            best.assumptions.append(f"Grouping requested without an aggregation word; assumed 'sum'.")
    elif agg:
        mode = "agg"
    elif targets:
        mode = "lookup"
    elif best.conds or best.date_conds:
        mode = "records"
    elif best.bare_columns:
        mode = "records"
    else:
        mode = "records"
    plan = {"ds": ds, "conds": best.conds, "date_conds": best.date_conds, "date_col": date_col,
            "targets": targets, "agg": agg, "group": best.group, "mode": mode}

    num_cols = ds.numeric_cols()
    # a bare column or an aggregation with no usable target: ask, never guess
    if not best.conds and not best.date_conds and not targets and not (agg == "count"):
        if best.bare_columns:
            col = best.bare_columns[0]
            r = Result("ask_target", q, headline=f"{col} found.", message=f"What would you like to know about {col}?", warnings=ds_warns, **base)
            r.options = [{"label": f"{AGG_NAMES[a]} {col}", "query": f"{a_word} {col}"} for a, a_word in (("sum", "total"), ("avg", "average"), ("max", "highest"), ("min", "lowest"))] if col in num_cols else [{"label": f"List {col}", "query": f"{col}"}]
            return _finish(r, datasets)
        r = Result("not_found", q, headline=NOT_FOUND, message=NOT_FOUND_SUB, reasons=[f"Nothing in the question matched the data. Available columns: {avail}"], warnings=ds_warns, **base)
        return _finish(r, datasets)

    if agg in ("sum", "avg", "max", "min") and not targets:
        r = Result("ask_target", q, headline="Which field?", message=f"Which numeric field should be used for the {AGG_NAMES[agg].lower()}?",
                   options=[{"label": c, "query": f"{q} {c}"} for c in num_cols], warnings=ds_warns, **base)
        return _finish(r, datasets)
    if agg in ("sum", "avg", "max", "min") or (mode == "group"):
        bad = [t for t in targets if t not in num_cols]
        if bad:
            r = Result("cannot", q, headline=CANNOT, message=f"'{bad[0]}' is not numeric, so '{AGG_NAMES.get(agg or 'sum')}' cannot be computed.",
                       reasons=[f"Column '{bad[0]}' is not a numeric column."], warnings=ds_warns, **base)
            return _finish(r, datasets)
    if mode == "lookup" and not best.conds and not best.date_conds:
        mode = plan["mode"] = "distinct" if not any(t in num_cols for t in targets) else "lookup"
        if mode == "lookup":   # bare numeric column with no condition and no aggregation word
            c = targets[0]
            r = Result("ask_target", q, headline=f"{c} found.", message=f"What would you like to know about {c}?",
                       options=[{"label": f"{AGG_NAMES[a]} {c}", "query": f"{w} {c}"} for a, w in (("sum", "total"), ("avg", "average"), ("max", "highest"), ("min", "lowest"))],
                       warnings=ds_warns, **base)
            return _finish(r, datasets)

    # ---- find matching rows
    mask = _mask_df(ds, plan)
    n_rows = int(mask.sum())
    steps.append(f"Row filter: {len(plan['conds']) + len(plan['date_conds'])} condition(s) applied to the same row → {n_rows} match(es)")
    if n_rows == 0:
        reasons = ["No matching records were found for all conditions together."]
        for col, v in plan["conds"]:
            cnt = int((ds.df[col].map(norm_text) == norm_text(v)).sum())
            reasons.append(f"{col} = {v}: {cnt} row(s) on its own")
        return _finish(_not_found(q, ds.name, reasons, ds.quality, ds_warns, steps), datasets)

    # contradictory values between datasets?
    mrows = ds.df[mask]
    for cf in conflicts:
        if ds.name in (cf["a"], cf["b"]) and cf["col"] in targets:
            kc = cf["key"] if cf["key"] in ds.df.columns else None
            if kc and any(str(v) in cf["ids"] for v in mrows[kc]):
                other = cf["b"] if cf["a"] == ds.name else cf["a"]
                r = Result("cannot", q, headline=CANNOT, message=f"'{cf['col']}' contradicts {other} for the matching record(s).",
                           reasons=[f"{ds.name} and {other} disagree on '{cf['col']}' for the same {cf['key']}."],
                           warnings=ds_warns, **base)
                return _finish(r, datasets)

    # currency inconsistency across summed rows
    if agg in ("sum", "avg") or (mode == "group"):
        from .loader import CURRENCY_RE, _norm_sym
        for t in targets:
            seen = set()
            if t in ds.currency_cols:
                for cell in ds.raw.loc[mrows.index, t].dropna().astype(str):
                    m = CURRENCY_RE.match(cell)
                    if m:
                        seen |= {_norm_sym(g) for g in (m.group("s1"), m.group("s2")) if g}
            if len(seen) > 1:
                r = Result("cannot", q, headline=CANNOT, message=f"'{t}' mixes currencies ({', '.join(sorted(seen))}) in the matching rows; totals would be meaningless.",
                           reasons=["Currency/unit inconsistency detected."], warnings=ds_warns, **base)
                return _finish(r, datasets)
        for cc in [c for c in ds.df.columns if "currency" in c.lower()]:
            if mrows[cc].dropna().nunique() > 1:
                r = Result("cannot", q, headline=CANNOT, message=f"Matching rows use more than one currency ('{cc}'); they cannot be added safely.",
                           reasons=["Currency/unit inconsistency detected."], warnings=ds_warns, **base)
                return _finish(r, datasets)

    # ---- records / ask target
    head_bits = [v for _, v in plan["conds"]] + [d.label() for d in plan["date_conds"]]
    heads = " · ".join(head_bits)
    recs = [source_record(ds, i, currency_symbol) for i in mrows.index[:25]]
    if mode == "records":
        what = " + ".join(head_bits) + "".join(f" {c.lower()}" for c in best.bare_columns[:1])
        r = Result("ask_target", q, headline=f"{what} found.", message=f"{n_rows} matching record{'s' if n_rows != 1 else ''} found. What would you like to know?",
                   source_records=recs, n_matches=n_rows, warnings=ds_warns, **base)
        used = {c for c, _ in plan["conds"]}
        ct = _cond_text(plan)
        opts = [{"label": c, "query": f"{ct} {c}"} for c in ds.df.columns if c not in used and c not in ds.date_cols]
        if n_rows > 1:
            for c in num_cols:
                if c not in used:
                    opts.append({"label": f"Total {c}", "query": f"total {c} {ct}"})
                    opts.append({"label": f"Average {c}", "query": f"average {c} {ct}"})
        r.options = _tidy_options(opts)
        r.assumptions = best.assumptions
        return _finish(r, datasets)

    # ---- lookup with several rows: decide whether the answer is unambiguous
    if mode == "lookup" and n_rows > 1:
        same = all(mrows[t].nunique(dropna=False) == 1 for t in targets)
        if not same:
            ct = _cond_text(plan)
            opts = []
            for t in targets:
                if t in num_cols:
                    opts += [{"label": f"Total {t}", "query": f"total {t} {ct}"}, {"label": f"Average {t}", "query": f"average {t} {ct}"}]
            r = Result("clarify", q, headline=f"{n_rows} matching records found.",
                       message="More than one record matches and they differ, so I won't pick one. Aggregate them, or add an Order ID / date to narrow it down.",
                       source_records=recs, n_matches=n_rows, options=opts, warnings=ds_warns, assumptions=best.assumptions, **base)
            return _finish(r, datasets)
        best.assumptions.append(f"{n_rows} matching records all share the same value for {', '.join(targets)}.")

    # ---- generate, execute, verify
    steps.append("Generating Pandas code")
    analysis, full = build_code(ds, plan)
    steps.append("Executing code")
    result, err = execute(ds, analysis)
    r = Result("answer", q, headline=heads.upper() if heads else "RESULT", code=full, code_executed=err is None,
               exec_error=err, n_matches=n_rows, source_records=recs, warnings=ds_warns, assumptions=list(best.assumptions), **base)
    if err:
        r.kind = "cannot"
        r.headline = CANNOT
        r.message = "The generated code failed to run, so no answer is shown."
        r.reasons = [err]
        return _finish(r, datasets)
    steps.append("Verifying independently")
    ok, checks = verify(ds, plan, result)
    r.verification_passed, r.verification_checks = ok, checks
    if not ok:
        r.kind = "cannot"
        r.headline = CANNOT
        r.message = "Independent verification disagreed with the executed code, so the answer is withheld."
        return _finish(r, datasets)

    # ---- format the answer
    first = mrows.index[0]
    for t in targets or []:
        miss = int(mrows[t].isna().sum())
        if miss and mode == "lookup" and n_rows == 1:
            r.kind = "cannot"
            r.headline = CANNOT
            r.message = f"The matching record has no value for '{t}'."
            r.reasons = ["Missing value in the source record."]
            return _finish(r, datasets)
        if miss:
            r.warnings.append(f"{miss} of the {n_rows} matching rows have a missing '{t}' and were excluded from the calculation.")
            r.assumptions.append(f"Missing '{t}' values are excluded (not treated as zero).")
            r.data_quality = "Fair" if r.data_quality == "Good" else r.data_quality
    if agg in ("sum", "avg") and n_rows > 1:
        kc = next((c for c in ds.id_cols), None)
        if kc and mrows[kc].dropna().duplicated().any():
            r.warnings.append(f"Duplicate '{kc}' values among matching rows — totals may double-count.")
        elif mrows.duplicated().any():
            r.warnings.append("Duplicate rows among matching records — totals may double-count.")
    ctx = " · ".join(f"{c}: {v}" for c, v in plan["conds"])
    if mode == "lookup":
        for t, vals in result["values"].items():
            v = vals[0]
            raw = ds.raw.at[first, t] if t in ds.currency_cols else None
            r.answer_lines.append((t, fmt_value(ds, t, v, currency_symbol, raw)))
        r.message = ctx
    elif mode == "agg":
        for t, v in result["values"].items():
            label = "Matching records" if t == "count" else f"{AGG_NAMES[agg]} {t}"
            if t == "count":
                r.answer_lines.append((label, str(v)))
            elif agg == "count":
                r.answer_lines.append((f"Non-empty {t}", str(v)))
            else:
                r.answer_lines.append((label, fmt_value(ds, t, v, currency_symbol)))
        r.message = (ctx + " · " if ctx else "") + f"computed over {n_rows} record{'s' if n_rows != 1 else ''}"
        if agg in ("max", "min"):
            r.source_records = [source_record(ds, i, currency_symbol) for i in result["row_index"][:25]]
    elif mode == "group":
        t = targets[0]
        for g, v in result["groups"][t].items():
            r.group_table.append({plan["group"]: g, f"{AGG_NAMES[agg]} {t}": fmt_value(ds, t, v, currency_symbol)})
        r.answer_lines.append((f"{AGG_NAMES[agg]} {t} by {plan['group']}", f"{len(r.group_table)} groups"))
        r.message = ctx or "all records"
    elif mode == "distinct":
        for t, vals in result["values"].items():
            r.answer_lines.append((t, ", ".join(vals)))
        r.message = f"{len(next(iter(result['values'].values())))} distinct value(s)"
    r.overall = VERIFIED
    return _finish(r, datasets)


# ---------------------------------------------------------------- autocomplete
def suggest(partial: str, datasets: list[Dataset], limit: int = 8) -> list[dict]:
    """Suggestions for the last word(s) typed, built from the real schema and values."""
    text = partial.rstrip()
    if not text:
        return []
    words = text.split()
    out, seen = [], set()

    def add(label, kind, n_words):
        head = " ".join(words[:-n_words]) if n_words < len(words) else ""
        qy = (head + " " + label).strip()
        if label.lower() not in seen and qy.lower() != text.lower():
            seen.add(label.lower())
            out.append({"label": label, "query": qy, "kind": kind})

    for n_words in (2, 1):
        if len(words) < n_words:
            continue
        frag = compact(" ".join(words[-n_words:]))
        if len(frag) < 2:
            continue
        for ds in datasets:
            for c in ds.df.columns:
                cc, toks = compact(c), [compact(t) for t in re.findall(r"[A-Za-z0-9]+", str(c))]
                if cc.startswith(frag) or any(t.startswith(frag) for t in toks):
                    add(c, "column", n_words)
            if len(ds.df) and n_words == 1:
                from .parser import SYNONYMS
                related = dict(SYNONYMS)
                related["price"] = SYNONYMS["price"] + ["revenue", "sales"]   # suggestion-only: price-ish -> money columns
                for key, targets in related.items():
                    if key.startswith(frag):
                        for c in ds.df.columns:
                            if any(sing(w) in {sing(t) for t in re.findall(r"[a-z0-9]+", c.lower())} for w in targets):
                                add(c, "column", n_words)
            from .parser import Index
            idx = Index(ds)
            for (col, canon), vc in idx.raw_values.items():
                if vc.startswith(frag) or any(compact(w).startswith(frag) for w in canon.split()) or (len(frag) >= 4 and frag in vc):
                    add(canon, "value", n_words)
        if out:
            break
    if not out:
        frag = compact(words[-1])
        if len(frag) >= 4:
            for ds in datasets:
                from .parser import Index
                for (col, canon), vc in Index(ds).raw_values.items():
                    if similarity(frag, vc) >= 0.78:
                        add(canon, "value", 1)
    return out[:limit]
