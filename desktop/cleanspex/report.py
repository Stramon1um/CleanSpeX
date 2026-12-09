"""Report: charts with their captions and the tables of the statistics, as PDF, Word or HTML.

The charts, in this order: the bench map, then for every parameter the time course and
the chart of the chosen day, the values from the time course (area under the curve,
growth rates), the correlation matrix and the PCA biplot. Each caption is written from
the data unless it was edited by hand. At the end the tables: excluded pots, tests on
the chosen day, tests on every day, the mixed model, the tests of the growth values.

The three formats hold the same content. The PDF is drawn page by page with matplotlib
(vector charts, also used for the preview); Word and HTML embed each chart as an image,
so the text stays editable. Adapted from Root2Data.
"""

from __future__ import annotations

import base64
import datetime as _dt
import html as _html
import io
import textwrap
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from cleanspex import APP_NAME, __version__
from cleanspex.analysis import METRICS, Analysis
from cleanspex.charts import bench_map, groups, multivariate as cmv, timecourse
from cleanspex.charts.style import ChartOptions, chart_colors, error_name, fit_letters
from cleanspex.i18n import N_, _, format_date, ngettext
from cleanspex.stats import compare, growth, mixed

FORMATS = {"pdf": "PDF", "docx": "Word", "html": "HTML"}
PAGE_CM = (21.0, 29.7)  # A4 portrait
MARGIN_CM = 2.0
CAPTION_PT = 9.0
WRAP = 98  # characters of a caption line across the text width at CAPTION_PT
MAX_CHART_CM = 13.0
TITLE_WRAP = 46
FOOTER_TITLE = 70
TABLE_PT = 7.5
FIGURE_KINDS = {"map": N_("Bench map"), "time": N_("Time course"), "day": N_("Chosen day"),
                "growth": N_("Growth and area under the curve"), "corr": N_("Correlation matrix"),
                "pca": N_("PCA biplot")}
TABLE_KINDS = {"excluded": N_("Excluded pots"), "day": N_("Tests on the chosen day"),
               "days": N_("Tests on every day"), "mixed": N_("Mixed model"),
               "growth": N_("Tests of the growth values")}


@dataclass(frozen=True)
class ReportFigure:
    kind: str  # map, time, day, growth, corr, pca
    key: str = ""  # the parameter; growth: "parameter|metric"

    @property
    def id(self) -> str:
        return f"{self.kind}:{self.key}"

    @property
    def param(self) -> str:
        return self.key.split("|")[0]

    @property
    def metric(self) -> str:
        return self.key.split("|")[1] if "|" in self.key else ""

    def label(self) -> str:
        if self.kind == "map":
            return _("Bench map")
        if self.kind == "time":
            return _("{param} over time").format(param=self.key)
        if self.kind == "day":
            return _("{param} on the chosen day").format(param=self.key)
        if self.kind == "growth":
            return growth.metric_label(self.metric, self.param)
        return _(FIGURE_KINDS[self.kind])


@dataclass
class ReportSpec:
    title: str
    analysis: Analysis
    notes: str = ""
    per_page: int = 2
    include: dict = field(default_factory=lambda: {"map": True, "time": True, "day": True,
                                                   "growth": False, "corr": False, "pca": False})
    tables: dict = field(default_factory=lambda: {"excluded": True, "day": True, "days": False,
                                                  "mixed": True, "growth": False})
    captions: dict = field(default_factory=dict)
    map_spec: bench_map.MapSpec | None = None
    date: str = ""

    def __post_init__(self):
        self.per_page = 1 if int(self.per_page) == 1 else 2
        if not self.date:
            self.date = _dt.date.today().isoformat()
        base = self.analysis.s.opts
        # in a report every chart stands alone: no shared title, no panel letter
        self.opts = ChartOptions(**{**base.__dict__, "title": "", "columns": 1,
                                    "panel_letters": False})
        self._figures: list[ReportFigure] | None = None
        self._tables: list[tuple[str, str, pd.DataFrame]] | None = None
        self._colors = None

    @property
    def a(self) -> Analysis:
        return self.analysis

    def colors(self) -> dict:
        if self._colors is None:
            self._colors = chart_colors(self.a.order, self.opts)
        return self._colors

    def figures(self) -> list[ReportFigure]:
        if self._figures is None:
            out = []
            inc = self.include
            params = self.a.s.params
            if inc.get("map") and self.map_spec is not None:
                out.append(ReportFigure("map"))
            for p in params:
                if inc.get("time"):
                    out.append(ReportFigure("time", p))
                if inc.get("day"):
                    out.append(ReportFigure("day", p))
            if inc.get("growth"):
                out += [ReportFigure("growth", f"{p}|{m}") for p in params for m in self.a.s.metrics]
            if inc.get("corr") and not self.a.corr().is_empty():
                out.append(ReportFigure("corr"))
            if inc.get("pca") and not self.a.pca().is_empty():
                out.append(ReportFigure("pca"))
            self._figures = out
        return self._figures

    def is_empty(self) -> bool:
        return not self.figures() and not self.table_list()

    def table_list(self) -> list[tuple[str, str, pd.DataFrame]]:
        if self._tables is None:
            self._tables = build_tables(self)
        return self._tables


# ------------------------------------------------------------------- captions
def format_p(p: float) -> str:
    if p is None or not np.isfinite(p):
        return _("p not available")
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


