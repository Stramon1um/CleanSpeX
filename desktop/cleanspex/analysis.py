"""Everything computed on the experiment for charts, tables and report.

An ``Analysis`` is a snapshot of the experiment (daily means with their groups, selected
pots, order of the groups, two-factor design) and of the choices of the Charts page
(parameters, day, range of days, test). Results are computed when first asked for and
kept in a cache shared by the snapshots of the same data, so the Charts page and the
Report never compute the same test twice.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from cleanspex.charts.style import ChartOptions
from cleanspex.core import daily as dl
from cleanspex.i18n import _, format_date
from cleanspex.stats import compare, daily_tests, growth, mixed, multivariate as mv

METRICS = ("auc", "agr", "rgr")
CORR_SOURCES = ("day", "auc", "agr", "rgr")


@dataclass
class Inputs:
    """The experiment, as the pages left it."""

    grouped: pd.DataFrame  # daily means with the group column
    params: list[str]
    selected: frozenset
    order: list[str]
    design: compare.Design | None
    factor_name: str  # name of the single factor (Treatment, Genotype, Group)
    group_word: str  # "treatment", "genotype", "treatment x genotype"
    version: int = 0  # changes whenever the data, the pots or the grouping change
    source: str = ""
    excluded: dict = field(default_factory=dict)
    pots: pd.DataFrame | None = None  # unit, group (for the table of excluded pots)

    @property
    def dates(self) -> list[pd.Timestamp]:
        return sorted(pd.Timestamp(d) for d in self.grouped["date"].unique())


@dataclass
class Settings:
    params: list[str] = field(default_factory=list)  # parameters of the charts and tests
    day: pd.Timestamp | None = None
    start: pd.Timestamp | None = None
    end: pd.Timestamp | None = None
    method: str = "tukey"
    alpha: float = 0.05
    log_scale: bool = False  # mixed model on the logarithm
    metrics: tuple = METRICS
    corr_source: str = "day"
    opts: ChartOptions = field(default_factory=ChartOptions)


class Analysis:
    def __init__(self, inputs: Inputs, settings: Settings, cache: dict | None = None):
        self.i = inputs
        self.s = settings
        self.cache = cache if cache is not None else {}
        dates = inputs.dates
        if dates:
            self.s.day = self._nearest(self.s.day, dates[-1])
            self.s.start = self._nearest(self.s.start, dates[0])
            self.s.end = self._nearest(self.s.end, dates[-1])
            if self.s.start > self.s.end:
                self.s.start, self.s.end = self.s.end, self.s.start
        self.s.params = [p for p in self.s.params if p in inputs.params]

    def _nearest(self, d, default):
        dates = self.i.dates
        if d is None:
            return default
        d = pd.Timestamp(d)
        return d if d in dates else min(dates, key=lambda x: abs((x - d).days))

    def _cached(self, key: tuple, fn):
        key = (self.i.version,) + key
        if key not in self.cache:
            self.cache[key] = fn()
        return self.cache[key]

    def has_cached(self, key: tuple) -> bool:
        return (self.i.version,) + key in self.cache

    # ------------------------------------------------------------------ data
    @property
    def order(self) -> list[str]:
        return self.i.order

    @property
    def design(self):
        return self.i.design

    def range_dates(self) -> list[pd.Timestamp]:
        return [d for d in self.i.dates if self.s.start <= d <= self.s.end]

    def means(self) -> pd.DataFrame:
        return self._cached(("means", tuple(self.i.params)), lambda: dl.group_day_means(
            self.i.grouped, self.i.params, self.i.selected))

    def day_table(self, day=None) -> pd.DataFrame:
        day = pd.Timestamp(day) if day is not None else self.s.day
        return daily_tests.day_table(self.i.grouped, day, self.i.selected)

    # ------------------------------------------------------------------ tests on one day
    def _test_key(self) -> tuple:
        return (tuple(self.order), self.s.method, self.s.alpha, self.design is not None)

    def day_result(self, param: str, day=None) -> compare.ComparisonResult:
        day = pd.Timestamp(day) if day is not None else self.s.day
        return self._cached(("day", param, day) + self._test_key(), lambda: daily_tests.compare_on_day(
            self.i.grouped, param, day, self.i.selected, self.order, self.s.alpha, self.s.method,
            self.design))

    def day_results(self) -> list[compare.ComparisonResult]:
        return [self.day_result(p) for p in self.s.params]

    def day_letters(self) -> dict[str, dict[str, str]]:
        return {p: self.day_result(p).letters for p in self.s.params}

    # ------------------------------------------------------------------ tests on every day
    def day_tests(self, param: str) -> daily_tests.DayTests:
        dates = tuple(self.range_dates())
        return self._cached(("days", param, dates) + self._test_key(), lambda: daily_tests.tests_per_day(
            self.i.grouped, param, dates, self.i.selected, self.order, self.s.alpha, self.s.method,
            self.design))

    def stars(self) -> dict[str, dict]:
        return {p: self.day_tests(p).significant() for p in self.s.params}

    # ------------------------------------------------------------------ mixed model
    def mixed_key(self, param: str) -> tuple:
        return ("mixed", param, tuple(self.range_dates()), tuple(self.order), self.s.log_scale,
                self.design is not None, self.s.alpha)

    def mixed(self, param: str) -> mixed.MixedResult:
        return self._cached(self.mixed_key(param), lambda: mixed.fit_mixed(
            self.i.grouped, param, self.i.selected, self.order, self.range_dates(), self.design,
            self.i.factor_name, self.s.log_scale, self.s.alpha))

    def mixed_ready(self, param: str) -> bool:
        return self.has_cached(self.mixed_key(param))

    def mixed_available(self) -> list[mixed.MixedResult]:
        return [self.mixed(p) for p in self.s.params if self.mixed_ready(p)]

    # ------------------------------------------------------------------ growth
    def growth(self, param: str) -> growth.Growth:
        return self._cached(("growth", param, self.s.start, self.s.end), lambda: growth.per_plant_growth(
            self.i.grouped, param, self.s.start, self.s.end, self.i.selected))

    def growth_table(self, metric: str) -> pd.DataFrame:
        """One row per plant (unit, group) and a column per parameter: the metric."""
        out = None
        for p in self.s.params:
            t = self.growth(p).table[["unit", "group", metric]].rename(columns={metric: p})
            out = t if out is None else out.merge(t, on=["unit", "group"], how="outer")
        return out if out is not None else pd.DataFrame(columns=["unit", "group"])

    def growth_result(self, param: str, metric: str) -> compare.ComparisonResult:
        def run():
            t = self.growth(param).table
            groups = daily_tests.values_by_group(t, metric, self.order)
            return compare.compare_groups(groups, f"{growth.metric_label(metric, param)}",
                                          self.order, self.s.alpha, self.s.method, self.design)
        return self._cached(("growth_test", param, metric, self.s.start, self.s.end)
                            + self._test_key(), run)

    # ------------------------------------------------------------------ multivariate
    def units_table(self) -> pd.DataFrame:
        """One row per plant: the day values or a growth metric, for correlation and PCA."""
        if self.s.corr_source in METRICS:
            return self.growth_table(self.s.corr_source)
        return self.day_table()

    def corr(self) -> mv.Correlation:
        return self._cached(("corr", tuple(self.s.params), self.s.corr_source, self.s.day,
                             self.s.start, self.s.end, self.s.opts.corr_method, tuple(self.order)),
                            lambda: mv.correlation(self.units_table(), self.s.params, self.order,
                                                   self.s.opts.corr_method))

    def pca(self) -> mv.PCA:
        return self._cached(("pca", tuple(self.s.params), self.s.corr_source, self.s.day,
                             self.s.start, self.s.end, tuple(self.order)),
                            lambda: mv.pca(self.units_table(), self.s.params, self.order))

    def source_text(self) -> str:
        if self.s.corr_source in METRICS:
            return _("{metric} from {start} to {end}").format(
                metric=_(growth.METRICS[self.s.corr_source]).lower(),
                start=format_date(self.s.start), end=format_date(self.s.end, "long"))
        return _("daily means on {day}").format(day=format_date(self.s.day, "long"))

    # ------------------------------------------------------------------ tables
    def excluded_table(self) -> pd.DataFrame:
        pots = self.i.pots.set_index("unit") if self.i.pots is not None else pd.DataFrame()
        rows = [{_("Pot"): u, _("Group"): str(pots.at[u, "group"]) if u in pots.index else "",
                 _("Reason"): r or "-"} for u, r in sorted(self.i.excluded.items())]
        return pd.DataFrame(rows, columns=[_("Pot"), _("Group"), _("Reason")])

    def day_tests_table(self) -> pd.DataFrame:
        return daily_tests.day_tests_table([self.day_tests(p) for p in self.s.params])

    def growth_tests_table(self) -> pd.DataFrame:
        return compare.tests_table([self.growth_result(p, m) for p in self.s.params
                                    for m in self.s.metrics])


def nan_to_dash(v) -> str:
    if v is None:
        return "-"
    if isinstance(v, (float, np.floating)):
        if not np.isfinite(v):
            return "-"
        return f"{v:.4g}"
    return str(v)
