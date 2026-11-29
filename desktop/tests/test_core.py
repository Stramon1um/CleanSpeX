"""Reading, daily means, grouping, map values and outliers: the cases of the web app
(tests/run_tests.R) and the same numbers as the R functions on the example data."""

import numpy as np
import pandas as pd
import pytest
from conftest import EXAMPLE, SICK, r_reference

from cleanspex.core import bench, daily as dl
from cleanspex.core.planteye import (PlantEyeError, count_non_numeric, example_path,
                                     param_unit, parse_dates, read_planteye)

HDR = "unit,timestamp,treatment,genotype,Height mm"
DAY = pd.Timestamp("2024-03-01")


# --------------------------------------------------------------------------- metadata

def test_metadata_kept_as_written(csv_file):
    x = read_planteye(csv_file([HDR, "1:1:1,2024-03-01,T,001,1", "1:1:2,2024-03-01,F,002,2"]))
    assert set(x.raw["treatment"]) == {"T", "F"}
    assert set(x.raw["genotype"]) == {"001", "002"}
    x = read_planteye(csv_file([HDR, "1:1:1,2024-03-01,01,A,1", "1:1:2,2024-03-01,02,A,2"]))
    assert set(x.raw["treatment"]) == {"01", "02"}
    x = read_planteye(csv_file([HDR, "1:1:1,2024-03-01,NA,A,1", "1:1:2,2024-03-01,K,A,2"]))
    assert set(x.raw["treatment"]) == {"NA", "K"}
    x = read_planteye(csv_file([HDR, "1:1:1,2024-03-01,,A,1", "1:1:2,2024-03-01,K,A,2"]))
    assert "(none)" in set(x.raw["treatment"])


def test_short_rows_are_empty(csv_file):
    x = read_planteye(csv_file([HDR, "1:1:1,2024-03-01,C"]))
    assert x.raw.loc[0, "genotype"] == "" and x.raw.loc[0, "Height mm"] == ""


# --------------------------------------------------------------------------- daily means

def test_daily_mean_and_scans(csv_file):
    x = read_planteye(csv_file([HDR, "1:1:1,2024-03-01,C,A,1.5", "1:1:1,2024-03-01 12:00,C,A,2.5",
                                "1:1:2,2024-03-01,C,A,NA", "1:1:3,2024-03-01,C,A,"]))
    d = dl.daily_mean_per_plant(x.raw, ["Height mm"])
    assert d["Height mm"].iloc[0] == 2 and d["n_scans"].iloc[0] == 2
    assert d["Height mm"].iloc[1:3].isna().all()


def test_group_mean_and_se():
    d = pd.DataFrame({"unit": ["a", "b"], "date": DAY, "group": "C", "v": [10.0, 30.0]})
    a = dl.group_day_means(d, ["v"], ["a", "b"])
    assert a["mean"].iloc[0] == 20 and abs(a["se"].iloc[0] - 10) < 1e-9 and a["n"].iloc[0] == 2


# --------------------------------------------------------------------------- dates

def test_dates():
    p = parse_dates(["03/04/2024", "03/05/2024"])
    assert p.ambiguous and p.dates.iloc[0] == pd.Timestamp("2024-04-03")
    p = parse_dates(["03/15/2024", "03/16/2024"])
    assert not p.ambiguous and p.dates.iloc[0] == pd.Timestamp("2024-03-15")
    p = parse_dates(["25/03/2024", "26/03/2024"])
    assert not p.ambiguous and p.dates.iloc[0] == pd.Timestamp("2024-03-25")
    p = parse_dates(["2024-03-01 08:00:00", "2024-03-02", "boh"])
    assert p.dates.isna().tolist() == [False, False, True]
    assert parse_dates(["15.03.2024"]).dates.iloc[0] == pd.Timestamp("2024-03-15")
    assert parse_dates(["15-03-2024"]).dates.iloc[0] == pd.Timestamp("2024-03-15")
    assert parse_dates(["boh", "", "mah"]).dates.isna().all()
    assert parse_dates(["2024-02-30"]).dates.isna().all()
    assert parse_dates(["1850-01-01"]).dates.isna().all()