def test_text(r: compare.ComparisonResult) -> str:
    """The overall test in words ('' when it could not be computed)."""
    if not r.two_way.empty:
        ranks = r.method == "dunn"
        bits = []
        for _i, e in r.two_way.iterrows():
            if ranks:
                bits.append(f"{e['effect']} H({e['df']:g}) = {e['statistic']:.3g}, {format_p(e['p'])}")
            else:
                bits.append(f"{e['effect']} F({e['df']:g}, {r.two_way_df_resid:g}) = "
                            f"{e['statistic']:.3g}, {format_p(e['p'])}")
        name = _("Scheirer-Ray-Hare test") if ranks else _("Two-way ANOVA (type II)")
        return f"{name}: " + "; ".join(bits)
    if r.method == "dunn":
        if np.isfinite(r.kruskal_p):
            return f"Kruskal-Wallis H = {r.kruskal_H:.3g}, {format_p(r.kruskal_p)}"
    elif np.isfinite(r.anova_p):
        return f"ANOVA F({r.anova_df1:g}, {r.anova_df2:g}) = {r.anova_F:.3g}, {format_p(r.anova_p)}"
    return ""


def mixed_text(m: mixed.MixedResult) -> str:
    if not m.ok():
        return ""
    bits = [f"{t['term']} χ²({int(t['df'])}) = {t['chi2']:.3g}, {format_p(t['p'])}"
            for _i, t in m.terms.iterrows()]
    return _("Mixed model ({formula}), likelihood-ratio tests: {tests}").format(
        formula=m.formula, tests="; ".join(bits))


def _n_text(counts: list[int], order: list[str]) -> str:
    counts_order = [(t, c) for t, c in zip(order, counts) if c]
    if not counts_order:
        return ""
    if len({c for _t, c in counts_order}) == 1:
        return _("n = {n} plants per group.").format(n=counts_order[0][1])
    return "n = " + ", ".join(f"{c} ({t})" for t, c in counts_order) + "."


def _what(spec: ReportSpec) -> str:
    o = spec.opts
    err = error_name(o.error)
    with_err = o.error != "none"
    text = {"bars": _("Bars show the mean"), "points": _("Horizontal marks show the mean"),
            "boxplot": _("Boxes show the median and the quartiles, whiskers reach 1.5 times the "
                         "interquartile range")}[o.group_kind]
    if o.group_kind != "boxplot" and with_err:
        text += f" ± {err}"
    if o.show_points or o.group_kind == "points":
        text += _("; points are the plants.")
    else:
        text += "."
    return text


def _design_text(spec: ReportSpec, chart: str) -> str:
    d = spec.a.design
    if d is None:
        return ""
    a, b = d.names()
    colour, other = (a, b) if spec.opts.color_by == 0 else (b, a)
    if chart == "time":
        return _("Colours are the levels of {c}, line styles the levels of {o}.").format(c=colour, o=other)
    if chart == "pca":
        return _("Colours are the levels of {c}, markers the levels of {o}.").format(c=colour, o=other)
    return _("{o} is on the horizontal axis, the colours are the levels of {c} (hatching: {o})."
             ).format(c=colour, o=other)


def _letters_text(spec: ReportSpec, r: compare.ComparisonResult) -> str:
    if spec.opts.show_letters and r.letters:
        return _("Groups sharing a letter do not differ ({method}, alpha {alpha:g}).").format(
            method=r.posthoc_method, alpha=spec.a.s.alpha)
    return ""


def figure_of(spec: ReportSpec, f) -> ReportFigure:
    if isinstance(f, ReportFigure):
        return f
    for fig in spec.figures():
        if fig.id == f or fig.key == f:
            return fig
    raise KeyError(f)


def caption(spec: ReportSpec, f) -> str:
    """Caption of a chart, without 'Figure n.': the one edited by hand, if any."""
    f = figure_of(spec, f)
    edited = (spec.captions.get(f.id) or "").strip()
    return edited or auto_caption(spec, f)


