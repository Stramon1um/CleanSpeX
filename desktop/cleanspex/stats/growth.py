"""One value per plant from its time course: area under the curve and growth rates.

Over a range of scan days, for every plant:

- ``auc``: area under the curve of the daily means, trapezoid rule on the real dates
  (unit of the parameter x day). A plant needs a value on the first and on the last
  day of the range, otherwise its area would not cover the same period as the others;
- ``agr``: absolute growth rate, the least-squares slope of the value against the day
  (unit per day);
- ``rgr``: relative growth rate, the slope of the natural logarithm (per day), only
  for values that are all positive.

These values are then compared between groups like any other parameter.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from cleanspex.core.planteye import param_unit
from cleanspex.i18n import N_, _

METRICS = {"auc": N_("Area under the curve"), "agr": N_("Absolute growth rate"),
           "rgr": N_("Relative growth rate")}


def metric_label(metric: str, param: str) -> str:
    return f"{_(METRICS[metric])}: {param}"


def metric_unit(metric: str, param: str) -> str:
    unit = param_unit(param)
    if metric == "auc":
        return f"{unit} · d" if unit else "d"
    if metric == "agr":
        return f"{unit}/d" if unit else "1/d"
    return "1/d"


@dataclass
class Growth:
    parameter: str
    start: pd.Timestamp
    end: pd.Timestamp
    table: pd.DataFrame  # unit, group, n_days, auc, agr, rgr
    notes: list[str] = field(default_factory=list)

    def values(self, metric: str) -> pd.DataFrame:
        return self.table[["unit", "group", metric]].rename(columns={metric: "value"})


def _slope(x: np.ndarray, y: np.ndarray) -> float:
    if len(x) < 2 or np.ptp(x) == 0:
        return np.nan
    xm = x - x.mean()
    return float((xm * (y - y.mean())).sum() / (xm ** 2).sum())


def per_plant_growth(daily: pd.DataFrame, param: str, start, end, selected) -> Growth:
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    sub = daily[(daily["date"] >= start) & (daily["date"] <= end)
                & daily["unit"].isin(set(selected))]
    days = sorted(sub["date"].unique())
    rows = []
    notes = []
    if len(days) < 2:
        notes.append(_("Choose a range with at least two scan days."))
        return Growth(param, start, end, pd.DataFrame(columns=["unit", "group", "n_days", "auc",
                                                               "agr", "rgr"]), notes)
    first, last = days[0], days[-1]
    incomplete = 0
    positive = param in sub.columns and bool((pd.to_numeric(sub[param], errors="coerce").dropna() > 0).all())
    for unit, g in sub.groupby("unit", sort=False):
        g = g.sort_values("date")
        v = pd.to_numeric(g[param], errors="coerce") if param in g.columns else pd.Series(dtype=float)
        ok = v.notna().to_numpy()
        dates = g["date"].to_numpy()[ok]
        y = v.to_numpy(float)[ok]
        t = (pd.to_datetime(dates) - first).total_seconds().to_numpy() / 86400.0 if len(dates) else np.array([])
        auc = np.nan
        if len(dates) and dates[0] == first and dates[-1] == last and len(y) >= 2:
            auc = float(np.trapezoid(y, t))
        elif len(dates):
            incomplete += 1
        agr = _slope(t, y)
        rgr = _slope(t, np.log(y)) if positive and len(y) >= 2 and (y > 0).all() else np.nan
        rows.append({"unit": unit, "group": str(g["group"].iloc[0]), "n_days": int(len(y)),
                     "auc": auc, "agr": agr, "rgr": rgr})
    if incomplete:
        notes.append(_("{n} plant(s) without a value on the first or the last day of the range "
                       "have no area under the curve.").format(n=incomplete))
    if not positive:
        notes.append(_("The relative growth rate needs values that are all positive."))
    return Growth(param, pd.Timestamp(first), pd.Timestamp(last),
                  pd.DataFrame(rows, columns=["unit", "group", "n_days", "auc", "agr", "rgr"]),
                  notes)
