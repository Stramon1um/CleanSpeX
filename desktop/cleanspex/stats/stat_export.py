"""Export for R and Python: a long CSV of the daily means and two example scripts.

The table has one row per plant, day and parameter (selected pots only). The scripts
fit the mixed model of the app, written for the dataset:

    value ~ factors * day + (1 | plant)

with the factors of the chosen grouping (treatment, genotype or both) in their order,
the day as a factor and the plant as random effect; then the comparisons of the groups
within every day (emmeans in R).
"""

from __future__ import annotations

import itertools
import json
import textwrap
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from cleanspex import APP_NAME, __version__
from cleanspex.core.daily import genotype_labels


@dataclass
class LongData:
    frame: pd.DataFrame
    factors: list[str]
    levels: dict[str, list[str]]
    parameters: list[str] = field(default_factory=list)
    days: list[int] = field(default_factory=list)


def long_data(daily: pd.DataFrame, parameters: list[str], selected, by: str,
              order: list[str]) -> LongData:
    """``order``: the groups in their order (for ``both``, "treatment x genotype")."""
    pars = [p for p in parameters if p in daily.columns]
    sub = daily[daily["unit"].isin(set(selected))].reset_index(drop=True)
    if sub.empty or not pars:
        raise ValueError("Nothing to export: no selected pot or no parameter.")
    first = sub["date"].min()
    out = pd.DataFrame({"plant": sub["unit"].astype(str),
                        "bench_x": sub["posX"], "bench_y": sub["posY"]})
    out["treatment"] = sub["treatment"].astype(str)
    if "genotype" in sub.columns:
        out["genotype"] = genotype_labels(sub).to_numpy()
    out["date"] = sub["date"].dt.strftime("%Y-%m-%d")
    out["day"] = ((sub["date"] - first).dt.days).astype(int)
    if by == "both":
        factors = ["treatment", "genotype"]
        split = [str(g).split(" × ") for g in order]
        levels = {"treatment": list(dict.fromkeys(s[0] for s in split)),
                  "genotype": list(dict.fromkeys(s[-1] for s in split))}
    else:
        factors = [by if by in ("treatment", "genotype") else "treatment"]
        levels = {factors[0]: [str(g) for g in order]}
    for f in factors:
        present = out[f].unique().tolist()
        levels[f] = [v for v in levels[f] if v in present] + [v for v in present if v not in levels[f]]
    values = sub[pars].apply(pd.to_numeric, errors="coerce")
    long = pd.concat([out, values], axis=1).melt(
        id_vars=list(out.columns), value_vars=pars, var_name="parameter", value_name="value")
    return LongData(long, factors, levels, pars, sorted(out["day"].unique().tolist()))


def _quote(text: str) -> str:
    return json.dumps(str(text), ensure_ascii=False)


# read as text, exactly as written: a treatment "01" stays "01", a genotype "NA" is a name
TEXT_COLUMNS = ("plant", "treatment", "genotype")


def _text_columns(data: LongData) -> list[str]:
    return [c for c in TEXT_COLUMNS if c in data.frame.columns]


def _header(data: LongData, csv_name: str, language: str) -> list[str]:
    cols = {"plant": "pot identifier (a:x:y), one plant per pot: the experimental unit",
            "bench_x": "column of the pot on the bench", "bench_y": "row of the pot on the bench",
            "treatment": "treatment", "genotype": "genotype",
            "date": "scan day", "day": "days since the first scan day",
            "parameter": "PlantEye parameter, with its unit",
            "value": "daily mean of the plant (its scans of that day averaged)"}
    fixed = " x ".join(data.factors + ["day"])
    lines = [f"Example analysis in {language}, written by {APP_NAME} {__version__} for this dataset.",
             "", f"Data: {csv_name} (long format: one row per plant, day and parameter; decimal",
             "point, columns separated by commas; an empty value is missing; excluded pots are",
             "left out).", ""]
    lines += [f"  {c:<10} {cols.get(c, '')}" for c in data.frame.columns]
    lines += ["", f"Model: value ~ {fixed} + (1 | plant). The day is a factor (no assumption on the "
                  "shape of the growth curve); the plant has a random intercept because it is "
                  "measured every day. For parameters that grow exponentially, consider log(value).",
              "It is a starting point: check the model and its assumptions for your experiment."]
    out = []
    for ln in lines:
        out += [ln] if len(ln) <= 92 or ln.startswith("  ") else textwrap.wrap(ln, 92)
    return out


