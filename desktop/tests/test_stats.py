"""Statistics: tests between groups, per day, growth and AUC, mixed model (against lme4),
correlation and PCA, export for R and Python."""

import shutil
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest
from conftest import SICK, r_reference
from scipy import stats

from cleanspex.core import daily as dl
from cleanspex.stats import compare, daily_tests, growth, mixed, multivariate, stat_export

DAY = pd.Timestamp("2024-03-01")


# --------------------------------------------------------------------------- compare

def test_letters_and_tukey():
    rng = np.random.default_rng(1)
    groups = {"A": rng.normal(10, 1, 8), "B": rng.normal(10.2, 1, 8), "C": rng.normal(20, 1, 8)}
    r = compare.compare_groups(groups, "x")
    f, p = stats.f_oneway(*groups.values())
    assert r.anova_F == pytest.approx(f) and r.anova_p == pytest.approx(p)
    assert r.letters["A"] == r.letters["B"] and r.letters["C"] != r.letters["A"]
    assert r.letters["C"] == "a"  # highest mean first
    assert len(r.posthoc) == 3


# ptukey(q, k, df, lower.tail = FALSE) in R 4
R_PTUKEY = [(3.5, 3, 20, 0.0558918490820594), (2, 2, 9, 0.190947117169764),
            (4.5, 4, 45, 0.0136253205671442), (0.8, 6, 370, 0.993143035186012),
            (6, 3, 801, 7.31616868031582e-05), (3.3, 5, 5000, 0.134497684341931),
            (10, 12, 100, 1.40022800021455e-08)]


def test_studentized_range_as_r():
    from cleanspex.stats.ptukey import studentized_range_sf

    for q, k, df, p in R_PTUKEY:
        assert studentized_range_sf(q, k, df) == pytest.approx(p, rel=1e-6, abs=1e-11)
    # all the values at once, and against scipy (which integrates adaptively)
    q = np.array([[0.5, 2.0, 3.6], [4.2, 7.0, 0.0]])
    got = studentized_range_sf(q, 4, 30)
    assert got.shape == q.shape and got[1, 2] == 1.0
    assert got == pytest.approx(stats.studentized_range.sf(q, 4, 30), abs=1e-7)
    out = studentized_range_sf(np.array([np.inf, np.nan]), 3, 12)
    assert out[0] == 0.0 and np.isnan(out[1])


def test_tukey_as_scipy():
    from cleanspex.stats.ptukey import tukey_hsd

    rng = np.random.default_rng(4)
    data = [rng.normal(m, 1.0, n) for m, n in ((10, 5), (11, 8), (10.4, 6), (13, 9))]
    diff, p = tukey_hsd(data)
    ref = stats.tukey_hsd(*data)
    assert diff == pytest.approx(ref.statistic) and p == pytest.approx(ref.pvalue, abs=1e-7)


def test_kruskal_holm():
    groups = {"A": np.arange(8.0), "B": np.arange(8.0) + 20, "C": np.arange(8.0) + 40}
    r = compare.compare_groups(groups, "x", method="dunn")
    assert r.kruskal_p == pytest.approx(stats.kruskal(*groups.values()).pvalue)
    raw = [stats.mannwhitneyu(groups[a], groups[b]).pvalue for a, b in (("A", "B"), ("A", "C"), ("B", "C"))]
    assert r.posthoc["p_adj"].tolist() == pytest.approx(compare.holm(raw))
    assert len(set(r.letters.values())) == 3


def test_compare_edge_cases():
    assert "two or more" in compare.compare_groups({"A": [1.0], "B": [2.0]}).note
    assert "identical" in compare.compare_groups({"A": [1.0, 1.0], "B": [1.0, 1.0]}).note
    r = compare.compare_groups({"A": [1.0, 2.0, 3.0], "B": [4.0, 5.0, 6.0], "C": [9.0]})
    assert "single plant" in r.note and r.n_groups == 3 and np.isfinite(r.anova_p)


def test_holm_keeps_nan():
    out = compare.holm([0.01, np.nan, 0.04])
    assert out[0] == pytest.approx(0.02) and np.isnan(out[1]) and out[2] == pytest.approx(0.04)


