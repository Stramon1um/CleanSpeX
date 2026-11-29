"""Main window: sidebar with the steps, menus, project files."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (QButtonGroup, QFileDialog, QHBoxLayout, QLabel, QMainWindow,
                               QMessageBox, QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from cleanspex import APP_NAME, AUTHOR, DOI, REPOSITORY, WEBSITE, __version__
from cleanspex import project as prj
from cleanspex.core.planteye import PlantEyeError
from cleanspex.i18n import _
from cleanspex.ui import common
from cleanspex.ui.bench_page import BenchPage
from cleanspex.ui.charts_page import ChartsPage
from cleanspex.ui.export_page import ExportPage
from cleanspex.ui.load_page import LoadPage
from cleanspex.ui.params_page import ParamsPage
from cleanspex.ui.report_page import ReportPage
from cleanspex.ui.session import Session
from cleanspex.ui.settings_page import SettingsPage
from cleanspex.ui.style import apply_prefs_style

(PAGE_LOAD, PAGE_PARAMS, PAGE_BENCH, PAGE_CHARTS, PAGE_REPORT, PAGE_EXPORT, PAGE_SETTINGS) = range(7)
STYLE_KEYS = ("theme", "accent", "font_size")


def about_text() -> str:
    return _(
        "<p>Cleaning, exploration, statistics and reports for PlantEye F600 (Phenospex) spectral "
        "phenotyping data, entirely on this computer.</p>"
        "<p><b>Author:</b> {author}</p>"
        "<p><b>Methods:</b> daily mean per plant (scans of the same pot and day are technical "
        "replicates); robust z-score of Iglewicz and Hoaglin for the possible outliers; one-way "
        "ANOVA with Tukey HSD, Kruskal-Wallis with Mann-Whitney tests adjusted by Holm (1979); "
        "compact letter display after Piepho (2004); two-way ANOVA with type II sums of squares "
        "and Scheirer-Ray-Hare; linear mixed model with a random intercept per plant "
        "(profiled likelihood, as lme4), likelihood-ratio tests of type II; area under the curve "
        "and growth rates "
        "per plant; principal components of the correlation matrix with a biplot after Gabriel "
        "(1971).</p>"
        "<p><b>Built with:</b> Python, Qt for Python (PySide6), NumPy, SciPy, pandas, patsy, "
        "Matplotlib and python-docx. Statistics, charts and report follow "
        "Root2Data.</p>"
        "<p><b>Colour palettes:</b> NPG (after the ggsci package) and Okabe &amp; Ito (2008), "
        "readable with colour-vision deficiency.</p>"
        "<p><b>How to cite:</b> Maver, M. (2026). CleanSpeX. Zenodo. "
        "<a href='https://doi.org/{doi}'>doi:{doi}</a></p>").format(author=AUTHOR, doi=DOI)


class MainWindow(QMainWindow):
    def __init__(self, prefs):
        super().__init__()
        self.prefs = prefs
        self.session = Session(prefs)
        self.resize(1400, 900)
        self.setMinimumSize(1080, 680)

        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.setCentralWidget(central)
        side = QWidget()
        side.setObjectName("sidebar")
        side.setFixedWidth(214)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)
        brand = QLabel(APP_NAME)
        brand.setObjectName("brand")
        sub = QLabel(_("PlantEye data, from scans\nto statistics"))
        sub.setObjectName("brandSub")
        sl.addWidget(brand)
        sl.addWidget(sub)

        s = self.session
        self.load_page = LoadPage(s)
        self.params_page = ParamsPage(s)
        self.bench_page = BenchPage(s)
        self.charts_page = ChartsPage(s)
        self.report_page = ReportPage(s, self.charts_page, self.bench_page)
        self.export_page = ExportPage(s)
        self.settings_page = SettingsPage(prefs)
        self.pages = [(_("Load"), self.load_page), (_("Parameters"), self.params_page),
                      (_("Bench map"), self.bench_page), (_("Charts && statistics"), self.charts_page),
                      (_("Report"), self.report_page), (_("Export"), self.export_page),
                      (_("Settings"), self.settings_page)]
        self.stack = QStackedWidget()
        self.nav = QButtonGroup(self)
        self.nav.setExclusive(True)
        for i, (name, page) in enumerate(self.pages):
            workflow = i != PAGE_SETTINGS
            b = QPushButton(f"{i + 1}   {name}" if workflow else name)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.toggled.connect(lambda on, k=i: on and self.show_page(k))
            self.nav.addButton(b, i)
            if not workflow:
                sl.addStretch(1)
                self.side_info = QLabel("")
                self.side_info.setObjectName("sideInfo")
                self.side_info.setWordWrap(True)
                sl.addWidget(self.side_info)
            sl.addWidget(b)
            self.stack.addWidget(page)
        version = QLabel(_("version {v}").format(v=__version__))
        version.setObjectName("sideInfo")
        sl.addWidget(version)
        root.addWidget(side)
        root.addWidget(self.stack, 1)

        lp = self.load_page
        lp.browseCsv.connect(self.open_csv_dialog)
        lp.browseProject.connect(self.open_project_dialog)
        lp.openCsv.connect(self.open_csv)
        lp.openProject.connect(self.open_project)
        lp.openExample.connect(self.open_example)
        self._build_menus()
        s.dataChanged.connect(self._update)
        s.modifiedChanged.connect(lambda _m: self._update())
        s.selectionChanged.connect(self._update)
        prefs.changed.connect(self._pref_changed)
        self._update()
        self.show_page(PAGE_LOAD)

    # ------------------------------------------------------------------ menus
    def _action(self, menu, text: str, slot, shortcut=None) -> QAction:
        a = QAction(text, self)
        if shortcut is not None:
            a.setShortcut(QKeySequence(shortcut))
        a.triggered.connect(slot)
        menu.addAction(a)
        return a

    def _build_menus(self) -> None:
        bar = self.menuBar()
        m = bar.addMenu(_("File"))
        self._action(m, _("Open PlantEye File..."), self.open_csv_dialog, QKeySequence.StandardKey.Open)
        self._action(m, _("Open Project..."), self.open_project_dialog, "Ctrl+Shift+O")
        self.recent_menu = m.addMenu(_("Open Recent Project"))
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        self._action(m, _("Open Example Data"), self.open_example)
        m.addSeparator()
        self.save_act = self._action(m, _("Save Project"), self.save_project, QKeySequence.StandardKey.Save)
        self.save_as_act = self._action(m, _("Save Project As..."), self.save_project_as,
                                        QKeySequence.StandardKey.SaveAs)
        self.close_act = self._action(m, _("Close"), self.close_data, QKeySequence.StandardKey.Close)
        m.addSeparator()
        prefs = self._action(m, _("Settings..."), lambda: self.show_page(PAGE_SETTINGS),
                             QKeySequence.StandardKey.Preferences)
        prefs.setMenuRole(QAction.MenuRole.PreferencesRole)
        quit_act = self._action(m, _("Quit"), self.close, QKeySequence.StandardKey.Quit)
        quit_act.setMenuRole(QAction.MenuRole.QuitRole)

        m = bar.addMenu(_("Edit"))
        self.undo_act = self._action(m, _("Undo Pot Exclusion"), self.session.undo,
                                     QKeySequence.StandardKey.Undo)
        self.redo_act = self._action(m, _("Redo Pot Exclusion"), self.session.redo,
                                     QKeySequence.StandardKey.Redo)
        self._action(m, _("Include All Pots"), self.session.include_all)

        m = bar.addMenu(_("View"))
        for i, (name, _p) in enumerate(self.pages[:PAGE_SETTINGS]):
            self._action(m, name.replace("&&", "&"), lambda _c=False, k=i: self.show_page(k),
                         f"Ctrl+{i + 1}")

        m = bar.addMenu(_("Help"))
        self._action(m, _("CleanSpeX User Manual"), self.show_manual, QKeySequence.StandardKey.HelpContents)
        self._action(m, _("CleanSpeX Website"), lambda: QDesktopServices.openUrl(QUrl(WEBSITE)))
        self._action(m, _("Source Code and Issues"), lambda: QDesktopServices.openUrl(QUrl(REPOSITORY)))
        about = self._action(m, _("About CleanSpeX"), self.about)
        about.setMenuRole(QAction.MenuRole.AboutRole)

    def _fill_recent(self) -> None:
        self.recent_menu.clear()
        items = self.prefs.recent()
        for p in items:
            a = self.recent_menu.addAction(Path(p).name)
            a.setToolTip(p)
            a.triggered.connect(lambda _c=False, path=p: self.open_project(path))
        if not items:
            a = self.recent_menu.addAction(_("No recent project"))
            a.setEnabled(False)

    # ------------------------------------------------------------------ pages
    def show_page(self, k: int) -> None:
        self.stack.setCurrentIndex(k)
        b = self.nav.button(k)
        if not b.isChecked():
            b.setChecked(True)
        page = self.pages[k][1]
        if hasattr(page, "shown"):
            page.shown()

    def _update(self) -> None:
        s = self.session
        has = s.has_data()
        self.setWindowTitle(f"{APP_NAME} — {s.title_name}[*]" if has else APP_NAME)
        self.setWindowModified(s.modified)
        for k in (PAGE_PARAMS, PAGE_BENCH, PAGE_CHARTS, PAGE_REPORT, PAGE_EXPORT):
            self.nav.button(k).setEnabled(has)
        for a in (self.save_act, self.save_as_act, self.close_act):
            a.setEnabled(has)
        self.undo_act.setEnabled(s.can_undo())
        self.redo_act.setEnabled(s.can_redo())
        if has:
            excl = len(s.excluded)
            self.side_info.setText(f"{s.title_name}{' •' if s.modified else ''}\n"
                                   + _("{n} pots, {e} excluded").format(n=len(s.data.units), e=excl))
        else:
            self.side_info.setText(_("No file loaded"))

    def _pref_changed(self, key: str) -> None:
        if key in STYLE_KEYS:
            from PySide6.QtWidgets import QApplication

            apply_prefs_style(QApplication.instance(), self.prefs)
            self.bench_page.canvas.redraw()

    # ------------------------------------------------------------------ files
    def _keep_changes(self) -> bool:
        """True when it is fine to replace the current experiment (saved, or the user agrees)."""
        s = self.session
        if not (s.has_data() and s.modified):
            return True
        box = QMessageBox(QMessageBox.Icon.Question, APP_NAME,
                          _("Save the changes to {name}?").format(name=s.title_name),
                          QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
                          | QMessageBox.StandardButton.Cancel, self)
        box.setInformativeText(_("Excluded pots, grouping and the other choices are saved in a "
                                 "project file."))
        answer = box.exec()
        if answer == QMessageBox.StandardButton.Save:
            return self.save_project()
        return answer == QMessageBox.StandardButton.Discard

    def _folder(self) -> str:
        return self.prefs.get("last_dir") or str(Path.home())

    def open_csv_dialog(self) -> None:
        path, _f = QFileDialog.getOpenFileName(self, _("Open PlantEye file"), self._folder(),
                                               _("PlantEye CSV (*.csv);;All files (*)"))
        if path:
            self.open_csv(path)

    def open_csv(self, path: str) -> None:
        if not self._keep_changes():
            return
        try:
            self.session.load_csv(path)
        except (PlantEyeError, OSError, ValueError) as e:
            common.error(self, _("The file cannot be used.\n\n{error}").format(error=e))
            return
        self.prefs.set("last_dir", str(Path(path).parent))
        self.statusBar().showMessage(_("Loaded {name}").format(name=Path(path).name), 8000)
        self.show_page(PAGE_LOAD)

    def open_example(self) -> None:
        if not self._keep_changes():
            return
        self.session.load_example()
        self.show_page(PAGE_LOAD)

    def open_project_dialog(self) -> None:
        path, _f = QFileDialog.getOpenFileName(self, _("Open project"), self._folder(),
                                               _("CleanSpeX project (*{suffix})").format(suffix=prj.SUFFIX))
        if path:
            self.open_project(path)

    def open_project(self, path: str) -> None:
        if not self._keep_changes():
            return
        try:
            self.session.open_project(path)
        except (prj.ProjectError, PlantEyeError, OSError) as e:
            common.error(self, _("The project cannot be opened.\n\n{error}").format(error=e))
            if not Path(path).exists():
                self.prefs.remove_recent(path)
            return
        self.prefs.add_recent(str(path))
        self.prefs.set("last_dir", str(Path(path).parent))
        self._update()
        self.show_page(PAGE_BENCH)

    def save_project(self) -> bool:
        s = self.session
        if not s.has_data():
            return False
        if not s.project_path:
            return self.save_project_as()
        return self._write_project(s.project_path)

    def save_project_as(self) -> bool:
        s = self.session
        if not s.has_data():
            return False
        default = Path(s.project_path).name if s.project_path else f"{s.data.base_name}{prj.SUFFIX}"
        path, _f = QFileDialog.getSaveFileName(self, _("Save project"), str(Path(self._folder()) / default),
                                               _("CleanSpeX project (*{suffix})").format(suffix=prj.SUFFIX))
        if not path:
            return False
        if not path.endswith(prj.SUFFIX):
            path += prj.SUFFIX
        return self._write_project(path)

    def _write_project(self, path: str) -> bool:
        try:
            self.session.save_project(path)
        except OSError as e:
            common.error(self, _("The project could not be saved: {error}").format(error=e))
            return False
        self.prefs.add_recent(path)
        self.prefs.set("last_dir", str(Path(path).parent))
        self._update()
        self.statusBar().showMessage(_("Saved {path}").format(path=path), 8000)
        return True

    def close_data(self) -> None:
        if self._keep_changes():
            self.session.close()
            self.show_page(PAGE_LOAD)

    def closeEvent(self, event):  # noqa: N802
        if self._keep_changes():
            event.accept()
        else:
            event.ignore()

    # ------------------------------------------------------------------ help
    def show_manual(self) -> None:
        from cleanspex.ui.manual import ManualWindow

        if getattr(self, "_manual", None) is None:
            self._manual = ManualWindow(parent=self)
        self._manual.show()
        self._manual.raise_()

    def about(self) -> None:
        box = QMessageBox(self)
        box.setWindowTitle(_("About {app}").format(app=APP_NAME))
        box.setText(f"<b>{APP_NAME} {__version__}</b>")
        box.setInformativeText(about_text())
        box.exec()