def auto_caption(spec: ReportSpec, f) -> str:
    f = figure_of(spec, f)
    a = spec.a
    o = spec.opts
    group_word = a.i.group_word
    if f.kind == "map":
        m = spec.map_spec
        n_ex = len(a.i.excluded)
        bits = [_("Position of the pots on the bench, grouped by {g}.").format(g=group_word)]
        if m is not None and m.mode in ("value", "resid") and m.values:
            bits.append(_("Colour: {what}; the border keeps the colour of the group.").format(
                what=m.scale_title))
            if m.mode == "resid":
                bits.append(_("The deviation is the value minus the mean of the group on that "
                              "day, computed on the selected pots: it shows the effect of the "
                              "position on the bench."))
        if n_ex:
            bits.append(ngettext("{n} excluded pot is gray with a dashed border.",
                                 "{n} excluded pots are gray with a dashed border.", n_ex).format(n=n_ex))
        if m is not None and m.flagged:
            bits.append(_("! marks possible outliers (robust z-score beyond 3.5 within the group "
                          "and day)."))
        return " ".join(bits)
    if f.kind == "time":
        m = a.means()
        sub = m[m["param"] == f.key]
        err = error_name(o.error)
        bits = [_("{param} over time, by {g}.").format(param=f.key, g=group_word),
                _("Lines show the mean") + (f" ± {err}" if o.error != "none" else "")
                + _(" of the plants of each group") + (_(" (band)") if o.ribbon and o.error != "none" else "")
                + "."]
        if not sub.empty:
            lo, hi = int(sub["n"].min()), int(sub["n"].max())
            bits.append(_("n = {n} plants per group and day.").format(
                n=str(hi) if lo == hi else f"{lo}-{hi}"))
        if o.show_plants:
            bits.append(_("Thin lines are the single plants."))
        if _design_text(spec, "time"):
            bits.append(_design_text(spec, "time"))
        if o.show_stars:
            t = a.day_tests(f.key)
            if t.significant():
                bits.append(_("Stars mark the days on which the groups differ ({method}; p adjusted "
                              "across {n} days with Holm's method: * < 0.05, ** < 0.01, *** < 0.001)."
                              ).format(method=compare.method_name(a.s.method), n=len(t.dates)))
            elif len(t.dates):
                bits.append(_("On no day do the groups differ after Holm's adjustment across "
                              "{n} days ({method}).").format(n=len(t.dates),
                                                             method=compare.method_name(a.s.method)))
        if a.mixed_ready(f.key):
            text = mixed_text(a.mixed(f.key))
            if text:
                bits.append(text + ".")
        return " ".join(bits)
    if f.kind in ("day", "growth"):
        if f.kind == "day":
            r = a.day_result(f.key)
            bits = [_("{param} on {day}, by {g}.").format(param=f.key, day=format_date(a.s.day, "long"),
                                                         g=group_word)]
        else:
            r = a.growth_result(f.param, f.metric)
            unit = growth.metric_unit(f.metric, f.param)
            bits = [_("{metric} of {param} from {start} to {end} ({unit}), one value per plant, "
                      "by {g}.").format(metric=_(growth.METRICS[f.metric]), param=f.param,
                                       start=format_date(a.s.start), end=format_date(a.s.end, "long"),
                                       unit=unit, g=group_word)]
            bits += a.growth(f.param).notes_of(f.metric)
        bits.append(_what(spec))
        if _design_text(spec, "group"):
            bits.append(_design_text(spec, "group"))
        counts = [r.counts.get(g, 0) for g in a.order]
        bits.append(_n_text(counts, a.order))
        t = test_text(r)
        if t:
            bits.append(t + ".")
        elif r.note:
            bits.append(r.note)
        lt = _letters_text(spec, r)
        if lt:
            bits.append(lt)
        return " ".join(b for b in bits if b)
    if f.kind == "corr":
        c = a.corr()
        pairs = len(c.parameters) * (len(c.parameters) - 1) // 2
        bits = [_("Correlation between the parameters ({source}).").format(source=a.source_text()),
                _("{method} r on {n} plants of every group together; stars are p values adjusted "
                  "for {pairs} pairs (Holm): * p < 0.05, ** p < 0.01, *** p < 0.001.").format(
                    method=c.method.capitalize(), n=c.units, pairs=pairs)]
        return " ".join(bits + c.notes)
    if f.kind == "pca":
        c = a.pca()
        x, y = c.axes(o.pca_axes)
        share = 100 * (c.explained[x - 1] + c.explained[y - 1])
        bits = [_("Principal component analysis of {k} standardised parameters ({source}).").format(
                    k=len(c.parameters), source=a.source_text()),
                _("Points are the plants (n = {n}), arrows the parameters; PC{x} and PC{y} explain "
                  "{share:.1f} % of the variance.").format(n=c.units, x=x, y=y, share=share)]
        if _design_text(spec, "pca"):
            bits.append(_design_text(spec, "pca"))
        if o.ellipses:
            bits.append(_("Ellipses hold 95 % of each group (bivariate t, at least four plants)."))
        return " ".join(bits + c.notes)
    return ""


# --------------------------------------------------------------------- tables
def _num(v, digits: int = 3) -> str:
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return "-"
    if isinstance(v, (float, np.floating)):
        if v != 0 and abs(v) < 0.001:
            return "< 0.001" if digits == 3 else f"{v:.2e}"
        return f"{v:.{digits}g}" if abs(v) >= 1000 else f"{v:.{digits}f}"
    return str(v)


def _pnum(p) -> str:
    if p is None or not np.isfinite(p):
        return "-"
    return "< 0.001" if p < 0.001 else f"{p:.3f}"


