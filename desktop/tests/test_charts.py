"""Charts: every kind draws, saves as PNG, PDF and SVG, and the map finds the pots."""

import numpy as np
import pandas as pd
import pytest
from conftest import SICK
from matplotlib.colors import to_hex
from matplotlib.figure import Figure

from cleanspex.charts import bench_map, groups, multivariate as cmv, style, timecourse
from cleanspex.core import bench, daily as dl
from cleanspex.stats import compare, multivariate as mv


def test_palettes_as_web_app():
    npg = style.palette_colors("npg", 12)
    assert to_hex(npg[0]) == "#e64b35" and npg[10] == npg[0] and npg[0][3] == pytest.approx(0.8)
    assert style.palette_colors("okabe", 9)[8] == style.palette_colors("okabe", 1)[0]
    for n in (1, 2, 12):
        assert len(set(style.palette_colors("gray", n))) == n
    assert style.palette_colors("unknown", 2) == style.palette_colors("npg", 2)
    # R: gray.colors(3, 0.2, 0.7)
    assert style.gray_colors(3) == ["#333333", "#868686", "#B3B3B3"]


def test_label_colors():
    assert style.label_color(style.palette_colors("okabe", 4)[3]) == style.INK  # yellow
    assert style.label_color(style.palette_colors("gray", 3)[0]) == "#FFFFFF"
    assert style.label_color(style.palette_colors("npg", 1)[0]) == "#FFFFFF"
    light = style.palette_colors("gray", 2)[1]
    assert style.label_color(light) == style.INK and style.label_color(light, "#1E261D") == "#FFFFFF"


def test_colors_two_factors(daily):
    order = compare.default_order(dl.with_groups(daily, "both")["group"])
    design = compare.Design("Treatment", "Genotype", dl.group_levels(daily, "both"))
    cols = style.group_colors(order, "npg", design=design)
    by_trt = style.group_colors(["Control", "Drought", "Salt"], "npg")
    assert cols["Control × G1"] == cols["Control × G2"] == by_trt["Control"]
    assert style.panel_letter(0) == "A" and style.panel_letter(26) == "AA"


@pytest.fixture
def grouped(daily):
    g = dl.with_groups(daily, "treatment")
    return g, compare.default_order(g["group"])


def _save_all(fig, tmp_path, name):
    for ext in ("png", "pdf", "svg"):
        f = tmp_path / f"{name}.{ext}"
        style.save_figure(fig, str(f), dpi=100)
        head = f.read_bytes()[:5]
        assert head.startswith({"png": b"\x89PNG", "pdf": b"%PDF", "svg": b"<?xml"}[ext])


def test_time_course(grouped, daily, tmp_path):
    g, order = grouped
    params = ["Height mm", "PSRI", "Hue [0-20]"]
    means = dl.group_day_means(g, params, set(daily["unit"]))
    fig = Figure(figsize=(8, 6))
    opts = style.ChartOptions(show_plants=True, error="ci", ribbon=False)
    timecourse.draw_time_course(fig, means, params, order, opts, g, set(daily["unit"]),
                                stars={"Height mm": {daily["date"].max(): "**"}})
    assert len(fig.axes) == 3
    assert any(t.get_text() == "**" for t in fig.axes[0].texts)
    assert fig.axes[0].get_ylabel() == "Mean value [mm]" and fig.axes[1].get_ylabel() == "Mean value"
    _save_all(fig, tmp_path, "time")


def test_time_course_one_day_and_limits(grouped, daily):
    g, order = grouped
    one = g[g["date"] == g["date"].min()]
    means = dl.group_day_means(one, ["Height mm"], set(daily["unit"]))
    fig = Figure()
    timecourse.draw_time_course(fig, means, ["Height mm"], order, style.ChartOptions())
    assert fig.axes[0].lines  # a point per group
    fig = Figure()
    timecourse.draw_time_course(fig, means, [], order, style.ChartOptions())
    assert "Select at least one parameter" in fig.axes[0].texts[0].get_text()
    assert "At most 40" in style.panels_error(["p"] * 41) and not style.panels_error(["p"] * 40)


@pytest.mark.parametrize("kind", ["bars", "boxplot", "points"])
def test_group_chart(grouped, tmp_path, kind):
    g, order = grouped
    last = g[g["date"] == g["date"].max()].copy()
    last.loc[last["group"] == "Control", "group"] = "Contrôle €"  # accents and symbols
    order = ["Contrôle €"] + order[1:]
    letters = {"Height mm": {o: "ab" for o in order}}
    fig = Figure(figsize=(6, 4))
    groups.draw_group_chart(fig, last.rename(columns={"Height mm": "Altezza µm²"}),
                            ["Altezza µm²", "PSRI"], order,
                            style.ChartOptions(group_kind=kind),
                            letters={"Altezza µm²": letters["Height mm"]})
    assert any(t.get_gid() == "significance-letter" for t in fig.axes[0].texts)
    _save_all(fig, tmp_path, kind)