def test_unreadable_dates(csv_file):
    with pytest.raises(PlantEyeError) as e:
        read_planteye(csv_file([HDR, "1:1:1,boh,C,A,1"]))
    assert e.value.code == "date"
    x = read_planteye(csv_file([HDR, "1:1:1,2024-03-01,C,A,1", "1:1:2,boh,C,A,1"]))
    assert x.bad_dates == 1 and len(x.raw) == 1


def test_required_columns_and_units(csv_file):
    with pytest.raises(PlantEyeError) as e:
        read_planteye(csv_file(["unit,timestamp,Height mm", "1:1:1,2024-03-01,1"]))
    assert e.value.code == "cols" and "treatment" in str(e.value)
    with pytest.raises(PlantEyeError) as e:
        read_planteye(csv_file([HDR, "1:1,2024-03-01,C,A,1"]))
    assert e.value.code == "unit"


# --------------------------------------------------------------------------- encodings

def test_latin1_and_bom(csv_file):
    raw = (b"unit,timestamp,treatment,Altezza \xb5m\n1:1:1,2024-03-01,Contr\xf4le,1\n")
    x = read_planteye(csv_file(raw))
    assert x.raw.loc[0, "treatment"] == "Contrôle" and "Altezza µm" in x.raw.columns
    assert x.latin1
    raw = b"\xef\xbb\xbf" + "unit,timestamp,treatment,X\n1:1:1,2024-03-01,Contrôle,1\n".encode()
    x = read_planteye(csv_file(raw))
    assert x.raw.columns[0] == "unit" and x.raw.loc[0, "treatment"] == "Contrôle"
    assert not x.latin1


def test_non_numeric(csv_file):
    x = read_planteye(csv_file(["unit,timestamp,treatment,Height mm,Note",
                                '1:1:1,2024-03-01,C,"1,5",ciao', "1:1:2,2024-03-01,C,2.5,",
                                "1:1:3,2024-03-01,C,NA,NaN"]))
    assert count_non_numeric(x.raw, ["Height mm", "Note", "absent"]) == {"Height mm": 1, "Note": 1}


def test_units_of_parameters():
    names = ["Height mm", "NDVI average", "Digital biomass", "PSRI", "Leaf area mm2",
             "Height (mm)", "Mass g"]
    assert [param_unit(n) for n in names] == ["mm", "", "", "", "mm2", "mm", "g"]


# --------------------------------------------------------------------------- example data

def test_example_bundled_copy():
    assert example_path().read_bytes() == EXAMPLE.read_bytes()


def test_example(example, daily):
    assert len(example.main) == 5 and len(example.dist) == 4
    assert len(daily) == 48 * 6 and (daily["n_scans"] == 2).all()
    assert not count_non_numeric(example.raw, example.parameters) and example.bad_dates == 0
    long = dl.to_long(daily, example.parameters)
    assert len(long) == len(daily) * len(example.parameters)
    assert list(long["parameter"].iloc[:9]) == example.parameters


def test_grouping(example, daily):
    assert dl.has_genotypes(example.raw)
    assert not dl.has_genotypes(pd.DataFrame({"genotype": ["A", "A"]}))
    assert not dl.has_genotypes(pd.DataFrame({"treatment": ["C"]})) and not dl.has_genotypes(None)
    gx = pd.DataFrame({"treatment": ["C", "C", "D"], "genotype": ["G1", "", None]})
    assert list(dl.group_labels(gx, "genotype")) == ["G1", "(none)", "(none)"]
    assert list(dl.group_labels(gx, "both")) == ["C × G1", "C × (none)", "D × (none)"]
    assert list(dl.group_labels(gx)) == ["C", "C", "D"]
    g = dl.with_groups(daily, "both")
    a = dl.group_day_means(g, ["Height mm"], set(daily["unit"]))
    assert a["group"].nunique() == 6 and (a["n"] == 8).all()
    assert set(daily["treatment"]) == {"Control", "Drought", "Salt"}


def test_g_alias_kept(csv_file):
    x = read_planteye(csv_file(["unit,timestamp,treatment,genotype,g_alias,Height mm",
                                "1:1:1,2024-03-01,C,001,Linea A,1"]))
    d = dl.daily_mean_per_plant(x.raw, ["Height mm"])
    assert d["g_alias"].tolist() == ["Linea A"] and dl.daily_parameters(d) == ["Height mm"]
    assert "g_alias" in dl.to_long(d, ["Height mm"]).columns