def build_tables(spec: ReportSpec) -> list[tuple[str, str, pd.DataFrame]]:
    a = spec.a
    t = spec.tables
    out = []
    method = compare.method_name(a.s.method)
    if t.get("excluded") and a.i.excluded:
        out.append((_(TABLE_KINDS["excluded"]),
                    _("Pots left out of every chart, test and export, with the reason given."),
                    a.excluded_table()))
    if t.get("day") and a.s.params:
        rows = []
        for p in a.s.params:
            r = a.day_result(p)
            rows.append({_("Parameter"): p, "n": r.n_total, _("Test"): test_text(r) or r.note or "-",
                         "Shapiro-Wilk p": _pnum(r.shapiro_p), "Levene p": _pnum(r.levene_p),
                         _("Letters"): ", ".join(f"{g}: {r.letters[g]}" for g in a.order if g in r.letters)})
        note = _("{method} on the daily mean of every plant on {day}, alpha {alpha:g}. Shapiro-Wilk "
                 "tests the normality of the residuals, Levene the homogeneity of the variances: "
                 "when either p is small, prefer Kruskal-Wallis.").format(
            method=method, day=format_date(a.s.day, "long"), alpha=a.s.alpha)
        if a.design is not None:
            note += " " + _("With two factors the test is the two-way analysis (type II); the "
                            "letters compare every combination.")
        out.append((_("Tests on {day}").format(day=format_date(a.s.day, "long")), note, pd.DataFrame(rows)))
    if t.get("days") and a.s.params:
        rows = []
        for p in a.s.params:
            dt = a.day_tests(p)
            for k, (d, r) in enumerate(zip(dt.dates, dt.results)):
                row = {_("Parameter"): p, _("Day"): format_date(d), "n": r.n_total,
                       r.statistic_name: _num(r.statistic), "p": _pnum(r.p),
                       _("p (Holm)"): _pnum(dt.p_adj[k])}
                for e, adj in dt.two_way_adj.items():
                    row[f"{e} p (Holm)"] = _pnum(adj[k])
                row[_("Letters")] = " ".join(f"{g}:{r.letters[g]}" for g in a.order if g in r.letters)
                rows.append(row)
        out.append((_(TABLE_KINDS["days"]),
                    _("{method} on every scan day from {start} to {end}. The p values are adjusted "
                      "across the days with Holm's method, per parameter. The same plants are "
                      "measured every day: for the time course as a whole see the mixed model."
                      ).format(method=method, start=format_date(a.s.start),
                               end=format_date(a.s.end, "long")),
                    pd.DataFrame(rows)))
    if t.get("mixed"):
        models = a.mixed_available()
        rows, info = [], []
        for m in models:
            for _i, term in m.terms.iterrows():
                rows.append({_("Parameter"): m.parameter, _("Term"): term["term"],
                             _("df"): int(term["df"]), "χ²": _num(term["chi2"]),
                             "p": _pnum(term["p"])})
            info.append({_("Parameter"): m.parameter, _("Model"): m.formula,
                         _("Observations"): m.n_obs, _("Plants"): m.n_plants,
                         _("Plant variance"): _num(m.plant_var, 4),
                         _("Residual variance"): _num(m.resid_var, 4), "ICC": _num(m.icc),
                         "Shapiro-Wilk p": _pnum(m.shapiro_p), _("Notes"): " ".join(m.notes) or "-"})
        if rows:
            out.append((_(TABLE_KINDS["mixed"]),
                        _("Linear mixed model of every parameter over the days from {start} to {end}: "
                          "the groups and the day (as a factor) as fixed effects with their "
                          "interaction, the plant as random effect (it is measured every day). Each "
                          "term is tested with a likelihood-ratio test of type II on models fitted by "
                          "maximum likelihood (profiled likelihood, as lme4).").format(
                            start=format_date(a.s.start), end=format_date(a.s.end, "long")),
                        pd.DataFrame(rows)))
            out.append((_("Mixed model: variances and fit"),
                        _("Variances of the REML fit; ICC: share of the variance due to the "
                          "differences between plants."), pd.DataFrame(info)))
    if t.get("growth") and a.s.params:
        rows = []
        for p in a.s.params:
            for metric in a.s.metrics:
                r = a.growth_result(p, metric)
                rows.append({_("Parameter"): p, _("Value"): _(growth.METRICS[metric]),
                             _("Unit"): growth.metric_unit(metric, p), "n": r.n_total,
                             _("Test"): test_text(r) or r.note or "-",
                             _("Letters"): ", ".join(f"{g}: {r.letters[g]}" for g in a.order if g in r.letters)})
        out.append((_(TABLE_KINDS["growth"]),
                    _("Area under the curve and growth rates of every plant from {start} to {end}, "
                      "compared between groups ({method}, alpha {alpha:g}).").format(
                        start=format_date(a.s.start), end=format_date(a.s.end, "long"),
                        method=method, alpha=a.s.alpha),
                    pd.DataFrame(rows)))
    return out


def header_lines(spec: ReportSpec) -> list[str]:
    a = spec.a
    lines = []
    if a.i.source:
        lines.append(_("Data: {source}").format(source=a.i.source))
    n_sel, n_ex = len(a.i.selected), len(a.i.excluded)
    dates = a.i.dates
    info = [_("{n} plants ({ex} excluded), grouped by {g}: {groups}.").format(
        n=n_sel, ex=n_ex, g=a.i.group_word, groups=", ".join(a.order))]
    if dates:
        info.append(_("{k} scan days, {first} to {last}.").format(
            k=len(dates), first=format_date(dates[0]), last=format_date(dates[-1], "long")))
    lines.append(" ".join(info))
    lines.append(_("The plant (pot) is the experimental unit: the scans of a plant on the same "
                   "day are averaged first."))
    lines.append(f"{spec.date} - {APP_NAME} {__version__}")
    return lines


# --------------------------------------------------------------------- charts
def draw_one(fig: Figure, rect: tuple, spec: ReportSpec, f: ReportFigure):
    """Chart ``f`` in ``rect`` (x, y, w, h) of ``fig``. Returns its axes (None for the map)."""
    a = spec.a
    o = spec.opts
    if f.kind == "map":
        bench_map.draw_bench_map(fig, spec.map_spec, rect=rect)
        return None
    ax = fig.add_axes(rect)
    order = a.order
    colors = spec.colors()
    if f.kind == "time":
        stars = a.day_tests(f.key).significant() if o.show_stars else None
        timecourse.draw_time_panel(ax, a.means(), f.key, order, o, colors, a.i.grouped,
                                   a.i.selected, stars, legend=True)
    elif f.kind == "day":
        r = a.day_result(f.key)
        groups.draw_group_panel(ax, a.day_table(), f.key, order, o, colors,
                                letters=r.letters, title=f"{f.key} · {format_date(a.s.day, 'long')}",
                                ylabel=timecourse.y_label(f.key, ChartOptions(ylabel=_("Value"))))
    elif f.kind == "growth":
        r = a.growth_result(f.param, f.metric)
        groups.draw_group_panel(ax, a.growth(f.param).table, f.metric, order, o, colors,
                                letters=r.letters, title=growth.metric_label(f.metric, f.param),
                                ylabel=growth.metric_unit(f.metric, f.param))
    elif f.kind == "corr":
        cmv.draw_correlation_panel(ax, a.corr(), o)
    elif f.kind == "pca":
        cmv.draw_biplot_panel(ax, a.pca(), order, o, colors)
    return ax


