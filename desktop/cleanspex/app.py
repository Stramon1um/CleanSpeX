"""Application entry point."""

from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path

from cleanspex import APP_NAME, __version__


def _log_dir() -> Path:
    from PySide6.QtCore import QStandardPaths

    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    return Path(base or Path.home() / f".{APP_NAME.lower()}")


def _install_excepthook() -> None:
    """Show unexpected errors instead of closing the app silently, and log them."""
    from PySide6.QtWidgets import QApplication, QMessageBox

    from cleanspex.i18n import _

    def hook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        sys.stderr.write(text)
        try:
            log = _log_dir() / f"{APP_NAME}.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            with log.open("a", encoding="utf-8") as f:
                f.write(text + "\n")
        except OSError:
            pass
        if QApplication.instance() is not None:
            box = QMessageBox(QMessageBox.Icon.Warning, APP_NAME,
                              _("Something went wrong. Your files are not changed."))
            box.setInformativeText(f"{exc_type.__name__}: {exc}")
            box.setDetailedText(text)
            box.exec()

    sys.excepthook = hook


def self_test() -> int:
    """Run the whole pipeline once on the example data (checks an installation).

    ``CleanSpeX --self-test`` prints OK and exits with 0 when everything works.
    """
    import tempfile

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib.figure import Figure

    from cleanspex import project as prj
    from cleanspex.charts import bench_map, groups, multivariate as cmv, style, timecourse
    from cleanspex.core import bench, daily as dl
    from cleanspex.core.planteye import example_path, read_planteye
    from cleanspex.stats import compare, daily_tests, growth, mixed, multivariate as mv, stat_export

    data = read_planteye(example_path())
    daily = dl.daily_mean_per_plant(data.raw, data.parameters)
    g = dl.with_groups(daily, "both")
    design = compare.Design("Treatment", "Genotype", dl.group_levels(daily, "both"))
    order = compare.default_order(g["group"])
    units = set(daily["unit"])
    flagged = bench.find_outliers(g, "Height mm", units)
    if flagged.empty or flagged["unit"].iloc[0] != "1:6:3":
        raise RuntimeError("outlier self-test: the sick plant was not found")
    days = sorted(daily["date"].unique())
    tests = daily_tests.tests_per_day(g, "Height mm", days, units, order, design=design)
    model = mixed.fit_mixed(g, "Height mm", units, order, design=design)
    if not model.ok():
        raise RuntimeError(f"mixed-model self-test: {model.notes}")
    gr = growth.per_plant_growth(g, "Height mm", days[0], days[-1], units)
    last = g[g["date"] == days[-1]]
    pca = mv.pca(last, data.main, order)
    opts = style.ChartOptions(design=design)
    with tempfile.TemporaryDirectory() as tmp:
        fig = Figure(figsize=(8, 6))
        timecourse.draw_time_course(fig, dl.group_day_means(g, data.main, units), data.main, order,
                                    opts, stars={"Height mm": tests.significant()})
        for ext in ("png", "pdf", "svg"):
            style.save_figure(fig, str(Path(tmp) / f"chart.{ext}"))
        groups.draw_group_chart(fig, gr.table, ["auc", "agr"], order, opts)
        cmv.draw_biplot(fig, pca, order, opts)
        bench_map.draw_bench_map(fig, bench_map.MapSpec(
            dl.with_groups(data.pot_table(), "both"), style.group_colors(order), units))
        style.save_figure(fig, str(Path(tmp) / "map.pdf"))
        long = stat_export.long_data(g, data.main, units, "both", order)
        if len(stat_export.write(long, Path(tmp) / "data_long.csv")) != 3:
            raise RuntimeError("R and Python self-test: files missing")
        from cleanspex import report

        spec = report.example_spec(data, daily)
        for ext in report.FORMATS:
            out = Path(tmp) / f"report.{ext}"
            report.write(spec, str(out))
            if out.stat().st_size < 2000:
                raise RuntimeError(f"report self-test: empty {ext} file")
        path = Path(tmp) / f"test{prj.SUFFIX}"
        prj.save(path, prj.Project(example_path().read_bytes(), {"excluded": {"1:6:3": "sick"}}))
        if prj.load(path).state["excluded"] != {"1:6:3": "sick"}:
            raise RuntimeError("project self-test: the project did not come back the same")
    from cleanspex.ui.manual import manual_path

    if getattr(sys, "frozen", False) and manual_path() is None:
        raise RuntimeError("the user manual (docs/MANUAL.md) is missing from the app")
    print(f"OK  {APP_NAME} {__version__}  plants: {len(units)}  days: {len(days)}  "
          f"mixed model: {', '.join(f'{t} p={p:.2g}' for t, p in zip(model.terms['term'], model.terms['p']))}")
    return 0


def _persistent_caches() -> None:
    """Keep matplotlib's font cache between launches of the packaged app."""
    if getattr(sys, "frozen", False):
        from PySide6.QtCore import QStandardPaths

        base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation)
        cache = Path(base or Path.home() / ".cache" / APP_NAME) / "matplotlib"
        try:
            cache.mkdir(parents=True, exist_ok=True)
            os.environ["MPLCONFIGDIR"] = str(cache)
        except OSError:
            pass


def main(argv: list[str] | None = None) -> int:
    argv = list(argv if argv is not None else sys.argv)
    from PySide6.QtCore import QCoreApplication, QEvent, QSettings
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    QCoreApplication.setOrganizationName(APP_NAME)
    QCoreApplication.setOrganizationDomain("cleanspex.local")
    QCoreApplication.setApplicationName(APP_NAME)
    QCoreApplication.setApplicationVersion(__version__)
    _persistent_caches()
    if "--self-test" in argv:
        return self_test()

    from cleanspex import i18n
    from cleanspex.prefs import Prefs

    settings = QSettings()
    prefs = Prefs(settings)
    i18n.set_language(prefs.get("language"))  # before any page is built

    class App(QApplication):
        """Files opened from the Finder (double click on a .cleanspex project)."""

        window = None
        pending: list[str] = []

        def event(self, e):  # noqa: D102
            if e.type() == QEvent.Type.FileOpen:
                path = e.file()
                if self.window is not None:
                    _open(self.window, path)
                else:
                    self.pending.append(path)
                return True
            return super().event(e)

    app = App(argv)
    from cleanspex.ui.style import apply_prefs_style
    icon = Path(__file__).parent / "resources" / "app_icon.png"
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    _install_excepthook()
    apply_prefs_style(app, prefs)
    from cleanspex.ui.main_window import MainWindow

    window = MainWindow(prefs)
    App.window = window

    def follow_system(*_a) -> None:
        """The system switched between light and dark."""
        if prefs.get("theme") == "system":
            apply_prefs_style(app, prefs)  # does nothing when the scheme is the same
            window.bench_page.canvas.redraw()

    try:
        app.styleHints().colorSchemeChanged.connect(follow_system)
    except AttributeError:
        pass
    window.show()
    for path in App.pending + [a for a in argv[1:] if Path(a).is_file()]:
        _open(window, path)
    return app.exec()


def _open(window, path: str) -> None:
    from cleanspex import project as prj

    if path.lower().endswith(prj.SUFFIX):
        window.open_project(path)
    elif path.lower().endswith(".csv"):
        window.open_csv(path)


if __name__ == "__main__":
    sys.exit(main())
