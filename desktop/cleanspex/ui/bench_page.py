"""Step 3: the bench map. Grouping, pot exclusion, colours by parameter, possible outliers."""

from __future__ import annotations

from html import escape

import numpy as np
import pandas as pd
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QCursor
from PySide6.QtWidgets import (QAbstractItemView, QColorDialog, QComboBox, QDialog,
                               QDialogButtonBox, QFormLayout, QGroupBox, QHeaderView, QLabel,
                               QListWidget, QListWidgetItem, QPushButton, QScrollArea, QSplitter,
                               QTableWidget, QTableWidgetItem, QToolTip, QVBoxLayout, QWidget)

from cleanspex.charts import bench_map
from cleanspex.charts.style import PALETTE_NAMES, group_colors
from cleanspex.core import bench
from cleanspex.core.daily import usable_parameters
from cleanspex.i18n import N_, _, format_date, format_number
from cleanspex.ui import canvas as cv
from cleanspex.ui import common
from cleanspex.ui.session import group_by_label

MODES = [("group", N_("Group")), ("value", N_("Value of a parameter")), ("resid", N_("Deviation from the group"))]
LABELS = [("unit", N_("Pot name")), ("value", N_("Value")), ("none", N_("None"))]
KINDS = {"level": N_("unusual value"), "jump": N_("unusual change from the previous day")}
SHORT_KINDS = {"level": N_("value"), "jump": N_("change")}


def kind_text(kind: str, short: bool = False) -> str:
    return _((SHORT_KINDS if short else KINDS).get(kind, kind))


class ColorsDialog(QDialog):
    """A colour for each group (empty = the colour of the palette)."""

    def __init__(self, groups: list[str], palette: str, custom: dict[str, str], parent=None):
        super().__init__(parent)
        self.setWindowTitle(_("Group colours"))
        self.custom = {g: c for g, c in custom.items() if g in groups}
        self.groups, self.palette = groups, palette
        lay = QVBoxLayout(self)
        lay.addWidget(common.hint_label(_("Click a colour to change it.")))
        self.form = QFormLayout()
        self.buttons: dict[str, QPushButton] = {}
        for g in groups:
            b = QPushButton()
            b.setObjectName("swatch")
            b.clicked.connect(lambda _c=False, name=g: self._pick(name))
            self.buttons[g] = b
            self.form.addRow(g, b)
        lay.addLayout(self.form)
        reset = QPushButton(_("Use the palette colours"))
        reset.clicked.connect(self._reset)
        lay.addLayout(common.row(reset))
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)
        self._paint()

    def _paint(self) -> None:
        cols = group_colors(self.groups, self.palette, self.custom)
        for g, b in self.buttons.items():
            c = QColor.fromRgbF(*cols[g][:3])
            b.setStyleSheet(f"background: {c.name()};")

    def _pick(self, g: str) -> None:
        cols = group_colors(self.groups, self.palette, self.custom)
        c = QColorDialog.getColor(QColor.fromRgbF(*cols[g][:3]), self, g)
        if c.isValid():
            self.custom[g] = c.name()
            self._paint()

    def _reset(self) -> None:
        self.custom = {}
        self._paint()


