"""Correlation matrix and principal components of the parameters (from Root2Data).

Both work on one row per plant: its daily mean on the chosen day, or its area under
the curve / growth rate.

* Correlation: Pearson or Spearman on the plants that have both parameters, with p
  values adjusted for the number of pairs (Holm).
* PCA: principal components of the standardised parameters (the correlation matrix),
  by singular value decomposition, on the plants without missing values. A loading is
  the correlation of a parameter with a component.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy import stats

from cleanspex.i18n import _
from cleanspex.stats.compare import holm

CORR_METHODS = {"pearson": "Pearson", "spearman": "Spearman"}
MIN_UNITS = 4  # fewer plants say nothing about the relations between parameters
MAX_PCS = 8


@dataclass
class Correlation:
    parameters: list[str]
    method: str
    r: pd.DataFrame
    p: pd.DataFrame
    p_adj: pd.DataFrame
    n: pd.DataFrame
    units: int
    notes: list[str] = field(default_factory=list)

    def is_empty(self) -> bool:
        return len(self.parameters) < 2 or self.units < MIN_UNITS

    def table(self) -> pd.DataFrame:
        """One row per pair of parameters, the strongest correlation first."""
        cols = [_("parameter 1"), _("parameter 2"), "n", "r", "p", _("p adjusted (Holm)")]
        rows = []
        for i, a in enumerate(self.parameters):
            for b in self.parameters[i + 1:]:
                rows.append([a, b, int(self.n.at[a, b]), self.r.at[a, b], self.p.at[a, b],
                             self.p_adj.at[a, b]])
        out = pd.DataFrame(rows, columns=cols)
        if out.empty:
            return out
        return out.sort_values("r", key=lambda s: -s.abs(), kind="stable").reset_index(drop=True)


@dataclass
class PCA:
    parameters: list[str]
    scores: pd.DataFrame  # unit, group, PC1, PC2, ...
    loadings: pd.DataFrame  # parameters x components
    eigenvalues: np.ndarray
    explained: np.ndarray
    units: int
    notes: list[str] = field(default_factory=list)

    def is_empty(self) -> bool:
        return self.loadings.shape[1] < 2

    def components(self) -> list[str]:
        return list(self.loadings.columns)

    def axis_label(self, k: int) -> str:
        return f"PC{k} ({100 * self.explained[k - 1]:.1f} %)"

    def axes(self, wanted: tuple[int, int]) -> tuple[int, int]:
        last = len(self.components())
        a, b = (min(max(1, int(v)), last) for v in wanted)
        if a == b:
            b = 2 if a == 1 else 1
        return a, b

    def table(self) -> pd.DataFrame:
        cols = self.components()[:MAX_PCS]
        k = len(cols)
        out = self.loadings[cols].copy()
        out.loc[_("Eigenvalue")] = self.eigenvalues[:k]
        out.loc[_("Explained variance (%)")] = 100 * self.explained[:k]
        out.loc[_("Cumulative variance (%)")] = 100 * np.cumsum(self.explained)[:k]
        return out.rename_axis(_("parameter")).reset_index()

    def scores_table(self) -> pd.DataFrame:
        ids = [c for c in self.scores.columns if c not in self.loadings.columns]
        return self.scores[ids + self.components()[:MAX_PCS]].copy()


def listed(names: list[str], most: int = 6) -> str:
    text = ", ".join(names[:most])
    if len(names) > most:
        text += " " + _("and {n} more").format(n=len(names) - most)
    return text


def _unit_values(units: pd.DataFrame, parameters: list[str], order: list[str]
                 ) -> tuple[pd.DataFrame, list[str], list[str]]:
    parameters = [p for p in dict.fromkeys(parameters) if p in units.columns]
    u = units[units["group"].astype(str).isin([str(t) for t in order])].copy().reset_index(drop=True)
    for p in parameters:
        u[p] = pd.to_numeric(u[p], errors="coerce").replace([np.inf, -np.inf], np.nan)
    kept, constant = [], []
    for p in parameters:
        v = u[p].dropna().to_numpy(float)
        varies = len(v) >= 2 and np.ptp(v) > 1e-12 * max(1.0, float(np.abs(v).max()))
        (kept if varies else constant).append(p)
    notes = []
    if constant:
        notes.append(_("Left out (empty or all the same): {names}.").format(names=listed(constant)))
    return u, kept, notes


def correlation(units: pd.DataFrame, parameters: list[str], order: list[str],
                method: str = "pearson") -> Correlation:
    method = method if method in CORR_METHODS else "pearson"
    u, pars, notes = _unit_values(units, parameters, order)
    x = u[pars].astype(float) if pars else pd.DataFrame(index=u.index)
    valid = x.notna().to_numpy(float)
    n = pd.DataFrame((valid.T @ valid).astype(int), index=pars, columns=pars)
    r = x.corr(method=method, min_periods=MIN_UNITS) if pars else pd.DataFrame(index=pars, columns=pars, dtype=float)
    rv = np.clip(r.to_numpy(float), -1.0, 1.0)
    nv = n.to_numpy(float)
    with np.errstate(all="ignore"):
        t = np.abs(rv) * np.sqrt((nv - 2) / np.maximum(1e-300, 1 - rv ** 2))
        pv = 2 * stats.t.sf(t, nv - 2)
    pv = np.where(np.isfinite(rv) & (nv > 2), pv, np.nan)
    adj = np.full_like(pv, np.nan)
    iu = np.triu_indices(len(pars), 1)
    raw = pv[iu]
    if np.isfinite(raw).any():
        values = np.asarray(holm(raw), float)
        adj[iu] = values
        adj.T[iu] = values
    if pars and len(u) < MIN_UNITS:
        notes.append(_("At least {n} plants are needed.").format(n=MIN_UNITS))
    frame = lambda a: pd.DataFrame(a, index=pars, columns=pars)  # noqa: E731
    return Correlation(pars, method, frame(rv), frame(pv), frame(adj), n, len(u), notes)


def pca(units: pd.DataFrame, parameters: list[str], order: list[str]) -> PCA:
    """A parameter missing in more than half of the plants is left out; so are, then,
    the plants with a missing value."""
    u, pars, notes = _unit_values(units, parameters, order)
    sparse = [p for p in pars if u[p].isna().mean() > 0.5]
    if sparse:
        pars = [p for p in pars if p not in sparse]
        notes.append(_("Left out (missing in more than half of the plants): {names}.").format(
            names=listed(sparse)))
    complete = u[u[pars].notna().all(axis=1)] if pars else u.iloc[:0]
    dropped = len(u) - len(complete)
    if pars and dropped:
        notes.append(_("{n} plant(s) with missing values are left out.").format(n=dropped))
    flat = [p for p in pars if len(complete) < 2 or np.ptp(complete[p].to_numpy(float)) == 0]
    if flat and len(complete) >= 2:
        pars = [p for p in pars if p not in flat]
        notes.append(_("Left out (all the same): {names}.").format(names=listed(flat)))
    ids = [c for c in ("unit", "group") if c in complete.columns]
    if len(pars) < 2 or len(complete) < MIN_UNITS:
        notes.append(_("A PCA needs at least two parameters that vary and {n} plants.").format(
            n=MIN_UNITS))
        return PCA(pars, complete[ids].reset_index(drop=True), pd.DataFrame(index=pars),
                   np.zeros(0), np.zeros(0), len(complete), notes)
    x = complete[pars].to_numpy(float)
    z = (x - x.mean(axis=0)) / x.std(axis=0, ddof=1)
    uu, s, vt = np.linalg.svd(z, full_matrices=False)
    eig = s ** 2 / (len(z) - 1)
    k = min(max(2, int(np.sum(eig > 1e-10 * eig[0]))), len(eig))
    # the sign of a component is arbitrary: its largest loading is positive, always
    for j in range(k):
        if vt[j, int(np.argmax(np.abs(vt[j])))] < 0:
            vt[j], uu[:, j] = -vt[j], -uu[:, j]
    names = [f"PC{j + 1}" for j in range(k)]
    scores = pd.concat([complete[ids].reset_index(drop=True),
                        pd.DataFrame(uu[:, :k] * s[:k], columns=names)], axis=1)
    loadings = pd.DataFrame((vt[:k] * np.sqrt(eig[:k])[:, None]).T, index=pars, columns=names)
    return PCA(pars, scores, loadings, eig[:k], eig[:k] / eig.sum(), len(complete), notes)


def ellipse_points(x, y, level: float = 0.95, points: int = 120) -> np.ndarray | None:
    """Outline of the ellipse that holds ``level`` of a group (bivariate t), or None."""
    xy = np.column_stack([np.asarray(x, float), np.asarray(y, float)])
    n = len(xy)
    if n < 4:
        return None
    cov = np.cov(xy, rowvar=False)
    if not np.all(np.isfinite(cov)) or np.linalg.det(cov) <= 1e-12 * max(1e-300, np.trace(cov) ** 2):
        return None
    chol = np.linalg.cholesky(cov)
    radius = np.sqrt(2 * stats.f.ppf(level, 2, n - 1))
    a = np.linspace(0, 2 * np.pi, points)
    return xy.mean(axis=0) + radius * (np.column_stack([np.cos(a), np.sin(a)]) @ chol.T)
