"""Correlation matrix and PCA biplot (from Root2Data)."""

from __future__ import annotations

import numpy as np
from matplotlib.figure import Figure

from cleanspex.charts.style import (INK, ChartOptions, active_design, chart_colors, font,
                                    group_styles, message, tight)
from cleanspex.core.planteye import param_unit
from cleanspex.i18n import _
from cleanspex.stats.compare import stars
from cleanspex.stats.multivariate import CORR_METHODS, MIN_UNITS, PCA, Correlation, ellipse_points


def _short(name: str) -> str:
    """A parameter name without its unit (``Height mm`` -> ``Height``)."""
    unit = param_unit(name)
    if unit:
        name = name.strip()
        name = name[: name.rstrip(")").rfind(" ")].strip() if " " in name else name
    return name.split("(")[0].strip() or name


def short_names(parameters: list[str]) -> dict[str, str]:
    out = {p: _short(p) for p in parameters}
    seen = list(out.values())
    return {p: (s if seen.count(s) == 1 else p) for p, s in out.items()}


def draw_correlation(fig: Figure, corr: Correlation, opts: ChartOptions) -> None:
    fig.clear()
    if corr.is_empty():
        message(fig, "\n".join([_("A correlation matrix needs at least two parameters and {n} "
                                  "plants.").format(n=MIN_UNITS)] + corr.notes))
        return
    ax = fig.add_subplot(111)
    draw_correlation_panel(ax, corr, opts)
    if opts.title:
        ax.set_title(opts.title, fontsize=font(opts) + 2)
    tight(fig)
    fit_labels(ax, opts)


def draw_correlation_panel(ax, corr: Correlation, opts: ChartOptions) -> None:
    """The lower triangle of the matrix as coloured cells with r and its stars."""
    import matplotlib as mpl

    fs = font(opts)
    pars = corr.parameters
    k = len(pars)
    values = corr.r.to_numpy(float)
    shown = np.where(np.tril(np.ones((k, k), bool)), values, np.nan)
    cmap = mpl.colormaps["RdBu_r"].with_extremes(bad="none")
    mesh = ax.imshow(np.ma.masked_invalid(shown), cmap=cmap, vmin=-1, vmax=1, aspect="equal",
                     interpolation="nearest")
    ax._csx_cells = []
    for i in range(k):
        for j in range(i + 1):
            r = values[i, j]
            text = "-" if not np.isfinite(r) else (
                "1" if i == j else f"{r:.2f}\n{stars(corr.p_adj.iat[i, j])}".rstrip())
            color = "white" if np.isfinite(r) and abs(r) > 0.62 else "#222222"
            ax._csx_cells.append(ax.text(j, i, text, ha="center", va="center", color=color,
                                         fontsize=fs, linespacing=0.9, clip_on=True))
    names = short_names(pars)
    ax.set_xticks(range(k))
    ax.set_xticklabels([names[p] for p in pars], rotation=45, ha="right", rotation_mode="anchor",
                       fontsize=fs - 1)
    ax.set_yticks(range(k))
    ax.set_yticklabels([names[p] for p in pars], fontsize=fs - 1)
    ax.tick_params(length=0)
    ax.set_xticks(np.arange(-0.5, k, 1), minor=True)
    ax.set_yticks(np.arange(-0.5, k, 1), minor=True)
    ax.grid(which="minor", color="white", linewidth=1.2)
    ax.tick_params(which="minor", length=0)
    ax.spines[:].set_visible(False)
    cax = ax.inset_axes([0.955, 0.45, 0.03, 0.55]) if k > 2 else ax.inset_axes([1.04, 0.0, 0.05, 1.0])
    bar = ax.figure.colorbar(mesh, cax=cax, ticks=[-1, -0.5, 0, 0.5, 1])
    bar.ax.yaxis.set_ticks_position("left" if k > 2 else "right")
    bar.ax.tick_params(labelsize=fs - 1, length=2)
    bar.outline.set_visible(False)
    bar.set_label(f"{CORR_METHODS[corr.method]} r", fontsize=fs - 1)
    bar.ax.yaxis.set_label_position("left" if k > 2 else "right")


def draw_biplot(fig: Figure, res: PCA, order: list[str], opts: ChartOptions) -> None:
    fig.clear()
    if res.is_empty():
        message(fig, "\n".join([_("No PCA for these data.")] + res.notes))
        return
    ax = fig.add_subplot(111)
    draw_biplot_panel(ax, res, order, opts, chart_colors(order, opts))
    if opts.title:
        ax.set_title(opts.title, fontsize=font(opts) + 2)
    tight(fig)
    fit_labels(ax, opts)