def comparisons(factors: list[str]) -> list[tuple[str, str, str]]:
    """(term, model with it, model without it): type II likelihood-ratio tests."""
    terms = [tuple(c) for k in range(1, len(factors) + 1)
             for c in itertools.combinations(factors, k)]
    out = []
    for term in terms:
        others = [t for t in terms if not set(term) <= set(t)]
        without = " + ".join(":".join(t) for t in others) or "1"
        with_term = " + ".join(":".join(t) for t in others + [term])
        out.append((":".join(term), f"value ~ {with_term}", f"value ~ {without}"))
    return out


def r_script(data: LongData, csv_name: str) -> str:
    fixed = " * ".join(data.factors + ["day"])
    by = " + ".join(data.factors)
    text = ", ".join(f'{c} = "character"' for c in _text_columns(data))
    lines = [f"# {ln}".rstrip() for ln in _header(data, csv_name, "R")]
    lines += ["", "# In RStudio: Session > Set Working Directory > To Source File Location.",
              "# From a terminal (Rscript) the folder of this script is used.",
              'file_arg <- grep("^--file=", commandArgs(FALSE), value = TRUE)',
              'if (length(file_arg) == 1) setwd(dirname(normalizePath(sub("^--file=", "", file_arg))))',
              "", '# Once: install.packages(c("lme4", "lmerTest", "emmeans"))',
              "suppressPackageStartupMessages(library(lmerTest))  # lme4 with F tests (Satterthwaite)",
              'with_emmeans <- requireNamespace("emmeans", quietly = TRUE)',
              'if (!with_emmeans) message("Package emmeans is not installed: no comparison of means.")',
              "", "# names as written (01 stays 01, NA is a name); an empty value is missing",
              f"data <- read.csv({_quote(csv_name)}, fileEncoding = \"UTF-8\", "
              f"stringsAsFactors = FALSE, na.strings = \"\", colClasses = c({text}))"]
    for f in data.factors:
        levels = ", ".join(_quote(v) for v in data.levels[f])
        lines += [f"data${f} <- factor(data${f}, levels = c({levels}))"]
    lines += ["data$day <- factor(data$day, levels = sort(unique(data$day)))",
              "data$plant <- factor(data$plant)", "",
              "analyse <- function(d, name) {",
              "  d <- droplevels(d[!is.na(d$value), ])",
              '  cat("\\n==========", name, " n =", nrow(d), "==========\\n")',
              f"  model <- lmer(value ~ {fixed} + (1 | plant), data = d)",
              '  print(anova(model, type = "II"))',
              "  print(VarCorr(model))",
              "  # normality of the residuals; plot(model) shows their spread",
              "  if (nrow(d) >= 3 && nrow(d) <= 5000) print(shapiro.test(residuals(model)))",
              "  if (with_emmeans) {",
              f"    means <- emmeans::emmeans(model, ~ {by} | day)",
              "    print(means)",
              '    print(pairs(means, adjust = "holm"))',
              "  }",
              "  invisible(model)",
              "}", "",
              "for (p in unique(data$parameter)) {",
              "  tryCatch(analyse(data[data$parameter == p, ], p),",
              '           error = function(e) cat("Not analysed:", conditionMessage(e), "\\n"))',
              "}"]
    return "\n".join(lines) + "\n"


