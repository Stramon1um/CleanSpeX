"""Reading the CSV file exported by the PlantEye / Phenospex software.

The same rules as the web app (``parse_planteye`` in CleanSpeX.qmd):

- every column is read as text, so that metadata stay exactly as written
  (``T``, ``01``, ``NA``); parameters become numbers when they are averaged;
- UTF-8 with or without a byte order mark; lines that are not UTF-8 are read as Latin-1;
- ``unit``, ``timestamp`` and ``treatment`` are required; ``unit`` is ``a:x:y``;
- dates in ISO or European formats, also followed by a time; the format that reads
  most rows wins, so one broken date does not reject the file.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from cleanspex.i18n import _

META_COLS = ["unit", "timestamp", "sensor", "genotype", "g_alias", "treatment",
             "date", "posA", "posX", "posY"]
ID_COLS_DAILY = ["unit", "date", "treatment", "posX", "posY", "genotype", "g_alias", "n_scans"]
REQUIRED = ["unit", "timestamp", "treatment"]
# label of the pots without a treatment (or genotype): "" cannot name a colour
NO_TREATMENT = "(none)"
UNIT_TOKENS = {"nm", "mm", "cm", "dm", "m", "mm2", "cm2", "dm2", "m2", "mm3", "cm3", "dm3", "m3",
               "mm²", "cm²", "dm²", "m²", "mm³", "cm³", "dm³",
               "m³", "g", "mg", "kg", "µg", "°", "deg", "px"}
DIST_RE = re.compile(r"\[.+\]")

# date formats tried, in this order; the first that reads most rows wins
DATE_FORMATS = ["%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d.%m.%Y", "%d-%m-%Y", "%m/%d/%Y"]
_DATE_RES = {
    "%Y-%m-%d": (re.compile(r"^(\d{1,4})-(\d{1,2})-(\d{1,2})"), ("y", "m", "d")),
    "%Y/%m/%d": (re.compile(r"^(\d{1,4})/(\d{1,2})/(\d{1,2})"), ("y", "m", "d")),
    "%d/%m/%Y": (re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{1,4})"), ("d", "m", "y")),
    "%d.%m.%Y": (re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{1,4})"), ("d", "m", "y")),
    "%d-%m-%Y": (re.compile(r"^(\d{1,2})-(\d{1,2})-(\d{1,4})"), ("d", "m", "y")),
    "%m/%d/%Y": (re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{1,4})"), ("m", "d", "y")),
}
YEAR_RANGE = (1990, 2100)


class PlantEyeError(Exception):
    """A file that cannot be used; ``code`` is one of cols, date, unit, empty."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def param_unit(p: str) -> str:
    """Unit in the last word of a parameter name (``Height mm`` -> ``mm``), or ""."""
    p = p.strip()
    tok = re.sub(r"^\(|\)$", "", re.sub(r"^.*\s", "", p))
    return tok if re.search(r"\s", p) and tok in UNIT_TOKENS else ""


def _read_one(texts: pd.Series, fmt: str) -> pd.Series:
    rx, order = _DATE_RES[fmt]
    parts = texts.str.extract(rx)
    parts.columns = list(order)
    out = pd.Series(pd.NaT, index=texts.index, dtype="datetime64[ns]")
    ok = parts.notna().all(axis=1)
    if not ok.any():
        return out
    num = parts[ok].astype(int)
    good = (num["y"] >= YEAR_RANGE[0]) & (num["y"] <= YEAR_RANGE[1])
    num = num[good]
    if num.empty:
        return out
    # invalid days (30 February) become NaT
    dates = pd.to_datetime(dict(year=num["y"], month=num["m"], day=num["d"]), errors="coerce")
    out.loc[dates.index] = dates.astype("datetime64[ns]")
    return out


@dataclass
class DateReading:
    dates: pd.Series
    format: str
    ambiguous: bool


def parse_dates(values) -> DateReading:
    """Dates of the scans; time and anything after the date is ignored.

    ``ambiguous`` is True when DD/MM/YYYY was chosen and MM/DD/YYYY reads as many rows.
    """
    s = pd.Series(values, dtype="object").astype(str).str.strip()
    s = s.where(pd.Series(values, dtype="object").notna(), "")
    parsed = {f: _read_one(s, f) for f in DATE_FORMATS}
    n_ok = {f: int(d.notna().sum()) for f, d in parsed.items()}
    best = max(DATE_FORMATS, key=lambda f: (n_ok[f], -DATE_FORMATS.index(f)))
    ambiguous = best == "%d/%m/%Y" and n_ok[best] > 0 and n_ok["%m/%d/%Y"] == n_ok[best]
    return DateReading(parsed[best], best, ambiguous)


def _decode(raw: bytes) -> tuple[str, bool]:
    """Text of the file and whether some lines had to be read as Latin-1."""
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    try:
        return raw.decode("utf-8"), False
    except UnicodeDecodeError:
        pass
    lines = []
    for line in raw.splitlines(keepends=True):
        try:
            lines.append(line.decode("utf-8"))
        except UnicodeDecodeError:
            lines.append(line.decode("latin-1"))
    return "".join(lines), True


def _clean_header(name: str) -> str:
    for bom in ("﻿", "ï»¿"):  # a byte order mark, also read as Latin-1
        if name.startswith(bom) and len(name) > len(bom):
            name = name[len(bom):]
    return name.strip()


def _position(parts: list[str], i: int):
    if len(parts) < 3:
        return np.nan
    text = parts[i].strip()
    try:
        return int(text)
    except ValueError:
        try:
            v = float(text)
        except ValueError:
            return np.nan
        return int(v) if np.isfinite(v) else np.nan


