"""Settings: appearance, files and the defaults of a new experiment."""

from __future__ import annotations

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox, QPushButton,
                               QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from cleanspex.charts.style import ERROR_BARS, PALETTE_NAMES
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
        self.alpha = QComboBox()
        for a in (0.05, 0.01, 0.1):
            self.alpha.addItem(f"{a:g}", a)
        self.error = QComboBox()
        for key, label in ERROR_BARS.items():
            self.error.addItem(_(label), key)
        self.chart_font = QSpinBox()
        self.chart_font.setRange(5, 24)
        self.chart_font.setSuffix(" pt")
        self.width_cm = QDoubleSpinBox()
        self.height_cm = QDoubleSpinBox()
        for sb in (self.width_cm, self.height_cm):
            sb.setRange(4, 100)
            sb.setDecimals(1)
            sb.setSuffix(" cm")
        self.dpi = QSpinBox()
        self.dpi.setRange(72, 1200)
        self.dpi.setSuffix(" dpi")
        f.addRow(_("Palette"), self.palette)
        f.addRow(_("Test"), self.method)
        f.addRow(_("Alpha"), self.alpha)
        f.addRow(_("Error"), self.error)
        f.addRow(_("Chart text size"), self.chart_font)
        f.addRow(_("Chart width"), self.width_cm)
        f.addRow(_("Chart height"), self.height_cm)
        f.addRow(_("PNG resolution"), self.dpi)
        f.addRow(common.hint_label(_("A file opened from now on starts with these choices; a "
                                     "project keeps its own. Width and height are those of the "
                                     "saved charts and bench map.")))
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
                         (self.palette, "palette"), (self.method, "stats_method"),
                         (self.alpha, "stats_alpha"), (self.error, "chart_error")]
        self.spins = [(self.chart_font, "chart_font_size", int),
                      (self.width_cm, "chart_width_cm", float),
                      (self.height_cm, "chart_height_cm", float), (self.dpi, "chart_dpi", int)]
        for combo, key in self.bindings:
            combo.currentIndexChanged.connect(lambda _i, c=combo, k=key: self._set(k, c.currentData()))
        for spin, key, kind in self.spins:
            spin.valueChanged.connect(lambda v, k=key, t=kind: self._set(k, t(v)))
        prefs.changed.connect(lambda _k: self.load())
        common.guard_wheel(inner)
        self.load()

    def load(self) -> None:
        self._loading = True
        for combo, key in self.bindings:
            i = combo.findData(self.p.get(key))
            combo.setCurrentIndex(max(0, i))
        for spin, key, _kind in self.spins:
            spin.setValue(self.p.get(key))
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
