"""Step 2: choose the parameters; the daily mean per plant follows at once."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QGroupBox, QLabel, QListWidget, QListWidgetItem, QPushButton,
                               QSplitter, QVBoxLayout, QWidget)

from cleanspex.core import daily as dl
from cleanspex.core.planteye import count_non_numeric
from cleanspex.i18n import _, format_date, ngettext
from cleanspex.ui import common


class ParamsPage(QWidget):
    def __init__(self, session):
        super().__init__()
        self.s = session
        self._loading = False
        lay = common.page_layout(self, _("Parameters"), _(
            "Tick the parameters to keep. All scans of the same pot on the same day are technical "
            "replicates: they are averaged, so every plant gives one row per day (n_scans counts "
            "them)."))
        split = QSplitter(Qt.Orientation.Horizontal)
        lay.addWidget(split, 1)

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 6, 0)
        g = QGroupBox(_("Main parameters"))
        v = QVBoxLayout(g)
        self.main_list = QListWidget()
        self.main_list.itemChanged.connect(self._changed)
        v.addWidget(self.main_list)
        ll.addWidget(g, 2)
        g = QGroupBox(_("Distribution parameters (colour bins)"))
        v = QVBoxLayout(g)
        self.dist_list = QListWidget()
        self.dist_list.itemChanged.connect(self._changed)
        v.addWidget(self.dist_list)
        ll.addWidget(g, 2)
        b_main = QPushButton(_("Main only"))
        b_main.clicked.connect(lambda: self._select("main"))
        b_all = QPushButton(_("All"))
        b_all.clicked.connect(lambda: self._select("all"))
        b_none = QPushButton(_("None"))
        b_none.clicked.connect(lambda: self._select("none"))
        ll.addLayout(common.row(b_main, b_all, b_none))
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(6, 0, 0, 0)
        self.info = QLabel("")
        self.info.setObjectName("card")
        self.info.setWordWrap(True)
        rl.addWidget(self.info)
        self.warn = QLabel("")
        self.warn.setObjectName("warnCard")
        self.warn.setWordWrap(True)
        rl.addWidget(self.warn)
        rl.addWidget(common.hint_label(_("Daily mean per plant (first rows):")))
        self.model = common.DataFrameModel()
        self.table = common.make_table(self.model)
        rl.addWidget(self.table, 1)
        self.save_btn = common.primary_button(_("Save cleaned CSV..."))
        self.save_btn.clicked.connect(self.save_clean)
        rl.addLayout(common.row(self.save_btn))
        split.addWidget(right)
        split.setSizes([320, 700])

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)  # several ticks in a row: compute once
        self._timer.timeout.connect(self._apply)
        session.dataChanged.connect(self.refresh)
        session.dailyChanged.connect(self.refresh_preview)
        self.refresh()

    def refresh(self) -> None:
        self._loading = True
        d = self.s.data
        for lst, names in ((self.main_list, d.main if d else []), (self.dist_list, d.dist if d else [])):
            lst.clear()
            for p in names:
                it = QListWidgetItem(p)
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(Qt.CheckState.Checked if p in self.s.params else Qt.CheckState.Unchecked)
                lst.addItem(it)
        self._loading = False
        self.setEnabled(d is not None)
        self.refresh_preview()

    def _checked(self) -> list[str]:
        out = []
        for lst in (self.main_list, self.dist_list):
            for i in range(lst.count()):
                if lst.item(i).checkState() == Qt.CheckState.Checked:
                    out.append(lst.item(i).text())
        return out

    def _changed(self, *_a) -> None:
        if not self._loading:
            self._timer.start()

    def _apply(self) -> None:
        self.s.set_params(self._checked())

    def _select(self, which: str) -> None:
        if self.s.data is None:
            return
        self._loading = True
        for lst, is_main in ((self.main_list, True), (self.dist_list, False)):
            for i in range(lst.count()):
                on = which == "all" or (which == "main" and is_main)
                lst.item(i).setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self._loading = False
        self._apply()

    def refresh_preview(self) -> None:
        daily = self.s.daily
        if daily is None or self.s.data is None:
            self.model.set_frame(None)
            self.info.setText(_("Load a file first."))
            self.warn.hide()
            self.save_btn.setEnabled(False)
            return
        params = dl.daily_parameters(daily)
        usable = dl.usable_parameters(daily, params)
        n = len(params)
        self.info.setText(
            ngettext("{n} parameter kept", "{n} parameters kept", n).format(n=n) + " · "
            + _("{plants} plants · {days} days · {rows} rows").format(
                plants=daily["unit"].nunique(), days=daily["date"].nunique(), rows=len(daily))
            + f" · {self.s.data.base_name}_clean.csv")
        warn = []
        if not params:
            warn.append(_("Select at least one parameter."))
        elif not usable:
            warn.append(_("The selected parameters have no numeric value."))
        bad = count_non_numeric(self.s.data.raw, params)
        if bad:
            shown = ", ".join(f"{p} ({k})" for p, k in list(bad.items())[:5])
            warn.append(_("Values that are not numbers were treated as missing (a decimal comma? "
                          "use a dot): {list}.").format(list=shown))
        self.warn.setText("\n".join(warn))
        self.warn.setVisible(bool(warn))
        preview = daily.head(200).copy()
        preview["date"] = [format_date(x, "iso") for x in preview["date"]]
        self.model.set_frame(preview)
        self.save_btn.setEnabled(bool(usable))

    def save_clean(self) -> None:
        if not self.s.has_daily():
            return
        path = csv_save_path(self, self.s.prefs, f"{self.s.data.base_name}_clean")
        if not path:
            return
        try:
            dl.write_csv(self.s.daily, path, sep=self.s.prefs.get("csv_sep"))
        except OSError as e:
            common.error(self, _("The file could not be written: {error}").format(error=e))
            return
        self.window().statusBar().showMessage(_("Saved {path}").format(path=path), 8000)


def csv_save_path(parent, prefs, name: str) -> str:
    from pathlib import Path

    from PySide6.QtWidgets import QFileDialog

    folder = prefs.get("last_dir") or str(Path.home())
    path, _f = QFileDialog.getSaveFileName(parent, _("Save CSV"), str(Path(folder) / f"{name}.csv"),
                                           "CSV (*.csv)")
    if path:
        if not path.lower().endswith(".csv"):
            path += ".csv"
        prefs.set("last_dir", str(Path(path).parent))
    return path