class BenchPage(QWidget):
    def __init__(self, session):
        super().__init__()
        self.s = session
        self._loading = False
        self._layout = bench_map.BenchLayout()
        self._outliers = bench.no_outliers()
        self._highlight = ""
        self._hover = ""
        self._stale = False  # the map changed while the page was hidden
        lay = common.page_layout(self, _("Bench map"), _(
            "Every pot at its place on the bench. Click a pot to exclude it from charts, statistics "
            "and export (a dead plant, a border effect); click again to include it."))
        split = QSplitter(Qt.Orientation.Horizontal)
        lay.addWidget(split, 1)

        panel = QWidget()
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(0, 0, 6, 0)
        g = QGroupBox(_("Groups"))
        f = QFormLayout(g)
        self.group_by = QComboBox()
        for key in ("treatment", "genotype", "both"):
            self.group_by.addItem(group_by_label(key), key)
        self.group_by.currentIndexChanged.connect(self._group_by_changed)
        f.addRow(_("Group by"), self.group_by)
        self.order = QListWidget()
        self.order.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.order.setMaximumHeight(130)
        self.order.model().rowsMoved.connect(self._order_changed)
        self.order.setToolTip(_("Drag the groups to change their order in charts, tables and "
                                "report. Colours follow the order of the palette."))
        f.addRow(_("Order"), self.order)
        default = QPushButton(_("Default order"))
        default.clicked.connect(lambda: self.s.set_order([]))
        colors = QPushButton(_("Colours..."))
        colors.clicked.connect(self._colors)
        f.addRow(common.row(default, colors))
        self.palette = QComboBox()
        for key, label in PALETTE_NAMES.items():
            self.palette.addItem(_(label), key)
        self.palette.currentIndexChanged.connect(
            lambda: not self._loading and self.s.set_palette(self.palette.currentData()))
        f.addRow(_("Palette"), self.palette)
        pl.addWidget(g)

        g = QGroupBox(_("Colour pots by"))
        f = QFormLayout(g)
        self.mode = QComboBox()
        for key, label in MODES:
            self.mode.addItem(_(label), key)
        self.param = QComboBox()
        self.day = QComboBox()
        self.labels = QComboBox()
        for key, label in LABELS:
            self.labels.addItem(_(label), key)
        for w in (self.mode, self.param, self.day, self.labels):
            w.currentIndexChanged.connect(self._view_changed)
        f.addRow(_("Colour"), self.mode)
        f.addRow(_("Parameter"), self.param)
        f.addRow(_("Day"), self.day)
        f.addRow(_("Labels"), self.labels)
        self.mode_note = common.hint_label("")
        f.addRow(self.mode_note)
        pl.addWidget(g)

        g = QGroupBox(_("Possible outliers"))
        v = QVBoxLayout(g)
        self.out_note = common.hint_label("")
        v.addWidget(self.out_note)
        self.out_table = QTableWidget(0, 4)
        self.out_table.setHorizontalHeaderLabels([_("Pot"), _("Day"), _("Unusual"), "z"])
        self.out_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.out_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.out_table.verticalHeader().hide()
        self.out_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.out_table.setMaximumHeight(170)
        self.out_table.itemSelectionChanged.connect(self._outlier_selected)
        v.addWidget(self.out_table)
        self.exclude_flag = QPushButton(_("Exclude this pot"))
        self.exclude_flag.clicked.connect(self._exclude_selected_outlier)
        v.addLayout(common.row(self.exclude_flag))
        pl.addWidget(g)

        g = QGroupBox(_("Excluded pots"))
        v = QVBoxLayout(g)
        self.excl_table = QTableWidget(0, 3)
        self.excl_table.setHorizontalHeaderLabels([_("Pot"), _("Group"), _("Reason (optional)")])
        self.excl_table.verticalHeader().hide()
        self.excl_table.horizontalHeader().setStretchLastSection(True)
        self.excl_table.setMaximumHeight(160)
        self.excl_table.itemChanged.connect(self._reason_changed)
        v.addWidget(self.excl_table)
        self.undo_btn = QPushButton(_("Undo"))
        self.undo_btn.clicked.connect(self.s.undo)
        self.redo_btn = QPushButton(_("Redo"))
        self.redo_btn.clicked.connect(self.s.redo)
        self.all_btn = QPushButton(_("Include all"))
        self.all_btn.clicked.connect(self.s.include_all)
        v.addLayout(common.row(self.undo_btn, self.redo_btn, self.all_btn))
        pl.addWidget(g)
        pl.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(panel)
        scroll.setMinimumWidth(330)
        split.addWidget(scroll)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(6, 0, 0, 0)
        self.summary = QLabel("")
        self.summary.setObjectName("card")
        rl.addWidget(self.summary)
        self.canvas = cv.Canvas()
        self.canvas.draw_fn = self._draw
        self.canvas.mpl_connect("button_press_event", self._clicked)
        self.canvas.mpl_connect("motion_notify_event", self._moved)
        rl.addWidget(self.canvas, 1)
        self.saver = cv.SaveButtons(self._save)
        rl.addLayout(common.row(self.saver))
        split.addWidget(right)
        split.setSizes([360, 800])
        common.guard_wheel(panel)
        # the map is drawn once the events waiting are handled: several clicks, one drawing
        self._redraw_timer = QTimer(self)
        self._redraw_timer.setSingleShot(True)
        self._redraw_timer.setInterval(0)
        self._redraw_timer.timeout.connect(self._redraw_now)

        session.dataChanged.connect(self.refresh)
        session.dailyChanged.connect(self.refresh)
        session.groupingChanged.connect(self.refresh)
        session.selectionChanged.connect(self._selection_changed)
        session.stateLoaded.connect(self.restore)
        self.refresh()

    # ------------------------------------------------------------------ state
    def restore(self) -> None:
        st = self.s.page_state("bench")
        self._loading = True
        for combo, key in ((self.mode, "mode"), (self.labels, "labels")):
            i = combo.findData(st.get(key))
            if i >= 0:
                combo.setCurrentIndex(i)
        i = self.param.findText(st.get("param", ""))
        if i >= 0:
            self.param.setCurrentIndex(i)
        i = self.day.findData(st.get("day", ""))
        if i >= 0:
            self.day.setCurrentIndex(i)
        self._loading = False
        self.refresh()

    def _store(self) -> None:
        self.s.set_page_state("bench", {"mode": self.mode.currentData(), "labels": self.labels.currentData(),
                                        "param": self.param.currentText(), "day": self.day.currentData()})

    def refresh(self) -> None:
        self._loading = True
        s = self.s
        has = s.has_daily()
        self.setEnabled(s.has_data())
        i = self.group_by.findData(s.group_by)
        self.group_by.setCurrentIndex(max(0, i))
        model = self.group_by.model()
        for k in (1, 2):
            model.item(k).setEnabled(s.has_genotypes())
        self.palette.setCurrentIndex(max(0, self.palette.findData(s.palette)))
        self.order.clear()
        cols = s.map_colors()
        for g in s.order():
            it = QListWidgetItem(g)
            c = cols.get(g)
            if c is not None:
                it.setIcon(_swatch(QColor.fromRgbF(*c[:3])))
            self.order.addItem(it)
        old_param, old_day = self.param.currentText(), self.day.currentData()
        self.param.clear()
        self.day.clear()
        if has:
            for p in usable_parameters(s.daily, s.params):
                self.param.addItem(p)
            for d in sorted(s.daily["date"].unique()):
                self.day.addItem(format_date(d, "long"), format_date(d, "iso"))
            i = self.param.findText(old_param)
            self.param.setCurrentIndex(i if i >= 0 else 0)
            i = self.day.findData(old_day)
            self.day.setCurrentIndex(i if i >= 0 else self.day.count() - 1)
        self._loading = False
        self._selection_changed()

    def _selection_changed(self) -> None:
        self._update_outliers()
        self._update_excluded()
        s = self.s
        self.undo_btn.setEnabled(s.can_undo())
        self.redo_btn.setEnabled(s.can_redo())
        self.all_btn.setEnabled(bool(s.excluded))
        if s.has_data():
            n = len(s.data.units)
            self.summary.setText(_("{sel} of {n} pots selected · grouped by {by}").format(
                sel=len(s.selected), n=n, by=group_by_label(s.group_by).lower()))
        else:
            self.summary.setText(_("Load a file first."))
        self.mode_note.setText(_(
            "Deviation: value minus the mean of its group on that day (selected pots only). It "
            "removes the effect of the group and leaves that of the position on the bench.")
            if self.mode.currentData() == "resid" else "")
        self.saver.setEnabled(s.has_data())
        self._redraw()

    def _redraw(self) -> None:
        """Draw the map soon; a hidden page draws it when it is shown."""
        if self.isVisible():
            self._redraw_timer.start()
        else:
            self._stale = True

    def _redraw_now(self) -> None:
        self._redraw_timer.stop()
        self._stale = False
        self.canvas.redraw()

    def shown(self) -> None:
        if self._stale:
            self._redraw_now()

    # ------------------------------------------------------------------ controls
    def _group_by_changed(self) -> None:
        if not self._loading:
            self.s.set_group_by(self.group_by.currentData())

    def _order_changed(self, *_a) -> None:
        if not self._loading:
            self.s.set_order([self.order.item(i).text() for i in range(self.order.count())])

    def _colors(self) -> None:
        if not self.s.has_data():
            return
        dlg = ColorsDialog(self.s.order(), self.s.palette, self.s.colors, self)
        if dlg.exec():
            self.s.set_colors(dlg.custom)

    def _view_changed(self, *_a) -> None:
        if self._loading:
            return
        self._highlight = ""
        self._store()
        self._selection_changed()

    def _day(self):
        d = self.day.currentData()
        return pd.Timestamp(d) if d else None

    # ------------------------------------------------------------------ outliers
    def _update_outliers(self) -> None:
        # emptying the table drops its selection: no signal, or the map would be drawn twice
        self.out_table.blockSignals(True)
        try:
            self._fill_outliers()
        finally:
            self.out_table.blockSignals(False)
        self._highlight = ""
        self.exclude_flag.setEnabled(False)

    def _fill_outliers(self) -> None:
        s = self.s
        param = self.param.currentText()
        self.out_table.setRowCount(0)
        if not s.has_daily() or not param:
            self._outliers = bench.no_outliers()
            self.out_note.setText("")
            return
        self._outliers = bench.find_outliers(s.grouped, param, s.selected)
        o = self._outliers
        self.out_note.setText(
            _("{param}: plants far from the median of their group on the same day, or with an "
              "unusual change since the previous scan day (robust z beyond ±3.5). Only "
              "flagged: excluding a pot is your choice.").format(param=param)
            if not o.empty else
            _("{param}: no possible outlier among the selected pots.").format(param=param))
        self.out_table.setRowCount(len(o))
        for i, r in enumerate(o.itertuples(index=False)):
            tip = f"{r.unit} \u00b7 {r.group} \u00b7 {kind_text(r.type)}"
            for j, text in enumerate([r.unit, format_date(r.date), kind_text(r.type, short=True),
                                      format_number(r.z, signed=True)]):
                it = QTableWidgetItem(str(text))
                it.setData(Qt.ItemDataRole.UserRole, r.unit)
                it.setToolTip(tip)
                self.out_table.setItem(i, j, it)

    def _outlier_selected(self) -> None:
        rows = self.out_table.selectionModel().selectedRows()
        unit = self.out_table.item(rows[0].row(), 0).text() if rows else ""
        self._highlight = unit
        self.exclude_flag.setEnabled(bool(unit))
        if unit:
            date = self._outliers.iloc[rows[0].row()]["date"]
            i = self.day.findData(format_date(date, "iso"))
            if i >= 0 and i != self.day.currentIndex():
                self._loading = True
                self.day.setCurrentIndex(i)
                self._loading = False
                self._store()
        self._redraw()

    def _exclude_selected_outlier(self) -> None:
        if not self._highlight:
            return
        o = self._outliers[self._outliers["unit"] == self._highlight]
        reason = ""
        if len(o):
            r = o.iloc[0]
            reason = _("possible outlier: {param}, {kind} on {day}").format(
                param=self.param.currentText(), kind=kind_text(r["type"]), day=format_date(r["date"]))
        self.s.set_excluded(self._highlight, True, reason)
        self._highlight = ""

    def _update_excluded(self) -> None:
        self._loading = True
        s = self.s
        pots = s.pots.set_index("unit") if s.has_data() else pd.DataFrame()
        items = sorted(s.excluded.items())
        self.excl_table.setRowCount(len(items))
        for i, (unit, reason) in enumerate(items):
            a = QTableWidgetItem(unit)
            a.setFlags(a.flags() & ~Qt.ItemFlag.ItemIsEditable)
            grp = str(pots.at[unit, "group"]) if unit in pots.index else ""
            b = QTableWidgetItem(grp)
            b.setFlags(b.flags() & ~Qt.ItemFlag.ItemIsEditable)
            c = QTableWidgetItem(reason)
            c.setData(Qt.ItemDataRole.UserRole, unit)
            for j, it in enumerate((a, b, c)):
                self.excl_table.setItem(i, j, it)
        self._loading = False

    def _reason_changed(self, item: QTableWidgetItem) -> None:
        if self._loading or item.column() != 2:
            return
        self.s.set_reason(item.data(Qt.ItemDataRole.UserRole), item.text().strip())

    # ------------------------------------------------------------------ map
    def spec(self, dark: bool | None = None) -> bench_map.MapSpec | None:
        s = self.s
        if not s.has_data():
            return None
        mode = self.mode.currentData() or "group"
        param = self.param.currentText()
        values, title = {}, ""
        day = self._day()
        if mode != "group" and s.has_daily() and param and day is not None:
            m = bench.map_values(s.grouped, param, day, s.selected)
            values = dict(zip(m["unit"], m["resid"] if mode == "resid" else m["value"]))
            title = (_("Deviation from the group mean: {param}") if mode == "resid"
                     else "{param}").format(param=param) + f" · {format_date(day, 'long')}"
        flagged = {}
        for r in self._outliers.itertuples(index=False):
            flagged.setdefault(r.unit, []).append(
                f"{kind_text(r.type)} ({format_date(r.date)}, z = {format_number(r.z, signed=True)})")
        if dark is None:  # on screen the map follows the theme; files are always light
            from PySide6.QtWidgets import QApplication
            dark = QApplication.instance().property("csx_theme") == "dark"
        labels = self.labels.currentData() or "unit"
        if labels == "value" and mode == "group":
            labels = "unit"
        return bench_map.MapSpec(s.pots, s.map_colors(), s.selected, mode=mode, values=values,
                                 flagged={u: "; ".join(t) for u, t in flagged.items()},
                                 scale_title=title, labels=labels, dark=dark,
                                 highlight=self._highlight, order=s.order())

    def _draw(self, fig) -> None:
        spec = self.spec()
        if spec is None:
            fig.clear()
            fig.set_facecolor("none")
            self._layout = bench_map.BenchLayout()
            return
        self._layout = bench_map.draw_bench_map(fig, spec)

    def _clicked(self, event) -> None:
        if event.button != 1 or self._layout.ax is None or event.inaxes is not self._layout.ax:
            return
        unit = self._layout.pot_at(event.xdata, event.ydata)
        if unit:
            self._highlight = ""
            self.s.toggle_pot(unit)
            self._hover = ""  # the next move shows the tooltip again, with the new state

    def _moved(self, event) -> None:
        if self._layout.ax is None or event.inaxes is not self._layout.ax:
            if self._hover:
                QToolTip.hideText()
                self._hover = ""
            return
        unit = self._layout.pot_at(event.xdata, event.ydata)
        if unit == self._hover:
            return
        self._hover = unit or ""
        if not unit:
            QToolTip.hideText()
            return
        QToolTip.showText(QCursor.pos(), self._tooltip(unit), self.canvas)

    def _tooltip(self, unit: str) -> str:
        """Rich text: names, groups and reasons are escaped (a reason "h<5 cm" stays whole)."""
        s = self.s
        pots = s.pots.set_index("unit")
        group = str(pots.at[unit, "group"]) if unit in pots.index else ""
        lines = [f"<b>{escape(unit)}</b>", escape(group)]
        param, day = self.param.currentText(), self._day()
        if s.has_daily() and param and day is not None:
            m = bench.map_values(s.grouped, param, day, s.selected).set_index("unit")
            if unit in m.index:
                v, r = m.at[unit, "value"], m.at[unit, "resid"]
                lines.append(escape(f"{param} ({format_date(day)}): {format_number(v)}"))
                if np.isfinite(r):
                    lines.append(escape(_("deviation from the group: {value}").format(
                        value=format_number(r, signed=True))))
        for r in self._outliers[self._outliers["unit"] == unit].itertuples(index=False):
            lines.append(escape(f"⚠ {kind_text(r.type)} ({format_date(r.date)}, z = "
                                f"{format_number(r.z, signed=True)})"))
        if unit in s.excluded:
            lines.append(escape(_("excluded") + (f": {s.excluded[unit]}" if s.excluded[unit] else "")))
        lines.append(escape(_("Click to include") if unit in s.excluded else _("Click to exclude")))
        return "<br>".join(x for x in lines if x)

    def _save(self, ext: str) -> None:
        spec = self.spec(dark=False)
        if spec is None:
            return
        path = cv.save_dialog(self, self.s.prefs, f"{self.s.data.base_name}_bench_map", ext)
        if not path:
            return
        width = self.s.prefs.get("chart_width_cm")
        height = width * bench_map.map_aspect(spec.pots)
        try:
            cv.save_drawing(lambda fig: bench_map.draw_bench_map(fig, spec), path, width, height,
                            self.s.prefs.get("chart_dpi"))
        except OSError as e:
            common.error(self, _("The file could not be written: {error}").format(error=e))


def _swatch(color: QColor):
    from PySide6.QtGui import QIcon, QPixmap

    pm = QPixmap(14, 14)
    pm.fill(color)
    return QIcon(pm)