def test_two_way_matches_statsmodels():
    import statsmodels.formula.api as smf
    from statsmodels.stats.anova import anova_lm

    rng = np.random.default_rng(3)
    rows = []
    for a in ("C", "D"):
        for b in ("G1", "G2", "G3"):
            n = 4 if (a, b) != ("D", "G3") else 6  # unbalanced
            for v in rng.normal(10 + (a == "D") * 2 + (b == "G2"), 1, n):
                rows.append({"a": a, "b": b, "y": v})
    df = pd.DataFrame(rows)
    design = compare.Design("Treatment", "Genotype",
                            {f"{a} × {b}": (a, b) for a, b in zip(df["a"], df["b"])})
    groups = {f"{a} × {b}": g["y"].to_numpy() for (a, b), g in df.groupby(["a", "b"])}
    table, df_res = compare.two_way_anova(groups, design)
    ref = anova_lm(smf.ols("y ~ C(a) * C(b)", df).fit(), typ=2)
    assert table["statistic"].tolist() == pytest.approx(ref["F"].iloc[:3].tolist())
    assert table["p"].tolist() == pytest.approx(ref["PR(>F)"].iloc[:3].tolist())
    assert df_res == ref["df"].iloc[3]


def test_default_order():
    assert compare.default_order(["T10", "T2", "Control", "b"]) == ["Control", "b", "T2", "T10"]
    both = ["Salt × G2", "Control × G2", "Control × G1"]
    assert compare.default_order(both)[:2] == ["Control × G1", "Control × G2"]


# --------------------------------------------------------------------------- per day

def test_tests_per_day(daily):
    g = dl.with_groups(daily, "treatment")
    order = compare.default_order(g["group"])
    days = sorted(daily["date"].unique())
    t = daily_tests.tests_per_day(g, "Height mm", days, set(daily["unit"]), order)
    assert len(t.results) == 6
    assert t.p_adj == pytest.approx(compare.holm([r.anova_p for r in t.results]))
    # differences grow with the stress (between plants the border effect is large, so one
    # day alone, after Holm, is just at the limit: the mixed model sees it clearly)
    assert t.results[-1].anova_p < 0.05 < t.results[0].anova_p
    assert t.p_adj[-1] == pytest.approx(0.05, abs=0.005)
    table = daily_tests.day_tests_table([t])
    assert len(table) == 6 and "p (Holm across days)" in table.columns


def test_significant_days():
    d = _linear_daily()
    d.loc[d["group"] == "B", "v"] += np.repeat([0.0, 0.3, -0.2, 0.1], 5)  # plants differ a little
    t = daily_tests.tests_per_day(d, "v", sorted(d["date"].unique()), set(d["unit"]), ["A", "B"])
    sig = t.significant()
    assert DAY not in sig  # same start
    assert all(day in sig for day in sorted(d["date"].unique())[2:])
    assert t.letters()[sorted(d["date"].unique())[-1]] == {"B": "a", "A": "b"}


def test_tests_per_day_two_factors(daily):
    g = dl.with_groups(daily, "both")
    design = compare.Design("Treatment", "Genotype", dl.group_levels(daily, "both"))
    order = compare.default_order(g["group"])
    t = daily_tests.tests_per_day(g, "Height mm", sorted(daily["date"].unique()),
                                  set(daily["unit"]), order, design=design)
    assert set(t.two_way_adj) == {"Treatment", "Genotype", "Treatment × Genotype"}
    assert not t.results[0].two_way.empty


# --------------------------------------------------------------------------- growth

def _linear_daily():
    rows = []
    for i, (grp, slope) in enumerate([("A", 1.0)] * 4 + [("B", 2.0)] * 4):
        for d in range(5):
            rows.append({"unit": f"u{i}", "date": DAY + pd.Timedelta(days=d), "group": grp,
                         "v": 10.0 + slope * d})
    return pd.DataFrame(rows)


