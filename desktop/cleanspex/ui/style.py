"""Application look: light and dark themes, accent colour and text size."""

from __future__ import annotations

from string import Template

from cleanspex.i18n import N_

DEFAULT_ACCENT = "#3A6B35"
ACCENTS = [(N_("Green"), "#3A6B35"), (N_("Teal"), "#00796B"), (N_("Blue"), "#2F6DB5"),
           (N_("Indigo"), "#4B55A8"), (N_("Purple"), "#7B4BA8"), (N_("Rust"), "#B4532A"),
           (N_("Graphite"), "#4A545C")]
TEXT_SIZES = [(N_("Small"), 12), (N_("Medium"), 13), (N_("Large"), 15), (N_("Extra large"), 17)]

THEMES = {
    "light": {
        "bg": "#F6F7F5", "panel": "#FFFFFF", "border": "#D5DAD3", "border_strong": "#C3CAC1",
        "text": "#1F2933", "dim": "#607D8B", "disabled": "#9AA3A0", "disabled_bg": "#F1F2F0",
        "header": "#ECEFEA", "alt": "#F7F9F6", "hover": "#EEF2EC", "pressed": "#E0E6DD",
        "grid": "#E6E9E4", "warn": "#B26A00", "tooltip": "#FFFFE1",
        "sidebar": "#263238", "sidebar_hover": "#2F3E46", "sidebar_active": "#37474F",
        "sidebar_text": "#CFD8DC", "sidebar_dim": "#9FB0B8",
    },
    "dark": {
        "bg": "#1E2226", "panel": "#282D33", "border": "#3A4149", "border_strong": "#4A525B",
        "text": "#E4E8EB", "dim": "#9AA7B0", "disabled": "#6B757D", "disabled_bg": "#23282D",
        "header": "#31373E", "alt": "#2C3238", "hover": "#353C44", "pressed": "#3E464F",
        "grid": "#363D45", "warn": "#E0A040", "tooltip": "#3A4149",
        "sidebar": "#14171A", "sidebar_hover": "#1E2327", "sidebar_active": "#272D33",
        "sidebar_text": "#C5CED4", "sidebar_dim": "#8794A0",
    },
}