def python_script(data: LongData, csv_name: str) -> str:
    fixed = data.factors + ["day_f"]
    lines = ['"""' + "\n".join(_header(data, csv_name, "Python")) + "\n\n"
             "Once: pip install pandas scipy statsmodels\n" + '"""', "",
             "import warnings", "from pathlib import Path", "", "import pandas as pd",
             "import statsmodels.formula.api as smf", "from scipy import stats", "",
             f"DATA = Path(__file__).resolve().parent / {_quote(csv_name)}",
             "# levels in their order, the first one is the reference", "LEVELS = {"]
    for f in data.factors:
        lines.append(f"    {_quote(f)}: [{', '.join(_quote(v) for v in data.levels[f])}],")
    lines += ["}", "# term of the model, model with it, model without it", "COMPARISONS = ["]
    for term, with_term, without in comparisons(fixed):
        lines += [f"    ({_quote(term)},", f"     {_quote(with_term)},", f"     {_quote(without)}),"]
    lines += ["]", f"MODEL = {_quote('value ~ ' + ' * '.join(fixed))}", "",
              "# names as written (01 stays 01, NA is a name); an empty value is missing",
              "data = pd.read_csv(DATA, dtype={"
              + ", ".join(f"{_quote(c)}: str" for c in _text_columns(data)) + "},",
              '                   keep_default_na=False, na_values={"value": [""]})',
              "for name, levels in LEVELS.items():",
              "    data[name] = pd.Categorical(data[name], categories=levels)",
              'data["day_f"] = pd.Categorical(data["day"], categories=sorted(data["day"].unique()))',
              "", "",
              "def fit(formula, d, reml=False):",
              '    """Mixed model with a random intercept per plant (ML to compare fixed effects)."""',
              '    return smf.mixedlm(formula, d, groups="plant").fit(reml=reml)',
              "", "",
              "def analyse(d, name):",
              '    d = d.dropna(subset=["value"]).reset_index(drop=True)',
              '    for c in list(LEVELS) + ["day_f"]:',
              "        d[c] = d[c].cat.remove_unused_categories()",
              '    print(f"\\n========== {name}  n = {len(d)} ==========")',
              "    rows = []",
              "    for term, with_term, without in COMPARISONS:  # likelihood-ratio tests",
              "        a, b = fit(with_term, d), fit(without, d)",
              "        df = len(a.fe_params) - len(b.fe_params)",
              "        chi2 = max(0.0, 2 * (a.llf - b.llf))",
              '        rows.append({"term": term, "chi2": chi2, "df": df, "p": stats.chi2.sf(chi2, df)})',
              "    print(pd.DataFrame(rows).to_string(index=False))",
              "    model = fit(MODEL, d, reml=True)",
              "    print(model.summary())",
              "    w, p = stats.shapiro(model.resid)",
              '    print(f"Shapiro-Wilk of the residuals: W = {w:.3f}, p = {p:.3g}")',
              "", "",
              'if __name__ == "__main__":',
              '    warnings.simplefilter("ignore")  # convergence messages; comment out to read them',
              '    for parameter, d in data.groupby("parameter", sort=False):',
              "        try:",
              "            analyse(d.copy(), parameter)",
              "        except Exception as error:  # e.g. too few values for this parameter",
              '            print(f"{parameter}: not analysed ({error})")']
    return "\n".join(lines) + "\n"


def _free(path: Path, text: str) -> Path:
    """``path``, or a numbered one when it holds something else: a script the user has
    edited is never replaced."""
    n, out = 2, path
    while out.exists() and out.read_text(encoding="utf-8", errors="replace") != text:
        out = path.with_name(f"{path.stem}_{n}{path.suffix}")
        n += 1
    return out


def write(data: LongData, csv_path: str | Path) -> list[Path]:
    """Write the CSV and the two scripts next to it. Returns the files."""
    csv_path = Path(csv_path)
    base = csv_path.stem[:-5] if csv_path.stem.endswith("_long") else csv_path.stem
    frame = data.frame.copy()
    frame["value"] = frame["value"].astype(float)
    frame.to_csv(csv_path, index=False, encoding="utf-8", float_format="%.10g", na_rep="",
                 lineterminator="\n")
    files = [csv_path]
    for text, suffix in ((r_script(data, csv_path.name), ".R"),
                         (python_script(data, csv_path.name), ".py")):
        path = _free(csv_path.with_name(f"{base}_analysis{suffix}"), text)
        path.write_text(text, encoding="utf-8")
        files.append(path)
    return files