def test_growth_known_values():
    d = _linear_daily()
    gr = growth.per_plant_growth(d, "v", DAY, DAY + pd.Timedelta(days=4), set(d["unit"]))
    a = gr.table[gr.table["group"] == "A"].iloc[0]
    assert a["agr"] == pytest.approx(1.0) and a["auc"] == pytest.approx(10 * 4 + 0.5 * 16)
    b = gr.table[gr.table["group"] == "B"].iloc[0]
    assert b["rgr"] == pytest.approx(stats.linregress(range(5), np.log(10 + 2.0 * np.arange(5))).slope)
    assert not gr.notes


def test_growth_missing_end_day():
    d = _linear_daily()
    d = d[~((d["unit"] == "u0") & (d["date"] == DAY + pd.Timedelta(days=4)))]
    gr = growth.per_plant_growth(d, "v", DAY, DAY + pd.Timedelta(days=4), set(d["unit"]))
    assert np.isnan(gr.table.set_index("unit").at["u0", "auc"])
    assert np.isfinite(gr.table.set_index("unit").at["u0", "agr"])
    assert any("first or the last day" in n for n in gr.notes)


def test_growth_notes_by_metric():
    """Each note goes with its own metric (the report puts it under the right chart)."""
    d = _linear_daily()
    d.loc[d.index[0], "v"] = -1.0  # not all positive: no relative growth rate
    d = d[~((d["unit"] == "u1") & (d["date"] == DAY))]  # u1 has no first day: no area
    gr = growth.per_plant_growth(d, "v", DAY, DAY + pd.Timedelta(days=4), set(d["unit"]))
    assert len(gr.notes_of("auc")) == 1 and "first or the last day" in gr.notes_of("auc")[0]
    assert len(gr.notes_of("rgr")) == 1 and "positive" in gr.notes_of("rgr")[0]
    assert gr.notes_of("agr") == [] and gr.notes == gr.notes_of("auc") + gr.notes_of("rgr")
    short = growth.per_plant_growth(d, "v", DAY, DAY, set(d["unit"]))
    assert all(short.notes_of(m) == short.notes for m in growth.METRICS)


def test_growth_example(daily):
    g = dl.with_groups(daily, "treatment")
    gr = growth.per_plant_growth(g, "Height mm", daily["date"].min(), daily["date"].max(),
                                 set(daily["unit"]))
    sick = gr.table.set_index("unit").loc[SICK]
    others = gr.table[(gr.table["group"] == "Control") & (gr.table["unit"] != SICK)]
    assert sick["agr"] < others["agr"].min()
    order = compare.default_order(g["group"])
    r = compare.compare_groups(daily_tests.values_by_group(gr.table, "agr", order), "AGR", order)
    assert r.anova_p < 0.05


# --------------------------------------------------------------------------- mixed model vs lme4

CASES = {
    "treatment": ("treatment", "Height mm", False),
    "both_log": ("both", "Leaf area mm2", True),
    "genotype_psri": ("genotype", "PSRI", False),
}
TERMS = {"g": None, "a": "Treatment", "b": "Genotype", "day": "Day"}


def _fit_case(daily, name):
    by, param, log = CASES[name]
    g = dl.with_groups(daily, by)
    design = compare.Design("Treatment", "Genotype", dl.group_levels(daily, by)) if by == "both" else None
    factor = {"treatment": "Treatment", "genotype": "Genotype"}.get(by, "Group")
    return mixed.fit_mixed(g, param, set(daily["unit"]), design=design, factor_name=factor,
                           log_scale=log), factor


@pytest.mark.parametrize("name", list(CASES))
def test_mixed_matches_lme4(daily, name):
    res, factor = _fit_case(daily, name)
    names = dict(TERMS, g=factor)
    terms = r_reference(f"mixed_{name}_terms.csv")
    ref_names = [" × ".join(names[f] for f in t.split(":")) for t in terms["term"]]
    assert res.terms["term"].tolist() == ref_names
    assert res.terms["df"].tolist() == terms["df"].tolist()
    # the same profiled likelihood as lme4: equal up to rounding (variances up to the
    # tolerance of lme4's own optimiser)
    np.testing.assert_allclose(res.terms["chi2"], terms["chi2"], rtol=1e-8, atol=1e-8)
    info = r_reference(f"mixed_{name}_info.csv").iloc[0]
    assert res.loglik == pytest.approx(info["loglik_ml"], rel=1e-10)
    assert res.plant_var == pytest.approx(info["plant_var"], rel=1e-5)
    assert res.resid_var == pytest.approx(info["resid_var"], rel=1e-5)
    assert res.notes == []


