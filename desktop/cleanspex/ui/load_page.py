"""Step 1: load the PlantEye file, the example data or a project."""

from __future__ import annotations

from html import escape
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QFrame, QGridLayout, QLabel, QListWidget, QListWidgetItem,
                               QPushButton, QVBoxLayout, QWidget)

from cleanspex import project as prj
from cleanspex.core.daily import genotype_labels, has_genotypes
from cleanspex.i18n import _, format_date, ngettext
from cleanspex.ui import common


class DropFrame(QFrame):
    """Drop a .csv or .cleanspex file here."""

    dropped = Signal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName("drop")
        self.setAcceptDrops(True)
        self.setMinimumHeight(150)
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title = QLabel(_("Drop the PlantEye .csv file here"))
        title.setObjectName("title")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub = common.hint_label(_("or a CleanSpeX project (.cleanspex)"))
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(title)
        lay.addWidget(sub)

    def _path(self, event) -> str:
        urls = event.mimeData().urls() if event.mimeData().hasUrls() else []
        for u in urls:
            p = u.toLocalFile()
            if p.lower().endswith((".csv", prj.SUFFIX)):
                return p
        return ""

    def _hover(self, on: bool) -> None:
        self.setProperty("hover", "true" if on else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, event):  # noqa: N802
        if self._path(event):
            event.acceptProposedAction()
            self._hover(True)

    def dragLeaveEvent(self, event):  # noqa: N802
        self._hover(False)

    def dropEvent(self, event):  # noqa: N802
        self._hover(False)
        p = self._path(event)
        if p:
            event.acceptProposedAction()
            self.dropped.emit(p)


def stat_box(value: str, label: str) -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 12, 0)
    lay.setSpacing(0)
    v = QLabel(value)
    v.setObjectName("stat")
    lab = QLabel(label)
    lab.setObjectName("statLabel")
    lay.addWidget(v)
    lay.addWidget(lab)
    return w


class LoadPage(QWidget):
    openCsv = Signal(str)
    openProject = Signal(str)
    openExample = Signal()
    browseCsv = Signal()
    browseProject = Signal()

    def __init__(self, session):
        super().__init__()
        self.s = session
        lay = common.page_layout(self, _("Load"), _(
            "A .csv file exported from the PlantEye / Phenospex software, one row per scan, with "
            "the columns unit (a:x:y), timestamp and treatment. Your data never leave this computer."))
        self.drop = DropFrame()
        self.drop.dropped.connect(self._dropped)
        lay.addWidget(self.drop)
        b_csv = common.primary_button(_("Open PlantEye file..."))
        b_csv.clicked.connect(self.browseCsv)
        b_prj = QPushButton(_("Open project..."))
        b_prj.clicked.connect(self.browseProject)
        b_ex = QPushButton(_("Try the example data"))
        b_ex.clicked.connect(self.openExample)
        lay.addLayout(common.row(b_csv, b_prj, b_ex))
        self.summary = QWidget()
        self.summary_lay = QVBoxLayout(self.summary)
        self.summary_lay.setContentsMargins(0, 6, 0, 0)
        lay.addWidget(self.summary)
        self.recent_title = QLabel(_("Recent projects"))
        self.recent_title.setObjectName("sectionNote")
        self.recent = QListWidget()
        self.recent.setMaximumHeight(170)
        self.recent.itemActivated.connect(lambda it: self.openProject.emit(it.data(Qt.ItemDataRole.UserRole)))
        lay.addWidget(self.recent_title)
        lay.addWidget(self.recent)
        lay.addStretch(1)
        session.dataChanged.connect(self.refresh)
        session.prefs.changed.connect(lambda k: k == "recent" and self.refresh_recent())
        self.refresh()

    def _dropped(self, path: str) -> None:
        (self.openProject if path.lower().endswith(prj.SUFFIX) else self.openCsv).emit(path)

    def refresh_recent(self) -> None:
        self.recent.clear()
        items = [p for p in self.s.prefs.recent() if Path(p).exists()]
        for p in items:
            it = QListWidgetItem(f"{Path(p).name}    {common.short_path(Path(p).parent)}")
            it.setData(Qt.ItemDataRole.UserRole, p)
            it.setToolTip(p)
            self.recent.addItem(it)
        self.recent.setVisible(bool(items))
        self.recent_title.setVisible(bool(items))

    def refresh(self) -> None:
        self.refresh_recent()
        while self.summary_lay.count():
            item = self.summary_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        d = self.s.data
        if d is None:
            return
        raw = d.raw
        name = QLabel(f"<b>{escape(d.name)}</b>" + (f" &nbsp;—&nbsp; {escape(self.s.title_name)}"
                                                     if self.s.project_path else ""))
        name.setObjectName("card")
        self.summary_lay.addWidget(name)
        if self.s.is_example:
            self.summary_lay.addWidget(common.hint_label(_("Synthetic example data, not real "
                                                           "measurements.")))
        grid = QGridLayout()
        dates = d.dates
        stats = [(f"{len(raw)}", _("scans")), (f"{raw['unit'].nunique()}", _("plants (pots)")),
                 (f"{raw['treatment'].nunique()}", _("treatments")),
                 (f"{genotype_labels(raw).nunique() if has_genotypes(raw) else 1}", _("genotypes")),
                 (f"{len(dates)}", _("scan days")),
                 (f"{len(d.main)} + {len(d.dist)}", _("parameters (main + distribution)"))]
        for i, (v, label) in enumerate(stats):
            grid.addWidget(stat_box(v, label), 0, i)
        grid.setColumnStretch(len(stats), 1)
        box = QWidget()
        box.setLayout(grid)
        self.summary_lay.addWidget(box)
        if dates:
            self.summary_lay.addWidget(common.hint_label(
                _("From {first} to {last}.").format(first=format_date(dates[0], "long"),
                                                    last=format_date(dates[-1], "long"))))
        for text in self._warnings():
            w = QLabel(text)
            w.setObjectName("warnCard")
            w.setWordWrap(True)
            self.summary_lay.addWidget(w)

    def _warnings(self) -> list[str]:
        d = self.s.data
        out = []
        if d.bad_dates:
            out.append(ngettext("{n} row without a readable date was left out.",
                                "{n} rows without a readable date were left out.",
                                d.bad_dates).format(n=d.bad_dates))
        if d.ambiguous_dates:
            out.append(_("The dates can be read both as DD/MM/YYYY and as MM/DD/YYYY: they were "
                         "read as DD/MM/YYYY. Check the days in the charts."))
        if d.latin1:
            out.append(_("The file is not UTF-8: some lines were read as Latin-1. Check accented "
                         "names."))
        if d.multi_sensor():
            out.append(_("Some pots were read by more than one sensor head on the same day: "
                         "their readings are averaged with the other scans of the day."))
        return out
