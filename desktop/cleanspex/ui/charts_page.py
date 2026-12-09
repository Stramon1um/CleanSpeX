"""Step 4: charts and statistics.

Time course (with the days that differ), the chosen day (bars, boxplots or points with
letters), growth and area under the curve per plant, correlation matrix and PCA; the
tests behind them, the mixed model over the days, and the tables to export.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from PySide6.QtCore import Qt, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QGroupBox, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPushButton, QScrollArea, QSpinBox, QSplitter, QTabWidget,
                               QVBoxLayout, QWidget)

from cleanspex.analysis import METRICS, Analysis, Inputs, Settings
from cleanspex.charts import groups, multivariate as cmv, timecourse
from cleanspex.charts.style import ERROR_BARS, ChartOptions, error_name
from cleanspex.core import daily as dl
from cleanspex.i18n import N_, _, format_date
from cleanspex.stats import compare, growth, mixed
from cleanspex.ui import canvas as cv
from cleanspex.ui import common
from cleanspex.ui.session import group_by_label

KINDS = [("time", N_("Time course")), ("day", N_("Chosen day")), ("growth", N_("Growth and area under the curve")),
         ("corr", N_("Correlation matrix")), ("pca", N_("PCA biplot"))]
GROUP_KINDS = [("boxplot", N_("Boxplot")), ("bars", N_("Bars (mean and error)")), ("points", N_("Points (mean and error)"))]
ANGLES = [("auto", N_("Automatic")), ("0", N_("Horizontal")), ("45", N_("45°")), ("90", N_("Vertical"))]
SOURCES = {"day": N_("Values on the chosen day"), "auc": N_("Area under the curve"),
           "agr": N_("Absolute growth rate"), "rgr": N_("Relative growth rate")}


class ChartsPage(QWidget):
    mixedFailed = Signal(str)  # a fit in the background stopped with an error

    def __init__(self, session, *_args):
        super().__init__()
        self.s = session
        self.prefs = session.prefs
        self._loading = False
        self.cache: dict = {}
        self._cache_version = -1
        self._worker = None
        self._pending_fit: list = []
        lay = common.page_layout(self, _("Charts & statistics"), _(
            "The selected pots of the bench map, grouped and ordered as there. The plant is the "
            "experimental unit: means, SE and tests are computed across plants."))
        split = QSplitter(Qt.Orientation.Horizontal)
        lay.addWidget(split, 1)

        panel = QWidget()
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(0, 0, 6, 0)
        g = QGroupBox(_("Parameters"))
        v = QVBoxLayout(g)
        self.param_list = QListWidget()
        self.param_list.setMinimumHeight(120)
        self.param_list.itemChanged.connect(self._changed)
        v.addWidget(self.param_list)
        pl.addWidget(g)

        g = QGroupBox(_("Chart"))
        f = QFormLayout(g)
        self.kind = self._combo(KINDS)
        self.day = QComboBox()
        self.start = QComboBox()
        self.end = QComboBox()
        self.group_kind = self._combo(GROUP_KINDS)
        self.metric_boxes = {m: QCheckBox(_(growth.METRICS[m])) for m in METRICS}
        for b in self.metric_boxes.values():
            b.setChecked(True)
        self.source = self._combo(list(SOURCES.items()))
        self.corr_method = self._combo([("pearson", "Pearson (linear)"), ("spearman", "Spearman (ranks)")])
        self.pca_x = QSpinBox()
        self.pca_y = QSpinBox()
        for sb, v0 in ((self.pca_x, 1), (self.pca_y, 2)):
            sb.setRange(1, 8)
            sb.setValue(v0)
        self.columns = QSpinBox()
        self.columns.setRange(1, 6)
        self.columns.setValue(2)
        f.addRow(_("Type"), self.kind)
        self.row_day = self._row(f, _("Day"), self.day)
        self.row_start = self._row(f, _("From"), self.start)
        self.row_end = self._row(f, _("To"), self.end)
        self.row_group_kind = self._row(f, _("Shown as"), self.group_kind)
        metrics = QWidget()
        ml = QVBoxLayout(metrics)
        ml.setContentsMargins(0, 0, 0, 0)
        for b in self.metric_boxes.values():
            ml.addWidget(b)
        self.row_metrics = self._row(f, _("Values"), metrics)
        self.row_source = self._row(f, _("Plants by"), self.source)
        self.row_corr = self._row(f, _("Correlation"), self.corr_method)
        axes = common.row(self.pca_x, QLabel(_("vs")), self.pca_y)
        axes_w = QWidget()
        axes_w.setLayout(axes)
        self.row_axes = self._row(f, _("Axes"), axes_w)
        self.row_columns = self._row(f, _("Panels per row"), self.columns)
        self.ribbon = QCheckBox(_("Error as a band (otherwise bars)"))
        self.ribbon.setChecked(True)
        self.plants = QCheckBox(_("A thin line per plant"))
        self.stars = QCheckBox(_("Stars over the days that differ"))
        self.stars.setChecked(True)
        self.points = QCheckBox(_("Show the plants as points"))
        self.points.setChecked(True)
        self.letters = QCheckBox(_("Show significance letters"))
        self.letters.setChecked(True)
        self.ellipses = QCheckBox(_("95 % ellipse of each group"))
        self.ellipses.setChecked(True)
        for w in (self.ribbon, self.plants, self.stars, self.points, self.letters, self.ellipses):
            f.addRow(w)
        pl.addWidget(g)

        g = QGroupBox(_("Statistics"))
        f = QFormLayout(g)
        self.method = self._combo([("tukey", "ANOVA + Tukey HSD"),
                                   ("dunn", "Kruskal-Wallis + Mann-Whitney (Holm)")])
        self.alpha = QComboBox()
        for a in (0.05, 0.01, 0.1):
            self.alpha.addItem(f"{a:g}", a)
        self.log_scale = QCheckBox(_("Mixed model on the logarithm"))
        self.log_scale.setToolTip(_("Only for parameters that are always positive. For parameters "
                                    "that grow exponentially (area, biomass) the differences are "
                                    "relative: the model compares ratios."))
        f.addRow(_("Test"), self.method)
        f.addRow(_("Alpha"), self.alpha)
        f.addRow(self.log_scale)
        f.addRow(common.hint_label(_("The days of the range From-To are those of the tests on "
                                     "every day, of the mixed model and of growth and area.")))
        pl.addWidget(g)

        g = QGroupBox(_("Style"))
        f = QFormLayout(g)
        self.title = QLineEdit()
        self.title.setPlaceholderText(_("optional"))
        self.error = self._combo([(k, v) for k, v in ERROR_BARS.items()])
        self.font = QSpinBox()
        self.font.setRange(5, 24)
        self.font.setSuffix(" pt")
        self.letter_size = QSpinBox()
        self.letter_size.setRange(0, 48)
        self.letter_size.setSpecialValueText(_("Automatic"))
        self.letter_size.setSuffix(" pt")
        self.letter_bold = QCheckBox(_("Significance letters in bold"))
        self.letter_bold.setChecked(True)
        self.angle = self._combo(ANGLES)
        self.show_n = QCheckBox(_("Show n in the labels"))
        self.show_n.setChecked(True)
        self.zero = QCheckBox(_("Start the y axis at zero"))
        self.grid = QCheckBox(_("Grid lines"))
        self.grid.setChecked(True)
        self.panel_letters = QCheckBox(_("Panel letters (A, B, C, ...)"))
        self.color_by = self._combo([("0", "Treatment"), ("1", "Genotype")])
        f.addRow(_("Title"), self.title)
        f.addRow(_("Error"), self.error)
        f.addRow(_("Text size"), self.font)
        f.addRow(_("Letter size"), self.letter_size)
        f.addRow(self.letter_bold)
        f.addRow(_("Labels"), self.angle)
        self.row_color_by = self._row(f, _("Colour by"), self.color_by)
        for w in (self.show_n, self.zero, self.grid, self.panel_letters):
            f.addRow(w)
        pl.addWidget(g)

        g = QGroupBox(_("Saved file"))
        f = QFormLayout(g)
        self.width_cm = QDoubleSpinBox()
        self.height_cm = QDoubleSpinBox()
        for sb in (self.width_cm, self.height_cm):
            sb.setRange(4, 100)
            sb.setDecimals(1)
            sb.setSuffix(" cm")
        self.dpi = QSpinBox()
        self.dpi.setRange(72, 1200)
        self.dpi.setSuffix(" dpi")
        f.addRow(_("Width"), self.width_cm)
        f.addRow(_("Height"), self.height_cm)
        f.addRow(_("PNG resolution"), self.dpi)
        pl.addWidget(g)
        pl.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(panel)
        scroll.setMinimumWidth(380)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        split.addWidget(scroll)

        self.tabs = QTabWidget()
        chart_tab = QWidget()
        cl = QVBoxLayout(chart_tab)
        self.canvas = cv.Canvas()
        self.canvas.draw_fn = self._draw
        cl.addWidget(self.canvas, 1)
        self.note = common.hint_label("")
        cl.addWidget(self.note)
        self.saver = cv.SaveButtons(self._save)
        cl.addLayout(common.row(self.saver))
        self.tabs.addTab(chart_tab, _("Chart"))
        # every table has its button, named after it (four alike would not fit nor tell apart)
        self.tabs.addTab(self._table_tab("stats", [N_("Tests"), N_("Pairs")]), _("Statistics"))
        self.tabs.addTab(self._table_tab("mixed", [N_("Terms"), N_("Variances"), N_("Means"),
                                                   N_("Pairs")]), _("Mixed model"))
        self.tabs.addTab(self._table_tab("multi", [N_("Correlations"), N_("PCA")]),
                         _("Multivariate"))
        self.tabs.currentChanged.connect(lambda _i: self.refresh_tables())
        split.addWidget(self.tabs)
        split.setSizes([400, 880])
        common.guard_wheel(panel)

        self._watch = [self.kind, self.day, self.start, self.end, self.group_kind, self.source,
                       self.corr_method, self.pca_x, self.pca_y, self.columns, self.ribbon,
                       self.plants, self.stars, self.points, self.letters, self.ellipses,
                       self.method, self.alpha, self.log_scale, self.title, self.error, self.font,
                       self.letter_size, self.letter_bold, self.angle, self.show_n, self.zero,
                       self.grid, self.panel_letters, self.color_by, self.width_cm,
                       self.height_cm, self.dpi] + list(self.metric_boxes.values())
        for w in self._watch:
            sig = (w.currentIndexChanged if isinstance(w, QComboBox) else
                   w.toggled if isinstance(w, QCheckBox) else
                   w.textChanged if isinstance(w, QLineEdit) else w.valueChanged)
            sig.connect(self._changed)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self.update_all)
        # a new experiment starts from the defaults of the Settings (a project then restores
        # its own choices on stateLoaded)
        session.dataChanged.connect(self._defaults)
        for sig in (session.dataChanged, session.dailyChanged, session.groupingChanged):
            sig.connect(self.refresh)
        # pots excluded or included: the lists of parameters and days stay as they are
        session.selectionChanged.connect(self.update_all)
        session.stateLoaded.connect(self.restore)
        self._defaults()
        self.refresh()

    # ------------------------------------------------------------------ widgets
    def _combo(self, items) -> QComboBox:
        c = QComboBox()
        for key, label in items:
            c.addItem(_(label), key)
        return c

    def _row(self, form: QFormLayout, label: str, widget: QWidget):
        lab = QLabel(label)
        form.addRow(lab, widget)
        return (lab, widget)

    def _show_row(self, row, on: bool) -> None:
        for w in row:
            w.setVisible(on)

    def _table_tab(self, name: str, tables: list[str]) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        top = common.hint_label("")
        lay.addWidget(top)
        models, views = [], []
        for _k in tables:
            m = common.DataFrameModel()
            v = common.make_table(m)
            lay.addWidget(v, 1)
            models.append(m)
            views.append(v)
        buttons = []
        for k, label in enumerate(tables):
            b = QPushButton(_("{table} (CSV)...").format(table=_(label)))
            b.setToolTip(_("Export this table as CSV"))
            b.clicked.connect(lambda _c=False, n=name, i=k: self._export_table(n, i))
            buttons.append(b)
        fit = None
        if name == "mixed":
            fit = common.primary_button(_("Fit the mixed model"))
            fit.clicked.connect(lambda: self.fit_mixed())
        lay.addLayout(common.row(*([fit] if fit else []), *buttons))
        setattr(self, f"_{name}_parts", (top, models, views, buttons, fit))
        return w

    def _defaults(self) -> None:
        p = self.prefs
        self._loading = True
        self.error.setCurrentIndex(max(0, self.error.findData(p.get("chart_error"))))
        self.font.setValue(p.get("chart_font_size"))
        self.method.setCurrentIndex(max(0, self.method.findData(p.get("stats_method"))))
        self.alpha.setCurrentIndex(max(0, self.alpha.findData(p.get("stats_alpha"))))
        self.width_cm.setValue(p.get("chart_width_cm"))
        self.height_cm.setValue(p.get("chart_height_cm"))
        self.dpi.setValue(p.get("chart_dpi"))
        self._loading = False

    # ------------------------------------------------------------------ state
    def state(self) -> dict:
        out = {"params": self.checked_params()}
        names = ["kind", "day", "start", "end", "group_kind", "source", "corr_method", "pca_x",
                 "pca_y", "columns", "ribbon", "plants", "stars", "points", "letters", "ellipses",
                 "method", "alpha", "log_scale", "title", "error", "font", "letter_size",
                 "letter_bold", "angle", "show_n", "zero", "grid", "panel_letters", "color_by",
                 "width_cm", "height_cm", "dpi"]
        for n in names:
            w = getattr(self, n)
            out[n] = (w.currentData() if isinstance(w, QComboBox) else
                      w.isChecked() if isinstance(w, QCheckBox) else
                      w.text() if isinstance(w, QLineEdit) else w.value())
        out["metrics"] = [m for m, b in self.metric_boxes.items() if b.isChecked()]
        return out

    def restore(self) -> None:
        st = self.s.page_state("charts")
        if not st:
            return
        self._loading = True
        for n, v in st.items():
            w = getattr(self, n, None)
            if isinstance(w, QComboBox):
                i = w.findData(v)
                if i >= 0:
                    w.setCurrentIndex(i)
            elif isinstance(w, QCheckBox):
                w.setChecked(bool(v))
            elif isinstance(w, QLineEdit):
                w.setText(str(v))
            elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
                try:
                    w.setValue(v)
                except TypeError:
                    pass
        for m, b in self.metric_boxes.items():
            b.setChecked(m in st.get("metrics", METRICS))
        self._loading = False
        self.refresh()

    # ------------------------------------------------------------------ refresh
    def refresh(self) -> None:
        """New data, parameters, pots or grouping."""
        s = self.s
        self._loading = True
        st = s.page_state("charts")
        old = set(self.checked_params()) if self.param_list.count() else set(st.get("params", []))
        self.param_list.clear()
        if s.has_daily():
            avail = dl.usable_parameters(s.daily, s.params)
            wanted = [p for p in avail if p in old] or [p for p in avail if p in s.data.main][:6] or avail[:6]
            for p in avail:
                it = QListWidgetItem(p)
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(Qt.CheckState.Checked if p in wanted else Qt.CheckState.Unchecked)
                self.param_list.addItem(it)
            dates = sorted(s.daily["date"].unique())
            for combo, default in ((self.day, -1), (self.start, 0), (self.end, -1)):
                keep = combo.currentData() or st.get({self.day: "day", self.start: "start",
                                                      self.end: "end"}[combo])
                combo.clear()
                for d in dates:
                    combo.addItem(format_date(d, "long"), format_date(d, "iso"))
                i = combo.findData(keep)
                combo.setCurrentIndex(i if i >= 0 else (len(dates) - 1 if default == -1 else 0))
        else:
            for combo in (self.day, self.start, self.end):
                combo.clear()
        self.color_by.setEnabled(s.group_by == "both")
        self._loading = False
        self.setEnabled(s.has_daily())
        self.update_all()

    def shown(self) -> None:
        self.update_all()

    def _changed(self, *_a) -> None:
        if not self._loading:
            self._timer.start()

    def checked_params(self) -> list[str]:
        return [self.param_list.item(i).text() for i in range(self.param_list.count())
                if self.param_list.item(i).checkState() == Qt.CheckState.Checked]

    def options(self) -> ChartOptions:
        s = self.s
        return ChartOptions(
            kind=self.kind.currentData(), group_kind=self.group_kind.currentData(), palette=s.palette,
            error=self.error.currentData(), ribbon=self.ribbon.isChecked(),
            show_points=self.points.isChecked(), show_plants=self.plants.isChecked(),
            show_letters=self.letters.isChecked(), show_stars=self.stars.isChecked(),
            columns=self.columns.value(), title=self.title.text().strip(),
            font_size=self.font.value(), label_angle=self.angle.currentData(),
            zero=self.zero.isChecked(), show_n=self.show_n.isChecked(), grid=self.grid.isChecked(),
            colors=dict(s.colors), panel_letters=self.panel_letters.isChecked(),
            design=s.design(), color_by=int(self.color_by.currentData() or 0),
            letter_size=self.letter_size.value(), letter_bold=self.letter_bold.isChecked(),
            corr_method=self.corr_method.currentData(),
            pca_axes=(self.pca_x.value(), self.pca_y.value()), ellipses=self.ellipses.isChecked())

    def analysis(self) -> Analysis | None:
        s = self.s
        if not s.has_daily() or not s.selected:
            return None
        inputs = Inputs(s.grouped, dl.usable_parameters(s.daily, s.params), frozenset(s.selected),
                        s.selected_order(), s.design(), s.factor_name(),
                        group_by_label(s.group_by).lower(), s.version,
                        s.data.name, dict(s.excluded), s.pots)
        day = self.day.currentData()
        settings = Settings(
            params=self.checked_params(), day=pd.Timestamp(day) if day else None,
            start=pd.Timestamp(self.start.currentData()) if self.start.currentData() else None,
            end=pd.Timestamp(self.end.currentData()) if self.end.currentData() else None,
            method=self.method.currentData(), alpha=float(self.alpha.currentData()),
            log_scale=self.log_scale.isChecked(),
            metrics=tuple(m for m, b in self.metric_boxes.items() if b.isChecked()) or ("auc",),
            corr_source=self.source.currentData() or "day", opts=self.options())
        if self._cache_version != s.version:
            # results of older data, pots or grouping are never asked for again; the dict is
            # emptied in place, as a fit running in the background writes into it
            for key in [k for k in list(self.cache) if k[0] != s.version]:
                self.cache.pop(key, None)
            self._cache_version = s.version
        if len(self.cache) > 4000:
            self.cache.clear()
        return Analysis(inputs, settings, self.cache)

    def update_all(self) -> None:
        kind = self.kind.currentData()
        two = self.s.group_by == "both"
        rows = {self.row_day: kind in ("day",) or (kind in ("corr", "pca") and self.source.currentData() == "day"),
                self.row_start: kind in ("time", "growth") or (kind in ("corr", "pca") and self.source.currentData() != "day"),
                self.row_end: kind in ("time", "growth") or (kind in ("corr", "pca") and self.source.currentData() != "day"),
                self.row_group_kind: kind in ("day", "growth"),
                self.row_metrics: kind == "growth", self.row_source: kind in ("corr", "pca"),
                self.row_corr: kind == "corr", self.row_axes: kind == "pca",
                self.row_columns: kind in ("time", "day", "growth"), self.row_color_by: two}
        for row, on in rows.items():
            self._show_row(row, on)
        for w, on in ((self.ribbon, kind == "time"), (self.plants, kind == "time"),
                      (self.stars, kind == "time"), (self.points, kind in ("day", "growth")),
                      (self.letters, kind in ("day", "growth")), (self.ellipses, kind == "pca")):
            w.setVisible(on)
        if not self._loading and self.s.has_data():
            self.s.set_page_state("charts", self.state())
        self.saver.setEnabled(self.s.has_daily())
        if not self.isVisible():
            # the chart and the tests of a hidden page wait until it is shown (``shown``): a
            # pot clicked on the bench map must not recompute the tests of every day
            return
        self.canvas.redraw()
        self.refresh_tables()

    # ------------------------------------------------------------------ drawing
    def _draw(self, fig) -> None:
        a = self.analysis()
        if a is None:
            fig.clear()
            self.note.setText(_("Load a file and select at least one pot."))
            return
        self.draw_on(fig, a)

    def draw_on(self, fig, a: Analysis) -> None:
        o = a.s.opts
        kind = o.kind
        params = a.s.params
        order = a.order
        if kind == "time":
            timecourse.draw_time_course(fig, a.means(), params, order, o, a.i.grouped,
                                        a.i.selected, a.stars() if o.show_stars else None)
            self.note.setText(_("Mean ± {err} across the plants of each group (n in the "
                                "legend). Stars: days on which the groups differ ({method}, p "
                                "adjusted across the {k} days from {start} to {end} with Holm's "
                                "method).").format(err=error_name(o.error),
                                                   method=compare.method_name(a.s.method),
                                                   k=len(a.range_dates()), start=format_date(a.s.start),
                                                   end=format_date(a.s.end, "long")))
        elif kind == "day":
            titles = {p: f"{p} · {format_date(a.s.day)}" for p in params}
            groups.draw_group_chart(fig, a.day_table(), params, order, o,
                                    letters=a.day_letters() if o.show_letters else None, titles=titles)
            self.note.setText(_("{day}: one value per plant (its daily mean). {what} Letters: "
                                "{method}, alpha {alpha:g}.").format(
                day=format_date(a.s.day, "long"), what=self._what(o),
                method=compare.method_name(a.s.method), alpha=a.s.alpha))
        elif kind == "growth":
            table, cols, titles, ylabels, letters = self.growth_frame(a)
            groups.draw_group_chart(fig, table, cols, order, o,
                                    letters=letters if o.show_letters else None, titles=titles,
                                    ylabels=ylabels)
            self.note.setText(_("One value per plant from {start} to {end}: area under the curve "
                                "(trapezoids), absolute and relative growth rate (slope of the "
                                "value and of its logarithm against the day). {what}").format(
                start=format_date(a.s.start), end=format_date(a.s.end, "long"), what=self._what(o)))
        elif kind == "corr":
            cmv.draw_correlation(fig, a.corr(), o)
            self.note.setText(_("Plants: {source}. Stars: p adjusted for the number of pairs "
                                "(Holm).").format(source=a.source_text()))
        elif kind == "pca":
            cmv.draw_biplot(fig, a.pca(), order, o)
            self.note.setText(_("Plants: {source}. Principal components of the standardised "
                                "parameters.").format(source=a.source_text()))

    def _what(self, o: ChartOptions) -> str:
        if o.group_kind == "boxplot":
            return _("Boxes: median and quartiles.")
        return _("Mean ± {err}.").format(err=error_name(o.error))

    def growth_frame(self, a: Analysis):
        table = None
        cols, titles, ylabels, letters = [], {}, {}, {}
        for p in a.s.params:
            g = a.growth(p).table
            for m in a.s.metrics:
                col = f"{p}|{m}"
                t = g[["unit", "group", m]].rename(columns={m: col})
                table = t if table is None else table.merge(t, on=["unit", "group"], how="outer")
                cols.append(col)
                titles[col] = growth.metric_label(m, p)
                ylabels[col] = growth.metric_unit(m, p)
                letters[col] = a.growth_result(p, m).letters
        return (table if table is not None else pd.DataFrame(columns=["unit", "group"]), cols,
                titles, ylabels, letters)

    def _save(self, ext: str) -> None:
        a = self.analysis()
        if a is None:
            return
        name = f"{self.s.data.base_name}_{a.s.opts.kind}"
        path = cv.save_dialog(self, self.prefs, name, ext)
        if not path:
            return
        try:
            cv.save_drawing(lambda fig: self.draw_on(fig, a), path, self.width_cm.value(),
                            self.height_cm.value(), self.dpi.value())
        except OSError as e:
            common.error(self, _("The file could not be written: {error}").format(error=e))
            return
        self.window().statusBar().showMessage(_("Saved {path}").format(path=path), 8000)

    # ------------------------------------------------------------------ tables
    def refresh_tables(self) -> None:
        a = self.analysis()
        tab = self.tabs.currentIndex()
        if tab == 1:
            self._fill("stats", *self._stats_tables(a))
        elif tab == 2:
            self._fill("mixed", *self._mixed_tables(a))
            if a is not None and any(not a.mixed_ready(p) for p in a.s.params):
                self.fit_mixed()
        elif tab == 3:
            self._fill("multi", *self._multi_tables(a))

    def _fill(self, name: str, text: str, frames: list) -> None:
        top, models, views, buttons, _fit = getattr(self, f"_{name}_parts")
        top.setText(text)
        for k in range(len(models)):
            df = frames[k] if k < len(frames) else None
            models[k].set_frame(_display(df) if df is not None else None)
            views[k].setVisible(df is not None)
            buttons[k].setVisible(df is not None)
        self._frames = getattr(self, "_frames", {})
        self._frames[name] = frames

    def _stats_tables(self, a):
        if a is None or not a.s.params:
            return _("Select at least one parameter."), []
        kind = a.s.opts.kind
        method = compare.method_name(a.s.method)
        if kind == "time":
            return (_("{method} on every day from {start} to {end}; p adjusted across the days "
                      "(Holm). Below: the pairwise comparisons of the last day.").format(
                        method=method, start=format_date(a.s.start), end=format_date(a.s.end, "long")),
                    [a.day_tests_table(), compare.pairwise_table(
                        [a.day_tests(p).results[-1] for p in a.s.params if a.day_tests(p).results])])
        if kind == "growth":
            return (_("Area under the curve and growth rates, compared between groups ({method}, "
                      "alpha {alpha:g}).").format(method=method, alpha=a.s.alpha),
                    [a.growth_tests_table(), compare.pairwise_table(
                        [a.growth_result(p, m) for p in a.s.params for m in a.s.metrics])])
        results = a.day_results()
        text = _("{method} on {day} (alpha {alpha:g}). Shapiro-Wilk tests the normality of the "
                 "residuals, Levene the homogeneity of the variances: when either p is small, "
                 "prefer Kruskal-Wallis. Below: every pair with its adjusted p.").format(
            method=method, day=format_date(a.s.day, "long"), alpha=a.s.alpha)
        return text, [compare.tests_table(results), compare.pairwise_table(results)]

    def _mixed_tables(self, a):
        if a is None or not a.s.params:
            return _("Select at least one parameter."), []
        ready = a.mixed_available()
        missing = [p for p in a.s.params if not a.mixed_ready(p)]
        text = _("value ~ group × day + (1 | plant), days from {start} to {end}. Every term "
                 "is tested with a likelihood-ratio test (type II, ML); the estimated means and "
                 "the comparisons within each day come from the REML fit (Holm within the day). "
                 "Tables: the tests of the terms, the variances, the means with their letters, "
                 "every pair of groups on every day."
                 ).format(start=format_date(a.s.start), end=format_date(a.s.end, "long"))
        if missing:
            text += " " + _("Fitting: {names}...").format(names=", ".join(missing))
        if not ready:
            return text, []
        return text, [mixed.terms_table(ready), mixed.model_table(ready), mixed.means_table(ready),
                      mixed.pairwise_table(ready)]

    def _multi_tables(self, a):
        if a is None:
            return "", []
        corr, pca = a.corr(), a.pca()
        text = _("Plants: {source}. Correlation of every pair of parameters (Holm-adjusted p), "
                 "loadings of the principal components with the explained variance.").format(
            source=a.source_text())
        notes = corr.notes + pca.notes
        if notes:
            text += " " + " ".join(dict.fromkeys(notes))
        frames = [corr.table()]
        if not pca.is_empty():
            frames.append(pca.table())
        return text, frames

    def _export_table(self, name: str, k: int) -> None:
        frames = getattr(self, "_frames", {}).get(name, [])
        if k >= len(frames) or frames[k] is None or not self.s.has_data():
            return
        folder = self.prefs.get("last_dir") or str(Path.home())
        default = Path(folder) / f"{self.s.data.base_name}_{name}_{k + 1}.csv"
        path, _f = QFileDialog.getSaveFileName(self, _("Export table"), str(default), "CSV (*.csv)")
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        self.prefs.set("last_dir", str(Path(path).parent))
        try:
            dl.write_csv(frames[k], path, sep=self.prefs.get("csv_sep"))
        except OSError as e:
            common.error(self, _("The file could not be written: {error}").format(error=e))

    # ------------------------------------------------------------------ mixed model in background
    def fit_mixed(self, done=None) -> None:
        """Fit the mixed models of the ticked parameters in the background."""
        a = self.analysis()
        if a is None:
            return
        todo = [p for p in a.s.params if not a.mixed_ready(p)]
        if done is not None and done not in self._pending_fit:
            self._pending_fit.append(done)
        if not todo:
            self._fit_done()
            return
        if self._worker is not None and not self._worker.finished:
            return  # the running fit calls back; the rest is fitted at the next refresh
        _top, _m, _v, _b, fit = self._mixed_parts
        fit.setEnabled(False)
        self.window().statusBar().showMessage(_("Fitting the mixed model..."))
        self._worker = common.Worker(lambda: [a.mixed(p) for p in todo])
        self._worker.signals.done.connect(self._fit_done)
        self._worker.signals.failed.connect(self._fit_failed)
        QThreadPool.globalInstance().start(self._worker)

    def _fit_done(self, _result=None) -> None:
        _top, _m, _v, _b, fit = self._mixed_parts
        fit.setEnabled(True)
        self.window().statusBar().clearMessage()
        callbacks, self._pending_fit = self._pending_fit, []
        a = self.analysis()
        # pots clicked during the fit changed the data: fit again only for someone waiting
        # (the report) or for the table on screen; a fit nobody looks at would only slow
        # down the window (the tab fits it again when it is shown)
        wanted = bool(callbacks) or (self.isVisible() and self.tabs.currentIndex() == 2)
        if a is not None and wanted and any(not a.mixed_ready(p) for p in a.s.params):
            self._pending_fit = callbacks
            self.fit_mixed()
            return
        if self.isVisible():  # otherwise ``shown`` draws them
            self.refresh_tables()
            self.canvas.redraw()
        for cb in callbacks:
            cb()

    def _fit_failed(self, message: str) -> None:
        _top, _m, _v, _b, fit = self._mixed_parts
        fit.setEnabled(True)
        self.window().statusBar().clearMessage()
        # whoever waited (the report) is told, not called back: it would only fit again
        self._pending_fit = []
        self.mixedFailed.emit(message)
        common.error(self, _("The mixed model could not be fitted: {error}").format(error=message))

    # ------------------------------------------------------------------ manual screenshots
    def screenshots(self):
        def kind(k):
            def go():
                self.window().show_page(3)
                self.kind.setCurrentIndex(self.kind.findData(k))
                self.update_all()
            return go

        def tab(i):
            def go():
                self.tabs.setCurrentIndex(i)
                if i == 2:
                    for p in self.analysis().s.params:
                        self.analysis().mixed(p)
                self.refresh_tables()
            return go

        return [("chart_day", kind("day")), ("chart_growth", kind("growth")),
                ("chart_corr", kind("corr")), ("chart_pca", kind("pca")),
                ("chart_time", kind("time")), ("stats_days", tab(1)), ("stats_mixed", tab(2)),
                ("stats_multivariate", tab(3))]


def _display(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for c in out.columns:
        if pd.api.types.is_datetime64_any_dtype(out[c]):
            out[c] = [format_date(x, "iso") for x in out[c]]
    return out