def test_mixed_means_match_lme4(daily):
    res, _f = _fit_case(daily, "treatment")
    ref = r_reference("mixed_treatment_means.csv")
    ref["date"] = pd.to_datetime(ref["day"])
    m = res.means.merge(ref.rename(columns={"g": "group"}), on=["date", "group"], suffixes=("", "_r"))
    assert len(m) == 18
    np.testing.assert_allclose(m["mean"], m["mean_r"], rtol=1e-9)
    np.testing.assert_allclose(m["se"], m["se_r"], rtol=1e-5)


def test_mixed_letters_and_log(daily):
    res, _f = _fit_case(daily, "treatment")
    last = daily["date"].max()
    assert len(set(res.letters[last].values())) == 3  # the three treatments differ at the end
    assert set(res.letters[daily["date"].min()].values()) == {"a"}
    pairs = mixed.pairwise_table([res])  # the table of the Mixed model tab
    assert len(pairs) == 3 * 6 and {"group1", "group2", "diff", "se", "p_adj"} <= set(pairs.columns)
    assert pairs["date"].iloc[0] == daily["date"].min().strftime("%Y-%m-%d")
    res_log, _f = _fit_case(daily, "both_log")
    assert res_log.log_scale and {"ratio", "se_log"} <= set(res_log.pairwise.columns)
    assert res_log.formula.startswith("log(Leaf area mm2)")
    g = dl.with_groups(daily, "treatment")
    neg = mixed.fit_mixed(g, "PSRI", set(daily["unit"]), log_scale=True)
    assert not neg.log_scale and any("positive" in n for n in neg.notes)


def test_mixed_too_few(daily):
    g = dl.with_groups(daily, "treatment")
    r = mixed.fit_mixed(g, "Height mm", list(daily["unit"].unique()[:3]))
    assert not r.ok() and r.notes


def test_mixed_missing_cells(daily):
    """A group missing on a day: the design is reduced to full rank, the model still fits."""
    g = dl.with_groups(daily, "treatment")
    first = daily["date"].min()
    g = g[~((g["group"] == "Salt") & (g["date"] == first))]
    r = mixed.fit_mixed(g, "Height mm", set(daily["unit"]))
    assert r.ok() and r.terms.loc[r.terms["term"] == "Group × Day", "df"].iloc[0] == 9
    assert not ((r.means["group"] == "Salt") & (r.means["date"] == first)).any()


# --------------------------------------------------------------------------- multivariate

def test_correlation_and_pca(daily):
    g = dl.with_groups(daily, "treatment")
    last = g[g["date"] == g["date"].max()]
    pars = ["Height mm", "Leaf area mm2", "Digital biomass", "NDVI average", "PSRI"]
    order = compare.default_order(g["group"])
    c = multivariate.correlation(last, pars, order)
    assert c.r.at["Height mm", "Leaf area mm2"] > 0.8 and len(c.table()) == 10
    p = multivariate.pca(last, pars, order)
    assert not p.is_empty() and p.explained.sum() == pytest.approx(1.0)
    assert (p.loadings.abs() <= 1 + 1e-9).all().all() and len(p.scores) == 48
    assert multivariate.ellipse_points(p.scores["PC1"], p.scores["PC2"]) is not None


def test_multivariate_notes():
    u = pd.DataFrame({"unit": list("abc"), "group": "A", "x": [1, 2, 3], "y": [1, 1, 1]})
    c = multivariate.correlation(u, ["x", "y"], ["A"])
    assert c.is_empty() and c.notes
    assert multivariate.pca(u, ["x", "y"], ["A"]).is_empty()


# --------------------------------------------------------------------------- export for R and Python

def _export(daily, tmp_path, by="both"):
    g = dl.with_groups(daily, by)
    order = compare.default_order(g["group"])
    data = stat_export.long_data(g, ["Height mm", "PSRI"], set(daily["unit"]) - {SICK}, by, order)
    return data, stat_export.write(data, tmp_path / "example_long.csv")


