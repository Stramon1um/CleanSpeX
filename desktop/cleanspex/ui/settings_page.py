"""Settings: appearance, files and the defaults of a new experiment."""

from __future__ import annotations

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QComboBox, QFormLayout, QGroupBox, QPushButton, QScrollArea,
                               QSpinBox, QVBoxLayout, QWidget)

from cleanspex.charts.style import PALETTE_NAMES
from cleanspex.i18n import _, available_languages
from cleanspex.ui import common
from cleanspex.ui.style import ACCENTS, TEXT_SIZES

LANGUAGE_NAMES = {"en": "English", "it": "Italiano", "es": "Español", "fr": "Français"}


class SettingsPage(QWidget):
    def __init__(self, prefs):
        super().__init__()
        self.p = prefs
        self._loading = False
        lay = common.page_layout(self, _("Settings"), _(
            "These settings hold for every experiment. The choices made on one experiment are saved "
            "in its project file."))
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setContentsMargins(0, 0, 0, 0)

        g = QGroupBox(_("Appearance"))
        f = QFormLayout(g)
        self.theme = QComboBox()
        for key, label in (("system", _("Same as the system")), ("light", _("Light")),
                           ("dark", _("Dark"))):
            self.theme.addItem(label, key)
        self.accent = QComboBox()
        for name, color in ACCENTS:
            self.accent.addItem(_(name), color)
            self.accent.setItemData(self.accent.count() - 1, QColor(color),
                                    role=_decoration_role())
        self.font = QComboBox()
        for name, size in TEXT_SIZES:
            self.font.addItem(_(name), size)
        self.language = QComboBox()
        for code in available_languages():
            self.language.addItem(LANGUAGE_NAMES.get(code, code), code)
        f.addRow(_("Theme"), self.theme)
        f.addRow(_("Accent colour"), self.accent)
        f.addRow(_("Text size"), self.font)
        f.addRow(_("Language"), self.language)
        self.lang_note = common.hint_label(_("Only English for now: the texts are ready to be "
                                             "translated. A new language applies at the next start."))
        f.addRow(self.lang_note)
        il.addWidget(g)

        g = QGroupBox(_("Files"))
        f = QFormLayout(g)
        self.sep = QComboBox()
        self.sep.addItem(_("Comma ,  (as the web app; R and Python read it as it is)"), ",")
        self.sep.addItem(_("Semicolon ;  (Excel with a decimal comma)"), ";")
        f.addRow(_("CSV separator"), self.sep)
        f.addRow(common.hint_label(_("The decimal mark is always the dot.")))
        il.addWidget(g)

        g = QGroupBox(_("Defaults of a new experiment"))
        f = QFormLayout(g)
        self.palette = QComboBox()
        for key, label in PALETTE_NAMES.items():
            self.palette.addItem(_(label), key)
        self.method = QComboBox()
        self.method.addItem(_("ANOVA + Tukey HSD"), "tukey")
        self.method.addItem(_("Kruskal-Wallis + Mann-Whitney (Holm)"), "dunn")
        self.dpi = QSpinBox()
        self.dpi.setRange(72, 1200)
        self.dpi.setSuffix(" dpi")
        f.addRow(_("Palette"), self.palette)
        f.addRow(_("Test"), self.method)
        f.addRow(_("PNG resolution"), self.dpi)
        il.addWidget(g)
        reset = QPushButton(_("Restore all settings"))
        reset.clicked.connect(self._reset)
        il.addLayout(common.row(reset))
        il.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(inner)
        lay.addWidget(scroll, 1)

        self.bindings = [(self.theme, "theme"), (self.accent, "accent"), (self.font, "font_size"),
                         (self.language, "language"), (self.sep, "csv_sep"),
                         (self.palette, "palette"), (self.method, "stats_method")]
        for combo, key in self.bindings:
            combo.currentIndexChanged.connect(lambda _i, c=combo, k=key: self._set(k, c.currentData()))
        self.dpi.valueChanged.connect(lambda v: self._set("chart_dpi", int(v)))
        prefs.changed.connect(lambda _k: self.load())
        common.guard_wheel(inner)
        self.load()

    def load(self) -> None:
        self._loading = True
        for combo, key in self.bindings:
            i = combo.findData(self.p.get(key))
            combo.setCurrentIndex(max(0, i))
        self.dpi.setValue(self.p.get("chart_dpi"))
        self.lang_note.setVisible(len(available_languages()) < 2)
        self._loading = False

    def _set(self, key: str, value) -> None:
        if not self._loading:
            self.p.set(key, value)

    def _reset(self) -> None:
        if common.confirm(self, _("Restore every setting to its default?")):
            self.p.reset()


def _decoration_role():
    from PySide6.QtCore import Qt

    return Qt.ItemDataRole.DecorationRole
