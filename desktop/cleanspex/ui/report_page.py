"""Step 5: the report. Charts with their captions and the tables of the statistics."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit,
                               QPushButton, QScrollArea, QSplitter, QVBoxLayout, QWidget)

from cleanspex import report
from cleanspex.i18n import _, ngettext
from cleanspex.ui import canvas as cv
from cleanspex.ui import common

FIGURE_KEYS = list(report.FIGURE_KINDS)
TABLE_KEYS = list(report.TABLE_KINDS)


class ReportPage(QWidget):
    def __init__(self, session, charts_page, bench_page):
        super().__init__()
        self.s = session
        self.charts = charts_page
        self.bench = bench_page
        self.prefs = session.prefs
        self._loading = False
        self._spec: report.ReportSpec | None = None
        self._pages: list = []
        self._page = 0
        self.captions: dict[str, str] = {}
        lay = common.page_layout(self, _("Report"), _(
            "The last step: charts with their captions and the tables of the statistics in one "
            "file. Parameters, days, tests and style are those of the Charts & statistics page; "
            "the bench map is the one on screen in step 3."))
        split = QSplitter()
        lay.addWidget(split, 1)
        panel = QWidget()
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(0, 0, 6, 0)

        g = QGroupBox(_("Content"))
        f = QFormLayout(g)
        self.title = QLineEdit()
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText(_("Aim of the trial, growth conditions, remarks..."))
        self.notes.setMaximumHeight(90)
        f.addRow(_("Title"), self.title)
        f.addRow(_("Notes"), self.notes)
        pl.addWidget(g)

        g = QGroupBox(_("Charts"))
        v = QVBoxLayout(g)
        self.fig_boxes = {}
        for key in FIGURE_KEYS:
            b = QCheckBox(_(report.FIGURE_KINDS[key]))
            b.setChecked(key in ("map", "time", "day"))
            v.addWidget(b)
            self.fig_boxes[key] = b
        v.addWidget(common.hint_label(_("Time course and chosen day: one chart per parameter "
                                        "ticked in Charts & statistics.")))
        pl.addWidget(g)

        g = QGroupBox(_("Tables of the statistics"))
        v = QVBoxLayout(g)
        self.table_boxes = {}
        for key in TABLE_KEYS:
            b = QCheckBox(_(report.TABLE_KINDS[key]))
            b.setChecked(key in ("excluded", "day", "mixed"))
            v.addWidget(b)
            self.table_boxes[key] = b
        pl.addWidget(g)

        g = QGroupBox(_("Captions"))
        v = QVBoxLayout(g)
        self.cap_list = QListWidget()
        self.cap_list.setMaximumHeight(140)
        self.cap_list.currentRowChanged.connect(self._caption_selected)
        self.cap_text = QPlainTextEdit()
        self.cap_text.setMaximumHeight(130)
        self.cap_text.textChanged.connect(self._caption_typed)
        auto = QPushButton(_("Automatic caption"))
        auto.clicked.connect(self._auto_caption)
        v.addWidget(self.cap_list)
        v.addWidget(self.cap_text)
        v.addLayout(common.row(auto))
        pl.addWidget(g)

        g = QGroupBox(_("Layout"))
        f = QFormLayout(g)
        self.per_page = QComboBox()
        self.per_page.addItem(_("1 chart per page"), 1)
        self.per_page.addItem(_("2 charts per page"), 2)
        self.fmt = QComboBox()
        for key in report.FORMATS:
            label = {"pdf": _("PDF (ready to print)"), "docx": _("Word (.docx, editable text)"),
                     "html": _("HTML (one file, opens in a browser)")}[key]
            self.fmt.addItem(label, key)
        self.open_after = QCheckBox(_("Open the report when it is saved"))
        f.addRow(_("Charts"), self.per_page)
        f.addRow(_("Format"), self.fmt)
        f.addRow(self.open_after)
        pl.addWidget(g)
        self.summary = common.hint_label("")
        pl.addWidget(self.summary)
        self.save_btn = common.primary_button(_("Save report..."))
        self.save_btn.clicked.connect(self.save)
        pl.addLayout(common.row(self.save_btn))
        pl.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(panel)
        scroll.setMinimumWidth(380)
        split.addWidget(scroll)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(6, 0, 0, 0)
        self.canvas = cv.PageView(report.PAGE_CM)
        self.canvas.draw_fn = self._draw_page
        rl.addWidget(self.canvas, 1)
        prev = QPushButton(_("Previous"))
        prev.clicked.connect(lambda: self._go(self._page - 1))
        nxt = QPushButton(_("Next"))
        nxt.clicked.connect(lambda: self._go(self._page + 1))
        self.page_label = QLabel("")
        rl.addLayout(common.row(1, prev, self.page_label, nxt, 1, stretch=False))
        split.addWidget(right)
        split.setSizes([380, 820])
        common.guard_wheel(panel)

        p = self.prefs
        self.per_page.setCurrentIndex(max(0, self.per_page.findData(p.get("report_per_page"))))
        self.fmt.setCurrentIndex(max(0, self.fmt.findData(p.get("report_format"))))
        self.open_after.setChecked(p.get("report_open"))
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(400)
        self._timer.timeout.connect(self.rebuild)
        for w in list(self.fig_boxes.values()) + list(self.table_boxes.values()) + [self.open_after]:
            w.toggled.connect(self._changed)
        for w in (self.per_page, self.fmt):
            w.currentIndexChanged.connect(self._changed)
        self.title.textChanged.connect(self._changed)
        self.notes.textChanged.connect(self._changed)
        for sig in (session.dataChanged, session.dailyChanged, session.selectionChanged,
                    session.groupingChanged):
            sig.connect(self._changed)
        session.dataChanged.connect(self._new_data)
        session.stateLoaded.connect(self.restore)
        charts_page.mixedFailed.connect(self._mixed_failed)

    # ------------------------------------------------------------------ state
    def _new_data(self) -> None:
        self.captions = {}
        self._loading = True
        self.title.setText(self._default_title())
        self.notes.setPlainText("")
        self._loading = False

    def _default_title(self) -> str:
        if not self.s.has_data():
            return ""
        return _("PlantEye trial: {name}").format(name=self.s.data.base_name)

    def state(self) -> dict:
        return {"title": self.title.text(), "notes": self.notes.toPlainText(),
                "figures": [k for k, b in self.fig_boxes.items() if b.isChecked()],
                "tables": [k for k, b in self.table_boxes.items() if b.isChecked()],
                "per_page": self.per_page.currentData(), "format": self.fmt.currentData(),
                "captions": dict(self.captions)}

    def restore(self) -> None:
        st = self.s.page_state("report")
        if not st:
            return
        self._loading = True
        self.title.setText(st.get("title", self._default_title()))
        self.notes.setPlainText(st.get("notes", ""))
        for k, b in self.fig_boxes.items():
            b.setChecked(k in st.get("figures", []))
        for k, b in self.table_boxes.items():
            b.setChecked(k in st.get("tables", []))
        for combo, key in ((self.per_page, "per_page"), (self.fmt, "format")):
            i = combo.findData(st.get(key))
            if i >= 0:
                combo.setCurrentIndex(i)
        self.captions = {str(k): str(v) for k, v in dict(st.get("captions", {})).items()}
        self._loading = False

    def _changed(self, *_a) -> None:
        if self._loading:
            return
        if self.s.has_data():
            self.s.set_page_state("report", self.state())
        self.prefs.set("report_per_page", self.per_page.currentData())
        self.prefs.set("report_format", self.fmt.currentData())
        self.prefs.set("report_open", self.open_after.isChecked())
        if self.isVisible():
            self._timer.start()

    def shown(self) -> None:
        if not self.title.text() and self.s.has_data():
            self._loading = True
            self.title.setText(self._default_title())
            self._loading = False
        self.rebuild()

    # ------------------------------------------------------------------ spec
    def spec(self) -> report.ReportSpec | None:
        a = self.charts.analysis()
        if a is None:
            return None
        map_spec = self.bench.spec(dark=False)
        return report.ReportSpec(
            self.title.text().strip() or self._default_title(), a, self.notes.toPlainText(),
            int(self.per_page.currentData() or 2),
            include={k: b.isChecked() for k, b in self.fig_boxes.items()},
            tables={k: b.isChecked() for k, b in self.table_boxes.items()},
            captions=dict(self.captions), map_spec=map_spec)

    def rebuild(self) -> None:
        self._spec = self.spec()
        spec = self._spec
        self.save_btn.setEnabled(spec is not None and not spec.is_empty())
        if spec is None:
            self._pages = []
            self.summary.setText(_("Load a file and select at least one pot."))
            self.cap_list.clear()
            self.canvas.redraw()
            return
        fitting = self.table_boxes["mixed"].isChecked() and any(
            not spec.a.mixed_ready(p) for p in spec.a.s.params)
        if fitting:  # the pages are laid out again when the fit is done
            self.charts.fit_mixed(done=self.rebuild)
        try:
            self._pages = report.pages(spec)
        except Exception as e:  # shown, not fatal
            self._pages = []
            self.summary.setText(_("The report cannot be laid out: {error}").format(error=e))
            return
        self._fill_captions()
        figs = spec.figures()
        edited = sum(1 for f in figs if (self.captions.get(f.id) or "").strip())
        text = ngettext("{n} chart", "{n} charts", len(figs)).format(n=len(figs))
        text += ", " + ngettext("{n} table", "{n} tables", len(spec.table_list())).format(
            n=len(spec.table_list()))
        text += ", " + ngettext("{n} page", "{n} pages", len(self._pages)).format(n=len(self._pages))
        if edited:
            text += "; " + ngettext("{n} caption edited", "{n} captions edited", edited).format(n=edited)
        text += "."
        if fitting:
            text += " " + _("Fitting the mixed model...")
        self.summary.setText(text)
        self._go(min(self._page, len(self._pages) - 1))

    def _mixed_failed(self, message: str) -> None:
        if self.table_boxes["mixed"].isChecked():
            self.summary.setText(_("The mixed model could not be fitted ({error}). Untick its "
                                   "table to save the report without it.").format(error=message))

    def _draw_page(self, fig) -> None:
        if not self._spec or not self._pages:
            fig.clear()
            return
        report.draw_page(fig, self._spec, self._page, self._pages)

    def _go(self, k: int) -> None:
        n = len(self._pages)
        self._page = max(0, min(k, n - 1)) if n else 0
        self.page_label.setText(_("page {k} of {n}").format(k=self._page + 1, n=max(n, 1)))
        self.canvas.redraw()

    # ------------------------------------------------------------------ captions
    def _fill_captions(self) -> None:
        self._loading = True
        current = self.cap_list.currentItem().data(256) if self.cap_list.currentItem() else None
        self.cap_list.clear()
        for k, f in enumerate(self._spec.figures()):
            mark = _(" (edited)") if (self.captions.get(f.id) or "").strip() else ""
            it = QListWidgetItem(_("Figure {k}. {label}").format(k=k + 1, label=f.label()) + mark)
            it.setData(256, f.id)
            self.cap_list.addItem(it)
            if f.id == current:
                self.cap_list.setCurrentItem(it)
        self._loading = False
        if self.cap_list.currentRow() < 0 and self.cap_list.count():
            self.cap_list.setCurrentRow(0)
        else:
            self._caption_selected(self.cap_list.currentRow())

    def _caption_selected(self, row: int) -> None:
        if self._loading or self._spec is None or row < 0:
            return
        f = self._spec.figures()[row]
        self._loading = True
        self.cap_text.setPlainText(report.caption(self._spec, f))
        self._loading = False
        page = report.page_of(self._spec, row)
        if page != self._page:
            self._go(page)

    def _caption_typed(self) -> None:
        if self._loading or self._spec is None:
            return
        it = self.cap_list.currentItem()
        if it is None:
            return
        fid = it.data(256)
        text = self.cap_text.toPlainText()
        auto = report.auto_caption(self._spec, fid)
        if text.strip() and text.strip() != auto.strip():
            self.captions[fid] = text
        else:
            self.captions.pop(fid, None)
        self.s.set_page_state("report", self.state())
        self._timer.start()

    def _auto_caption(self) -> None:
        it = self.cap_list.currentItem()
        if it is None:
            return
        self.captions.pop(it.data(256), None)
        self.s.set_page_state("report", self.state())
        self.rebuild()

    # ------------------------------------------------------------------ save
    def save(self) -> None:
        spec = self.spec()
        if spec is None or spec.is_empty():
            return
        if self.table_boxes["mixed"].isChecked() and any(
                not spec.a.mixed_ready(p) for p in spec.a.s.params):
            self.summary.setText(_("Fitting the mixed model... the report is saved when it is ready."))
            self.charts.fit_mixed(done=self.save)
            return
        ext = self.fmt.currentData()
        folder = self.prefs.get("last_dir") or str(Path.home())
        default = Path(folder) / f"{self.s.data.base_name}_report.{ext}"
        path, _f = QFileDialog.getSaveFileName(self, _("Save report"), str(default),
                                               f"{report.FORMATS[ext]} (*.{ext})")
        if not path:
            return
        if not path.lower().endswith(f".{ext}"):
            path += f".{ext}"
        self.prefs.set("last_dir", str(Path(path).parent))
        self.window().statusBar().showMessage(_("Writing the report..."))
        try:
            report.write(spec, path)
        except Exception as e:
            common.error(self, _("The report could not be written: {error}").format(error=e))
            return
        finally:
            self.window().statusBar().clearMessage()
        self.window().statusBar().showMessage(_("Saved {path}").format(path=path), 8000)
        if self.open_after.isChecked():
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
