# CleanSpeX desktop

The CleanSpeX pipeline as a desktop application, in Python: PlantEye data cleaning, bench map with
pot exclusion and outlier check, charts, statistics over time (tests on every day, mixed model,
growth rates and area under the curve, correlation and PCA) and a report as PDF, Word or HTML.
Everything runs on the computer: no data leave it.

The **[user manual](docs/MANUAL.md)** describes every page and method; in the app it opens with
*Help > CleanSpeX User Manual*.

It is tested on macOS. The code uses only Qt and Python libraries (no macOS API), so Windows and
Linux builds need only the packaging step; the tests also run on Linux in GitHub Actions.

## Install (macOS)

Open `dist/CleanSpeX.dmg` and drag **CleanSpeX** to **Applications**. The app is not signed with an
Apple developer certificate: on another Mac the first launch needs right-click > *Open*.

`/Applications/CleanSpeX.app/Contents/MacOS/CleanSpeX --self-test` runs the whole pipeline on the
example data and prints `OK`.

## Development

Python 3.11+, PySide6 (Qt), NumPy, SciPy, pandas, patsy, Matplotlib, python-docx
(statsmodels only for the tests: the Python script of *Export for R and Python* uses it).

```bash
cd desktop
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m cleanspex          # run from source
.venv/bin/python -m pytest             # tests
packaging/build_app.sh                 # dist/CleanSpeX.app and dist/CleanSpeX.dmg
```

```
cleanspex/
  core/planteye.py     reading the PlantEye CSV (as the web app: dates, encodings, metadata)
  core/daily.py        daily mean per plant, grouping, means per group and day, CSV files
  core/bench.py        values on the bench map, robust outlier check
  stats/compare.py     ANOVA/Tukey, Kruskal-Wallis/Mann-Whitney, two-way tests, letters
  stats/ptukey.py      p-values of Tukey's HSD (the algorithm of R's ptukey, vectorised)
  stats/daily_tests.py the test on one day and on every day (Holm across days)
  stats/mixed.py       mixed model over the days (profiled likelihood, as lme4), LRT of type II
  stats/growth.py      area under the curve, absolute and relative growth rate per plant
  stats/multivariate.py correlation matrix and PCA
  stats/stat_export.py long CSV and example scripts for R and Python
  charts/              time course, group charts, bench map, correlation, PCA (matplotlib)
  analysis.py          the results of an experiment, cached, shared by charts and report
  report.py            report as PDF, Word or HTML
  project.py           the .cleanspex project file
  ui/                  the window and the pages
docs/MANUAL.md         user manual (bundled in the app); docs/make_screenshots.py makes its pictures
tests/                 unit tests, parity with the web app, mixed model against lme4, GUI workflow
packaging/             PyInstaller recipe, icon, build script
```

### Parity with the web app and with R

The functions of the web app were translated from R. `tests/make_r_reference.R` runs the R
functions of `../CleanSpeX.qmd` on the example data and writes their results to
`tests/data/r_reference/`; the tests compare the Python results with them (daily means, means per
group and day, map values, outliers, for the three groupings, with and without the sick plant).
`tests/make_r_mixed_reference.R` does the same for the mixed model with lme4. Run them again
(`Rscript tests/make_r_reference.R` from this folder) when the web app or the example data change.

### Translations

Every text shown to the user goes through `_()` (gettext, `cleanspex/i18n.py`). To start a
language:

```bash
.venv/bin/pybabel extract -o cleanspex.pot cleanspex
.venv/bin/pybabel init -i cleanspex.pot -d cleanspex/locale -D cleanspex -l it
# translate cleanspex/locale/it/LC_MESSAGES/cleanspex.po, then
.venv/bin/pybabel compile -d cleanspex/locale -D cleanspex
```

The language appears in Settings and applies at the next start.
