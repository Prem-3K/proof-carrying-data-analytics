"""Dataset loading, cleaning and data-quality checks (no Streamlit dependency)."""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

import pandas as pd

CURRENCY_RE = re.compile(
    r"^\s*(?P<s1>[$₹€£¥]|rs\.?|inr|usd|eur|gbp)?\s*(?P<num>-?\d[\d,]*(?:\.\d+)?)\s*(?P<s2>[$₹€£¥]|inr|usd|eur|gbp)?\s*$",
    re.I,
)
SLASH_RE = re.compile(r"^\s*(\d{1,2})[/-](\d{1,2})[/-](\d{4})\s*$")
ID_NAME_RE = re.compile(r"(^|[\s_\-])id($|[\s_\-])|^id|id$", re.I)
# a clock time such as 07:00, 9:30, 14:05:10 or 7:00 PM (NOT a calendar date)
TIME_RE = re.compile(r"^\s*([01]?\d|2[0-3]):[0-5]\d(:[0-5]\d)?(\.\d+)?\s*([ap]\.?m\.?)?\s*$", re.I)
# ISO timestamps such as 2026-09-01 10:30:00 or 2026-09-01T10:30:00Z -> keep the date part
DATETIME_RE = re.compile(r"^(\d{4}-\d{1,2}-\d{1,2})[ T]\d{1,2}:\d{2}(:\d{2}(\.\d+)?)?\s*(Z|[+-]\d{2}:?\d{2})?$")
# a column that is mostly empty is a property of the data, not an error in it
SPARSE_FRAC = 0.5
SPARSE_MIN_ROWS = 10


@dataclass
class DateInfo:
    parsed: pd.Series              # datetime64 values (NaT where unusable)
    ambiguous: int = 0             # cells like 03/04/2026 (day/month unclear)
    invalid: list = field(default_factory=list)
    iso: bool = True               # True if column is plain ISO yyyy-mm-dd or real datetimes
    has_time: bool = False         # values carry a clock part (2026-09-01 10:30:00); code must parse as ISO8601


@dataclass
class Dataset:
    name: str
    source: str
    sheet: str | None
    raw: pd.DataFrame               # exactly as read from the file
    df: pd.DataFrame                # cleaned (currency text -> numbers)
    currency_cols: dict             # col -> set of currency symbols seen
    cleaned_cols: list              # columns converted from text to numbers
    date_cols: dict                 # col -> DateInfo
    id_cols: list
    warnings: list
    quality: str
    read_line: str                  # pandas line that loads this dataset
    time_cols: list = field(default_factory=list)     # columns holding clock times (07:00), kept as labels
    sparse_cols: dict = field(default_factory=dict)   # col -> (missing, rows) for mostly-empty columns
    notes: list = field(default_factory=list)         # informational profile notes (not warnings)

    @property
    def columns(self):
        return list(self.df.columns)

    def numeric_cols(self):
        return [c for c in self.df.columns
                if pd.api.types.is_numeric_dtype(self.df[c]) and c not in self.id_cols and c not in self.date_cols]


def _is_text(series: pd.Series) -> bool:
    return pd.api.types.is_string_dtype(series) or series.dtype == object


