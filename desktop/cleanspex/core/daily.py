"""Daily means per plant, grouping, means per group and day, export formats.

The experimental unit is the pot (``unit``, one plant per pot). Every scan of the same
pot on the same day (repeated scans, and the readings of different sensor heads) is a
technical replicate: they are averaged first, so every plant gives exactly one row per
day (``daily_mean_per_plant``, as in the web app).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from cleanspex.core.planteye import ID_COLS_DAILY, NO_TREATMENT, as_numeric

GROUP_BY = ("treatment", "genotype", "both")
TIMES = " × "  # treatment x genotype


def daily_mean_per_plant(raw: pd.DataFrame, params: list[str]) -> pd.DataFrame:
    """One row per pot and day: identifiers, ``n_scans`` and the mean of each parameter."""
    params = [p for p in params if p in raw.columns]
    info_cols = [c for c in ("unit", "date", "treatment", "posX", "posY", "genotype", "g_alias")
                 if c in raw.columns]
    keys = ["unit", "date"]
    info = raw.drop_duplicates(keys)[info_cols].reset_index(drop=True)
    grouped = raw.groupby(keys, sort=False)
    sizes = grouped.size()
    info["n_scans"] = sizes.reindex(pd.MultiIndex.from_frame(info[keys])).to_numpy().astype(int)
    if params:
        nums = pd.DataFrame({p: as_numeric(raw[p]) for p in params})
        nums[keys] = raw[keys]
        means = nums.groupby(keys, sort=False)[params].mean()
        means = means.reindex(pd.MultiIndex.from_frame(info[keys]))
        for p in params:
            info[p] = means[p].to_numpy()
    out = info.sort_values(["date", "posX", "posY"], kind="mergesort").reset_index(drop=True)
    return out


def daily_parameters(daily: pd.DataFrame) -> list[str]:
    return [c for c in daily.columns if c not in ID_COLS_DAILY and c != "group"]


def usable_parameters(daily: pd.DataFrame, params: list[str]) -> list[str]:
    """Parameters with at least one value."""
    return [p for p in params if p in daily.columns and daily[p].notna().any()]


# --------------------------------------------------------------------------- #
# Grouping: treatment, genotype or treatment x genotype
# --------------------------------------------------------------------------- #


def genotype_labels(df: pd.DataFrame) -> pd.Series:
    if "genotype" not in df.columns:
        return pd.Series(NO_TREATMENT, index=df.index, dtype=object)
    g = df["genotype"].astype(object).where(df["genotype"].notna(), "")
    g = g.astype(str)
    return g.where(g != "", NO_TREATMENT)


def has_genotypes(df: pd.DataFrame | None) -> bool:
    """Grouping by genotype makes sense with at least two genotypes."""
    return df is not None and "genotype" in df.columns and genotype_labels(df).nunique() > 1


def group_labels(df: pd.DataFrame, by: str = "treatment") -> pd.Series:
    if by == "genotype":
        return genotype_labels(df)
    if by == "both":
        return df["treatment"].astype(str) + TIMES + genotype_labels(df)
    return df["treatment"].astype(str)


def with_groups(df: pd.DataFrame, by: str = "treatment") -> pd.DataFrame:
    """A copy of ``df`` with a ``group`` column."""
    out = df.copy()
    out["group"] = group_labels(out, by).to_numpy()
    return out


def group_levels(df: pd.DataFrame, by: str) -> dict[str, tuple[str, str]]:
    """For ``both``: the treatment and genotype of every group."""
    if by != "both":
        return {}
    t = df["treatment"].astype(str)
    g = genotype_labels(df)
    return {f"{a}{TIMES}{b}": (a, b) for a, b in dict.fromkeys(zip(t, g))}


# --------------------------------------------------------------------------- #
# Means per group and day
# --------------------------------------------------------------------------- #


def t_half_width(sd: float, n: int, level: float = 0.95) -> float:
    if n < 2 or not np.isfinite(sd):
        return np.nan
    return float(stats.t.ppf(0.5 + level / 2, n - 1) * sd / np.sqrt(n))


def group_day_means(daily: pd.DataFrame, params: list[str], selected: set[str] | list[str],
                    group_col: str = "group") -> pd.DataFrame:
    """Mean, SD, SE, 95 % CI and n across the plants of every group and day.

    Only the ``selected`` pots; one row per parameter, date and group with at least one
    value (``agg_trt_day`` in the web app, where SE is 0 with a single plant; here it is
    NaN, and charts draw no bar).
    """
    sub = daily[daily["unit"].isin(set(selected))]
    cols = ["param", "date", "group", "n", "mean", "sd", "se", "ci"]
    if sub.empty:
        return pd.DataFrame(columns=cols)
    rows = []
    for p in params:
        if p not in sub.columns:
            continue
        v = sub[["date", group_col, p]].dropna(subset=[p])
        if v.empty:
            continue
        g = v.groupby(["date", group_col], sort=True)[p]
        agg = g.agg(["count", "mean", "std"]).reset_index()
        for _i, r in agg.iterrows():
            n = int(r["count"])
            sd = float(r["std"]) if n > 1 else np.nan
            rows.append({"param": p, "date": r["date"], "group": r[group_col], "n": n,
                         "mean": float(r["mean"]), "sd": sd,
                         "se": sd / np.sqrt(n) if n > 1 else np.nan,
                         "ci": t_half_width(sd, n)})
    return pd.DataFrame(rows, columns=cols)


def day_numbers(dates, origin=None) -> np.ndarray:
    """Days since ``origin`` (default: the first date)."""
    d = pd.to_datetime(pd.Series(dates))
    origin = d.min() if origin is None else pd.Timestamp(origin)
    return ((d - origin).dt.total_seconds() / 86400.0).to_numpy()


# --------------------------------------------------------------------------- #
# Export formats
# --------------------------------------------------------------------------- #

LONG_ID_COLS = ["unit", "timestamp", "date", "treatment", "sensor", "genotype", "g_alias",
                "posX", "posY", "n_scans"]


def to_long(df: pd.DataFrame, params: list[str]) -> pd.DataFrame:
    """``parameter`` and ``value`` columns, the parameters of a row one after the other."""
    params = [p for p in params if p in df.columns]
    ids = [c for c in LONG_ID_COLS if c in df.columns]
    long = df[ids + params].melt(id_vars=ids, value_vars=params, var_name="parameter",
                                 value_name="value", ignore_index=False)
    long["_row"] = long.index
    long["_par"] = long["parameter"].map({p: i for i, p in enumerate(params)})
    long = long.sort_values(["_row", "_par"], kind="mergesort").drop(columns=["_row", "_par"])
    long["value"] = pd.to_numeric(long["value"], errors="coerce")
    return long.reset_index(drop=True)


def final_dataset(daily: pd.DataFrame, selected: set[str] | list[str], long: bool = False
                  ) -> pd.DataFrame:
    """The daily means of the selected pots, wide or long (step 6 of the web app)."""
    df = daily[daily["unit"].isin(set(selected))].drop(columns=["group"], errors="ignore")
    df = df.reset_index(drop=True)
    return to_long(df, daily_parameters(df)) if long else df


def write_csv(df: pd.DataFrame, path: str | Path, sep: str = ",") -> None:
    """``sep`` as separator, ``.`` as decimal mark, dates as YYYY-MM-DD, empty cells for
    missing values; fields are quoted only when they contain the separator, quotes or
    line breaks (the same files as the web app)."""
    out = df.copy()
    for c in out.columns:
        if pd.api.types.is_datetime64_any_dtype(out[c]):
            out[c] = out[c].dt.strftime("%Y-%m-%d")
    out.to_csv(path, sep=sep, index=False, na_rep="", float_format="%.15g",
               lineterminator="\n", encoding="utf-8")