def fit_one(ax, spec: ReportSpec) -> None:
    if ax is not None:
        fit_letters(ax)
        cmv.fit_labels(ax, spec.opts)


def image_size_cm(spec: ReportSpec, f: ReportFigure) -> tuple[float, float]:
    if f.kind == "map" and spec.map_spec is not None:
        return 16.0, min(20.0, 16.0 * bench_map.map_aspect(spec.map_spec.pots))
    return (16.0, 8.5) if spec.per_page == 2 else (16.0, 11.5)


def chart_png(spec: ReportSpec, f: ReportFigure, dpi: int = 200) -> bytes:
    w, h = image_size_cm(spec, f)
    fig = Figure(figsize=(w / 2.54, h / 2.54), facecolor="white")
    if f.kind == "map":
        bench_map.draw_bench_map(fig, spec.map_spec)
    else:
        ax = draw_one(fig, (0.12, 0.15, 0.8, 0.75), spec, f)
        tight_one(fig, ax)
        fit_one(ax, spec)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, facecolor="white")
    return buf.getvalue()


def tight_one(fig: Figure, ax) -> None:
    if ax is not None:
        _fit_axes(fig, ax, (0.02, 0.02, 0.98, 0.98))
        tight_hooks(fig)


def tight_hooks(fig: Figure) -> None:
    for ax in fig.axes:
        hook = getattr(ax, "_csx_fit", None)
        if hook is not None:
            hook()


# ------------------------------------------------------- pages (PDF, preview)
def _pt(points: float) -> float:
    """Points as a fraction of the page height."""
    return points / 72 * 2.54 / PAGE_CM[1]


def _ptw(points: float) -> float:
    """Points as a fraction of the page width."""
    return points / 72 * 2.54 / PAGE_CM[0]


def _wrap(text: str, width: int = WRAP) -> list[str]:
    out = []
    for para in text.splitlines() or [""]:
        out += textwrap.wrap(para, width) or [""]
    return out


def _mathsafe(text: str) -> str:
    return str(text).replace("$", r"\$")


def _title_lines(spec: ReportSpec) -> list[str]:
    lines = _wrap(" ".join(spec.title.split()), TITLE_WRAP) or [""]
    if len(lines) > 3:
        lines = lines[:3]
        lines[2] = lines[2][:TITLE_WRAP - 1].rstrip() + "…"
    return lines


def _footer_title(spec: ReportSpec) -> str:
    title = " ".join(spec.title.split())
    return title if len(title) <= FOOTER_TITLE else title[:FOOTER_TITLE - 1].rstrip() + "…"


class _Measure:
    """Width of text in points, measured with matplotlib's own renderer."""

    def __init__(self):
        from matplotlib.backends.backend_agg import FigureCanvasAgg

        # at 72 dpi: screen rendering hints small text wider than the vector PDF, and the
        # preview of the pages is drawn at about that resolution
        self.fig = Figure(dpi=72)
        self.renderer = FigureCanvasAgg(self.fig).get_renderer()
        self.cache: dict = {}

    def width(self, text: str, size: float, bold: bool = False) -> float:
        key = (text, size, bold)
        if key not in self.cache:
            t = self.fig.text(0, 0, _mathsafe(text), fontsize=size,
                              fontweight="bold" if bold else "normal")
            self.cache[key] = t.get_window_extent(self.renderer).width * 72.0 / self.fig.dpi
            t.remove()
        return self.cache[key]


@dataclass
class _TableLayout:
    title: str
    note: list[str]
    header: list[list[str]]
    rows: list[list[list[str]]]  # cells as wrapped lines
    widths: list[float]  # points


def _layout_table(title: str, note: str, df: pd.DataFrame, width_pt: float, m: _Measure) -> _TableLayout:
    cols = [str(c) for c in df.columns]
    cells = [[str(v) for v in row] for row in df.itertuples(index=False)]
    pad = 8.0
    natural = []
    for j, c in enumerate(cols):
        w = max([m.width(c, TABLE_PT, True)] + [m.width(r[j], TABLE_PT) for r in cells]) + pad
        natural.append(w)
    widths = list(natural)
    # shrink the widest columns until the table fits (their text wraps)
    for _ in range(200):
        total = sum(widths)
        if total <= width_pt:
            break
        j = int(np.argmax(widths))
        widths[j] = max(40.0, widths[j] - (total - width_pt) - 1)
        if all(w <= 40.0 for w in widths):
            break

    def wrap_cell(text: str, w: float, bold: bool = False) -> list[str]:
        if m.width(text, TABLE_PT, bold) <= w - pad:
            return [text]
        chars = max(4, int(len(text) * (w - pad) / max(1.0, m.width(text, TABLE_PT, bold))))
        return textwrap.wrap(text, chars) or [text]

    header = [wrap_cell(c, w, True) for c, w in zip(cols, widths)]
    rows = [[wrap_cell(v, w) for v, w in zip(r, widths)] for r in cells]
    return _TableLayout(title, _wrap(note, WRAP + 14) if note else [], header, rows, widths)


TABLE_LINE = TABLE_PT * 1.3


def _row_height(cells: list[list[str]]) -> float:
    return max(len(c) for c in cells) * TABLE_LINE + 3.0


