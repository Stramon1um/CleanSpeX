"""The whole workflow in the window (offscreen): load, parameters, bench map, charts,
statistics, report, export, project file."""

from types import SimpleNamespace

import pandas as pd
import pytest
from conftest import SICK
from PySide6.QtCore import QCoreApplication, QSettings

from cleanspex import report
from cleanspex.core.planteye import read_planteye


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "settings"))
    QCoreApplication.setOrganizationName("CleanSpeXTests")
    QCoreApplication.setApplicationName("CleanSpeXTests")
    from cleanspex.prefs import Prefs
    from cleanspex.ui import common
    from cleanspex.ui.main_window import MainWindow

    # dialogs answer by themselves; "save the changes?" is answered "don't save"
    from PySide6.QtWidgets import QMessageBox

    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Discard)
    monkeypatch.setattr(common, "info", lambda *a, **k: None)
    monkeypatch.setattr(common, "error", lambda parent, msg, *a, **k: pytest.fail(msg))
    prefs = Prefs(QSettings())
    prefs.set("report_open", False)
    w = MainWindow(prefs)
    qtbot.addWidget(w)
    w.show()
    yield w
    w.session.set_modified(False)


def _click_pot(w, unit):
    bp = w.bench_page
    bp.canvas.redraw()
    x0, y0, x1, y1 = bp._layout.cells[unit]
    bp._clicked(SimpleNamespace(button=1, inaxes=bp._layout.ax, xdata=(x0 + x1) / 2,
                                ydata=(y0 + y1) / 2))


def test_workflow(window, qtbot, tmp_path, monkeypatch):
    w = window
    s = w.session
    w.open_example()
    assert s.has_daily() and len(s.daily) == 288 and s.params == s.data.main
    assert w.windowTitle().startswith("CleanSpeX")
    # parameters: add a distribution bin, the daily means follow
    pp = w.params_page
    pp.dist_list.item(0).setCheckState(pp.dist_list.item(0).checkState().__class__.Checked)
    qtbot.waitUntil(lambda: "Hue [0-20]" in s.params, timeout=3000)
    # bench map: exclude the sick plant by clicking it, undo, redo
    w.show_page(2)
    _click_pot(w, SICK)
    assert SICK in s.excluded and s.modified
    s.undo()
    assert SICK not in s.excluded
    s.redo()
    assert SICK in s.excluded
    s.set_reason(SICK, "sick")
    bp = w.bench_page
    bp.group_by.setCurrentIndex(bp.group_by.findData("both"))
    assert s.group_by == "both" and len(s.order()) == 6 and s.design() is not None
    bp.mode.setCurrentIndex(bp.mode.findData("resid"))
    assert "1:6:3" not in bp.spec().flagged  # an excluded pot is not checked
    # charts: every kind, every tab
    w.show_page(3)
    cp = w.charts_page
    for kind in ("time", "day", "growth", "corr", "pca"):
        cp.kind.setCurrentIndex(cp.kind.findData(kind))
        cp.update_all()
        assert not cp.note.text().startswith("Load")
        assert "could not be drawn" not in " ".join(t.get_text() for ax in cp.canvas.figure.axes
                                                    for t in ax.texts)
    cp.tabs.setCurrentIndex(2)  # the mixed model is fitted in the background
    qtbot.waitUntil(lambda: all(cp.analysis().mixed_ready(p) for p in cp.analysis().s.params),
                    timeout=60000)
    a = cp.analysis()
    assert a.mixed(a.s.params[0]).ok() and SICK not in a.i.selected
    # report in the three formats
    w.show_page(4)
    rp = w.report_page
    rp.fig_boxes["growth"].setChecked(True)
    rp.table_boxes["days"].setChecked(True)
    rp.rebuild()
    spec = rp.spec()
    assert spec.map_spec is not None and spec.figures()[0].kind == "map"
    rp.cap_list.setCurrentRow(1)
    rp.cap_text.setPlainText("My own caption.")
    assert rp.captions[spec.figures()[1].id] == "My own caption."
    for ext in ("pdf", "docx", "html"):
        out = tmp_path / f"report.{ext}"
        report.write(rp.spec(), str(out))
        assert out.stat().st_size > 5000
    assert "My own caption." in (tmp_path / "report.html").read_text()
    assert "sick" in (tmp_path / "report.html").read_text()  # the reason of the exclusion
    # export
    w.show_page(5)
    ep = w.export_page
    monkeypatch.setattr("cleanspex.ui.export_page.csv_save_path", lambda *a: str(tmp_path / "final.csv"))
    ep.save_final()
    final = pd.read_csv(tmp_path / "final.csv")
    assert SICK not in set(final["unit"]) and "Hue [0-20]" in final.columns
    ep.long.setChecked(True)
    ep.save_final()
    assert {"parameter", "value"} <= set(pd.read_csv(tmp_path / "final.csv").columns)
    monkeypatch.setattr("cleanspex.ui.export_page.QFileDialog.getSaveFileName",
                        lambda *a, **k: (str(tmp_path / "trial_long.csv"), ""))
    ep.export_stats()
    assert (tmp_path / "trial_analysis.R").exists() and (tmp_path / "trial_analysis.py").exists()
    # project file: save, close, open again
    project = tmp_path / "trial.cleanspex"
    assert w._write_project(str(project))
    assert not s.modified and w.prefs.recent()[0] == str(project)
    charts_state = dict(s.page_state("charts"))
    w.close_data()
    assert not s.has_data()
    w.open_project(str(project))
    assert s.excluded == {SICK: "sick"} and s.group_by == "both" and "Hue [0-20]" in s.params
    from PySide6.QtWidgets import QLabel

    cards = [lab.text() for lab in w.load_page.summary.findChildren(QLabel) if lab.objectName() == "card"]
    assert any("trial.cleanspex" in t for t in cards)  # the Load page names the project
    assert s.page_state("charts") == charts_state
    assert rp.captions.get(report.ReportFigure("time", "Height mm").id) == "My own caption."
    assert cp.kind.currentData() == charts_state["kind"] and not s.modified