def test_group_chart_two_factors(daily, tmp_path):
    g = dl.with_groups(daily, "both")
    order = compare.default_order(g["group"])
    design = compare.Design("Treatment", "Genotype", dl.group_levels(daily, "both"))
    fig = Figure(figsize=(6, 4))
    groups.draw_group_chart(fig, g[g["date"] == g["date"].max()], ["Height mm"], order,
                            style.ChartOptions(design=design, group_kind="bars"))
    ax = fig.axes[0]
    assert [t.get_text() for t in ax.get_xticklabels()] == ["G1", "G2"]
    assert ax.get_legend().get_title().get_text() == "Treatment"


def test_multivariate_charts(grouped, tmp_path):
    g, order = grouped
    last = g[g["date"] == g["date"].max()]
    pars = ["Height mm", "Leaf area mm2", "NDVI average", "PSRI"]
    fig = Figure(figsize=(5, 5))
    cmv.draw_correlation(fig, mv.correlation(last, pars, order), style.ChartOptions())
    _save_all(fig, tmp_path, "corr")
    fig = Figure(figsize=(6, 5))
    cmv.draw_biplot(fig, mv.pca(last, pars, order), order, style.ChartOptions())
    _save_all(fig, tmp_path, "pca")
    assert cmv.short_names(["Height mm", "Height (mm)", "NDVI average"])["NDVI average"] == "NDVI average"
    assert cmv.short_names(["Leaf area mm2"]) == {"Leaf area mm2": "Leaf area"}


def test_bench_map(example, daily, tmp_path):
    g = dl.with_groups(daily, "treatment")
    order = compare.default_order(g["group"])
    pots = dl.with_groups(example.pot_table(), "treatment")
    units = set(daily["unit"])
    m = bench.map_values(g, "Height mm", daily["date"].max(), units)
    spec = bench_map.MapSpec(pots, style.group_colors(order), units - {SICK}, mode="resid",
                             values=dict(zip(m["unit"], m["resid"])), flagged={SICK: "x"},
                             scale_title="Deviation", labels="value", order=order)
    fig = Figure(figsize=(6, 5))
    layout = bench_map.draw_bench_map(fig, spec)
    assert len(layout.cells) == 48
    x0, y0, x1, y1 = layout.cells["1:3:2"]
    assert layout.pot_at((x0 + x1) / 2, (y0 + y1) / 2) == "1:3:2"
    assert layout.pot_at(-5, -5) is None and layout.pot_at(None, 1) is None
    _save_all(fig, tmp_path, "map")


def test_bench_map_several_benches():
    pots = pd.DataFrame({"unit": ["1:2:3", "2:2:3", "10:1:1"], "group": "A",
                         "posA": ["1", "2", "10"], "posX": [2, 2, 1], "posY": [3, 3, 1]})
    fig = Figure()
    layout = bench_map.draw_bench_map(fig, bench_map.MapSpec(pots, {"A": (1, 0, 0, 0.8)},
                                                             set(pots["unit"])))
    boxes = list(layout.cells.values())
    assert len({b for b in boxes}) == 3  # no overlap
    titles = [t.get_text() for t in layout.ax.texts if t.get_text().startswith("Bench")]
    assert titles == ["Bench 1", "Bench 2", "Bench 10"]
    assert bench_map.bench_order(["10", "2", "b", "1"]) == ["1", "2", "10", "b"]
    assert np.isfinite(bench_map.map_aspect(pots))


# --------------------------------------------------------------------------- report


def _report_without_charts(example, daily, notes: str):
    from cleanspex import report

    spec = report.example_spec(example, daily)
    spec.include = {k: False for k in report.FIGURE_KINDS}
    spec.notes = notes
    spec._figures = spec._tables = None
    return spec


def test_report_tables_stay_on_the_page(example, daily):
    """Without charts the tables start under the title and the notes of the first page:
    on every page every line stays above the bottom margin."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    from cleanspex import report

    spec = _report_without_charts(example, daily, "Aim of the trial and growth conditions. " * 80)
    pages = report.pages(spec)
    assert pages[0][0] == "tables" and len(pages) >= 2
    margin = report.MARGIN_CM / report.PAGE_CM[1]
    for i in range(len(pages)):
        fig = report.new_page_figure()
        report.draw_page(fig, spec, i, pages)
        renderer = FigureCanvasAgg(fig).get_renderer()
        lowest = min(t.get_window_extent(renderer).y0 for t in fig.texts[:-1])  # not the footer
        assert lowest / fig.bbox.height >= margin - 1e-3, f"page {i + 1} runs over the margin"


def test_report_notes_that_fill_the_first_page(example, daily):
    """Notes that leave no room for a table: the tables start on the second page."""
    from cleanspex import report

    spec = _report_without_charts(example, daily, "A long remark on the trial. " * 150)
    pages = report.pages(spec)
    assert pages[0] == ("tables", []) and pages[1][1]
    report.draw_page(report.new_page_figure(), spec, 0, pages)


def test_cache_dropped_while_a_fit_runs(example, daily):
    """The Charts page may empty the shared cache while a fit in the background stores its
    result: the result is still returned."""
    from cleanspex import report
    from cleanspex.analysis import Analysis

    class Forgetful(dict):
        def __setitem__(self, key, value):  # emptied as soon as it is written
            pass

    a = report.example_spec(example, daily).analysis
    b = Analysis(a.i, a.s, Forgetful())
    assert b.day_result(a.s.params[0]).tested()
