"""Comparison of groups on one value per plant (adapted from Root2Data).

- ``tukey``: one-way ANOVA + Tukey HSD;
- ``dunn``: Kruskal-Wallis + pairwise Mann-Whitney with Holm's correction;
- Shapiro-Wilk on the residuals and Levene (median) on the variances;
- compact letter display (Piepho 2004): groups sharing a letter do not differ;
- with treatment x genotype, the two-way test of both factors and their interaction:
  ANOVA with type II sums of squares, or Scheirer-Ray-Hare on the ranks.

The plant is the experimental unit: every plant gives one value.
"""

from __future__ import annotations

import re
import warnings
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy import stats

from cleanspex.i18n import _
from cleanspex.stats.ptukey import tukey_hsd

METHODS = ("tukey", "dunn")
CONTROL_RE = re.compile(r"^(ctrl|ctr|control|controllo|contr|testimone|check|ck|blank|untreated|"
                        r"nt|wt|mock|0)$", re.IGNORECASE)


def method_name(method: str) -> str:
    return _("Kruskal-Wallis + Mann-Whitney (Holm)") if method == "dunn" else _("ANOVA + Tukey HSD")


# --------------------------------------------------------------------------- order

def _natural(t: str):
    return [(0, int(p), "") if p.isdigit() else (1, 0, p.lower()) for p in re.split(r"(\d+)", t)]


def default_order(groups) -> list[str]:
    """Control-like names first, then natural alphabetical order (``T2`` before ``T10``).

    For ``treatment x genotype`` the treatment decides first, then the genotype.
    """
    def key(t: str):
        parts = [p.strip() for p in str(t).split(" × ")]
        return [(0 if CONTROL_RE.match(p) else 1, _natural(p)) for p in parts]

    return sorted(dict.fromkeys(str(g) for g in groups), key=key)


# --------------------------------------------------------------------------- two factors

@dataclass
class Design:
    """Two crossed factors: every group is one level of factor A and one of factor B."""

    factor_a: str = "Treatment"
    factor_b: str = "Genotype"
    levels: dict[str, tuple[str, str]] = field(default_factory=dict)

    def names(self) -> tuple[str, str]:
        a = " ".join(self.factor_a.split()) or "Factor A"
        b = " ".join(self.factor_b.split()) or "Factor B"
        if a.lower() == b.lower():
            b = f"{b} (2)"
        return a, b

    def interaction(self) -> str:
        a, b = self.names()
        return f"{a} × {b}"

    def level(self, group: str) -> tuple[str, str]:
        a, b = self.levels.get(str(group), ("", ""))
        return str(a), str(b)

    def levels_of(self, order: list[str], which: int) -> list[str]:
        """Levels of factor A (``which`` 0) or B (1) in the order of the groups."""
        out = [self.level(t)[which] for t in order]
        return [v for v in dict.fromkeys(out) if v]

    def usable(self, groups: list[str]) -> bool:
        if not groups or any(not all(self.level(g)) for g in groups):
            return False
        return len(self.levels_of(groups, 0)) >= 2 and len(self.levels_of(groups, 1)) >= 2


# --------------------------------------------------------------------------- letters

def compact_letters(order: list[str], significant: dict[tuple[str, str], bool]) -> dict[str, str]:
    """Compact letter display: groups sharing a letter do not differ.

    ``order`` should be sorted by decreasing mean; ``significant[(a, b)]`` is True when
    a and b differ. Insert-and-absorb algorithm (Piepho 2004).
    """
    def sig(a: str, b: str) -> bool:
        return bool(significant.get((a, b), significant.get((b, a), False)))

    groups: list[set[str]] = [set(order)]
    for i, a in enumerate(order):
        for b in order[i + 1:]:
            if not sig(a, b):
                continue
            new_groups: list[set[str]] = []
            for g in groups:
                if a in g and b in g:
                    new_groups.append(g - {a})
                    new_groups.append(g - {b})
                else:
                    new_groups.append(g)
            uniq: list[set[str]] = []
            for g in sorted(new_groups, key=len, reverse=True):
                if g and not any(g <= u for u in uniq):
                    uniq.append(g)
            groups = uniq
    groups.sort(key=lambda g: min(order.index(t) for t in g))
    letters = {t: "" for t in order}
    for i, g in enumerate(groups):
        letter = chr(ord("a") + i) if i < 26 else f"({i + 1})"
        for t in order:
            if t in g:
                letters[t] += letter
    return letters