def test_bad_file_and_unsaved_changes(window, tmp_path, monkeypatch):
    w = window
    bad = tmp_path / "bad.csv"
    bad.write_text("a,b\n1,2\n")
    shown = []
    monkeypatch.setattr("cleanspex.ui.main_window.common.error", lambda parent, msg, *a: shown.append(msg))
    w.open_csv(str(bad))
    assert shown and "treatment" in shown[0] and not w.session.has_data()
    w.open_example()
    w.session.toggle_pot(SICK)
    from PySide6.QtWidgets import QMessageBox

    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Cancel)
    w.open_example()  # cancelled: the exclusion is still there
    assert SICK in w.session.excluded
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Discard)
    w.open_example()
    assert not w.session.excluded


def test_csv_round_trip(window, tmp_path, monkeypatch):
    """The cleaned CSV of the app reads back as the same daily means."""
    w = window
    w.open_example()
    monkeypatch.setattr("cleanspex.ui.params_page.csv_save_path", lambda *a: str(tmp_path / "c.csv"))
    w.params_page.save_clean()
    back = pd.read_csv(tmp_path / "c.csv")
    d = w.session.daily
    assert len(back) == len(d) and list(back.columns) == list(d.columns)
    assert (back["Height mm"] - d["Height mm"]).abs().max() < 1e-9


def test_settings_and_theme(window, qtbot):
    from PySide6.QtWidgets import QApplication

    w = window
    w.prefs.set("theme", "dark")
    assert QApplication.instance().property("csx_theme") == "dark"
    w.prefs.set("theme", "light")
    assert QApplication.instance().property("csx_theme") == "light"
    w.show_page(6)
    assert w.stack.currentWidget() is w.settings_page


