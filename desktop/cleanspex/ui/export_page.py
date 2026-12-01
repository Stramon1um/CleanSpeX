"""Step 6: the final dataset (selected pots, wide or long) and the export for R and Python."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (QButtonGroup, QFileDialog, QGroupBox, QLabel, QPushButton,
                               QRadioButton, QVBoxLayout, QWidget)

from cleanspex.core import daily as dl
from cleanspex.i18n import _, format_date
from cleanspex.stats import stat_export
from cleanspex.ui import common
from cleanspex.ui.params_page import csv_save_path


class ExportPage(QWidget):
    def __init__(self, session):
        super().__init__()
        self.s = session
        lay = common.page_layout(self, _("Export"), _(
            "The daily mean of every selected plant, for the parameters kept in step 2. Excluded "
            "pots are left out."))
        g = QGroupBox(_("Final dataset"))
        v = QVBoxLayout(g)
        self.wide = QRadioButton(_("Wide: one row per plant and day, a column per parameter"))
        self.long = QRadioButton(_("Long: one row per plant, day and parameter (columns "
                                   "parameter and value)"))
        self.wide.setChecked(True)
        group = QButtonGroup(self)
        group.addButton(self.wide)
        group.addButton(self.long)
        self.wide.toggled.connect(self.refresh)
        v.addWidget(self.wide)
        v.addWidget(self.long)
        self.info = QLabel("")
        self.info.setObjectName("card")
        v.addWidget(self.info)
        self.save_btn = common.primary_button(_("Save final CSV..."))
        self.save_btn.clicked.connect(self.save_final)
        v.addLayout(common.row(self.save_btn))
        lay.addWidget(g)

        g = QGroupBox(_("Statistics in R or Python"))
        v = QVBoxLayout(g)
        v.addWidget(common.hint_label(_(
            "A long CSV (plant, bench position, treatment, genotype, date, day, parameter, value) "
            "with two example scripts written for these data: the mixed model value ~ groups × "
            "day + (1 | plant) in R (lme4, lmerTest, emmeans) and in Python (statsmodels), with the "
            "grouping and the order of the bench map. An edited script is never replaced.")))
        self.stat_btn = QPushButton(_("Export for R and Python..."))
        self.stat_btn.clicked.connect(self.export_stats)
        v.addLayout(common.row(self.stat_btn))
        lay.addWidget(g)
        lay.addWidget(common.hint_label(_("Preview:")))
        self.model = common.DataFrameModel()
        lay.addWidget(common.make_table(self.model), 1)
        for sig in (session.dataChanged, session.dailyChanged, session.selectionChanged,
                    session.groupingChanged):
            sig.connect(self.refresh)
        self.refresh()

    def frame(self):
        return dl.final_dataset(self.s.daily, self.s.selected, long=self.long.isChecked())

    def shown(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        self.setEnabled(self.s.has_data())
        if not self.isVisible():  # the preview of a hidden page is made when it is shown
            return
        ok = self.s.has_daily() and bool(self.s.selected) and bool(dl.daily_parameters(self.s.daily))
        self.save_btn.setEnabled(ok)
        self.stat_btn.setEnabled(ok)
        if not ok:
            self.model.set_frame(None)
            self.info.setText(_("Nothing to export: load a file, keep at least one parameter and "
                                "select at least one pot."))
            return
        df = self.frame()
        self.info.setText(_("{rows} rows · {params} parameters · {pots} pots · {fmt} "
                            "· {name}").format(
            rows=len(df), params=len(dl.daily_parameters(self.s.daily)), pots=len(self.s.selected),
            fmt=_("long") if self.long.isChecked() else _("wide"),
            name=f"{self.s.data.base_name}_final.csv"))
        preview = df.head(200).copy()
        preview["date"] = [format_date(x, "iso") for x in preview["date"]]
        self.model.set_frame(preview)

    def save_final(self) -> None:
        path = csv_save_path(self, self.s.prefs, f"{self.s.data.base_name}_final")
        if not path:
            return
        try:
            dl.write_csv(self.frame(), path, sep=self.s.prefs.get("csv_sep"))
        except OSError as e:
            common.error(self, _("The file could not be written: {error}").format(error=e))
            return
        self.window().statusBar().showMessage(_("Saved {path}").format(path=path), 8000)

    def export_stats(self) -> None:
        s = self.s
        folder = s.prefs.get("last_dir") or str(Path.home())
        path, _f = QFileDialog.getSaveFileName(
            self, _("Export for R and Python"), str(Path(folder) / f"{s.data.base_name}_long.csv"),
            "CSV (*.csv)")
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        s.prefs.set("last_dir", str(Path(path).parent))
        try:
            data = stat_export.long_data(s.grouped, dl.daily_parameters(s.daily), s.selected,
                                         s.group_by, s.order())
            files = stat_export.write(data, path)
        except (OSError, ValueError) as e:
            common.error(self, _("The files could not be written: {error}").format(error=e))
            return
        common.info(self, _("Written:\n{files}").format(files="\n".join(str(f) for f in files)))
