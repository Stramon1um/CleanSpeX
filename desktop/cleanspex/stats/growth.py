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
    metric_notes: dict[str, list[str]] = field(default_factory=dict)  # the notes of each metric

    def values(self, metric: str) -> pd.DataFrame:
        return self.table[["unit", "group", metric]].rename(columns={metric: "value"})

    def notes_of(self, metric: str) -> list[str]:
        return list(self.metric_notes.get(metric, []))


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
    if len(days) < 2:
        note = _("Choose a range with at least two scan days.")
        return Growth(param, start, end, pd.DataFrame(columns=["unit", "group", "n_days", "auc",
                                                               "agr", "rgr"]), [note],
                      {m: [note] for m in METRICS})
    first, last = days[0], days[-1]
    incomplete = 0
    values = (pd.to_numeric(sub[param], errors="coerce").to_numpy(float) if param in sub.columns
              else np.full(len(sub), np.nan))
    positive = param in sub.columns and bool((values[~np.isnan(values)] > 0).all())
    # every plant's rows in date order, plants in their order in the data: the columns are
    # turned into arrays once (pandas on every plant took seconds on large trials)
    t_all = (sub["date"] - first).dt.total_seconds().to_numpy(float) / 86400.0
    codes, _uniques = pd.factorize(sub["unit"], sort=False)
    order = np.lexsort((t_all, codes))
    units, groups = sub["unit"].to_numpy(), sub["group"].astype(str).to_numpy()
    t_last = (pd.Timestamp(last) - first).total_seconds() / 86400.0
    for idx in np.split(order, np.flatnonzero(np.diff(codes[order])) + 1):
        if not len(idx):
            continue
        ok = ~np.isnan(values[idx])
        y, t = values[idx][ok], t_all[idx][ok]
        auc = np.nan
        if len(t) and t[0] == 0.0 and t[-1] == t_last and len(y) >= 2:
            auc = float(np.trapezoid(y, t))
        elif len(t):
            incomplete += 1
        agr = _slope(t, y)
        rgr = _slope(t, np.log(y)) if positive and len(y) >= 2 and (y > 0).all() else np.nan
        rows.append({"unit": units[idx[0]], "group": groups[idx[0]], "n_days": int(len(y)),
                     "auc": auc, "agr": agr, "rgr": rgr})
    by_metric: dict[str, list[str]] = {}
    if incomplete:
        by_metric["auc"] = [_("{n} plant(s) without a value on the first or the last day of the "
                              "range have no area under the curve.").format(n=incomplete)]
    if not positive:
        by_metric["rgr"] = [_("The relative growth rate needs values that are all positive.")]
    return Growth(param, pd.Timestamp(first), pd.Timestamp(last),
                  pd.DataFrame(rows, columns=["unit", "group", "n_days", "auc", "agr", "rgr"]),
                  [n for m in METRICS if m in by_metric for n in by_metric[m]], by_metric)