def test_defaults_of_a_new_experiment(window):
    """The chart defaults of the Settings are written there and a file opened afterwards
    starts with them."""
    w = window
    sp = w.settings_page
    sp.error.setCurrentIndex(sp.error.findData("sd"))
    sp.alpha.setCurrentIndex(sp.alpha.findData(0.01))
    sp.chart_font.setValue(11)
    sp.width_cm.setValue(25.0)
    sp.height_cm.setValue(9.5)
    p = w.prefs
    assert (p.get("chart_error"), p.get("stats_alpha"), p.get("chart_font_size")) == ("sd", 0.01, 11)
    assert (p.get("chart_width_cm"), p.get("chart_height_cm")) == (25.0, 9.5)
    w.open_example()
    cp = w.charts_page
    assert cp.error.currentData() == "sd" and cp.alpha.currentData() == 0.01
    assert cp.font.value() == 11 and cp.width_cm.value() == 25.0 and cp.height_cm.value() == 9.5
    assert not w.session.modified


def test_project_keeps_the_original_file(tmp_path):
    """The project holds the PlantEye file byte for byte, also when it is not UTF-8."""
    from cleanspex import project as prj

    raw = b"unit,timestamp,treatment,Height mm\n1:1:1,2024-03-01,Contr\xf4le,1\n"
    path = tmp_path / "p.cleanspex"
    prj.save(path, prj.Project(raw, {"source_name": "latin.csv", "excluded": {"1:1:1": ""}}))
    back = prj.load(path)
    assert back.csv == raw and back.source_name == "latin.csv"
    assert read_planteye(back.csv, back.source_name).raw.loc[0, "treatment"] == "Contrôle"
    (tmp_path / "broken.cleanspex").write_bytes(b"not a zip")
    with pytest.raises(prj.ProjectError):
        prj.load(tmp_path / "broken.cleanspex")
    import zipfile

    with zipfile.ZipFile(tmp_path / "odd.cleanspex", "w") as z:
        z.writestr(prj.DATA, raw)
        z.writestr(prj.STATE, '{"format": "one"}')
    with pytest.raises(prj.ProjectError):
        prj.load(tmp_path / "odd.cleanspex")


@pytest.mark.skipif(__import__("os").name != "posix", reason="POSIX permissions")
def test_project_file_permissions(tmp_path):
    """A project is readable as any file the user writes (not private like a temporary
    file), and keeps the permissions of the file it replaces."""
    import os
    import stat

    from cleanspex import project as prj

    path = tmp_path / "p.cleanspex"
    prj.save(path, prj.Project(b"unit,timestamp,treatment\n", {}))
    mask = os.umask(0)
    os.umask(mask)
    assert stat.S_IMODE(path.stat().st_mode) == 0o666 & ~mask
    path.chmod(0o640)
    prj.save(path, prj.Project(b"unit,timestamp,treatment\n", {}))
    assert stat.S_IMODE(path.stat().st_mode) == 0o640


def test_project_with_odd_settings(window, tmp_path):
    """Settings of the wrong kind (a file edited by hand) are ignored: the project opens."""
    import json
    import zipfile

    from cleanspex import project as prj
    from conftest import EXAMPLE

    path = tmp_path / "odd.cleanspex"
    state = {"format": 1, "parameters": "Height mm", "excluded": [SICK], "group_order": "x",
             "colors": 3, "pages": {"charts": [1, 2], "bench": {"mode": "value"}}}
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(prj.DATA, EXAMPLE.read_bytes())
        z.writestr(prj.STATE, json.dumps(state))
    w = window
    w.open_project(str(path))
    s = w.session
    assert s.has_daily() and s.params == s.data.main and s.excluded == {} and s.colors == {}
    assert s.page_state("bench") == {"mode": "value"} and s.page_state("charts") == {}
    assert s.project_path == str(path) and w.bench_page.mode.currentData() == "value"


