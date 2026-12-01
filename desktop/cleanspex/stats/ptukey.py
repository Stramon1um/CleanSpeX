"""The studentized range distribution: p-values of Tukey's HSD.

scipy's ``studentized_range.sf`` integrates adaptively and takes 3 ms per value; the
tests on every day of a time course need hundreds of them (seconds). This is the
algorithm of R's ``ptukey`` (Copenhaver and Holland 1988, as in R's nmath): Gauss-Legendre
quadrature of fixed order, here computed for all the values at once. It gives R's numbers.

P(Q < q) = integral over s of f(s) W(q s), where s is the ratio of the estimated to the
true standard deviation (s^2 = chi^2_df / df) and W(w) is the probability that the range
of k standard normal values is below w.
"""

from __future__ import annotations

import numpy as np
from scipy.special import gammaln, ndtr

# nodes and weights on [-1, 1]: 12 points for the range, 16 for the standard deviation
_X12, _A12 = np.polynomial.legendre.leggauss(12)
_X16, _A16 = np.polynomial.legendre.leggauss(16)
_SQRT_2PI = np.sqrt(2.0 * np.pi)


def _range_cdf(w: np.ndarray, k: int) -> np.ndarray:
    """W(w): probability that the range of ``k`` standard normal values is below ``w``
    (Hartley's form, R's ``wprob``)."""
    w = np.asarray(w, float)
    out = np.ones(w.shape)
    half = 0.5 * w
    todo = half < 8.0  # beyond, W = 1 within 1e-14
    for nint, sel in ((2, todo & (w > 3.0)), (3, todo & (w <= 3.0))):
        if not sel.any():
            continue
        ws, lo = w[sel], half[sel]
        # first term: all k values within +- w/2
        first = 2.0 * ndtr(lo) - 1.0
        first = np.where(first >= np.exp(-50.0 / k), first ** k, 0.0)
        # second term: 2 k times the integral from w/2 to 8 of
        # phi(z) (Phi(z) - Phi(z - w))^(k - 1), on nint intervals
        b = 0.5 * (8.0 - lo) / nint  # half width of an interval
        mids = lo[:, None] + b[:, None] * (2.0 * np.arange(nint) + 1.0)
        z = mids[:, :, None] + b[:, None, None] * _X12  # (values, intervals, nodes)
        inner = ndtr(z) - ndtr(z - ws[:, None, None])
        keep = (z * z <= 60.0) & (inner >= np.exp(-30.0 / (k - 1)))
        with np.errstate(under="ignore"):
            terms = np.where(keep, _A12 * np.exp(-0.5 * z * z) * np.power(np.maximum(inner, 0.0), k - 1),
                             0.0)
        second = terms.sum(axis=(1, 2)) * (2.0 * b * k / _SQRT_2PI)
        p = first + second
        out[sel] = np.where(p <= np.exp(-30.0), 0.0, np.minimum(p, 1.0))
    return out


def _cdf(q: np.ndarray, k: int, df: float) -> np.ndarray:
    """P(Q < q) for q > 0 and finite (R's ``ptukey`` with one range)."""
    if df > 25000:
        return _range_cdf(q, k)
    # the variable of integration is u = 2 s^2; its density, in logarithm, at the nodes
    f2 = 0.5 * df
    ulen = 1.0 if df <= 100 else 0.5 if df <= 800 else 0.25 if df <= 5000 else 0.125
    lead = f2 * np.log(df) - df * np.log(2.0) - gammaln(f2) + np.log(ulen)
    u = (2.0 * np.arange(1, 51)[:, None] - 1.0) * ulen + _X16 * ulen  # 50 intervals
    t1 = lead + (f2 - 1.0) * np.log(u) - u * (0.25 * df)
    keep = t1 >= -30.0  # exp(t1) < 1e-13 adds nothing
    u, weight = u[keep], (np.broadcast_to(_A16, keep.shape)[keep] * np.exp(t1[keep]))
    w = q[:, None] * np.sqrt(0.5 * u)[None, :]
    ans = (_range_cdf(w.ravel(), k).reshape(w.shape) * weight).sum(axis=1)
    return np.minimum(ans, 1.0)


def studentized_range_sf(q, k: int, df: float) -> np.ndarray:
    """P(Q >= q) for the range of ``k`` means with ``df`` degrees of freedom; ``q`` is
    an array of any shape (NaN stays NaN)."""
    q = np.asarray(q, float)
    out = np.full(q.shape, np.nan)
    if k < 2 or not np.isfinite(df) or df < 2:
        from scipy.stats import studentized_range  # outside R's range: scipy

        return np.asarray(studentized_range.sf(q, k, df), float)
    out[q <= 0] = 1.0
    out[np.isposinf(q)] = 0.0
    mid = np.isfinite(q) & (q > 0)
    if mid.any():
        out[mid] = np.maximum(0.0, 1.0 - _cdf(q[mid], int(k), float(df)))
    return out


def tukey_hsd(samples: list[np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    """Tukey-Kramer test of every pair of samples, as ``scipy.stats.tukey_hsd``: the
    matrix of the differences of the means (row minus column) and of the p-values."""
    args = [np.asarray(s, float) for s in samples]
    k = len(args)
    if k < 2 or any(a.size < 1 for a in args):
        raise ValueError("Tukey's test needs at least two groups.")
    n = np.array([a.size for a in args], float)
    means = np.array([a.mean() for a in args])
    df = n.sum() - k
    if df < 1:
        raise ValueError("Tukey's test needs more plants than groups.")
    var = np.array([a.var(ddof=1) if a.size > 1 else 0.0 for a in args])
    mse = float(np.sum(var * (n - 1)) / df)
    diff = means[:, None] - means[None, :]
    with np.errstate(divide="ignore", invalid="ignore"):
        stat = np.abs(diff) / np.sqrt(0.5 * mse * (1.0 / n[:, None] + 1.0 / n[None, :]))
    return diff, studentized_range_sf(stat, k, df)