def _norm_sym(s: str) -> str:
    s = s.strip().upper().rstrip(".")
    return {"RS": "₹", "INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}.get(s, s)


def _clean_numeric_text(df: pd.DataFrame):
    out = df.copy()
    cleaned, currency = [], {}
    for col in df.columns:
        s = df[col]
        if not _is_text(s):
            continue
        nn = s.dropna().astype(str)
        if nn.empty:
            continue
        ms = [CURRENCY_RE.match(v) for v in nn]
        ok = sum(m is not None for m in ms)
        if ok / len(nn) < 0.8:
            continue
        syms = set()
        for m in ms:
            if m:
                for g in (m.group("s1"), m.group("s2")):
                    if g:
                        syms.add(_norm_sym(g))
        has_comma = any("," in v for v in nn)
        if not syms and not has_comma:
            continue
        out[col] = pd.to_numeric(s.astype(str).str.replace(r"[^0-9.\-]", "", regex=True), errors="coerce")
        out.loc[s.isna(), col] = float("nan")
        cleaned.append(col)
        if syms:
            currency[col] = syms
    return out, cleaned, currency


def _detect_times(df: pd.DataFrame):
    """Columns whose values are clock times (07:00, 14:30:00, 7:00 PM): labels, not calendar dates."""
    out = []
    for col in df.columns:
        s = df[col]
        if pd.api.types.is_datetime64_any_dtype(s) or not _is_text(s):
            continue
        nn = s.dropna().astype(str)
        if nn.empty:
            continue
        if sum(TIME_RE.match(v) is not None for v in nn) / len(nn) >= 0.8:
            out.append(col)
    return out


def _detect_dates(df: pd.DataFrame, exclude=()):
    dates = {}
    for col in df.columns:
        if col in exclude:
            continue
        s = df[col]
        if pd.api.types.is_datetime64_any_dtype(s):
            dates[col] = DateInfo(parsed=s, iso=True)
            continue
        if not _is_text(s):
            continue
        nn = s.dropna()
        if nn.empty:
            continue
        # timestamps like "2026-09-01 10:30:00": the calendar date is what matters
        has_time = bool(s.dropna().astype(str).str.strip().str.match(DATETIME_RE).any())
        s = s.where(s.isna(), s.astype(str).str.strip().str.replace(DATETIME_RE, r"\1", regex=True))
        nn = s.dropna()
        iso = pd.to_datetime(s, format="%Y-%m-%d", errors="coerce")
        valid = int(iso.notna().sum())
        named = bool(re.search(r"date|time|\bday\b", str(col), re.I))
        if not (named or valid / len(nn) >= 0.8):
            continue
        parsed = iso.copy()
        invalid, ambiguous = [], 0
        for idx in nn.index[iso[nn.index].isna()]:
            v = str(s[idx]).strip()
            m = SLASH_RE.match(v)
            if m:
                a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
                if a <= 12 and b <= 12 and a != b:
                    ambiguous += 1
                    continue
                d, mo = (a, b) if a > 12 else (b, a)
                try:
                    parsed[idx] = pd.Timestamp(year=y, month=mo, day=d)
                    continue
                except ValueError:
                    pass
            invalid.append(v)
        if valid == 0 and ambiguous == 0 and not re.search(r"date|\bday\b", str(col), re.I):
            continue    # e.g. a column called "Time" with no parseable dates: plain text, not a date column
        if named or valid > 0 or ambiguous:
            dates[col] = DateInfo(parsed=parsed, ambiguous=ambiguous, invalid=invalid,
                                  iso=(ambiguous == 0 and not any(SLASH_RE.match(str(x)) for x in nn)),
                                  has_time=has_time)
    return dates


def _is_sparse(miss: int, n: int) -> bool:
    return n >= SPARSE_MIN_ROWS and miss / n >= SPARSE_FRAC


def quality_report(ds_df: pd.DataFrame, id_cols, date_cols, currency_cols):
    warns = []
    n = len(ds_df)
    penalty = 0
    for c in ds_df.columns:
        miss = int(ds_df[c].isna().sum())
        if miss and not _is_sparse(miss, n):
            warns.append(f"Missing values: {miss} of {n} in '{c}'")
            penalty += 1
    dup_rows = int(ds_df.duplicated().sum())
    if dup_rows:
        warns.append(f"Duplicate rows: {dup_rows} exact duplicate row(s)")
        penalty += 2
    for c in id_cols:
        dups = int(ds_df[c].dropna().duplicated().sum())
        if dups:
            warns.append(f"Duplicate IDs: {dups} repeated value(s) in '{c}'")
            penalty += 2
    for c, info in date_cols.items():
        if info.invalid:
            ex = ", ".join(map(str, info.invalid[:3]))
            warns.append(f"Invalid dates: {len(info.invalid)} in '{c}' (e.g. {ex})")
            penalty += 2
        if info.ambiguous:
            warns.append(f"Ambiguous dates: {info.ambiguous} in '{c}' could be DD/MM or MM/DD")
            penalty += 2
    for c, syms in currency_cols.items():
        if len(syms) > 1:
            warns.append(f"Currency inconsistency: '{c}' mixes {', '.join(sorted(syms))}")
            penalty += 3
    label = "Good" if penalty == 0 else ("Fair" if penalty <= 3 else "Poor")
    return warns, label


def build_dataset(source: str, sheet, raw: pd.DataFrame, read_line: str) -> Dataset:
    raw = raw.copy()
    raw.columns = [str(c).strip() for c in raw.columns]
    df, cleaned, currency = _clean_numeric_text(raw)
    times = _detect_times(df)
    dates = _detect_dates(df, exclude=times)
    ids = [c for c in df.columns if ID_NAME_RE.search(str(c)) and c not in dates]
    warns, label = quality_report(df, ids, dates, currency)
    n = len(df)
    sparse, notes = {}, []
    for c in df.columns:
        miss = int(df[c].isna().sum())
        if miss and _is_sparse(miss, n):
            sparse[c] = (miss, n)
            notes.append(f"'{c}' is mostly empty ({miss} of {n} rows). Questions about it use only the {n - miss} filled row(s).")
    for c in times:
        notes.append(f"'{c}' holds times of day (e.g. {df[c].dropna().astype(str).iloc[0]}); they are treated as labels, not calendar dates.")
    name = source if sheet is None else f"{source} [{sheet}]"
    return Dataset(name=name, source=source, sheet=sheet, raw=raw, df=df, currency_cols=currency,
                   cleaned_cols=cleaned, date_cols=dates, id_cols=ids, warnings=warns,
                   quality=label, read_line=read_line, time_cols=times, sparse_cols=sparse, notes=notes)


def load_dataset(file_name: str, data: bytes) -> list[Dataset]:
    ext = file_name.lower().rsplit(".", 1)[-1] if "." in file_name else ""
    out = []
    if ext == "csv":
        try:
            raw = pd.read_csv(io.BytesIO(data))
        except UnicodeDecodeError:
            raw = pd.read_csv(io.BytesIO(data), encoding="latin-1")
        frames = [(None, raw, f"df = pd.read_csv({file_name!r})")]
    elif ext in ("xlsx", "xlsm"):
        sheets = pd.read_excel(io.BytesIO(data), sheet_name=None, engine="openpyxl")
        frames = [(sh, f, f"df = pd.read_excel({file_name!r}, sheet_name={sh!r}, engine='openpyxl')")
                  for sh, f in sheets.items()]
    else:
        raise ValueError(f"Unsupported file type: {file_name} (use .csv or .xlsx)")
    for sheet, frame, line in frames:
        if frame.empty or len(frame.columns) == 0:
            continue
        out.append(build_dataset(file_name, sheet, frame, line))
    if not out:
        raise ValueError(f"{file_name} contains no data")
    return out


def _key(c):
    return re.sub(r"[^a-z0-9]", "", str(c).lower())


def cross_dataset_checks(datasets: list[Dataset]):
    """Find contradictory values for the same ID/column across datasets."""
    warnings, conflicts = [], []
    for i in range(len(datasets)):
        for j in range(i + 1, len(datasets)):
            a, b = datasets[i], datasets[j]
            shared_ids = [(ca, cb) for ca in a.id_cols for cb in b.id_cols if _key(ca) == _key(cb)]
            if not shared_ids:
                continue
            ca, cb = shared_ids[0]
            da = a.df.drop_duplicates(subset=[ca]).set_index(a.df.drop_duplicates(subset=[ca])[ca].astype(str))
            db = b.df.drop_duplicates(subset=[cb]).set_index(b.df.drop_duplicates(subset=[cb])[cb].astype(str))
            common = da.index.intersection(db.index)
            for col_a in a.numeric_cols():
                col_b = next((c for c in b.numeric_cols() if _key(c) == _key(col_a)), None)
                if col_b is None:
                    continue
                bad = []
                for k in common:
                    va, vb = da.at[k, col_a], db.at[k, col_b]
                    if pd.notna(va) and pd.notna(vb) and abs(float(va) - float(vb)) > 1e-9:
                        bad.append(k)
                if bad:
                    conflicts.append({"a": a.name, "b": b.name, "key": ca, "col": col_a,
                                      "ids": set(bad)})
                    warnings.append(
                        f"Conflicting values: '{col_a}' differs between {a.name} and {b.name} "
                        f"for {len(bad)} shared {ca} value(s) (e.g. {', '.join(bad[:3])})")
    return warnings, conflicts
