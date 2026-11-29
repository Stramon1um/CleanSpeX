"""Bars, boxplots or points per group, one value per plant (adapted from Root2Data).

Used for a single scan day (the daily means of the plants) and for the values computed
from the time course (area under the curve, growth rates). The significance letters
come from the post hoc test. With treatment x genotype the bars are grouped by
genotype on the x axis and coloured by treatment (or the other way round).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from cleanspex.charts.style import (INK, ChartOptions, active_design, chart_colors,
                                    error_values, fit_letters, font, grid_shape, group_styles,
                                    letter_points, message, panels_error, put_panel_letter,
                                    tight)
from cleanspex.i18n import _


def draw_group_panel(ax, table: pd.DataFrame, col: str, order: list[str], opts: ChartOptions,
                     colors: dict, rng=None, ncol: int = 1, legend: bool = True,
                     letters: dict[str, str] | None = None, title: str = "",
                     ylabel: str = "") -> list[int]:
    """One value column on ``ax``. Returns n of each group of ``order``."""
    fs = font(opts)
    rng = rng if rng is not None else np.random.default_rng(42)
    groups = table["group"].astype(str)
    vals = [pd.to_numeric(table.loc[groups == g, col], errors="coerce").dropna().to_numpy(float)
            for g in order]
    counts = [len(v) for v in vals]
    design = active_design(order, opts)
    if design is not None:
        cluster = 1 - opts.color_by
        a_levels = design.levels_of(order, cluster)
        b_levels = design.levels_of(order, opts.color_by)
        step = 0.8 / len(b_levels)
        x = np.array([a_levels.index(design.level(t)[cluster])
                      + (b_levels.index(design.level(t)[opts.color_by]) - (len(b_levels) - 1) / 2) * step
                      for t in order], float)
        bar_w, box_w, spread = step * 0.9, step * 0.8, step * 0.22
        mark = 600 * min(1.0, step / 0.7) ** 2
    else:
        x = np.arange(len(order), dtype=float)
        bar_w, box_w, spread, mark = 0.7, 0.55, 0.15, 600
    cols = [colors.get(t, "#888888") for t in order]
    styles = group_styles(order, design, opts.color_by)
    means = np.array([v.mean() if len(v) else np.nan for v in vals])
    errs = error_values(vals, opts.error)
    has_err = np.isfinite(errs)
    kind = opts.group_kind
    if kind == "boxplot":
        data = [v if len(v) else np.array([np.nan]) for v in vals]
        bp = ax.boxplot(data, positions=x, widths=box_w, patch_artist=True, showfliers=not opts.show_points,
                        manage_ticks=False, medianprops={"color": INK, "linewidth": 1.4},
                        flierprops={"marker": "o", "markersize": 3, "markerfacecolor": INK})
        for patch, c, g in zip(bp["boxes"], cols, order):
            patch.set_facecolor(c)
            patch.set_edgecolor(INK)
            hatch = styles.get(g, ("", "", ""))[2]
            if hatch:
                patch.set_hatch(hatch)
        tops = np.array([v.max() if len(v) else np.nan for v in vals])
    elif kind == "points":
        if has_err.any():
            ax.errorbar(x[has_err], means[has_err], yerr=errs[has_err], fmt="none", ecolor=INK,
                        capsize=4, linewidth=1, zorder=3)
        ax.scatter(x, means, marker="_", s=mark, color=INK, zorder=4, linewidths=1.5)
        tops = np.where(has_err, means + np.nan_to_num(errs), means)
    else:
        bars = ax.bar(x, np.nan_to_num(means, nan=0.0), color=cols, width=bar_w, edgecolor=INK,
                      linewidth=0.6, zorder=2)
        for b, g in zip(bars, order):
            hatch = styles.get(g, ("", "", ""))[2]
            if hatch:
                b.set_hatch(hatch)
        if has_err.any():
            ax.errorbar(x[has_err], means[has_err], yerr=errs[has_err], fmt="none", ecolor=INK,
                        capsize=4 if design is None else 3, linewidth=1, zorder=3)
        tops = np.where(has_err, means + np.nan_to_num(errs), means)
    if opts.show_points or kind == "points":
        for i, (xi, v, c) in enumerate(zip(x, vals, cols)):
            if not len(v):
                continue
            jit = rng.uniform(-spread, spread, len(v))
            face = c if kind == "points" else (1, 1, 1, 0.85)
            ax.scatter(xi + jit, v, s=16, facecolor=face, edgecolor=INK, linewidth=0.6,
                       zorder=5)
            tops[i] = np.nanmax([tops[i], v.max()])
    if kind == "bars" or opts.zero:
        _lo, hi = ax.get_ylim()
        if hi > 0:
            ax.set_ylim(bottom=0)
    if opts.show_letters and letters:
        lo, hi = ax.get_ylim()
        size = letter_points(opts, design is not None)
        for i, (xi, t) in enumerate(zip(x, order)):
            letter = letters.get(t, "")
            if letter and np.isfinite(tops[i]):
                ax.annotate(letter, (xi, tops[i]), xytext=(0, 3), textcoords="offset points",
                            ha="center", va="bottom", fontsize=size,
                            fontweight="bold" if opts.letter_bold else "normal",
                            gid="significance-letter")
        ax._csx_letters = (lo, hi, float(np.nanmax(tops)) if np.isfinite(tops).any() else hi, size)
        fit_letters(ax)
    if design is not None:
        ticks, names = np.arange(len(a_levels), dtype=float), list(a_levels)
        ax.set_xlabel(design.names()[cluster], fontsize=fs)
    else:
        ticks = x
        names = [f"{t} (n={len(v)})" if opts.show_n else t for t, v in zip(order, vals)]
    if opts.label_angle in ("0", "45", "90"):
        angle = int(opts.label_angle)
    else:
        crowded = len(names) > 4 or max(len(t) for t in names) * len(names) * ncol > 70
        angle = 35 if crowded else 0
        if not crowded and opts.show_n and design is None:
            names = [f"{t}\n(n={len(v)})" for t, v in zip(order, vals)]
    ax.set_xticks(ticks)
    ax.set_xticklabels(names, rotation=angle, rotation_mode="anchor" if angle else "default",
                       ha="right" if angle else "center",
                       va="center" if angle == 90 else "top", fontsize=fs - 1)
    ax.set_ylabel(ylabel or col, fontsize=fs)
    if title:
        ax.set_title(title, fontsize=fs + 1, fontweight="bold")
    ax.tick_params(axis="y", labelsize=fs - 1)
    ax.spines[["top", "right"]].set_visible(False)
    if opts.grid:
        ax.grid(axis="y", color="#E5E5E5", linewidth=0.7, zorder=0)
        ax.set_axisbelow(True)
    ax.margins(x=0.08 if design is None else 0.04)
    if design is not None and legend:
        _level_legend(ax, design, order, colors, fs, opts, points=kind == "points")
    return counts


def _level_legend(ax, design, order, colors, fs, opts: ChartOptions, points: bool = False) -> None:
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    handles = []
    for level in design.levels_of(order, opts.color_by):
        t = next(t for t in order if design.level(t)[opts.color_by] == level)
        c = colors.get(t, "#888888")
        handles.append(Line2D([], [], marker="o", linestyle="", markerfacecolor=c,
                              markeredgecolor=INK, markersize=6, label=level) if points
                       else Patch(facecolor=c, edgecolor=INK, linewidth=0.6, label=level))
    ax.legend(handles=handles, title=design.names()[opts.color_by], fontsize=fs - 1,
              title_fontsize=fs - 1, frameon=False, loc="upper left", bbox_to_anchor=(1.01, 1.0),
              borderaxespad=0)


def draw_group_chart(fig: Figure, table: pd.DataFrame, cols: list[str], order: list[str],
                     opts: ChartOptions, letters: dict[str, dict[str, str]] | None = None,
                     titles: dict[str, str] | None = None,
                     ylabels: dict[str, str] | None = None) -> None:
    """One panel per value column of ``table`` (one row per plant, a ``group`` column)."""
    fig.clear()
    cols = [c for c in cols if c in table.columns]
    problem = panels_error(cols)
    if problem or not order:
        message(fig, problem or _("No group to draw."))
        return
    colors = chart_colors(order, opts)
    nrow, ncol = grid_shape(len(cols), opts.columns)
    rng = np.random.default_rng(42)  # reproducible jitter
    for k, c in enumerate(cols):
        ax = fig.add_subplot(nrow, ncol, k + 1)
        draw_group_panel(ax, table, c, order, opts, colors, rng, ncol,
                         legend=k == min(ncol, len(cols)) - 1,
                         letters=(letters or {}).get(c), title=(titles or {}).get(c, c),
                         ylabel=(ylabels or {}).get(c, ""))
        put_panel_letter(ax, k, opts)
    if opts.title:
        fig.suptitle(opts.title, fontsize=font(opts) + 3)
    tight(fig)
