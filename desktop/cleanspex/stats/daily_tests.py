"""Tests on one scan day and on every day of a range.

On every day the groups are compared on the daily mean of every plant (the plant is the
experimental unit). Testing many days multiplies the chances of a false difference, so
the p values of the days are also adjusted with Holm's method, per parameter (and per
effect, with two factors). The days are not independent (the same plants every day):
for the time course as a whole use the mixed model.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from cleanspex.i18n import _, format_date
from cleanspex.stats.compare import (ComparisonResult, Design, compare_groups, holm,
                                     result_row, stars)


def values_by_group(table: pd.DataFrame, value_col: str, order: list[str],
                    group_col: str = "group") -> dict[str, np.ndarray]:
    """Values of every group of ``order`` (NaN left out)."""
    out = {}
    if value_col not in table.columns:
        return out
    v = pd.to_numeric(table[value_col], errors="coerce")
    g = table[group_col].astype(str)
    for name in order:
        x = v[g == name].to_numpy(float)
        x = x[np.isfinite(x)]
        if len(x):
            out[name] = x
    return out


def day_table(daily: pd.DataFrame, day, selected) -> pd.DataFrame:
    return daily[(daily["date"] == pd.Timestamp(day)) & daily["unit"].isin(set(selected))]


def compare_on_day(daily: pd.DataFrame, param: str, day, selected, order: list[str],
                   alpha: float = 0.05, method: str = "tukey",
                   design: Design | None = None) -> ComparisonResult:
    groups = values_by_group(day_table(daily, day, selected), param, order)
    return compare_groups(groups, param, order, alpha, method, design)


@dataclass
class DayTests:
    parameter: str
    dates: list[pd.Timestamp] = field(default_factory=list)
    results: list[ComparisonResult] = field(default_factory=list)
    p_adj: list[float] = field(default_factory=list)  # one-way p, Holm across the days
    two_way_adj: dict[str, list[float]] = field(default_factory=dict)
    alpha: float = 0.05

    def significant(self) -> dict[pd.Timestamp, str]:
        """Stars of the days whose adjusted p is below alpha."""
        out = {}
        for d, p in zip(self.dates, self.p_adj):
            if np.isfinite(p) and p < self.alpha:
                out[d] = stars(p) or "*"
        return out

    def letters(self) -> dict[pd.Timestamp, dict[str, str]]:
        return {d: r.letters for d, r in zip(self.dates, self.results) if r.letters}


def tests_per_day(daily: pd.DataFrame, param: str, dates, selected, order: list[str],
                  alpha: float = 0.05, method: str = "tukey",
                  design: Design | None = None) -> DayTests:
    dates = sorted(pd.Timestamp(d) for d in dates)
    res = DayTests(param, dates, alpha=alpha)
    for d in dates:
        res.results.append(compare_on_day(daily, param, d, selected, order, alpha, method, design))
    res.p_adj = holm([r.p for r in res.results])
    effects = list(dict.fromkeys(e for r in res.results if not r.two_way.empty
                                 for e in r.two_way["effect"]))
    for e in effects:
        raw = []
        for r in res.results:
            row = r.two_way[r.two_way["effect"] == e] if not r.two_way.empty else r.two_way
            raw.append(float(row["p"].iloc[0]) if len(row) else np.nan)
        res.two_way_adj[e] = holm(raw)
    return res


def day_tests_table(all_tests: list[DayTests]) -> pd.DataFrame:
    """One row per parameter and day."""
    rows = []
    for t in all_tests:
        for k, (d, r) in enumerate(zip(t.dates, t.results)):
            row = {_("parameter"): t.parameter, _("date"): format_date(d, "iso")}
            base = result_row(r)
            base.pop(_("parameter"), None)
            stat = r.statistic_name
            row.update({_("groups"): r.n_groups, "n": r.n_total, stat: r.statistic, "p": r.p,
                        _("p (Holm across days)"): t.p_adj[k]})
            for e, adj in t.two_way_adj.items():
                tw = r.two_way[r.two_way["effect"] == e] if not r.two_way.empty else r.two_way
                row[f"{e} {stat}"] = float(tw["statistic"].iloc[0]) if len(tw) else np.nan
                row[f"{e} p"] = float(tw["p"].iloc[0]) if len(tw) else np.nan
                row[f"{e} p ({_('Holm across days')})"] = adj[k]
            row[_("Shapiro-Wilk p (residuals)")] = r.shapiro_p
            row[_("Levene p")] = r.levene_p
            row[_("letters")] = base[_("letters")]
            row[_("note")] = r.note
            rows.append(row)
    return pd.DataFrame(rows)