_QSS = Template("""
* { font-size: ${font}px; }
QMainWindow, QWidget#page, QDialog { background: $bg; }
QWidget#sidebar { background: $sidebar; }
QLabel { color: $text; }
QLabel#brand { color: white; font-size: ${font_brand}px; font-weight: 600; padding: 18px 16px 4px 16px; }
QLabel#brandSub { color: $sidebar_dim; font-size: ${font_small}px; padding: 0 16px 14px 16px; }
QLabel#sideInfo { color: $sidebar_dim; font-size: ${font_small}px; padding: 10px 16px; }
QPushButton#nav {
    color: $sidebar_text; background: transparent; border: none; text-align: left;
    padding: 11px 16px; font-size: ${font_nav}px; border-left: 3px solid transparent;
    border-radius: 0;
}
QPushButton#nav:hover { background: $sidebar_hover; }
QPushButton#nav:checked { color: white; background: $sidebar_active; border-left: 3px solid $accent_light; }
QLabel#title { font-size: ${font_title}px; font-weight: 600; color: $text; }
QLabel#hint { color: $dim; }
QLabel#warn { color: $warn; }
QLabel#card {
    padding: 8px 12px; border-radius: 6px; border-left: 5px solid $accent; background: $accent_tint;
}
QLabel#warnCard {
    padding: 8px 12px; border-radius: 6px; border-left: 5px solid $warn; background: $panel;
}
QLabel#stat { font-size: ${font_title}px; font-weight: 600; color: $text; }
QLabel#statLabel { color: $dim; font-size: ${font_small}px; }
QFrame#drop { border: 2px dashed $border_strong; border-radius: 10px; background: $panel; }
QFrame#drop[hover="true"] { border-color: $accent; background: $accent_tint; }
QLabel#sectionNote { color: $dim; font-size: ${font_small}px; }
QGroupBox {
    border: 1px solid $border; border-radius: 6px; margin-top: 14px; padding: 8px;
    background: $panel; font-weight: 600; color: $text;
}
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; color: $text; }
QCheckBox, QRadioButton { color: $text; }
QCheckBox:disabled, QRadioButton:disabled, QLabel:disabled { color: $disabled; }
QPushButton {
    color: $text; background: $panel; border: 1px solid $border_strong; border-radius: 5px;
    padding: 5px 12px;
}
QPushButton:hover { background: $hover; }
QPushButton:pressed { background: $pressed; }
QPushButton:disabled { color: $disabled; background: $disabled_bg; }
QPushButton#primary { background: $accent; color: white; border: 1px solid $accent_dark; font-weight: 600; }
QPushButton#primary:hover { background: $accent_hover; }
QPushButton#primary:disabled { background: $accent_faded; border-color: $accent_faded; color: $disabled_bg; }
QPushButton#swatch { padding: 0; min-width: 44px; max-width: 44px; min-height: 22px; }
QToolBar { background: transparent; border: none; spacing: 2px; }
QToolTip { color: $text; background: $tooltip; border: 1px solid $border_strong; }
QToolButton { color: $text; border: 1px solid transparent; border-radius: 5px; padding: 4px 8px; }
QToolButton:hover { background: $hover; }
QToolButton:checked { background: $accent_tint; border: 1px solid $accent_light; }
QLineEdit {
    color: $text; background: $panel; border: 1px solid $border_strong; border-radius: 4px;
    padding: 3px 6px; selection-background-color: $accent; selection-color: white;
}
QLineEdit:disabled { color: $disabled; background: $disabled_bg; }
QLineEdit:focus { border: 1px solid $accent; }
QScrollBar:vertical { background: transparent; width: 11px; margin: 0; }
QScrollBar:horizontal { background: transparent; height: 11px; margin: 0; }
QScrollBar::handle:vertical { background: $border_strong; border-radius: 4px; min-height: 28px; margin: 2px; }
QScrollBar::handle:horizontal { background: $border_strong; border-radius: 4px; min-width: 28px; margin: 2px; }
QScrollBar::handle:hover { background: $dim; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QTableView, QTableWidget, QListWidget, QTreeWidget {
    color: $text; background: $panel; border: 1px solid $border; border-radius: 4px;
    alternate-background-color: $alt; gridline-color: $grid;
    selection-background-color: $accent; selection-color: white;
}
QHeaderView::section {
    color: $text; background: $header; border: none; border-right: 1px solid $border;
    border-bottom: 1px solid $border; padding: 4px 6px; font-weight: 600;
}
QTableCornerButton::section { background: $header; border: none; border-bottom: 1px solid $border; }
QTabWidget::pane { border: 1px solid $border; border-radius: 4px; background: $panel; top: -1px; }
QTabBar::tab { color: $text; padding: 6px 14px; border: 1px solid transparent; }
QTabBar::tab:selected { background: $panel; border: 1px solid $border; border-bottom-color: $panel;
    border-top-left-radius: 4px; border-top-right-radius: 4px; font-weight: 600; }
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
QSplitter::handle { background: transparent; }
QMenuBar, QMenu { color: $text; background: $panel; }
QMenu::item:selected { background: $accent; color: white; }
QStatusBar { background: $header; color: $dim; }
QProgressDialog, QMessageBox, QInputDialog { background: $bg; }
""")


def system_theme(app=None) -> str:
    """The appearance chosen in the system settings: 'light' or 'dark'.

    Read from Qt, so it works the same on macOS, Windows and Linux. The app forces a
    scheme only when the user chooses light or dark; with "same as the system" Qt keeps
    reporting (and signalling) the system's own.
    """
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication

        app = app or QGuiApplication.instance()
        return "dark" if app.styleHints().colorScheme() == Qt.ColorScheme.Dark else "light"
    except Exception:
        return "light"


def resolve_theme(app, theme: str) -> str:
    """'system' becomes 'light' or 'dark' according to the system appearance."""
    return theme if theme in THEMES else system_theme(app)