def test_project_in_a_new_window(window, qtbot, tmp_path):
    """Options saved in a project come back in a window that has never seen them."""
    from cleanspex.ui.main_window import MainWindow

    w = window
    w.open_example()
    w.session.set_excluded(SICK, True, "sick")
    cp = w.charts_page
    cp.kind.setCurrentIndex(cp.kind.findData("pca"))
    cp.method.setCurrentIndex(cp.method.findData("dunn"))
    cp.update_all()
    bp = w.bench_page
    bp.mode.setCurrentIndex(bp.mode.findData("value"))
    rp = w.report_page
    rp.title.setText("Drought trial 2026")
    rp.table_boxes["growth"].setChecked(True)
    project = tmp_path / "trial.cleanspex"
    assert w._write_project(str(project))

    w2 = MainWindow(w.prefs)
    qtbot.addWidget(w2)
    w2.open_project(str(project))
    assert w2.session.excluded == {SICK: "sick"}
    assert w2.charts_page.kind.currentData() == "pca"
    assert w2.charts_page.method.currentData() == "dunn"
    assert w2.bench_page.mode.currentData() == "value"
    assert w2.report_page.title.text() == "Drought trial 2026"
    assert w2.report_page.table_boxes["growth"].isChecked()
    assert not w2.session.modified
    w2.session.set_modified(False)


def test_looking_is_not_changing(window):
    """Opening a file and visiting every page leaves it unmodified; reordering groups does not."""
    w = window
    w.open_example()
    for k in range(7):
        w.show_page(k)
    assert not w.session.modified
    lw = w.bench_page.order
    first = lw.item(0).text()
    lw.model().moveRow(lw.model().index(0, 0).parent(), 0, lw.model().index(0, 0).parent(), 3)
    assert w.session.order()[0] != first and w.session.modified


def test_tooltip_keeps_the_reason_whole(window):
    """The tooltip is rich text: a reason with < or & is shown as written."""
    w = window
    w.open_example()
    w.session.set_excluded(SICK, True, "height <5 cm & dry")
    tip = w.bench_page._tooltip(SICK)
    assert "height &lt;5 cm &amp; dry" in tip and tip.startswith(f"<b>{SICK}</b>")
    w.session.set_modified(False)


def test_mixed_fit_failure_is_reported(window, qtbot, monkeypatch):
    """A fit that stops with an error clears the status bar and tells the report, which
    would otherwise wait for it."""
    w = window
    w.open_example()
    shown = []
    monkeypatch.setattr("cleanspex.ui.charts_page.common.error",
                        lambda parent, msg, *a, **k: shown.append(msg))

    def broken(self, param):
        raise RuntimeError("no luck")

    monkeypatch.setattr("cleanspex.analysis.Analysis.mixed", broken)
    w.show_page(4)  # the report has the table of the mixed model: it asks for the fit
    qtbot.waitUntil(lambda: bool(shown), timeout=20000)
    assert "no luck" in shown[0]
    assert w.statusBar().currentMessage() == ""
    assert "could not be fitted" in w.report_page.summary.text()
    assert w.charts_page._mixed_parts[4].isEnabled()


def test_clicking_pots_leaves_hidden_pages_alone(window, monkeypatch):
    """A pot clicked on the bench map does not redraw the charts and tests of the hidden
    Charts page (on a large trial, seconds per click); the page draws them when shown."""
    w = window
    w.open_example()
    w.show_page(2)
    cp = w.charts_page
    drawn = []
    monkeypatch.setattr(cp.canvas, "redraw", lambda: drawn.append(1))
    for unit in (SICK, "1:1:1", SICK):
        _click_pot(w, unit)
    assert w.session.excluded == {"1:1:1": ""} and not drawn
    w.show_page(3)
    assert drawn
    a = cp.analysis()
    assert "1:1:1" not in a.i.selected and SICK in a.i.selected
    assert all(k[0] == w.session.version for k in cp.cache)  # results of older pots dropped
    w.session.set_modified(False)
