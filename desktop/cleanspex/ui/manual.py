"""The user manual (docs/MANUAL.md), shown in a window of its own (Help > User Manual)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import (QDesktopServices, QImageReader, QKeySequence, QShortcut,
                           QTextCursor, QTextDocument)
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QSplitter, QTextBrowser,
                               QVBoxLayout)

from cleanspex import APP_NAME
from cleanspex.i18n import _

MANUAL_NAME = "MANUAL.md"
IMAGE_WIDTH = 820  # screenshots are drawn at most this wide


def manual_path() -> Path | None:
    """The manual file: next to the app's code when run from source, inside the app bundle
    once built. None when it cannot be found."""
    bases = []
    if getattr(sys, "frozen", False):
        bases.append(Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)))
        bases.append(Path(sys.executable).resolve().parent.parent / "Resources")
    bases.append(Path(__file__).resolve().parents[2])
    for base in bases:
        path = base / "docs" / MANUAL_NAME
        if path.is_file():
            return path
    return None


def slug(text: str) -> str:
    """The anchor of a heading, as GitHub makes it: '3. Analyze page' -> '3-analyze-page'."""
    text = re.sub(r"[^\w\- ]", "", text.strip().lower(), flags=re.UNICODE)
    return text.replace(" ", "-")


class ManualWindow(QDialog):
    """The manual with its contents on the left and a search field."""

    def __init__(self, path: Path | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(_("{app} User Manual").format(app=APP_NAME))
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.resize(1180, 820)
        self.path = path or manual_path()
        self.headings: list[tuple[int, str, int]] = []  # level, text, position in the text

        lay = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText(_("Search the manual (Enter: next match)"))
        self.search.returnPressed.connect(self.find_next)
        self.search.textChanged.connect(lambda _t: self.find_next(restart=True))
        self.found = QLabel("")
        self.found.setObjectName("hint")
        nxt = QPushButton(_("Next"))
        nxt.clicked.connect(lambda: self.find_next())
        top = QHBoxLayout()
        top.addWidget(self.search, 1)
        top.addWidget(nxt)
        top.addWidget(self.found)
        lay.addLayout(top)

        split = QSplitter(Qt.Orientation.Horizontal)
        self.contents = QListWidget()
        self.contents.itemClicked.connect(self._go_to_item)
        self.contents.setMinimumWidth(250)
        self.browser = QTextBrowser()
        self.browser.setOpenLinks(False)
        self.browser.anchorClicked.connect(self._link)
        split.addWidget(self.contents)
        split.addWidget(self.browser)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([290, 890])
        lay.addWidget(split, 1)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Find), self,
                  activated=lambda: (self.search.setFocus(), self.search.selectAll()))
        self.load()

    # ---------------------------------------------------------------- content
    def load(self) -> None:
        if self.path is None or not self.path.is_file():
            self.browser.setMarkdown(_(
                "# The manual is not available\n\nThe file `docs/MANUAL.md` was not found next "
                "to the application. It is part of the source code of CleanSpeX."))
            return
        text = self.path.read_text(encoding="utf-8")
        self.browser.setSearchPaths([str(self.path.parent)])
        doc = self.browser.document()
        doc.setBaseUrl(QUrl.fromLocalFile(str(self.path.parent) + "/"))
        doc.setMarkdown(text, QTextDocument.MarkdownFeature.MarkdownDialectGitHub)
        self._fit_images()
        self._read_headings()

    def _fit_images(self) -> None:
        """Screenshots are as wide as the app window: draw them smaller."""
        doc = self.browser.document()
        block = doc.begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                fmt = frag.charFormat()
                if frag.isValid() and fmt.isImageFormat():
                    image = fmt.toImageFormat()
                    source = self.path.parent / image.name()
                    size = QImageReader(str(source)).size()
                    if size.isValid() and size.width() > IMAGE_WIDTH:
                        image.setWidth(IMAGE_WIDTH)
                        image.setHeight(size.height() * IMAGE_WIDTH / size.width())
                        cursor = QTextCursor(doc)
                        cursor.setPosition(frag.position())
                        cursor.setPosition(frag.position() + frag.length(),
                                           QTextCursor.MoveMode.KeepAnchor)
                        cursor.setCharFormat(image)
                it += 1
            block = block.next()

    def _read_headings(self) -> None:
        self.contents.clear()
        self.headings = []
        block = self.browser.document().begin()
        while block.isValid():
            level = block.blockFormat().headingLevel()
            if level in (1, 2, 3) and block.text().strip():
                self.headings.append((level, block.text().strip(), block.position()))
                if level > 1 or not self.headings[:-1]:
                    item = QListWidgetItem(("    " if level == 3 else "") + block.text().strip())
                    item.setData(Qt.ItemDataRole.UserRole, block.position())
                    if level < 3:
                        font = item.font()
                        font.setBold(True)
                        item.setFont(font)
                    self.contents.addItem(item)
            block = block.next()

    # ------------------------------------------------------------- navigation
    def go_to(self, position: int) -> None:
        bar = self.browser.verticalScrollBar()
        cursor = QTextCursor(self.browser.document())
        cursor.setPosition(position)
        self.browser.setTextCursor(cursor)
        rect = self.browser.cursorRect(cursor)
        bar.setValue(bar.value() + rect.top() - 8)  # the heading at the top of the view

    def go_to_heading(self, anchor: str) -> bool:
        anchor = anchor.lstrip("#").lower()
        for _level, text, pos in self.headings:
            if slug(text) == anchor:
                self.go_to(pos)
                return True
        return False

    def _go_to_item(self, item: QListWidgetItem) -> None:
        self.go_to(int(item.data(Qt.ItemDataRole.UserRole)))

    def _link(self, url: QUrl) -> None:
        text = url.toString()
        if url.hasFragment() and (not url.path() or url.path().endswith(MANUAL_NAME)
                                  or text.startswith("#")):
            self.go_to_heading(url.fragment())
        elif url.scheme() in ("http", "https", "mailto"):
            QDesktopServices.openUrl(url)
        elif url.isLocalFile() or url.isRelative():
            local = url.toLocalFile() if url.isLocalFile() else str(self.path.parent / url.path())
            if Path(local).exists():
                QDesktopServices.openUrl(QUrl.fromLocalFile(local))

    def find_next(self, restart: bool = False) -> bool:
        text = self.search.text().strip()
        if not text:
            self.found.setText("")
            return False
        if restart:
            cursor = self.browser.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.Start)
            self.browser.setTextCursor(cursor)
        if self.browser.find(text):
            self.found.setText("")
            return True
        cursor = self.browser.textCursor()  # from the top again
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        self.browser.setTextCursor(cursor)
        ok = self.browser.find(text)
        self.found.setText("" if ok else _("not found"))
        return ok
