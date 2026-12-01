"""The bench map: every pot at its place on the bench (``unit`` = a:x:y).

As in the web app: pots coloured by group, or by the value of a parameter on a day
(viridis), or by the deviation from the mean of the group (red below, blue above;
3 robust SD use the whole scale, an outlier saturates). With a parameter colour the
border keeps the colour of the group. Excluded pots are gray with a dashed border;
possible outliers carry a ``!``. Every value of ``a`` is a block of its own.

The same drawing serves the window (clicks are found with ``BenchLayout.pot_at``),
the saved files and the report.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap, Normalize, to_rgba
from matplotlib.figure import Figure
from matplotlib.patches import Circle, FancyBboxPatch, Patch

from cleanspex.charts.style import label_color
from cleanspex.core.bench import resid_cap, value_limits
from cleanspex.i18n import _, format_number

SEQ_CMAP = "viridis"
DIV_CMAP = LinearSegmentedColormap.from_list(
    "csx_deviation", ["#B2182B", "#EF8A62", "#FDDBC7", "#F7F7F7", "#D1E5F0", "#67A9CF", "#2166AC"])
NA_FILL = "#F3F4F6"
EXCLUDED_FILL = "#D1D5DB"
EXCLUDED_EDGE = "#9CA3AF"
FLAG = "#B45309"
LIGHT = {"bg": "#FFFFFF", "fg": "#374151"}
DARK = {"bg": "#1E261D", "fg": "#D8E8D5"}
INSET = 0.06


@dataclass
class MapSpec:
    pots: pd.DataFrame  # unit, group, posA, posX, posY
    colors: dict  # group -> colour
    selected: set
    mode: str = "group"  # group, value, resid
    values: dict = field(default_factory=dict)  # unit -> value (or deviation)
    flagged: dict = field(default_factory=dict)  # unit -> text
    scale_title: str = ""
    labels: str = "unit"  # unit, value, none
    dark: bool = False
    highlight: str = ""
    order: list = field(default_factory=list)  # groups in the legend
    legend: bool = True


@dataclass
class BenchLayout:
    ax: object = None
    cells: dict = field(default_factory=dict)  # unit -> (x0, y0, x1, y1) in data coordinates

    def pot_at(self, x: float | None, y: float | None) -> str | None:
        if x is None or y is None:
            return None
        for unit, (x0, y0, x1, y1) in self.cells.items():
            if x0 <= x <= x1 and y0 <= y <= y1:
                return unit
        return None


def bench_order(values) -> list[str]:
    """Benches (the ``a`` of a:x:y) in numeric order when they are numbers."""
    def key(b):
        try:
            return (0, float(b), str(b))
        except ValueError:
            return (1, 0.0, str(b))
    return sorted(dict.fromkeys(str(v) for v in values), key=key)


def scale_colors(spec: MapSpec):
    """Colour of every pot for the value or deviation modes, the norm and the colormap."""
    units = spec.pots["unit"].tolist()
    x = np.array([spec.values.get(u, np.nan) for u in units], float)
    sel = np.array([u in spec.selected for u in units])
    if spec.mode == "resid":
        cap = resid_cap(x[sel & np.isfinite(x)])
        norm, cmap = Normalize(-cap, cap, clip=True), DIV_CMAP
    else:
        lo, hi = value_limits(x, sel)
        if hi <= lo:
            lo, hi = lo - 0.5, hi + 0.5
        import matplotlib as mpl
        norm, cmap = Normalize(lo, hi, clip=True), mpl.colormaps[SEQ_CMAP]
    cols = {u: (to_rgba(NA_FILL) if not np.isfinite(v) else cmap(norm(v))) for u, v in zip(units, x)}
    return cols, norm, cmap


def draw_bench_map(fig: Figure, spec: MapSpec, rect: tuple | None = None) -> BenchLayout:
    """The whole figure, or the rectangle ``rect`` (x, y, width, height in figure fractions)
    of a larger one (a page of the report)."""
    theme = DARK if spec.dark else LIGHT
    if rect is None:
        fig.clear()
        fig.set_facecolor(theme["bg"])
        rect = (0.0, 0.0, 1.0, 1.0)
    rx, ry, rw, rh = rect
    layout = BenchLayout()
    if spec.pots.empty:
        return layout
    ax = fig.add_axes([rx + 0.02 * rw, ry + 0.02 * rh, 0.96 * rw, 0.96 * rh])
    layout.ax = ax
    ax.set_facecolor(theme["bg"])
    ax.axis("off")
    benches = bench_order(spec.pots["posA"])
    ncol = int(spec.pots["posX"].max())
    by_value = spec.mode in ("value", "resid") and spec.values
    fills, norm, cmap = scale_colors(spec) if by_value else ({}, None, None)
    y_off = 0.0
    title_h = 0.9 if len(benches) > 1 else 0.0
    texts = []  # pot labels, resized after the layout
    for b in benches:
        part = spec.pots[spec.pots["posA"].astype(str) == b]
        nrow = int(part["posY"].max())
        if title_h:
            ax.text(0, y_off + 0.35, f"{_('Bench')} {b}", ha="left", va="center",
                    fontsize=10, fontweight="bold", color=theme["fg"])
        top = y_off + title_h + 0.55
        for cx in range(1, ncol + 1):
            texts.append(("axis", ax.text(cx - 0.5, top - 0.25, str(cx), ha="center", va="center",
                                          color=theme["fg"], fontsize=8)))
        for row in range(1, nrow + 1):
            texts.append(("axis", ax.text(-0.18, top + row - 0.5, str(row), ha="right",
                                          va="center", color=theme["fg"], fontsize=8)))
        for r in part.itertuples(index=False):
            unit, group = str(r.unit), str(r.group)
            sel = unit in spec.selected
            gcol = spec.colors.get(group, to_rgba("#888888"))
            col = fills.get(unit, gcol) if by_value else gcol
            x0, y0 = r.posX - 1 + INSET, top + r.posY - 1 + INSET
            w = 1 - 2 * INSET
            face = col if sel else to_rgba(EXCLUDED_FILL)
            edge = gcol if sel else to_rgba(EXCLUDED_EDGE)
            lw = (2.6 if by_value else 1.6) if sel else 1.2
            # add_artist, not add_patch: the limits of the axes are set below, and the data
            # limits of hundreds of rounded patches would cost a third of the drawing
            pot = FancyBboxPatch((x0, y0), w, w, boxstyle="round,pad=0,rounding_size=0.16",
                                 facecolor=face, edgecolor=edge, linewidth=lw,
                                 linestyle="-" if sel else (0, (3, 2)), zorder=2)
            ax.add_artist(pot)
            if unit == spec.highlight:
                ax.add_artist(FancyBboxPatch((x0 - 0.05, y0 - 0.05), w + 0.1, w + 0.1,
                                             boxstyle="round,pad=0,rounding_size=0.2",
                                             facecolor="none", edgecolor=theme["fg"],
                                             linewidth=2.2, zorder=4))
            layout.cells[unit] = (x0, y0, x0 + w, y0 + w)
            if spec.labels != "none":
                if spec.labels == "value" and by_value:
                    v = spec.values.get(unit, np.nan)
                    text = format_number(v, signed=spec.mode == "resid")
                else:
                    text = unit
                color = label_color(face, theme["bg"]) if sel else EXCLUDED_EDGE
                texts.append(("pot", ax.text(x0 + w / 2, y0 + w / 2, text, ha="center",
                                             va="center", color=color, fontsize=8,
                                             fontweight="bold", zorder=3)))
            if sel and unit in spec.flagged:
                cx, cy = x0 + w - 0.17, y0 + 0.17
                ax.add_artist(Circle((cx, cy), 0.14, facecolor=FLAG, edgecolor=theme["bg"],
                                     linewidth=1.2, zorder=5))
                texts.append(("flag", ax.text(cx, cy, "!", ha="center", va="center",
                                              color="white", fontsize=8, fontweight="bold",
                                              zorder=6)))
        y_off = top + nrow + 0.4
    ax.set_xlim(-0.45, ncol + 0.05)
    ax.set_ylim(y_off, -0.05)
    ax.set_aspect("equal")
    handles = []
    if spec.legend:
        order = spec.order or list(spec.colors)
        handles = [Patch(facecolor=spec.colors[g], edgecolor="none", label=g) for g in order
                   if g in spec.colors and (spec.pots["group"].astype(str) == g).any()]
    ncols = min(len(handles), 6) if handles else 1
    legend_rows = int(np.ceil(len(handles) / 6)) if handles else 0
    fh = fig.get_figheight() * 72.0 * rh  # points
    # room under the map, in points: colour scale (bar, ticks, title) and legend rows
    room = (54 if by_value else 0) + 20 * legend_rows + 8
    bottom = min(0.45, room / fh)
    ax.set_position([rx + 0.02 * rw, ry + bottom * rh, 0.96 * rw, (0.98 - bottom) * rh])
    ax.set_anchor("N")  # the map at the top, its legends right under it
    leg = None
    if handles:
        leg = fig.legend(handles=handles, loc="upper center", ncol=ncols, frameon=False,
                         fontsize=9, labelcolor=theme["fg"], handlelength=1.2, columnspacing=1.2)
    cax = None
    if by_value and norm is not None:
        import matplotlib as mpl
        cax = fig.add_axes([rx + 0.25 * rw, ry, 0.5 * rw, 0.02 * rh])
        bar = fig.colorbar(mpl.cm.ScalarMappable(norm=norm, cmap=cmap), cax=cax,
                           orientation="horizontal")
        bar.outline.set_visible(False)
        bar.ax.tick_params(labelsize=8, colors=theme["fg"], length=2)
        bar.set_label(spec.scale_title, fontsize=9, color=theme["fg"])

    def place_legends() -> None:
        ax.apply_aspect()
        h = fig.get_figheight() * 72.0
        y = ax.get_position().y0 - 8 / h
        if cax is not None:
            cax.set_position([rx + 0.25 * rw, y - 9 / h, 0.5 * rw, 9 / h])
            y -= 9 / h + 40 / h
        if leg is not None:
            leg.set_bbox_to_anchor((rx + 0.5 * rw, y), transform=fig.transFigure)

    def fit() -> None:
        """Pot labels as large as the pots allow."""
        ax.apply_aspect()
        bbox = ax.get_window_extent()
        x0, x1 = ax.get_xlim()
        cell_px = bbox.width / max(1e-9, (x1 - x0))
        cell_pt = cell_px * 72.0 / fig.dpi
        for kind, t in texts:
            if kind == "pot":
                n = max(4, len(t.get_text()))
                t.set_fontsize(max(3.0, min(11.0, cell_pt * 0.82 / (0.62 * n))))
            elif kind == "flag":
                t.set_fontsize(max(3.0, min(10.0, cell_pt * 0.2)))
            else:
                t.set_fontsize(max(4.0, min(10.0, cell_pt * 0.22)))

    def fit_all() -> None:
        fit()
        place_legends()

    ax._csx_fit = fit_all
    fit_all()
    return layout


def map_aspect(pots: pd.DataFrame) -> float:
    """Height / width of the map, for a figure of the right shape."""
    if pots.empty:
        return 0.6
    benches = bench_order(pots["posA"])
    rows = sum(int(pots[pots["posA"].astype(str) == b]["posY"].max()) + 1.0 for b in benches)
    rows += 0.9 * (len(benches) > 1) * len(benches)
    cols = int(pots["posX"].max()) + 0.5
    return min(3.0, max(0.25, rows / cols)) + 0.12
