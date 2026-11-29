"""Application preferences: typed values with defaults, stored in QSettings.

These are the choices of the user that hold for every experiment (appearance, file
format, defaults of the charts). The choices of one experiment live in its project file.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QObject, QSettings, Signal

DEFAULTS: dict[str, Any] = {
    # appearance
    "theme": "system",  # light, dark, system
    "accent": "#3A6B35",
    "font_size": 13,
    "language": "en",
    # files
    "csv_sep": ",",
    "last_dir": "",
    "recent": "",  # recent projects, separated by a newline
    # charts (defaults of a new experiment)
    "palette": "npg",
    "chart_error": "se",
    "chart_font_size": 9,
    "chart_width_cm": 18.0,
    "chart_height_cm": 12.0,
    "chart_dpi": 300,
    "stats_method": "tukey",
    "stats_alpha": 0.05,
    # report
    "report_format": "pdf",
    "report_per_page": 2,
    "report_open": True,
}

CHOICES: dict[str, list] = {
    "theme": ["light", "dark", "system"],
    "csv_sep": [",", ";"],
    "palette": ["npg", "okabe", "gray"],
    "chart_error": ["se", "sd", "ci", "none"],
    "stats_method": ["tukey", "dunn"],
    "stats_alpha": [0.05, 0.01, 0.1],
    "report_format": ["pdf", "docx", "html"],
    "report_per_page": [1, 2],
}
RANGES: dict[str, tuple[float, float]] = {
    "font_size": (10, 20), "chart_font_size": (5, 24), "chart_width_cm": (4, 100),
    "chart_height_cm": (4, 100), "chart_dpi": (72, 1200),
}
MAX_RECENT = 8


def _is_color(text: str) -> bool:
    from PySide6.QtGui import QColor

    return isinstance(text, str) and text.startswith("#") and QColor(text).isValid()


class Prefs(QObject):
    """Read and write preferences. Unknown or damaged stored values fall back to defaults."""

    changed = Signal(str)

    def __init__(self, settings: QSettings):
        super().__init__()
        self._s = settings

    def get(self, key: str) -> Any:
        default = DEFAULTS[key]
        raw = self._s.value(f"prefs/{key}", None)
        if raw is None:
            return default
        try:
            if isinstance(default, bool):
                value = raw if isinstance(raw, bool) else str(raw).strip().lower() in ("true", "1", "yes")
            elif isinstance(default, int):
                value = int(float(raw))
            elif isinstance(default, float):
                value = float(raw)
            else:
                value = str(raw)
        except (TypeError, ValueError):
            return default
        if key in CHOICES and value not in CHOICES[key]:
            return default
        if key in RANGES:
            lo, hi = RANGES[key]
            if not (lo <= value <= hi):
                return default
        if isinstance(default, str) and default.startswith("#") and not _is_color(value):
            return default
        return value

    def set(self, key: str, value: Any) -> None:
        if key not in DEFAULTS:
            raise KeyError(key)
        if self.get(key) == value:
            return
        self._s.setValue(f"prefs/{key}", value)
        self.changed.emit(key)

    def reset(self) -> None:
        for key in DEFAULTS:
            if key in ("recent", "last_dir"):
                continue
            before = self.get(key)
            self._s.remove(f"prefs/{key}")
            if before != DEFAULTS[key]:
                self.changed.emit(key)

    # recent projects
    def recent(self) -> list[str]:
        return [p for p in str(self.get("recent")).split("\n") if p]

    def add_recent(self, path: str) -> None:
        items = [path] + [p for p in self.recent() if p != path]
        self.set("recent", "\n".join(items[:MAX_RECENT]))

    def remove_recent(self, path: str) -> None:
        self.set("recent", "\n".join(p for p in self.recent() if p != path))
