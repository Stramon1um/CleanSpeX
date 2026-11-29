"""Regenerate the screenshots of the user manual (docs/screenshots/).

    .venv/bin/python docs/make_screenshots.py [output folder] [light|dark]

The app is driven offscreen on the example data, with temporary settings.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from PySide6.QtCore import QCoreApplication, QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "screenshots"
    theme = sys.argv[2] if len(sys.argv) > 2 else "light"
    out.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.mkdtemp()
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, tmp)
    QCoreApplication.setOrganizationName("CleanSpeXScreens")
    QCoreApplication.setApplicationName("CleanSpeXScreens")
    app = QApplication(sys.argv[:1])
    from cleanspex.prefs import Prefs
    from cleanspex.ui.main_window import MainWindow
    from cleanspex.ui.style import apply_prefs_style

    prefs = Prefs(QSettings())
    prefs.set("theme", theme)
    apply_prefs_style(app, prefs)
    w = MainWindow(prefs)
    w.resize(1400, 900)
    w.show()
    suffix = "" if theme == "light" else "_dark"

    def shot(name: str, widget=None) -> None:
        for _ in range(3):
            app.processEvents()
        path = out / f"{name}{suffix}.png"
        (widget or w).grab().save(str(path))
        try:  # 256 colours: a third of the size, no visible difference on a window
            from PIL import Image

            Image.open(path).convert("RGB").quantize(256, dither=Image.Dither.NONE).save(path, optimize=True)
        except Exception:
            pass

    shot("load_empty")
    w.session.load_example()
    shot("load")
    w.show_page(1)
    shot("parameters")
    w.show_page(2)
    bp = w.bench_page
    shot("bench_map")
    bp.mode.setCurrentIndex(bp.mode.findData("resid"))
    bp.labels.setCurrentIndex(bp.labels.findData("value"))
    shot("bench_deviation")
    bp.group_by.setCurrentIndex(bp.group_by.findData("both"))
    w.session.set_excluded("1:6:3", True, "plant got sick")
    shot("bench_genotype")
    for k, name in ((3, "charts"), (4, "report"), (5, "export"), (6, "settings")):
        w.show_page(k)
        shot(name)
    extra = getattr(w.charts_page, "screenshots", None)
    if extra:
        for name, prepare in extra():
            prepare()
            shot(name)
    print(f"Screenshots in {out}")
    w.session.set_modified(False)
    w.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