def holm(pvals) -> list[float]:
    """Holm's step-down adjustment; NaN stays NaN."""
    p = np.asarray(pvals, float)
    out = np.full(len(p), np.nan)
    ok = np.isfinite(p)
    vals = p[ok]
    m = len(vals)
    if m:
        order = np.argsort(vals, kind="stable")
        adj = np.empty(m)
        running = 0.0
        for rank, i in enumerate(order):
            running = max(running, (m - rank) * vals[i])
            adj[i] = min(1.0, running)
        out[ok] = adj
    return out.tolist()


# --------------------------------------------------------------------------- tests

@dataclass
class ComparisonResult:
    parameter: str
    n_groups: int = 0
    n_total: int = 0
    method: str = "tukey"
    anova_F: float = np.nan
    anova_df1: float = np.nan
    anova_df2: float = np.nan
    anova_p: float = np.nan
    kruskal_H: float = np.nan
    kruskal_p: float = np.nan
    shapiro_W: float = np.nan
    shapiro_p: float = np.nan
    levene_W: float = np.nan
    levene_p: float = np.nan
    posthoc: pd.DataFrame = field(default_factory=pd.DataFrame)  # group1, group2, diff, p_adj
    letters: dict[str, str] = field(default_factory=dict)
    posthoc_method: str = ""
    note: str = ""
    # two factors: effect, df, statistic (F, or H for Scheirer-Ray-Hare), p
    two_way: pd.DataFrame = field(default_factory=pd.DataFrame)
    two_way_method: str = ""
    two_way_df_resid: float = np.nan
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def p(self) -> float:
        """p of the one-way test of the chosen method."""
        return self.kruskal_p if self.method == "dunn" else self.anova_p

    @property
    def statistic(self) -> float:
        return self.kruskal_H if self.method == "dunn" else self.anova_F

    @property
    def statistic_name(self) -> str:
        return "H" if self.method == "dunn" else "F"

    def tested(self) -> bool:
        return np.isfinite(self.p)


def _add_note(res: ComparisonResult, text: str) -> None:
    res.note = f"{res.note} {text}".strip()


def compare_groups(groups: dict[str, np.ndarray], parameter: str = "",
                   order: list[str] | None = None, alpha: float = 0.05, method: str = "tukey",
                   design: Design | None = None) -> ComparisonResult:
    """One-way comparison of the groups (one value per plant), plus the two-way test of
    ``design`` when the groups are the combinations of two factors."""
    order = [g for g in (order or default_order(groups)) if g in groups]
    clean = {}
    for g in order:
        v = np.asarray(groups[g], float)
        v = v[np.isfinite(v)]
        if len(v):
            clean[g] = v
    names = list(clean)
    res = ComparisonResult(parameter, len(names), int(sum(len(v) for v in clean.values())),
                           method if method in METHODS else "tukey")
    res.counts = {g: len(v) for g, v in clean.items()}
    usable = [g for g in names if len(clean[g]) >= 2]
    if len(usable) < 2:
        res.note = _("At least two groups with two or more plants are needed.")
        return res
    if len(usable) < len(names):
        res.note = _("Groups with a single plant were left out of the tests.")
    data = [clean[g] for g in usable]
    if all(np.ptp(v) == 0 for v in data) and len({float(v[0]) for v in data}) == 1:
        res.note = _("All values are identical: nothing to test.")
        return res
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore")
        _run_tests(res, clean, usable, data, alpha)
        if design is not None and design.usable(usable):
            two = two_way_anova({g: clean[g] for g in usable}, design, rank=res.method == "dunn")
            if two is not None:
                res.two_way, res.two_way_df_resid = two
                res.two_way_method = (_("Scheirer-Ray-Hare (two-way on ranks)") if res.method == "dunn"
                                      else _("Two-way ANOVA (type II)"))
            else:
                _add_note(res, _("Two-way test not available: too few plants."))
    return res