def test_csv_format(tmp_path):
    df = pd.DataFrame({"unit": ["1:1:1", "a,b"], "date": [DAY, DAY], "treatment": ['x"y', "z"],
                       "v": [1 / 3, np.nan]})
    f = tmp_path / "o.csv"
    dl.write_csv(df, f)
    text = f.read_text(encoding="utf-8").splitlines()
    assert text[0] == "unit,date,treatment,v"
    assert text[1] == '1:1:1,2024-03-01,"x""y",0.333333333333333'
    assert text[2] == '"a,b",2024-03-01,z,'


def test_final_dataset(daily):
    units = sorted(set(daily["unit"]) - {SICK})
    wide = dl.final_dataset(daily, units)
    assert SICK not in set(wide["unit"]) and len(wide) == 47 * 6
    long = dl.final_dataset(daily, units, long=True)
    assert len(long) == len(wide) * len(dl.daily_parameters(daily))


# --------------------------------------------------------------------------- bench map

def _md():
    return pd.DataFrame({"unit": list("abcd"), "date": DAY, "group": ["A", "A", "B", "B"],
                         "v": [10, 20, 5, np.nan]})


def test_map_values():
    mv = bench.map_values(_md(), "v", DAY, list("abcd"))
    assert mv["resid"].tolist()[:3] == [-5, 5, 0] and np.isnan(mv["resid"].iloc[3])
    mv = bench.map_values(_md(), "v", DAY, ["a", "c"])
    assert mv["resid"].tolist()[:3] == [0, 10, 0]
    assert bench.map_values(_md(), "v", DAY, ["c"])["resid"].iloc[:2].isna().all()
    assert len(bench.map_values(_md(), "v", pd.Timestamp("2024-03-09"), ["a"])) == 0


def test_resid_cap():
    assert bench.resid_cap([-1, -0.5, 0, 0.5, 1, -100]) < 10
    assert bench.resid_cap([0, 0]) == 1


# --------------------------------------------------------------------------- outliers

@pytest.mark.parametrize("by", dl.GROUP_BY)
def test_sick_plant_is_the_outlier(daily, by):
    g = dl.with_groups(daily, by)
    fl = bench.find_outliers(g, "Height mm", set(daily["unit"]))
    sick = fl[fl["unit"] == SICK]
    assert len(fl) and fl["unit"].iloc[0] == SICK
    # it gets sick on the fourth day: flagged from that day, never before
    assert sick["date"].min() == pd.Timestamp("2026-03-05")
    assert set(sick["type"]) == {"level", "jump"}
    # with 8 plants per group (treatment x genotype) two healthy plants come out just
    # beyond the limit on one day; with 16 plants per group nothing else is flagged
    others = fl[fl["unit"] != SICK]
    assert others.empty if by != "both" else (others["z"].abs() < 4).all()


def test_outlier_details(daily):
    g = dl.with_groups(daily, "both")
    units = set(daily["unit"])
    fl = bench.find_outliers(g, "Height mm", units)
    assert set(fl["type"]) == {"level", "jump"} and (fl["z"] < 0).all()
    gt = dl.with_groups(daily, "treatment")
    assert bench.find_outliers(gt, "Height mm", units - {SICK}).empty
    assert bench.find_outliers(g, "absent", units).empty
    assert bench.find_outliers(g, "Height mm", set()).empty
    assert SICK in set(bench.find_outliers(g, "PSRI", units)["unit"])