def pages(spec: ReportSpec) -> list[tuple[str, list]]:
    """('charts', [figure index ...]) or ('tables', [(layout, first row, last row, head) ...])."""
    if spec.is_empty():
        return [("empty", [])]
    out: list[tuple[str, list]] = []
    idx = list(range(len(spec.figures())))
    for i in range(0, len(idx), spec.per_page):
        out.append(("charts", idx[i:i + spec.per_page]))
    tables = spec.table_list()
    if not tables:
        return out
    m = _Measure()
    text_w = (PAGE_CM[0] - 2 * MARGIN_CM) / 2.54 * 72
    room = (PAGE_CM[1] - 2 * MARGIN_CM) / 2.54 * 72 - 40  # points per page
    heading = 30.0  # the "Statistics" heading of the page
    # without charts the tables start on the first page, under the title and the notes
    current, used = [], heading + (0.0 if out else _header_points(spec))
    for title, note, df in tables:
        lay = _layout_table(title, note, df, text_w, m)
        head = 16 + len(lay.note) * 10.5 + 4 + _row_height(lay.header)
        start = 0
        first = True
        while start < len(lay.rows) or (first and not lay.rows):
            need = head + (_row_height(lay.rows[start]) if start < len(lay.rows) else 0)
            # a full page moves on; so does the first one when its header leaves no room
            if (current or used > heading) and used + need > room:
                out.append(("tables", current))
                current, used = [], heading
            used += head
            end = start
            while end < len(lay.rows) and used + _row_height(lay.rows[end]) <= room:
                used += _row_height(lay.rows[end])
                end += 1
            if end == start and start < len(lay.rows):  # a single very tall row
                used += _row_height(lay.rows[end])
                end += 1
            current.append((lay, start, end, first))
            used += 12
            first = False
            start = end
            if start >= len(lay.rows):
                break
    if current:
        out.append(("tables", current))
    return out


def page_of(spec: ReportSpec, k: int) -> int:
    return max(0, k) // spec.per_page if spec.figures() else 0


def new_page_figure(dpi: float = 72) -> Figure:
    return Figure(figsize=(PAGE_CM[0] / 2.54, PAGE_CM[1] / 2.54), dpi=dpi, facecolor="white")


def _header_points(spec: ReportSpec) -> float:
    """Height in points of what ``draw_page`` puts above the content of the first page:
    title, the lines under it and the notes."""
    n_small = len([ln for line in header_lines(spec) for ln in _wrap(line, WRAP + 10)])
    n_notes = len(_wrap(spec.notes.strip())) if spec.notes.strip() else 0
    return (26 + (len(_title_lines(spec)) - 1) * 21 + n_small * 11.5
            + (n_notes * 13 + 6 if n_notes else 0) + 10)


def draw_page(fig: Figure, spec: ReportSpec, index: int, pages_cache=None) -> None:
    """Draw page ``index`` (from 0) on an A4 figure."""
    fig.clear()
    all_pages = pages_cache or pages(spec)
    index = max(0, min(index, len(all_pages) - 1))
    kind, items = all_pages[index]
    left, right = MARGIN_CM / PAGE_CM[0], 1 - MARGIN_CM / PAGE_CM[0]
    bottom, top = MARGIN_CM / PAGE_CM[1], 1 - MARGIN_CM / PAGE_CM[1]
    if kind == "empty":
        fig.text(0.5, 0.5, _("Nothing to report yet.\nLoad a file, keep at least one parameter "
                             "and tick at least one chart or table."),
                 ha="center", va="center", color="#666666", fontsize=11)
        return
    y = top
    if index == 0:
        for ln in _title_lines(spec):
            fig.text(left, y, _mathsafe(ln), fontsize=17, fontweight="bold", va="top")
            y -= _pt(21)
        y -= _pt(5)
        for line in header_lines(spec):
            for ln in _wrap(line, WRAP + 10):
                fig.text(left, y, _mathsafe(ln), fontsize=8.5, color="#555555", va="top")
                y -= _pt(11.5)
        if spec.notes.strip():
            y -= _pt(6)
            for ln in _wrap(spec.notes.strip()):
                fig.text(left, y, _mathsafe(ln), fontsize=10, va="top")
                y -= _pt(13)
        y -= _pt(10)
    if kind == "charts":
        slot = (y - bottom) / spec.per_page
        for j, k in enumerate(items):
            _draw_slot(fig, spec, k, left, right, y - j * slot, slot)
    elif items:  # a first page filled by its notes holds no table
        fig.text(left, y, _("Statistics"), fontsize=13, fontweight="bold", va="top")
        y -= _pt(30)
        for lay, start, end, first in items:
            y = _draw_table(fig, lay, start, end, first, left, y)
            y -= _pt(12)
    fig.text(0.5, 1.0 / PAGE_CM[1], _("{title}  -  page {k} of {n}").format(
        title=_mathsafe(_footer_title(spec)), k=index + 1, n=len(all_pages)),
        ha="center", va="center", fontsize=7.5, color="#777777")


def _draw_table(fig: Figure, lay: _TableLayout, start: int, end: int, first: bool, left: float,
                y: float) -> float:
    title = lay.title if first else f"{lay.title} " + _("(continued)")
    fig.text(left, y, _mathsafe(title), fontsize=10, fontweight="bold", va="top")
    y -= _pt(16)
    if first:
        for ln in lay.note:
            fig.text(left, y, _mathsafe(ln), fontsize=7.5, color="#555555", va="top")
            y -= _pt(10.5)
    y -= _pt(4)
    xs = [left]
    for w in lay.widths[:-1]:
        xs.append(xs[-1] + _ptw(w))
    right = left + _ptw(sum(lay.widths))

    def draw_row(cells, y, bold=False):
        for x, lines in zip(xs, cells):
            fig.text(x, y, _mathsafe("\n".join(lines)), fontsize=TABLE_PT, va="top",
                     fontweight="bold" if bold else "normal", linespacing=1.15)
        return y - _pt(_row_height(cells))

    y = draw_row(lay.header, y, True)
    fig.add_artist(_hline(left, right, y + _pt(1.5), 0.9))
    for r in lay.rows[start:end]:
        y = draw_row(r, y)
        fig.add_artist(_hline(left, right, y + _pt(1.5), 0.3, "#CCCCCC"))
    return y