def theme_tokens(theme: str = "light", accent: str = DEFAULT_ACCENT, font_size: int = 13) -> dict:
    from PySide6.QtGui import QColor

    t = dict(THEMES.get(theme, THEMES["light"]))
    a = QColor(accent)
    if not a.isValid():
        a = QColor(DEFAULT_ACCENT)
    dark = theme == "dark"
    bg = QColor(t["panel"])

    def mix(c1: QColor, c2: QColor, k: float) -> str:
        return QColor(round(c1.red() * (1 - k) + c2.red() * k),
                      round(c1.green() * (1 - k) + c2.green() * k),
                      round(c1.blue() * (1 - k) + c2.blue() * k)).name()

    t.update({
        "accent": a.name(), "accent_dark": a.darker(125).name(), "accent_hover": a.lighter(115).name(),
        "accent_light": a.lighter(150 if dark else 135).name(),
        "accent_tint": mix(bg, a, 0.30 if dark else 0.20), "accent_faded": mix(bg, a, 0.45),
        "font": int(font_size), "font_small": max(9, int(font_size) - 2),
        "font_nav": int(font_size) + 1, "font_title": int(font_size) + 7,
        "font_brand": int(font_size) + 5,
    })
    return t


def build_stylesheet(tokens: dict) -> str:
    return _QSS.substitute(tokens)


def build_palette(tokens: dict):
    """An explicit palette, so the app never inherits unreadable system colours."""
    from PySide6.QtGui import QColor, QPalette

    p = QPalette()
    text, dim = QColor(tokens["text"]), QColor(tokens["disabled"])
    roles = {
        QPalette.ColorRole.Window: "bg", QPalette.ColorRole.Base: "panel",
        QPalette.ColorRole.AlternateBase: "alt", QPalette.ColorRole.Button: "panel",
        QPalette.ColorRole.ToolTipBase: "tooltip", QPalette.ColorRole.Highlight: "accent",
        QPalette.ColorRole.Light: "panel", QPalette.ColorRole.Midlight: "grid",
        QPalette.ColorRole.Mid: "border_strong", QPalette.ColorRole.Dark: "disabled",
        QPalette.ColorRole.Shadow: "dim", QPalette.ColorRole.Link: "accent_light",
    }
    for role, name in roles.items():
        p.setColor(role, QColor(tokens[name]))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text,
                 QPalette.ColorRole.ButtonText, QPalette.ColorRole.ToolTipText):
        p.setColor(role, text)
        p.setColor(QPalette.ColorGroup.Disabled, role, dim)
    p.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    p.setColor(QPalette.ColorRole.PlaceholderText, dim)
    p.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Base, QColor(tokens["disabled_bg"]))
    p.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Button, QColor(tokens["disabled_bg"]))
    return p


def apply_style(app, theme: str = "light", accent: str = DEFAULT_ACCENT, font_size: int = 13) -> str:
    """Fusion style with our own colours, whatever the system theme. Returns the theme used."""
    from PySide6.QtCore import Qt

    try:
        hints = app.styleHints()
        if theme in THEMES:
            hints.setColorScheme(Qt.ColorScheme.Dark if theme == "dark" else Qt.ColorScheme.Light)
        else:  # follow the system: no scheme of our own
            hints.unsetColorScheme()
    except (AttributeError, TypeError):  # Qt older than 6.8
        pass
    resolved = resolve_theme(app, theme)
    key = f"{resolved}|{accent}|{font_size}"
    if app.property("csx_style_key") == key:
        return resolved  # nothing to change: restyling every widget is slow
    tokens = theme_tokens(resolved, accent, font_size)
    app.setProperty("csx_style_key", key)
    app.setStyle("Fusion")
    app.setPalette(build_palette(tokens))
    app.setStyleSheet(build_stylesheet(tokens))
    app.setProperty("csx_theme", resolved)
    return resolved


def apply_prefs_style(app, prefs) -> str:
    return apply_style(app, prefs.get("theme"), prefs.get("accent"), prefs.get("font_size"))
