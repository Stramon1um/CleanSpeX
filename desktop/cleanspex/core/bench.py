"""Values on the bench map and possible outliers (``map_values``, ``resid_cap`` and
``find_outliers`` of the web app).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

OUTLIER_Z = 3.5
OUTLIER_MIN_GROUP = 3  # with two plants one cannot tell which of them is unusual
OUTLIER_MIN_DAY = 8    # deviations needed to estimate the scale of a day
MAD_K = 1.4826         # MAD -> SD of a normal distribution
MEAN_AD_K = 1.2533     # mean absolute deviation -> SD (sqrt(pi / 2))


def map_values(daily: pd.DataFrame, param: str, day, selected) -> pd.DataFrame:
    """Value of ``param`` on ``day`` and deviation from the mean of the group.

    The group mean uses the selected pots only: excluding a pot changes the deviations
    of the others. Columns: unit, value, resid.
    """
    sub = daily[daily["date"] == pd.Timestamp(day)]
    if param in sub.columns:
        v = pd.to_numeric(sub[param], errors="coerce").to_numpy(float)
    else:
        v = np.full(len(sub), np.nan)
    use = sub["unit"].isin(set(selected)).to_numpy() & ~np.isnan(v)
    groups = sub["group"].astype(str).to_numpy()
    means = pd.Series(v[use]).groupby(groups[use]).mean()
    gm = pd.Series(groups).map(means).to_numpy(float)
    return pd.DataFrame({"unit": sub["unit"].to_numpy(), "value": v, "resid": v - gm})


def resid_cap(r) -> float:
    """Limit of the deviation colour scale: 3 robust SD, so that an outlier saturates
    instead of flattening the colours of the other pots."""
    r = np.asarray(r, float)
    r = r[np.isfinite(r)]
    if not len(r):
        return 1.0
    top = float(np.max(np.abs(r)))
    s = MAD_K * float(np.median(np.abs(r - np.median(r))))
    cap = min(3 * s, top) if np.isfinite(s) and s > 0 else top
    return cap if cap > 0 else 1.0


def value_limits(x, selected_mask=None) -> tuple[float, float]:
    """Range of the values that set the colour scale (selected pots only)."""
    x = np.asarray(x, float)
    ok = np.isfinite(x) if selected_mask is None else (np.asarray(selected_mask) & np.isfinite(x))
    if not ok.any():
        return 0.0, 1.0
    return float(x[ok].min()), float(x[ok].max())


def robust_scale(e) -> float:
    e = np.asarray(e, float)
    e = e[np.isfinite(e)]
    if not len(e):
        return np.nan
    med = float(np.median(e))
    s = MAD_K * float(np.median(np.abs(e - med)))
    # with many equal values the MAD is 0: the mean absolute deviation is used instead
    if not np.isfinite(s) or s == 0:
        s = MEAN_AD_K * float(np.mean(np.abs(e - med)))
    return s if np.isfinite(s) and s > 0 else np.nan


OUTLIER_COLUMNS = ["unit", "date", "group", "value", "z", "type"]


def no_outliers() -> pd.DataFrame:
    return pd.DataFrame({"unit": pd.Series(dtype=object), "date": pd.Series(dtype="datetime64[ns]"),
                         "group": pd.Series(dtype=object), "value": pd.Series(dtype=float),
                         "z": pd.Series(dtype=float), "type": pd.Series(dtype=object)})


def find_outliers(daily: pd.DataFrame, param: str, selected, z: float = OUTLIER_Z,
                  min_group: int = OUTLIER_MIN_GROUP, min_day: int = OUTLIER_MIN_DAY
                  ) -> pd.DataFrame:
    """Possible outliers of ``param`` among the selected pots, per group and day.

    ``level``: the plant is far from the median of its group on that day;
    ``jump``: its change since the previous scan day differs from that of the group.
    The distance is a robust z-score (Iglewicz and Hoaglin): the deviation from the
    group median divided by 1.4826 x MAD of the deviations of all pots on that day
    (pooled across groups, as the MAD of 4-8 plants alone is too unstable). Parameters
    that are always positive are checked on the logarithm (relative deviations).
    Sorted by decreasing |z|.
    """
    empty = no_outliers()
    if param not in daily.columns:
        return empty
    keep = daily["unit"].isin(set(selected)).to_numpy()
    d = daily.loc[keep, ["unit", "date", "group"]].copy()
    d["value"] = pd.to_numeric(daily.loc[keep, param], errors="coerce").to_numpy(float)
    d = d[d["value"].notna()].reset_index(drop=True)
    if d.empty:
        return empty
    x = np.log(d["value"].to_numpy()) if (d["value"] > 0).all() else d["value"].to_numpy()
    dates = sorted(daily["date"].unique())
    pos = {dt: i for i, dt in enumerate(dates)}
    prev = [dates[pos[dt] - 1] if pos[dt] > 0 else None for dt in d["date"]]
    index = {(u, dt): i for i, (u, dt) in enumerate(zip(d["unit"], d["date"]))}
    delta = np.array([x[i] - x[index[(u, p)]] if p is not None and (u, p) in index else np.nan
                      for i, (u, p) in enumerate(zip(d["unit"], prev))])
    grp = d["group"].astype(str) + "\r" + d["date"].astype(str)
    found = []
    for kind, v in (("level", x), ("jump", delta)):
        vs = pd.Series(v)

        def centre(g: pd.Series) -> pd.Series:
            if g.notna().sum() < min_group:
                return pd.Series(np.nan, index=g.index)
            return g - g.median()

        e = vs.groupby(grp.to_numpy(), sort=False).transform(centre).to_numpy(float)
        zz = np.full(len(d), np.nan)
        for _day, rows in d.groupby("date", sort=False).groups.items():
            rows = np.asarray(rows)
            ed = e[rows]
            if np.isfinite(ed).sum() < min_day:
                continue
            s = robust_scale(ed)
            if np.isfinite(s):
                zz[rows] = ed / s
        hit = np.where(np.abs(np.nan_to_num(zz, nan=0.0)) > z)[0]
        if len(hit):
            found.append(pd.DataFrame({"unit": d["unit"].to_numpy()[hit],
                                       "date": d["date"].to_numpy()[hit],
                                       "group": d["group"].to_numpy()[hit],
                                       "value": d["value"].to_numpy()[hit],
                                       "z": zz[hit], "type": kind}))
    if not found:
        return empty
    res = pd.concat(found, ignore_index=True)
    order = np.argsort(-np.abs(res["z"].to_numpy()), kind="stable")
    return res.iloc[order].reset_index(drop=True)


def flagged_pots(outliers: pd.DataFrame) -> dict[str, list[dict]]:
    """Outliers per pot, most extreme first."""
    out: dict[str, list[dict]] = {}
    for r in outliers.to_dict("records"):
        out.setdefault(str(r["unit"]), []).append(r)
    return out
