"""Small widgets and helpers shared by the pages."""

from __future__ import annotations

import traceback

import numpy as np
import pandas as pd
from PySide6.QtCore import (QAbstractTableModel, QEvent, QModelIndex, QObject, QRunnable, Qt,
                            Signal)
from PySide6.QtWidgets import (QAbstractSpinBox, QComboBox, QHBoxLayout, QLabel, QMessageBox,
                               QPushButton, QSlider, QTableView, QVBoxLayout, QWidget)

from cleanspex import APP_NAME


def title_label(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("title")
    return lab


def hint_label(text: str = "") -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("hint")
    lab.setWordWrap(True)
    return lab


def primary_button(text: str) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("primary")
    return b


def page_layout(page: QWidget, title: str, subtitle: str = "") -> QVBoxLayout:
    page.setObjectName("page")
    lay = QVBoxLayout(page)
    lay.setContentsMargins(18, 14, 18, 12)
    lay.setSpacing(8)
    lay.addWidget(title_label(title))
    if subtitle:
        lay.addWidget(hint_label(subtitle))
    return lay


def row(*widgets, stretch: bool = True) -> QHBoxLayout:
    lay = QHBoxLayout()
    lay.setSpacing(6)
    for w in widgets:
        if isinstance(w, int):
            lay.addStretch(w)
        elif isinstance(w, QWidget):
            lay.addWidget(w)
        else:
            lay.addLayout(w)
    if stretch:
        lay.addStretch(1)
    return lay


def error(parent, message: str, title: str = APP_NAME) -> None:
    QMessageBox.warning(parent, title, message)


def info(parent, message: str, title: str = APP_NAME) -> None:
    QMessageBox.information(parent, title, message)


def confirm(parent, message: str, title: str = APP_NAME) -> bool:
    return QMessageBox.question(parent, title, message) == QMessageBox.StandardButton.Yes


def short_path(path) -> str:
    """A path with the home folder written as ~."""
    from pathlib import Path

    try:
        return "~/" + Path(path).relative_to(Path.home()).as_posix()
    except ValueError:
        return str(path)


def format_value(v) -> str:
    if v is None or v is pd.NA:
        return ""
    if isinstance(v, (float, np.floating)):
        if np.isnan(v):
            return ""
        if float(v).is_integer() and abs(v) < 1e12:
            return str(int(v))
        return f"{v:.5g}"
    return str(v)


class DataFrameModel(QAbstractTableModel):
    """Read-only table model over a pandas DataFrame."""

    def __init__(self, df: pd.DataFrame | None = None, parent=None):
        super().__init__(parent)
        self._df = df if df is not None else pd.DataFrame()

    def set_frame(self, df: pd.DataFrame | None) -> None:
        self.beginResetModel()
        self._df = df if df is not None else pd.DataFrame()
        self.endResetModel()

    def frame(self) -> pd.DataFrame:
        return self._df

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._df)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._df.columns)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            return format_value(self._df.iat[index.row(), index.column()])
        if role == Qt.ItemDataRole.TextAlignmentRole:
            v = self._df.iat[index.row(), index.column()]
            if isinstance(v, (int, float, np.integer, np.floating)) and not isinstance(v, bool):
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return str(self._df.columns[section]) if section < len(self._df.columns) else None
        if section < len(self._df):
            # the row number of the table (from 1), the same in a preview of its first rows
            label = self._df.index[section]
            if isinstance(label, (int, np.integer)) and not isinstance(label, bool):
                return str(int(label) + 1)
        return str(section + 1)


def make_table(model: QAbstractTableModel | None = None) -> QTableView:
    view = QTableView()
    view.setAlternatingRowColors(True)
    view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
    view.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
    view.verticalHeader().setDefaultSectionSize(24)
    view.horizontalHeader().setStretchLastSection(True)
    view.horizontalHeader().setResizeContentsPrecision(60)  # look at 60 rows, not all
    if model is not None:
        view.setModel(model)
        model.modelReset.connect(lambda v=view: fit_columns(v))
    return view


class _WheelGuard(QObject):
    """Keeps the mouse wheel for scrolling the panel.

    A combo box, spin box or slider under the pointer would otherwise take the
    wheel and change its value while the user only wants to scroll.
    """

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Wheel and not obj.hasFocus():
            event.ignore()  # goes on to the scroll area
            return True
        return False


_wheel_guard = _WheelGuard()


def guard_wheel(root: QWidget) -> None:
    """Combo boxes, spin boxes and sliders inside ``root`` react to the wheel only once clicked.

    Combo boxes also stop asking for the width of their longest item, so a side panel keeps
    the width it is given (the list still shows the whole text).
    """
    for kind in (QComboBox, QAbstractSpinBox, QSlider):
        for w in root.findChildren(kind):
            w.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            w.installEventFilter(_wheel_guard)
    for w in root.findChildren(QComboBox):
        w.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        w.setMinimumContentsLength(8)


def fit_columns(view: QTableView, widest: int = 380) -> None:
    """Size columns to their content, capped so one long text cannot hide the rest.

    The last column keeps stretching to the edge of the table.
    """
    view.resizeColumnsToContents()
    header = view.horizontalHeader()
    for i in range(header.count() - 1):
        if header.sectionSize(i) > widest:
            header.resizeSection(i, widest)
    # sizing the columns gave the last one a fixed width: let it reach the edge again
    # (otherwise a table filled while its tab opens keeps an empty band on the right)
    header.setStretchLastSection(False)
    header.setStretchLastSection(True)


class WorkerSignals(QObject):
    done = Signal(object)  # result
    failed = Signal(str)  # message


class Worker(QRunnable):
    """Run ``fn(*args)`` in the thread pool and report back through signals.

    Connect the signals to methods of a QObject (not lambdas) so they are
    delivered in the GUI thread, and keep a reference to the worker until it
    reports: the signals object dies with it.
    """

    def __init__(self, fn, *args):
        super().__init__()
        self.fn = fn
        self.args = args
        self.signals = WorkerSignals()
        self.finished = False
        self.setAutoDelete(False)  # owned by Python

    def run(self):
        try:
            self._run()
        finally:
            self.finished = True

    def _run(self):
        # ``finished`` is set before the signals: the slot runs in the GUI thread, maybe
        # before this thread goes on, and must not find the worker still running
        try:
            result = self.fn(*self.args)
        except Exception as e:  # reported to the user by the page
            traceback.print_exc()
            self.finished = True
            try:
                self.signals.failed.emit(f"{type(e).__name__}: {e}")
            except RuntimeError:
                pass
            return
        self.finished = True
        try:
            self.signals.done.emit(result)
        except RuntimeError:  # the window was closed meanwhile
            pass