def _hline(x0, x1, y, lw, color="#333333"):
    from matplotlib.lines import Line2D

    return Line2D([x0, x1], [y, y], linewidth=lw, color=color)


MAX_CAPTION_SHARE = 0.5


def caption_lines(spec: ReportSpec, k: int, height: float | None = None) -> tuple[list[str], bool]:
    f = spec.figures()[k]
    lines = _wrap(_("Figure {k}.").format(k=k + 1) + " " + caption(spec, f))
    if height is None:
        height = (1 - 2 * MARGIN_CM / PAGE_CM[1] - _pt(40)) / spec.per_page
    room = max(1, int(height * MAX_CAPTION_SHARE / _pt(CAPTION_PT * 1.35)))
    if len(lines) <= room:
        return lines, False
    lines = lines[:room]
    lines[-1] = lines[-1][:WRAP - 1].rstrip() + "…"
    return lines, True


def _draw_slot(fig: Figure, spec: ReportSpec, k: int, left: float, right: float, top: float,
               height: float) -> None:
    f = spec.figures()[k]
    lines, _cut = caption_lines(spec, k, height)
    label = _("Figure {k}.").format(k=k + 1)
    lines = [_mathsafe(ln) for ln in lines]
    lines[0] = r"$\mathbf{" + label.replace(" ", r"\ ") + "}$" + lines[0][len(label):]
    line_h = _pt(CAPTION_PT * 1.35)
    cap_h = len(lines) * line_h
    gap = _pt(8)
    chart_h = min(height - cap_h - gap - _pt(22), MAX_CHART_CM / PAGE_CM[1])
    chart_bottom = top - chart_h
    if f.kind == "map":
        draw_one(fig, (left, chart_bottom, right - left, chart_h), spec, f)
    else:
        ax = draw_one(fig, (left + 0.09, chart_bottom + 0.06, right - left - 0.1, chart_h - 0.07),
                      spec, f)
        _fit_axes(fig, ax, (left, chart_bottom, right, top))
        fit_one(ax, spec)
    fig.text(left, chart_bottom - gap, "\n".join(lines), fontsize=CAPTION_PT, va="top",
             linespacing=1.35)


def _fit_axes(fig: Figure, ax, rect: tuple[float, float, float, float]) -> None:
    """Move the axes so that they fill ``rect`` (figure fractions), labels included."""
    left, bottom, right, top = rect
    try:
        renderer = fig._get_renderer()
        for _ in range(3):
            box = ax.get_tightbbox(renderer).transformed(fig.transFigure.inverted())
            pos = ax.get_position()
            x0, x1 = pos.x0 + (left - box.x0), pos.x1 - (box.x1 - right)
            y0, y1 = pos.y0 + (bottom - box.y0), pos.y1 - (box.y1 - top)
            if x1 - x0 < 0.05 or y1 - y0 < 0.03:
                return
            ax.set_position([x0, y0, x1 - x0, y1 - y0])
    except Exception:
        pass


# -------------------------------------------------------------------- writers
def write_pdf(spec: ReportSpec, path: str) -> None:
    from matplotlib.backends.backend_pdf import PdfPages

    all_pages = pages(spec)
    with PdfPages(path) as pdf:
        info = pdf.infodict()
        info["Title"] = spec.title
        info["Creator"] = f"{APP_NAME} {__version__}"
        for i in range(len(all_pages)):
            fig = new_page_figure()
            draw_page(fig, spec, i, all_pages)
            pdf.savefig(fig, facecolor="white")


_CSS = """
body { font-family: -apple-system, "Segoe UI", "Helvetica Neue", Arial, sans-serif; color: #1c1c1c;
       max-width: 17cm; margin: 2cm auto; padding: 0 1cm; line-height: 1.45; }
h1 { font-size: 22pt; margin: 0 0 4pt; }
h2 { font-size: 14pt; margin: 28pt 0 6pt; }
h3 { font-size: 11pt; margin: 18pt 0 4pt; }
.meta { color: #555; font-size: 9.5pt; margin: 0; }
.notes { margin: 12pt 0 0; white-space: pre-wrap; }
figure { margin: 22pt 0 0; break-inside: avoid; page-break-inside: avoid; }
figure img { width: 100%; height: auto; display: block; }
figcaption { font-size: 10pt; margin-top: 6pt; }
table { border-collapse: collapse; font-size: 8.5pt; width: 100%; margin-top: 4pt; }
th, td { text-align: left; padding: 3pt 8pt 3pt 0; border-bottom: 1px solid #ddd; vertical-align: top; }
th { border-bottom: 1.5px solid #333; }
@media print {
  body { margin: 0; padding: 0; max-width: none; }
  figure.break { break-after: page; page-break-after: always; }
  h2 { break-before: page; page-break-before: always; }
}
@page { size: A4; margin: 2cm; }
"""