def _synthetic():
    rows = []
    for d in (0, 1):
        for i in range(12):
            rows.append({"unit": f"u{i + 1:02d}", "date": DAY + pd.Timedelta(days=d),
                         "group": "ABC"[i // 4], "v": 100.0 + i % 4})
    return pd.DataFrame(rows)


def test_outliers_synthetic():
    od = _synthetic()
    od.loc[(od["unit"] == "u01") & (od["date"] == DAY + pd.Timedelta(days=1)), "v"] = 160
    fo = bench.find_outliers(od, "v", set(od["unit"]))
    assert set(fo["type"]) == {"level", "jump"} and (fo["unit"] == "u01").all()
    assert bench.find_outliers(od, "v", {"u01", "u02", "u05", "u06", "u09", "u10"}).empty
    od["v"] = 100.0
    od.loc[od["unit"] == "u01", "v"] = 150
    assert "u01" in set(bench.find_outliers(od, "v", set(od["unit"]))["unit"])
    od["v"] = 100.0
    assert bench.find_outliers(od, "v", set(od["unit"])).empty


# --------------------------------------------------------------------------- parity with R

def test_parity_daily(daily):
    ref = r_reference("daily.csv")
    ref["date"] = pd.to_datetime(ref["date"])
    assert list(ref.columns) == list(daily.columns)
    pd.testing.assert_frame_equal(daily.reset_index(drop=True), ref, check_dtype=False,
                                  rtol=1e-12)


SELECTIONS = {"all": lambda u: u, "nosick": lambda u: u - {SICK}}


@pytest.mark.parametrize("by", dl.GROUP_BY)
@pytest.mark.parametrize("sel", list(SELECTIONS))
def test_parity_group_means(daily, by, sel):
    units = SELECTIONS[sel](set(daily["unit"]))
    py = dl.group_day_means(dl.with_groups(daily, by), dl.daily_parameters(daily), units)
    ref = r_reference(f"groupmeans_{by}_{sel}.csv").rename(columns={"treatment": "group"})
    ref["date"] = pd.to_datetime(ref["date"])
    key = ["param", "date", "group"]
    m = py.merge(ref, on=key, suffixes=("", "_r"), how="outer", indicator=True)
    assert (m["_merge"] == "both").all()
    np.testing.assert_allclose(m["mean"], m["mean_r"], rtol=1e-12)
    np.testing.assert_allclose(m["se"].fillna(0), m["se_r"], rtol=1e-10)
    assert (m["n"] == m["n_r"]).all()


@pytest.mark.parametrize("by", dl.GROUP_BY)
@pytest.mark.parametrize("sel", list(SELECTIONS))
def test_parity_outliers(daily, by, sel):
    units = SELECTIONS[sel](set(daily["unit"]))
    g = dl.with_groups(daily, by)
    ref = r_reference(f"outliers_{by}_{sel}.csv")
    for p in dl.daily_parameters(daily):
        py = bench.find_outliers(g, p, units)
        r = ref[ref["param"] == p].reset_index(drop=True)
        assert len(py) == len(r), p
        assert py["unit"].tolist() == r["unit"].tolist(), p
        assert py["type"].tolist() == r["type"].tolist(), p
        assert py["date"].dt.strftime("%Y-%m-%d").tolist() == r["date"].tolist(), p
        np.testing.assert_allclose(py["z"].to_numpy(float), r["z"].to_numpy(float), rtol=1e-9)


@pytest.mark.parametrize("by", dl.GROUP_BY)
@pytest.mark.parametrize("sel", list(SELECTIONS))
def test_parity_map_values(daily, by, sel):
    units = SELECTIONS[sel](set(daily["unit"]))
    g = dl.with_groups(daily, by)
    ref = r_reference(f"mapvalues_{by}_{sel}.csv")
    ref["date"] = pd.to_datetime(ref["date"])
    for p in ("Height mm", "PSRI"):
        for day in sorted(daily["date"].unique()):
            py = bench.map_values(g, p, day, units)
            r = ref[(ref["param"] == p) & (ref["date"] == day)].reset_index(drop=True)
            assert py["unit"].tolist() == r["unit"].tolist()
            np.testing.assert_allclose(py["value"], r["value"], rtol=1e-12)
            np.testing.assert_allclose(py["resid"], r["resid"], rtol=1e-9, atol=1e-9)


def test_parity_resid_cap(daily):
    ref = r_reference("resid_cap.csv")
    g = dl.with_groups(daily, "treatment")
    last = daily["date"].max()
    for p, cap in zip(ref["param"], ref["cap"]):
        m = bench.map_values(g, p, last, set(daily["unit"]))
        assert bench.resid_cap(m["resid"]) == pytest.approx(cap, rel=1e-12)