def test_export_files(daily, tmp_path):
    data, files = _export(daily, tmp_path)
    assert [f.name for f in files] == ["example_long.csv", "example_analysis.R", "example_analysis.py"]
    frame = pd.read_csv(files[0])
    assert len(frame) == 47 * 6 * 2 and SICK not in set(frame["plant"])
    assert data.factors == ["treatment", "genotype"] and data.levels["treatment"][0] == "Control"
    r = files[1].read_text()
    assert "lmer(value ~ treatment * genotype * day + (1 | plant)" in r
    # an edited script is never replaced
    files[1].write_text("# mine\n")
    _d, again = _export(daily, tmp_path)
    assert again[1].name == "example_analysis_2.R"


def test_export_keeps_names_as_written(daily, tmp_path):
    """Treatments coded 01, 02, 03 and a genotype called NA reach the scripts as written:
    read.csv and pandas would make them 1, 2, 3 and missing values."""
    d = daily.copy()
    codes = {t: f"{i:02d}" for i, t in enumerate(sorted(d["treatment"].unique()), 1)}
    d["treatment"] = d["treatment"].map(codes)
    d["genotype"] = d["genotype"].where(d["genotype"] != sorted(d["genotype"].unique())[0], "NA")
    g = dl.with_groups(d, "both")
    data = stat_export.long_data(g, ["Height mm"], set(d["unit"]), "both",
                                 compare.default_order(g["group"]))
    files = stat_export.write(data, tmp_path / "coded_long.csv")
    # Python: the script up to its first function, as it reads the data
    head = files[2].read_text().split("\ndef fit(")[0]
    ns = {"__file__": str(files[2])}
    exec(compile(head, str(files[2]), "exec"), ns)
    read = ns["data"]
    assert list(read["treatment"].cat.categories) == ["01", "02", "03"]
    assert read["treatment"].notna().all() and read["genotype"].notna().all()
    assert (read["genotype"] == "NA").sum() == len(read) // 2
    if shutil.which("Rscript") is None:
        return
    # R: the lines that read the data and make the factors (no package needed)
    lines = files[1].read_text().splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.startswith("data <- read.csv("))
    end = next(i for i, ln in enumerate(lines) if ln.startswith("analyse <- function"))
    script = tmp_path / "read.R"
    script.write_text("\n".join(lines[start:end]) + '\ncat(levels(data$treatment), '
                      'sum(is.na(data$treatment)), sum(is.na(data$genotype)), '
                      'sum(data$genotype == "NA"), "\\n")\n')
    out = subprocess.run(["Rscript", script.name], cwd=tmp_path, capture_output=True, text=True,
                         timeout=120)
    assert out.returncode == 0, out.stderr
    assert out.stdout.split() == ["01", "02", "03", "0", "0", str(len(read) // 2)]


@pytest.mark.skipif(shutil.which("Rscript") is None, reason="R not installed")
def test_export_r_script_runs(daily, tmp_path):
    ok = subprocess.run(["Rscript", "-e", "quit(status = !requireNamespace('lmerTest', quietly = TRUE))"])
    if ok.returncode:
        pytest.skip("lmerTest not installed")
    _data, files = _export(daily, tmp_path, by="treatment")
    out = subprocess.run(["Rscript", str(files[1])], capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stderr
    assert "Height mm" in out.stdout and "treatment:day" in out.stdout
    assert "Not analysed" not in out.stdout


def test_export_python_script_runs(daily, tmp_path):
    _data, files = _export(daily, tmp_path)
    out = subprocess.run([sys.executable, str(files[2])], capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stderr
    assert "treatment:genotype:day_f" in out.stdout and "not analysed" not in out.stdout


def test_app_runs_without_statsmodels():
    """The app does not need statsmodels (left out of the built app): the whole self-test
    runs with it blocked."""
    code = ("import sys; sys.modules['statsmodels'] = None\n"
            "from cleanspex.app import self_test\n"
            "sys.exit(self_test())")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=300,
                         env={**__import__("os").environ, "QT_QPA_PLATFORM": "offscreen"})
    assert out.returncode == 0, out.stderr[-2000:]
    assert out.stdout.startswith("OK")
