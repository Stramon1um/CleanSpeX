"""Linear mixed model of a parameter over the scan days.

    value ~ group * day + (1 | plant)

The day is a factor (no assumption on the shape of the curve), the plant (pot) has a
random intercept, because the same plant is measured every day. With treatment x
genotype the fixed part is ``treatment * genotype * day``.

- every term is tested with a likelihood-ratio test of type II: the model with the term
  against the same model without it, both containing every term that does not contain
  it (marginality), fitted by maximum likelihood (ML);
- estimated means of every group on every day, and the comparisons of the groups
  within each day (Wald z tests, Holm-adjusted within the day), come from the model
  fitted by REML, as with lme4 + emmeans;
- optionally on the natural logarithm, for parameters that are always positive: the
  means are then geometric means and the differences are ratios.

The model is fitted as lme4 does (profiled likelihood of the variance ratio, see
``_Fitter``); the design is reduced to full rank first, so groups missing on some days
do not stop the fit.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from patsy import build_design_matrices, dmatrix
from scipy import linalg, stats

from cleanspex.i18n import _, format_date
from cleanspex.stats.compare import Design, compact_letters, default_order, holm

MIN_PLANTS = 4
_FACTOR_ORDER = ("a", "b", "g", "day")


@dataclass
class MixedResult:
    parameter: str
    formula: str = ""
    log_scale: bool = False
    n_obs: int = 0
    n_plants: int = 0
    n_days: int = 0
    terms: pd.DataFrame = field(default_factory=pd.DataFrame)  # term, df, chi2, p
    means: pd.DataFrame = field(default_factory=pd.DataFrame)  # date, group, mean, se, lower, upper
    pairwise: pd.DataFrame = field(default_factory=pd.DataFrame)
    letters: dict = field(default_factory=dict)  # date -> {group: letters}
    plant_var: float = np.nan
    resid_var: float = np.nan
    loglik: float = np.nan
    shapiro_p: float = np.nan
    converged: bool = True
    notes: list[str] = field(default_factory=list)
    fixed: pd.Series = field(default_factory=pd.Series)  # REML fixed effects (reduced design)

    @property
    def icc(self) -> float:
        tot = self.plant_var + self.resid_var
        return self.plant_var / tot if np.isfinite(tot) and tot > 0 else np.nan

    def ok(self) -> bool:
        return not self.terms.empty

    def term_p(self, term: str) -> float:
        row = self.terms[self.terms["term"] == term]
        return float(row["p"].iloc[0]) if len(row) else np.nan


def _formula(terms) -> str:
    parts = []
    for t in terms:
        names = [f for f in _FACTOR_ORDER if f in t]
        parts.append(":".join(f"C({f})" for f in names))
    return "1 + " + " + ".join(parts) if parts else "1"


def _full_rank(x: np.ndarray, tol: float = 1e-9) -> np.ndarray:
    """Indices of a set of linearly independent columns of ``x`` (QR with pivoting)."""
    if x.shape[1] == 0:
        return np.arange(0)
    _q, r, piv = linalg.qr(x, mode="economic", pivoting=True)
    d = np.abs(np.diag(r))
    keep = d > tol * max(1.0, d[0])
    return np.sort(piv[: int(keep.sum())])


@dataclass
class _Fit:
    """A fitted random-intercept model, on the standardised response."""

    llf: float
    fe_params: np.ndarray
    cov: np.ndarray  # covariance of the fixed effects
    cov_re: float  # variance between plants
    scale: float  # residual variance
    resid: np.ndarray  # conditional residuals (plant effect removed)
    lam: float
    converged: bool = True


class _Fitter:
    """Random-intercept model fitted as lme4 does, by profiling the likelihood.

    With one random intercept per plant the likelihood depends on the variances only
    through their ratio lambda = var(plant) / var(residual). For a given lambda the
    fixed effects are generalised least squares, computed from sums within every plant
    (the transformation of Fuller and Battese), and the residual variance has a closed
    form; the maximum over lambda is found by a grid and a bounded one-dimensional
    search, lambda = 0 included. ML for the likelihood-ratio tests, REML for estimates.
    Deterministic: the same result on every computer, whatever its linear algebra.

    The response is standardised (mean 0, SD 1); the caller puts the results back on
    the scale of the data with ``center`` and ``scale``.
    """

    def __init__(self, data: pd.DataFrame):
        self.data = data
        y = data["y"].to_numpy(float)
        self.center = float(y.mean())
        sd = float(y.std(ddof=1)) if len(y) > 1 else 1.0
        self.scale = sd if np.isfinite(sd) and sd > 0 else 1.0
        self.y = (y - self.center) / self.scale
        codes, _uniques = pd.factorize(data["unit"].to_numpy(), sort=False)
        self.g = codes
        self.n_i = np.bincount(codes).astype(float)
        self.sum_y = np.bincount(codes, weights=self.y, minlength=len(self.n_i))
        self.yy = float(self.y @ self.y)
        self.cache: dict[tuple[frozenset, bool], tuple] = {}

    def _profile(self, lam: float, xtx, sx, xty, n: int, p: int, reml: bool):
        c = lam / (1.0 + lam * self.n_i)
        a = xtx - (sx.T * c) @ sx
        b = xty - sx.T @ (c * self.sum_y)
        yy = self.yy - float(np.sum(c * self.sum_y ** 2))
        chol = linalg.cho_factor(a, lower=True, check_finite=False)
        beta = linalg.cho_solve(chol, b, check_finite=False)
        rss = max(yy - float(b @ beta), 1e-300)
        logdet_v = float(np.sum(np.log1p(lam * self.n_i)))
        if reml:
            s2 = rss / (n - p)
            logdet_x = 2.0 * float(np.sum(np.log(np.abs(np.diag(chol[0])))))
            llf = -0.5 * ((n - p) * np.log(2 * np.pi * s2) + logdet_v + logdet_x + (n - p))
        else:
            s2 = rss / n
            llf = -0.5 * (n * np.log(2 * np.pi * s2) + logdet_v + n)
        return llf, beta, s2, chol

    def _solve(self, x: np.ndarray, reml: bool) -> _Fit:
        from scipy.optimize import minimize_scalar

        n, p = x.shape
        if n - p <= 0:
            raise ValueError(_("more fixed effects than observations"))
        sx = np.zeros((len(self.n_i), p))
        np.add.at(sx, self.g, x)
        xtx, xty = x.T @ x, x.T @ self.y

        def nll(log_lam: float) -> float:
            try:
                return -self._profile(10.0 ** log_lam, xtx, sx, xty, n, p, reml)[0]
            except (np.linalg.LinAlgError, ValueError):
                return np.inf

        grid = np.arange(-6.0, 6.0001, 0.25)
        values = np.array([nll(v) for v in grid])
        k = int(np.argmin(values))
        lo, hi = grid[max(k - 1, 0)], grid[min(k + 1, len(grid) - 1)]
        best = minimize_scalar(nll, bounds=(lo, hi), method="bounded", options={"xatol": 1e-9})
        candidates = [(float(best.fun), 10.0 ** float(best.x)), (float(values[k]), 10.0 ** grid[k])]
        try:  # the boundary: no variance between plants
            candidates.append((-self._profile(0.0, xtx, sx, xty, n, p, reml)[0], 0.0))
        except (np.linalg.LinAlgError, ValueError):
            pass
        _f, lam = min(candidates, key=lambda c: c[0])
        llf, beta, s2, chol = self._profile(lam, xtx, sx, xty, n, p, reml)
        cov = s2 * linalg.cho_solve(chol, np.eye(p), check_finite=False)
        raw = self.y - x @ beta
        mean_raw = np.bincount(self.g, weights=raw, minlength=len(self.n_i)) / self.n_i
        shrink = lam * self.n_i / (1.0 + lam * self.n_i)
        resid = raw - (shrink * mean_raw)[self.g]
        return _Fit(float(llf), beta, cov, float(lam * s2), float(s2), resid, float(lam))

    def fit(self, terms: list[frozenset], reml: bool):
        key = (frozenset(terms), reml)
        if key in self.cache:
            return self.cache[key]
        design = dmatrix(_formula(terms), self.data, return_type="matrix")
        x = np.asarray(design)
        keep = _full_rank(x)
        out = (self._solve(x[:, keep], reml), design, keep, int(len(keep)))
        self.cache[key] = out
        return out


def _all_terms(factors: list[str]) -> list[frozenset]:
    out = []
    for k in range(1, len(factors) + 1):
        out += [frozenset(c) for c in itertools.combinations(factors, k)]
    return out


def _term_name(term: frozenset, names: dict[str, str]) -> str:
    return " × ".join(names[f] for f in _FACTOR_ORDER if f in term)


def fit_mixed(daily: pd.DataFrame, param: str, selected, order: list[str] | None = None,
              dates=None, design: Design | None = None, factor_name: str = "Group",
              log_scale: bool = False, alpha: float = 0.05) -> MixedResult:
    """Fit the mixed model of ``param`` on the selected plants and days.

    ``design`` (treatment x genotype) replaces the single factor ``group`` with its two
    factors. ``factor_name`` names the single factor in the tables.
    """
    res = MixedResult(param, log_scale=log_scale)
    sub = daily[daily["unit"].isin(set(selected))]
    if dates is not None:
        sub = sub[sub["date"].isin([pd.Timestamp(d) for d in dates])]
    if param not in sub.columns:
        res.notes.append(_("Parameter not in the data."))
        return res
    d = sub[["unit", "date", "group"]].copy()
    d["value"] = pd.to_numeric(sub[param], errors="coerce").to_numpy(float)
    d = d[np.isfinite(d["value"])].reset_index(drop=True)
    if order is None:
        order = default_order(d["group"].unique())
    d = d[d["group"].astype(str).isin(order)].reset_index(drop=True)
    if log_scale:
        if (d["value"] <= 0).any():
            res.log_scale = False
            res.notes.append(_("The logarithm needs values that are all positive: the model "
                               "uses the values as they are."))
        else:
            d["value"] = np.log(d["value"])
    days = sorted(d["date"].unique())
    groups = [g for g in order if (d["group"] == g).any()]
    res.n_obs, res.n_plants, res.n_days = len(d), int(d["unit"].nunique()), len(days)
    two = design is not None and design.usable(groups)
    if res.n_plants < MIN_PLANTS or len(groups) < 2:
        res.notes.append(_("The mixed model needs at least two groups and {n} plants.").format(
            n=MIN_PLANTS))
        return res
    data = pd.DataFrame({"y": d["value"].to_numpy(float), "unit": d["unit"].astype(str).to_numpy()})
    day_codes = {dt: f"d{i}" for i, dt in enumerate(days)}
    data["day"] = pd.Categorical(d["date"].map(day_codes), categories=list(day_codes.values()))
    names = {"day": _("Day")}
    if two:
        a_levels, b_levels = design.levels_of(groups, 0), design.levels_of(groups, 1)
        lv = d["group"].map(lambda g: design.level(g))
        data["a"] = pd.Categorical([x[0] for x in lv], categories=a_levels)
        data["b"] = pd.Categorical([x[1] for x in lv], categories=b_levels)
        factors = ["a", "b"] + (["day"] if len(days) > 1 else [])
        names["a"], names["b"] = design.names()
        res.formula = f"{param} ~ {names['a']} * {names['b']}" + (
            f" * {names['day']}" if len(days) > 1 else "") + f" + (1 | {_('plant')})"
    else:
        data["g"] = pd.Categorical(d["group"].astype(str), categories=groups)
        factors = ["g"] + (["day"] if len(days) > 1 else [])
        names["g"] = factor_name
        res.formula = f"{param} ~ {factor_name}" + (f" * {names['day']}" if len(days) > 1 else "") \
            + f" + (1 | {_('plant')})"
    if log_scale and res.log_scale:
        res.formula = f"log({param})" + res.formula[len(param):]
    fitter = _Fitter(data)
    all_terms = _all_terms(factors)
    rows = []
    try:
        for t in all_terms:
            base = [s for s in all_terms if not t <= s]
            m0, _d0, _k0, r0 = fitter.fit(base, reml=False)
            m1, _d1, _k1, r1 = fitter.fit(base + [t], reml=False)
            df = r1 - r0
            chi2 = max(0.0, 2.0 * (m1.llf - m0.llf))
            p = float(stats.chi2.sf(chi2, df)) if df > 0 else np.nan
            rows.append({"term": _term_name(t, names), "df": df, "chi2": chi2, "p": p})
        full, design_m, keep, _rank = fitter.fit(all_terms, reml=True)
        ml_full = fitter.fit(all_terms, reml=False)[0]
    except (np.linalg.LinAlgError, ValueError) as e:
        res.notes.append(_("The model could not be fitted: {error}").format(error=e))
        return res
    res.terms = pd.DataFrame(rows, columns=["term", "df", "chi2", "p"])
    # back to the scale of the data: y = center + scale * y_standardised
    c0, sc = fitter.center, fitter.scale
    res.loglik = float(ml_full.llf) - len(data) * np.log(sc)
    beta = np.asarray(full.fe_params, float)
    cov = np.asarray(full.cov)
    columns = [design_m.design_info.column_names[i] for i in keep]
    fixed = pd.Series(sc * beta, index=columns)
    if "Intercept" in fixed.index:
        fixed["Intercept"] += c0
    res.fixed = fixed
    res.plant_var = float(full.cov_re) * sc ** 2
    res.resid_var = float(full.scale) * sc ** 2
    res.converged = bool(full.converged and ml_full.converged)
    resid = np.asarray(full.resid, float) * sc
    if 3 <= len(resid) <= 5000 and np.ptp(resid) > 0:
        res.shapiro_p = float(stats.shapiro(resid).pvalue)
    # estimated means of the cells that have plants
    cells = d.groupby(["group", "date"], sort=False).size().reset_index()[["group", "date"]]
    new = pd.DataFrame({"day": pd.Categorical(cells["date"].map(day_codes),
                                              categories=list(day_codes.values()))})
    if two:
        lv = cells["group"].map(lambda g: design.level(g))
        new["a"] = pd.Categorical([x[0] for x in lv], categories=data["a"].cat.categories)
        new["b"] = pd.Categorical([x[1] for x in lv], categories=data["b"].cat.categories)
    else:
        new["g"] = pd.Categorical(cells["group"].astype(str), categories=groups)
    xn = np.asarray(build_design_matrices([design_m.design_info], new)[0])[:, keep]
    est = c0 + sc * (xn @ beta)
    se = sc * np.sqrt(np.maximum(0.0, np.einsum("ij,jk,ik->i", xn, cov, xn)))
    zc = stats.norm.ppf(0.5 + (1 - alpha) / 2)
    means = pd.DataFrame({"date": cells["date"].to_numpy(), "group": cells["group"].to_numpy(),
                          "mean": est, "se": se, "lower": est - zc * se, "upper": est + zc * se})
    if res.log_scale:
        for c in ("mean", "lower", "upper"):
            means[c] = np.exp(means[c])
        means["se"] = np.nan  # an SE does not survive the back-transformation
    means["group"] = pd.Categorical(means["group"], categories=groups)
    res.means = means.sort_values(["date", "group"]).reset_index(drop=True)
    res.means["group"] = res.means["group"].astype(str)
    prow = []
    for dt in days:
        idx = {g: i for i, (g, c) in enumerate(zip(cells["group"], cells["date"])) if c == dt}
        present = [g for g in groups if g in idx]
        pairs = [(a, b) for i, a in enumerate(present) for b in present[i + 1:]]
        raw, items = [], []
        for a, b in pairs:
            lvec = xn[idx[a]] - xn[idx[b]]
            diff = sc * float(lvec @ beta)
            s = sc * float(np.sqrt(max(0.0, lvec @ cov @ lvec)))
            z = diff / s if s > 0 else np.nan
            p = float(2 * stats.norm.sf(abs(z))) if np.isfinite(z) else np.nan
            raw.append(p)
            items.append((a, b, diff, s, z, p))
        adj = holm(raw)
        for (a, b, diff, s, z, p), pa in zip(items, adj):
            row = {"date": dt, "group1": a, "group2": b,
                   ("ratio" if res.log_scale else "diff"): float(np.exp(diff)) if res.log_scale else diff,
                   "se": s, "z": z, "p": p, "p_adj": pa}
            prow.append(row)
        if present:
            by_mean = sorted(present, key=lambda g: -float(est[idx[g]]))
            sig = {(a, b): pa < alpha for (a, b, *_r), pa in zip(items, adj) if np.isfinite(pa)}
            res.letters[pd.Timestamp(dt)] = compact_letters(by_mean, sig)
    res.pairwise = pd.DataFrame(prow)
    if np.isfinite(res.plant_var) and res.plant_var < 1e-4 * max(res.resid_var, 1e-300):
        res.notes.append(_("The variance between plants is estimated at (almost) zero: the plants "
                           "differ no more than the days of the same plant."))
    return res


def terms_table(results: list[MixedResult]) -> pd.DataFrame:
    rows = []
    for r in results:
        for _i, t in r.terms.iterrows():
            rows.append({_("parameter"): r.parameter, _("term"): t["term"], _("df"): int(t["df"]),
                         "chi2": t["chi2"], "p": t["p"]})
    return pd.DataFrame(rows, columns=[_("parameter"), _("term"), _("df"), "chi2", "p"])


def model_table(results: list[MixedResult]) -> pd.DataFrame:
    rows = []
    for r in results:
        rows.append({_("parameter"): r.parameter, _("model"): r.formula, _("observations"): r.n_obs,
                     _("plants"): r.n_plants, _("days"): r.n_days,
                     _("plant variance"): r.plant_var, _("residual variance"): r.resid_var,
                     "ICC": r.icc, _("log-likelihood (ML)"): r.loglik,
                     _("Shapiro-Wilk p (residuals)"): r.shapiro_p,
                     _("notes"): " ".join(r.notes)})
    return pd.DataFrame(rows)


def means_table(results: list[MixedResult]) -> pd.DataFrame:
    frames = []
    for r in results:
        if r.means.empty:
            continue
        f = r.means.copy()
        f.insert(0, _("parameter"), r.parameter)
        f["date"] = [format_date(x, "iso") for x in f["date"]]
        f[_("letters")] = [r.letters.get(pd.Timestamp(dt), {}).get(g, "")
                           for dt, g in zip(r.means["date"], r.means["group"])]
        frames.append(f)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def pairwise_table(results: list[MixedResult]) -> pd.DataFrame:
    frames = []
    for r in results:
        if r.pairwise.empty:
            continue
        f = r.pairwise.copy()
        f.insert(0, _("parameter"), r.parameter)
        f["date"] = [format_date(x, "iso") for x in f["date"]]
        frames.append(f)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
