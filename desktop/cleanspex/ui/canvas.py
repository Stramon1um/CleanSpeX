"""A matplotlib figure inside a page, and saving it as PNG, PDF or SVG at a chosen size."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import matplotlib

matplotlib.use("QtAgg")
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from PySide6.QtCore import QTimer, Signal  # noqa: E402
from PySide6.QtWidgets import QFileDialog, QPushButton, QSizePolicy, QVBoxLayout, QWidget  # noqa: E402

from cleanspex.charts.style import save_figure, tight  # noqa: E402
from cleanspex.i18n import _  # noqa: E402
from cleanspex.ui import common  # noqa: E402

FORMATS = {"png": "PNG (*.png)", "pdf": "PDF (*.pdf)", "svg": "SVG (*.svg)"}


class Canvas(FigureCanvasQTAgg):
    """Redraws its content (``draw_fn``) when the size changes, so the layout fits."""

    resized = Signal()

    def __init__(self):
        self.figure = Figure(figsize=(6, 4), dpi=100)
        super().__init__(self.figure)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(200, 160)
        self.draw_fn: Callable[[Figure], None] | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self.redraw)

    def redraw(self) -> None:
        if self.draw_fn is None:
            self.figure.clear()
        else:
            try:
                self.draw_fn(self.figure)
            except Exception as e:  # a chart that cannot be drawn says why
                import traceback

                traceback.print_exc()
                self.figure.clear()
                ax = self.figure.add_subplot(111)
                ax.axis("off")
                ax.text(0.5, 0.5, _("The chart could not be drawn:\n{error}").format(error=e),
                        ha="center", va="center", color="#B26A00", wrap=True)
        self.draw_idle()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if self.draw_fn is not None:
            self._timer.start()


def save_dialog(parent, prefs, default_name: str, ext: str, title: str = "") -> str:
    folder = prefs.get("last_dir") or str(Path.home())
    path, _f = QFileDialog.getSaveFileName(parent, title or _("Save chart"),
                                           str(Path(folder) / f"{default_name}.{ext}"), FORMATS[ext])
    if path:
        if not path.lower().endswith(f".{ext}"):
            path += f".{ext}"
        prefs.set("last_dir", str(Path(path).parent))
    return path


def save_drawing(draw_fn: Callable[[Figure], None], path: str, width_cm: float, height_cm: float,
                 dpi: int) -> None:
    """Draw anew on a figure of the size of the file (not of the window) and save it."""
    fig = Figure(figsize=(width_cm / 2.54, height_cm / 2.54), dpi=100)
    draw_fn(fig)
    tight(fig)
    save_figure(fig, path, dpi=dpi, exact_size=True)


class SaveButtons(QWidget):
    """Save PNG... Save PDF... Save SVG..."""

    def __init__(self, on_save: Callable[[str], None], parent=None):
        super().__init__(parent)
        lay = common.row(stretch=False)
        lay.setContentsMargins(0, 0, 0, 0)
        self.buttons = {}
        for ext in FORMATS:
            b = QPushButton(_("Save {format}...").format(format=ext.upper()))
            b.clicked.connect(lambda _c=False, e=ext: on_save(e))
            lay.addWidget(b)
            self.buttons[ext] = b
        self.setLayout(lay)

    def setEnabled(self, on: bool) -> None:  # noqa: N802
        for b in self.buttons.values():
            b.setEnabled(on)


def canvas_box(canvas: Canvas) -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.addWidget(canvas, 1)
    return w


class PageView(QWidget):
    """A page (A4) drawn by ``draw_fn(fig)`` at the resolution of the widget, shown whole
    with its proportions, on a gray desk."""

    def __init__(self, page_cm: tuple[float, float]):
        super().__init__()
        self.page_cm = page_cm
        self.draw_fn: Callable[[Figure], None] | None = None
        self._image = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(240, 300)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self.redraw)

    def _page_rect(self):
        from PySide6.QtCore import QRectF

        w, h = self.width() - 24, self.height() - 24
        ratio = self.page_cm[1] / self.page_cm[0]
        if h / max(1, w) > ratio:
            pw, ph = w, w * ratio
        else:
            pw, ph = h / ratio, h
        return QRectF((self.width() - pw) / 2, (self.height() - ph) / 2, pw, ph)

    def redraw(self) -> None:
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from PySide6.QtGui import QImage

        if self.draw_fn is None:
            self._image = None
            self.update()
            return
        rect = self._page_rect()
        ratio = self.devicePixelRatioF() or 1.0
        dpi = max(30.0, rect.height() * ratio / (self.page_cm[1] / 2.54))
        fig = Figure(figsize=(self.page_cm[0] / 2.54, self.page_cm[1] / 2.54), dpi=dpi,
                     facecolor="white")
        try:
            self.draw_fn(fig)
        except Exception as e:
            import traceback

            traceback.print_exc()
            fig.clear()
            fig.text(0.5, 0.5, _("The page could not be drawn:\n{error}").format(error=e),
                     ha="center", va="center", color="#B26A00", wrap=True)
        agg = FigureCanvasAgg(fig)
        agg.draw()
        buf = agg.buffer_rgba()
        h, w = buf.shape[0], buf.shape[1]
        data = bytes(buf)
        # QImage does not own the bytes it is given: a copy keeps it valid
        image = QImage(data, w, h, 4 * w, QImage.Format.Format_RGBA8888).copy()
        image.setDevicePixelRatio(ratio)
        self._image = image
        self.update()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._timer.start()

    def paintEvent(self, _event):  # noqa: N802
        from PySide6.QtGui import QColor, QPainter

        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#7A8288"))
        rect = self._page_rect()
        p.fillRect(rect.translated(3, 3), QColor(0, 0, 0, 60))
        p.fillRect(rect, QColor("white"))
        if self._image is not None:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(rect, self._image)
        p.end()
