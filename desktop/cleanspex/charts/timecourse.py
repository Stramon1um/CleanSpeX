"""Time course: mean of every group on every scan day, with SE, SD or 95 % CI.

As in the web app: one panel per parameter, a line per group, the error as a band (or
as bars), n of the groups in the legend of the first panel, the date on the x axis.
Optionally a thin line per plant, and stars over the days whose test (adjusted across
the days) is significant.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from matplotlib import dates as mdates
from matplotlib import transforms
from matplotlib.figure import Figure
from matplotlib.ticker import FixedLocator, FuncFormatter

from cleanspex.charts.style import (ChartOptions, active_design, chart_colors, font,
                                    grid_shape, group_styles, message, panels_error,
                                    put_panel_letter, tight)
from cleanspex.core.planteye import param_unit
from cleanspex.i18n import _, format_date

ERROR_COLUMN = {"se": "se", "sd": "sd", "ci": "ci", "none": None}


def y_label(param: str, opts: ChartOptions) -> str:
    base = opts.ylabel or _("Mean value")
    unit = param_unit(param)
    return f"{base} [{unit}]" if unit else base


def _n_label(sub: pd.DataFrame) -> str:
    if sub.empty:
        return ""
    lo, hi = int(sub["n"].min()), int(sub["n"].max())
    return f" (n={hi})" if lo == hi else f" (n={lo}-{hi})"


def date_axis(ax, dates: list, fs: int) -> None:
    dates = sorted(pd.Timestamp(d) for d in dates)
    nums = mdates.date2num([d.to_pydatetime() for d in dates])
    if len(dates) <= 12:
        ax.xaxis.set_major_locator(FixedLocator(nums))
    else:
        ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=4, maxticks=10))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _p: format_date(mdates.num2date(v))))
    for lab in ax.get_xticklabels():
        lab.set_rotation(30)
        lab.set_ha("right")
        lab.set_fontsize(fs - 1)
    if len(nums) == 1:
        ax.set_xlim(nums[0] - 1, nums[0] + 1)
    else:
        pad = 0.03 * (nums[-1] - nums[0])
        ax.set_xlim(nums[0] - pad, nums[-1] + pad)


def draw_time_panel(ax, means: pd.DataFrame, param: str, order: list[str], opts: ChartOptions,
                    colors: dict, daily: pd.DataFrame | None = None, selected=None,
                    stars: dict | None = None, legend: bool = True) -> None:
    fs = font(opts)
    sub = means[means["param"] == param]
    styles = group_styles(order, active_design(order, opts), opts.color_by)
    err_col = ERROR_COLUMN.get(opts.error)
    nonneg = bool((sub["mean"].dropna() >= 0).all())
    all_dates = sorted(sub["date"].unique()) if not sub.empty else []
    if opts.show_plants and daily is not None and param in daily.columns:
        d = daily if selected is None else daily[daily["unit"].isin(set(selected))]
        for (_unit, grp), plant in d.groupby(["unit", "group"], sort=False):
            if grp not in order:
                continue
            plant = plant.sort_values("date")
            ax.plot(plant["date"], pd.to_numeric(plant[param], errors="coerce"),
                    color=colors.get(grp, "#888888"), linewidth=0.6, alpha=0.35, zorder=1)
    for g in order:
        d = sub[sub["group"] == g].sort_values("date")
        if d.empty:
            continue
        c = colors.get(g, "#888888")
        line, marker, _hatch = styles.get(g, ("-", "o", ""))
        x = d["date"].to_numpy()
        y = d["mean"].to_numpy(float)
        e = d[err_col].to_numpy(float) if err_col else np.full(len(d), np.nan)
        label = f"{g}{_n_label(d) if opts.show_n else ''}"
        ax.plot(x, y, linestyle=line, color=c, linewidth=2.0, zorder=3, label=label,
                marker=marker if (len(d) == 1 or not opts.ribbon or active_design(order, opts)) else None,
                markersize=4)
        ok = np.isfinite(e)
        if ok.any():
            lo = y - np.nan_to_num(e)
            if nonneg:
                lo = np.maximum(lo, 0)
            if opts.ribbon and len(d) > 1:
                ax.fill_between(x, lo, y + np.nan_to_num(e), color=c, alpha=0.18, linewidth=0,
                                zorder=2)
            else:
                ax.errorbar(x[ok], y[ok], yerr=[(y - lo)[ok], e[ok]], fmt="none", ecolor=c,
                            capsize=3, linewidth=1.0, zorder=3)
    if not all_dates:
        ax.axis("off")
        ax.text(0.5, 0.5, f"{param}\n{_('No values for the selected pots.')}", ha="center",
                va="center", color="#666666", fontsize=fs)
        return
    date_axis(ax, all_dates, fs)
    if opts.zero and nonneg:
        ax.set_ylim(bottom=0)
    ax.set_ylabel(y_label(param, opts), fontsize=fs)
    ax.tick_params(axis="y", labelsize=fs - 1)
    ax.spines[["top", "right"]].set_visible(False)
    if opts.grid:
        ax.grid(color="#E5E5E5", linewidth=0.7, zorder=0)
        ax.set_axisbelow(True)
    pad = 6
    if opts.show_stars and stars:
        trans = transforms.blended_transform_factory(ax.transData, ax.transAxes)
        for d, s in stars.items():
            ax.text(mdates.date2num(pd.Timestamp(d).to_pydatetime()), 1.0, s, transform=trans,
                    ha="center", va="bottom", fontsize=fs + 1, fontweight="bold", clip_on=False)
        pad = fs + 10
    ax.set_title(param, fontsize=fs + 1, fontweight="bold", pad=pad)
    if legend and ax.get_legend_handles_labels()[0]:
        ax.legend(fontsize=fs - 1, frameon=False, loc="best")


def draw_time_course(fig: Figure, means: pd.DataFrame, params: list[str], order: list[str],
                     opts: ChartOptions, daily: pd.DataFrame | None = None, selected=None,
                     stars: dict[str, dict] | None = None) -> None:
    """One panel per parameter. ``stars``: parameter -> {date: stars}."""
    fig.clear()
    params = [p for p in params if (means["param"] == p).any()] if not means.empty else []
    problem = panels_error(params)
    if problem or not order:
        message(fig, problem or _("No group to draw."))
        return
    colors = chart_colors(order, opts)
    nrow, ncol = grid_shape(len(params), opts.columns)
    for k, p in enumerate(params):
        ax = fig.add_subplot(nrow, ncol, k + 1)
        draw_time_panel(ax, means, p, order, opts, colors, daily, selected,
                        (stars or {}).get(p), legend=k == 0)
        put_panel_letter(ax, k, opts)
    if opts.title:
        fig.suptitle(opts.title, fontsize=font(opts) + 3)
    tight(fig)