def write_html(spec: ReportSpec, path: str) -> None:
    """One self-contained file: the charts are embedded."""
    e = _html.escape
    out = ["<!DOCTYPE html>", '<html lang="en"><head><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width, initial-scale=1">',
           f"<title>{e(spec.title)}</title>", f"<style>{_CSS}</style></head><body>",
           f"<h1>{e(spec.title)}</h1>"]
    out += [f'<p class="meta">{e(line)}</p>' for line in header_lines(spec)]
    if spec.notes.strip():
        out.append(f'<p class="notes">{e(spec.notes.strip())}</p>')
    if spec.is_empty():
        out.append(f"<p>{e(_('Nothing to report.'))}</p>")
    figures = spec.figures()
    for k, f in enumerate(figures):
        png = base64.b64encode(chart_png(spec, f)).decode("ascii")
        last_of_page = (k + 1) % spec.per_page == 0 and k + 1 < len(figures)
        text = e(caption(spec, f)).replace("\n", "<br>")
        cls = ' class="break"' if last_of_page else ""
        out.append(f'<figure{cls}><img alt="{e(f.label())}" src="data:image/png;base64,{png}">'
                   f"<figcaption><b>{e(_('Figure {k}.').format(k=k + 1))}</b> {text}</figcaption>"
                   f"</figure>")
    tables = spec.table_list()
    if tables:
        out.append(f"<h2>{e(_('Statistics'))}</h2>")
        for title, note, df in tables:
            out.append(f"<h3>{e(title)}</h3><p class=\"meta\">{e(note)}</p>")
            out.append("<table><thead><tr>" + "".join(f"<th>{e(str(c))}</th>" for c in df.columns)
                       + "</tr></thead><tbody>")
            for row in df.itertuples(index=False):
                out.append("<tr>" + "".join(f"<td>{e(str(v))}</td>" for v in row) + "</tr>")
            out.append("</tbody></table>")
    out.append("</body></html>")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out))


def write_docx(spec: ReportSpec, path: str) -> None:
    """A Word document: charts as pictures, captions and tables as editable text."""
    from docx import Document
    from docx.enum.text import WD_BREAK
    from docx.shared import Cm, Pt, RGBColor

    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(PAGE_CM[0]), Cm(PAGE_CM[1])
    sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = Cm(MARGIN_CM)
    doc.styles["Normal"].font.size = Pt(10.5)
    doc.core_properties.title = spec.title
    doc.core_properties.author = f"{APP_NAME} {__version__}"

    def small(text: str):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(0)
        run = p.add_run(text)
        run.font.size = Pt(9)
        run.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
        return p

    doc.add_heading(spec.title, level=0)
    for line in header_lines(spec):
        small(line)
    if spec.notes.strip():
        doc.add_paragraph(spec.notes.strip()).paragraph_format.space_before = Pt(10)
    if spec.is_empty():
        doc.add_paragraph(_("Nothing to report."))
    figures = spec.figures()
    n = len(figures)
    for k, f in enumerate(figures):
        width, _h = image_size_cm(spec, f)
        pic = doc.add_paragraph()
        pic.paragraph_format.space_before = Pt(12)
        pic.paragraph_format.space_after = Pt(4)
        pic.paragraph_format.keep_with_next = True
        pic.add_run().add_picture(io.BytesIO(chart_png(spec, f)), width=Cm(width))
        cap = doc.add_paragraph()
        cap.add_run(_("Figure {k}.").format(k=k + 1) + " ").bold = True
        cap.add_run(caption(spec, f))
        for run in cap.runs:
            run.font.size = Pt(9.5)
        if (k + 1) % spec.per_page == 0 and k + 1 < n:
            cap.add_run().add_break(WD_BREAK.PAGE)
    tables = spec.table_list()
    if tables:
        doc.add_page_break()
        doc.add_heading(_("Statistics"), level=1)
        for title, note, frame in tables:
            doc.add_heading(title, level=2)
            small(note).paragraph_format.space_after = Pt(6)
            table = doc.add_table(rows=1, cols=len(frame.columns))
            styles = [s.name for s in doc.styles]
            table.style = "Light List Accent 1" if "Light List Accent 1" in styles else "Table Grid"
            for cell, name in zip(table.rows[0].cells, frame.columns):
                cell.text = str(name)
            for row in frame.itertuples(index=False):
                for cell, value in zip(table.add_row().cells, row):
                    cell.text = str(value)
            for row in table.rows:
                for cell in row.cells:
                    for p in cell.paragraphs:
                        for run in p.runs:
                            run.font.size = Pt(8)
    doc.save(path)


def write(spec: ReportSpec, path: str) -> None:
    ext = path.rsplit(".", 1)[-1].lower()
    if ext == "pdf":
        write_pdf(spec, path)
    elif ext == "docx":
        write_docx(spec, path)
    elif ext in ("html", "htm"):
        write_html(spec, path)
    else:
        raise ValueError(f"Unknown report format: .{ext}")


# ----------------------------------------------------------------- self-test
def example_spec(data, daily) -> ReportSpec:
    """A report of the example data with every chart and table (self-test and tests)."""
    from cleanspex.analysis import Inputs, Settings
    from cleanspex.charts.style import group_colors
    from cleanspex.core import daily as dl

    g = dl.with_groups(daily, "treatment")
    order = compare.default_order(g["group"])
    excluded = {"1:6:3": "sick from the fourth day"}
    selected = frozenset(set(daily["unit"]) - set(excluded))
    pots = dl.with_groups(data.pot_table(), "treatment")
    inputs = Inputs(g, list(data.main), selected, order, None, "Treatment", "treatment", 1,
                    data.name, excluded, pots)
    a = Analysis(inputs, Settings(params=list(data.main[:2]), metrics=METRICS), {})
    for p in a.s.params:
        a.mixed(p)
    spec = ReportSpec("Example report", a,
                      include={k: True for k in FIGURE_KINDS},
                      tables={k: True for k in TABLE_KINDS},
                      map_spec=bench_map.MapSpec(pots, group_colors(order), set(selected),
                                                 order=order))
    return spec


__all__ = ["FORMATS", "ReportSpec", "ReportFigure", "write", "caption", "auto_caption", "pages",
           "draw_page", "example_spec"]