@dataclass
class PlantEyeData:
    """The scans of a PlantEye file, one row per scan, every column as text."""

    raw: pd.DataFrame
    name: str = ""
    bad_dates: int = 0
    ambiguous_dates: bool = False
    latin1: bool = False
    date_format: str = ""
    main: list[str] = field(default_factory=list)
    dist: list[str] = field(default_factory=list)

    @property
    def parameters(self) -> list[str]:
        return [c for c in self.raw.columns if c in self.main or c in self.dist]

    @property
    def base_name(self) -> str:
        return re.sub(r"\.csv$", "", self.name, flags=re.IGNORECASE) or "planteye"

    @property
    def units(self) -> list[str]:
        return list(dict.fromkeys(self.raw["unit"]))

    @property
    def dates(self) -> list[pd.Timestamp]:
        return sorted(self.raw["date"].unique())

    def multi_sensor(self) -> bool:
        """True when a pot was read by more than one sensor head on the same day."""
        if "sensor" not in self.raw.columns:
            return False
        s = self.raw[self.raw["sensor"] != ""]
        if s.empty:
            return False
        return bool((s.groupby(["unit", "date"])["sensor"].nunique() > 1).any())

    def pot_table(self) -> pd.DataFrame:
        """One row per pot: unit, treatment, genotype, posA, posX, posY (first scan)."""
        cols = [c for c in ("unit", "treatment", "genotype", "posA", "posX", "posY")
                if c in self.raw.columns]
        return self.raw[cols].drop_duplicates("unit").reset_index(drop=True)


def classify_params(columns) -> tuple[list[str], list[str]]:
    """Main parameters and distribution bins (names with ``[...]``)."""
    params = [c for c in columns if c not in META_COLS]
    dist = [c for c in params if DIST_RE.search(c)]
    return [c for c in params if c not in dist], dist


def read_planteye(source: str | Path | bytes, name: str | None = None) -> PlantEyeData:
    """Read a PlantEye CSV from a path or from its bytes."""
    if isinstance(source, (str, Path)):
        path = Path(source)
        raw_bytes = path.read_bytes()
        name = name or path.name
    else:
        raw_bytes = bytes(source)
    text, latin1 = _decode(raw_bytes)
    if not text.strip():
        raise PlantEyeError("empty", _("The file is empty."))
    try:
        df = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False, na_filter=False,
                         skipinitialspace=False)
    except (pd.errors.ParserError, pd.errors.EmptyDataError) as e:
        raise PlantEyeError("empty", _("The file cannot be read as CSV: {error}").format(error=e))
    df = df.fillna("")  # short rows: the missing fields are empty, as in read.csv
    df.columns = [_clean_header(str(c)) for c in df.columns]
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise PlantEyeError("cols", _("Required columns missing: {columns}. The file must have "
                                      "unit, timestamp and treatment.").format(
                                          columns=", ".join(missing)))
    df = df.loc[:, ~pd.Index(df.columns).duplicated()].copy()
    for m in META_COLS:
        if m in df.columns:
            df[m] = df[m].astype(str).str.strip()
    for m in ("unit", "timestamp"):
        df.loc[df[m] == "NA", m] = ""
    df.loc[df["treatment"] == "", "treatment"] = NO_TREATMENT
    reading = parse_dates(df["timestamp"])
    df["date"] = reading.dates
    if df["date"].isna().all():
        raise PlantEyeError("date", _("No readable date in the timestamp column. Accepted: "
                                      "YYYY-MM-DD, DD/MM/YYYY, DD.MM.YYYY, DD-MM-YYYY "
                                      "(optionally followed by the time)."))
    bad_dates = int(df["date"].isna().sum())
    df = df[df["date"].notna() & (df["unit"] != "")].copy()
    parts = df["unit"].str.split(":")
    df["posX"] = [_position(p, 1) for p in parts]
    df["posY"] = [_position(p, 2) for p in parts]
    if df.empty or df["posX"].isna().any() or df["posY"].isna().any():
        raise PlantEyeError("unit", _("The unit column must identify every pot as a:x:y "
                                      "(e.g. 1:3:5, column 3 and row 5 of the bench)."))
    df["posX"] = df["posX"].astype(int)
    df["posY"] = df["posY"].astype(int)
    df["posA"] = [p[0] for p in parts]
    df = df.reset_index(drop=True)
    main, dist = classify_params(df.columns)
    return PlantEyeData(df, name or "planteye.csv", bad_dates, reading.ambiguous, latin1,
                        reading.format, main, dist)


def as_numeric(values: pd.Series) -> pd.Series:
    """Numbers of a text column; text that is not a number becomes NaN."""
    if pd.api.types.is_numeric_dtype(values):
        return values.astype(float)
    return pd.to_numeric(values.astype(str).str.strip(), errors="coerce").astype(float)


def count_non_numeric(raw: pd.DataFrame, params: list[str]) -> dict[str, int]:
    """Values present but not numbers (e.g. a decimal comma), per parameter; only > 0."""
    out = {}
    for p in params:
        if p not in raw.columns:
            continue
        s = raw[p].astype(str).str.strip()
        present = (s != "") & ~s.str.upper().isin(["NA", "NAN"])
        n = int((present & as_numeric(s).isna()).sum())
        if n:
            out[p] = n
    return out


def example_path() -> Path:
    return Path(__file__).resolve().parent.parent / "resources" / "example_planteye.csv"