def draw_biplot_panel(ax, res: PCA, order: list[str], opts: ChartOptions, colors: dict) -> None:
    """Plants coloured by group, parameters as arrows."""
    fs = font(opts)
    kx, ky = res.axes(opts.pca_axes)
    px, py = f"PC{kx}", f"PC{ky}"
    styles = group_styles(order, active_design(order, opts), opts.color_by)
    present = [t for t in order if (res.scores["group"] == t).any()]
    for t in present:
        pts = res.scores[res.scores["group"] == t]
        c = colors.get(t, "#888888")
        line, marker, _hatch = styles.get(t, ("-", "o", ""))
        if opts.ellipses:
            outline = ellipse_points(pts[px].to_numpy(), pts[py].to_numpy())
            if outline is not None:
                ax.fill(outline[:, 0], outline[:, 1], facecolor=c, alpha=0.10, zorder=1)
                ax.plot(outline[:, 0], outline[:, 1], color=c, linestyle=line, linewidth=0.9,
                        zorder=2)
        ax.scatter(pts[px], pts[py], s=26, marker=marker, facecolor=c, edgecolor=INK,
                   linewidth=0.5, zorder=3, label=t)
    ax.axhline(0, color="#BBBBBB", linewidth=0.7, zorder=0)
    ax.axvline(0, color="#BBBBBB", linewidth=0.7, zorder=0)
    load = res.loadings[[px, py]].to_numpy(float)
    reach = float(np.abs(res.scores[[px, py]].to_numpy(float)).max())
    longest = float(np.hypot(load[:, 0], load[:, 1]).max())
    scale = 0.95 * reach / longest if longest > 0 else 1.0
    names = short_names(res.parameters)
    ax._csx_labels = []
    for name, (lx, ly) in zip(res.parameters, load * scale):
        ax.annotate("", xy=(lx, ly), xytext=(0, 0), zorder=4,
                    arrowprops={"arrowstyle": "-|>", "color": "#333333", "linewidth": 0.9,
                                "shrinkA": 0, "shrinkB": 0, "mutation_scale": 8})
        length = max(1e-12, float(np.hypot(lx, ly)))
        label = ax.annotate(
            names[name], (lx, ly), xytext=(5 * lx / length, 5 * ly / length),
            textcoords="offset points", fontsize=fs - 1, color="#222222", zorder=5,
            ha="left" if lx >= 0 else "right", va="center", annotation_clip=False,
            bbox={"boxstyle": "round,pad=0.12", "facecolor": "white", "alpha": 0.75, "linewidth": 0})
        ax._csx_labels.append(label)
    ax.set_aspect("equal", adjustable="datalim")
    ax.margins(0.12)
    ax.set_xlabel(res.axis_label(kx), fontsize=fs)
    ax.set_ylabel(res.axis_label(ky), fontsize=fs)
    ax.tick_params(labelsize=fs - 1)
    ax.spines[["top", "right"]].set_visible(False)
    if opts.grid:
        ax.grid(color="#EEEEEE", linewidth=0.6, zorder=0)
        ax.set_axisbelow(True)
    ax.legend(fontsize=fs - 1, frameon=False, loc="upper left", bbox_to_anchor=(1.01, 1.0),
              borderaxespad=0)


def fit_labels(ax, opts: ChartOptions) -> None:
    """After the layout: numbers that fit their cells, arrow names that do not overlap."""
    fs = font(opts)
    cells = getattr(ax, "_csx_cells", None)
    if cells:
        ax.apply_aspect()
        k = len(ax.get_xticks())
        side = ax.get_window_extent().width * 72.0 / ax.figure.dpi / max(1, k)
        size = min(float(fs), side / 2.6)
        for text in cells:
            text.set_fontsize(max(1.0, size))
            text.set_visible(size >= 3.0)
    labels = getattr(ax, "_csx_labels", None)
    if labels:
        try:
            _spread(ax, labels)
        except Exception:
            pass


def _spread(ax, labels: list, rounds: int = 150) -> None:
    """Move overlapping labels apart, vertically."""
    ax.apply_aspect()
    renderer = ax.figure._get_renderer()
    boxes = [lab.get_window_extent(renderer) for lab in labels]
    y = np.array([b.y0 for b in boxes])
    h = np.array([b.height for b in boxes])
    moved = np.zeros(len(labels))
    for _ in range(rounds):
        any_overlap = False
        for i in range(len(labels)):
            for j in range(i + 1, len(labels)):
                if boxes[i].x1 < boxes[j].x0 or boxes[j].x1 < boxes[i].x0:
                    continue
                yi, yj = y[i] + moved[i], y[j] + moved[j]
                overlap = min(yi + h[i], yj + h[j]) - max(yi, yj)
                if overlap <= 0.5:
                    continue
                any_overlap = True
                up, down = (i, j) if (yi, i) >= (yj, j) else (j, i)
                moved[up] += overlap / 2 + 0.2
                moved[down] -= overlap / 2 + 0.2
        if not any_overlap:
            break
    to_points = 72.0 / ax.figure.dpi
    for lab, dy in zip(labels, moved):
        if abs(dy) > 0.01:
            x0, y0 = lab.xyann
            lab.xyann = (x0, y0 + dy * to_points)