def _run_tests(res: ComparisonResult, groups: dict, usable: list[str], data: list,
               alpha: float) -> None:
    try:
        f, p = stats.f_oneway(*data)
        res.anova_F, res.anova_p = float(f), float(p)
        res.anova_df1 = len(data) - 1
        res.anova_df2 = sum(len(v) for v in data) - len(data)
    except Exception:
        pass
    try:
        h, p = stats.kruskal(*data)
        res.kruskal_H, res.kruskal_p = float(h), float(p)
    except Exception:
        pass
    resid = np.concatenate([v - v.mean() for v in data])
    if 3 <= len(resid) <= 5000 and np.ptp(resid) > 0:
        try:
            w, p = stats.shapiro(resid)
            res.shapiro_W, res.shapiro_p = float(w), float(p)
        except Exception:
            pass
    try:
        w, p = stats.levene(*data, center="median")
        res.levene_W, res.levene_p = float(w), float(p)
    except Exception:
        pass
    rows = []
    if res.method == "dunn":
        res.posthoc_method = _("Mann-Whitney U, Holm-adjusted")
        pairs, raw = [], []
        for i, a in enumerate(usable):
            for b in usable[i + 1:]:
                try:
                    _u, p = stats.mannwhitneyu(groups[a], groups[b], alternative="two-sided")
                except ValueError:
                    p = 1.0
                pairs.append((a, b))
                raw.append(float(p))
        for (a, b), p in zip(pairs, holm(raw)):
            rows.append({"group1": a, "group2": b,
                         "diff": float(np.mean(groups[a]) - np.mean(groups[b])), "p_adj": p})
    else:
        res.posthoc_method = _("Tukey HSD")
        try:
            diff, pvalue = tukey_hsd(data)  # the p-values of R's TukeyHSD
            for i, a in enumerate(usable):
                for j in range(i + 1, len(usable)):
                    p = float(pvalue[i, j])
                    rows.append({"group1": a, "group2": usable[j], "diff": float(diff[i, j]),
                                 "p_adj": 1.0 if np.isnan(p) else p})
        except Exception as e:  # e.g. zero variance everywhere
            _add_note(res, _("Post hoc test not available ({error}).").format(error=e))
    res.posthoc = pd.DataFrame(rows, columns=["group1", "group2", "diff", "p_adj"])
    if rows:
        by_mean = sorted(usable, key=lambda t: -float(np.mean(groups[t])))
        sig = {(r["group1"], r["group2"]): r["p_adj"] < alpha for r in rows}
        res.letters = compact_letters(by_mean, sig)


def _rss(x: np.ndarray, y: np.ndarray) -> tuple[float, int]:
    """Residual sum of squares of a least-squares fit, and the rank of ``x``."""
    beta, _res, rank, _sv = np.linalg.lstsq(x, y, rcond=None)
    resid = y - x @ beta
    return float(resid @ resid), int(rank)


def two_way_anova(groups: dict[str, np.ndarray], design: Design, rank: bool = False
                  ) -> tuple[pd.DataFrame, float] | None:
    """Two-way test of the factors of ``design``.

    Type II sums of squares (each factor adjusted for the other, the interaction for
    both), so unbalanced designs and missing combinations are handled; in a balanced
    design they equal the classical ones. ``rank``: Scheirer-Ray-Hare, the same
    partition on the ranks, H = SS / MS(total) against chi-square. Returns the table
    (effect, df, statistic, p) and the residual df, or None without residual df.
    """
    a_levels = design.levels_of(list(groups), 0)
    b_levels = design.levels_of(list(groups), 1)
    ys, ai, bi = [], [], []
    for g, v in groups.items():
        la, lb = design.level(g)
        ys.append(np.asarray(v, float))
        ai += [a_levels.index(la)] * len(v)
        bi += [b_levels.index(lb)] * len(v)
    y = np.concatenate(ys) if ys else np.array([])
    ai, bi = np.asarray(ai), np.asarray(bi)
    n = len(y)
    if n == 0:
        return None
    if rank:
        y = stats.rankdata(y)
    one = np.ones((n, 1))
    da = np.column_stack([(ai == i).astype(float) for i in range(1, len(a_levels))])
    db = np.column_stack([(bi == j).astype(float) for j in range(1, len(b_levels))])
    dab = np.column_stack([da[:, i] * db[:, j] for i in range(da.shape[1])
                           for j in range(db.shape[1])])
    rss_a, r_a = _rss(np.hstack([one, da]), y)
    rss_b, r_b = _rss(np.hstack([one, db]), y)
    rss_ab, r_ab = _rss(np.hstack([one, da, db]), y)
    rss_full, r_full = _rss(np.hstack([one, da, db, dab]), y)
    df_res = n - r_full
    if df_res <= 0:
        return None
    a, b = design.names()
    effects = [(a, rss_b - rss_ab, r_ab - r_b), (b, rss_a - rss_ab, r_ab - r_a)]
    if r_full > r_ab:  # missing combinations can leave nothing to estimate the interaction
        effects.append((design.interaction(), rss_ab - rss_full, r_full - r_ab))
    ms_res = rss_full / df_res
    total = float(((y - y.mean()) ** 2).sum())
    rows = []
    for name, ss, df_eff in effects:
        ss = max(float(ss), 0.0)
        if df_eff <= 0:
            continue
        if rank:
            h = ss / (total / (n - 1)) if total > 0 else np.nan
            p = float(stats.chi2.sf(h, df_eff)) if np.isfinite(h) else np.nan
        else:
            h = (ss / df_eff) / ms_res if ms_res > 0 else np.nan
            p = float(stats.f.sf(h, df_eff, df_res)) if np.isfinite(h) else np.nan
        rows.append({"effect": name, "df": float(df_eff), "statistic": float(h), "p": p})
    return pd.DataFrame(rows, columns=["effect", "df", "statistic", "p"]), float(df_res)


# --------------------------------------------------------------------------- tables

def summary(groups: dict[str, np.ndarray], order: list[str]) -> pd.DataFrame:
    """n, mean, SD, SE and 95 % CI per group."""
    rows = []
    for g in order:
        v = np.asarray(groups.get(g, []), float)
        v = v[np.isfinite(v)]
        n = len(v)
        sd = float(np.std(v, ddof=1)) if n > 1 else np.nan
        se = sd / np.sqrt(n) if n > 1 else np.nan
        ci = float(stats.t.ppf(0.975, n - 1) * se) if n > 1 else np.nan
        rows.append({"group": g, "n": n, "mean": float(v.mean()) if n else np.nan, "sd": sd,
                     "se": se, "ci95": ci})
    return pd.DataFrame(rows, columns=["group", "n", "mean", "sd", "se", "ci95"])


def letters_text(r: ComparisonResult) -> str:
    return ", ".join(f"{t}: {lt}" for t, lt in r.letters.items())


def result_row(r: ComparisonResult) -> dict:
    row = {_("parameter"): r.parameter, _("groups"): r.n_groups, "n": r.n_total,
           "ANOVA F": r.anova_F, "ANOVA p": r.anova_p,
           "Kruskal-Wallis H": r.kruskal_H, "Kruskal-Wallis p": r.kruskal_p,
           _("Shapiro-Wilk p (residuals)"): r.shapiro_p, _("Levene p"): r.levene_p}
    if not r.two_way.empty:
        stat = "H" if r.method == "dunn" else "F"
        for _i, e in r.two_way.iterrows():
            row[f"{e['effect']} {stat}"] = e["statistic"]
            row[f"{e['effect']} p"] = e["p"]
    row[_("letters")] = letters_text(r)
    row[_("note")] = r.note
    return row


def tests_table(results: list[ComparisonResult]) -> pd.DataFrame:
    return pd.DataFrame([result_row(r) for r in results])


def pairwise_table(results: list[ComparisonResult]) -> pd.DataFrame:
    frames = []
    for r in results:
        if not r.posthoc.empty:
            f = r.posthoc.copy()
            f.insert(0, _("parameter"), r.parameter)
            f[_("method")] = r.posthoc_method
            frames.append(f)
    if not frames:
        return pd.DataFrame(columns=[_("parameter"), "group1", "group2", "diff", "p_adj"])
    return pd.concat(frames, ignore_index=True)


def format_p(p: float) -> str:
    if p is None or not np.isfinite(p):
        return "NA"
    if p < 0.001:
        return "< 0.001"
    return f"{p:.3f}"


def stars(p: float) -> str:
    if p is None or not np.isfinite(p):
        return ""
    return "***" if p < 0.001 else "**" if p < 0.01 else "*" if p < 0.05 else ""
