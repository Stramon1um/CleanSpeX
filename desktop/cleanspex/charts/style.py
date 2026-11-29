"""Palettes, chart options and helpers shared by every chart.

The palettes are those of the web app (and of CleanRhizo): NPG (ggsci), Okabe-Ito
without black (readable with colour-vision deficiency) and a grayscale made on the
number of groups, every colour at 80 % opacity. Colours follow the order of the
palette: the first group shown takes the first colour. With treatment x genotype the
colour belongs to the treatment (as in the charts by treatment) and the genotype is
told apart by line style, marker and hatch.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field

import numpy as np
from matplotlib.colors import to_rgba
from matplotlib.figure import Figure
from scipy import stats

from cleanspex.i18n import N_, _
from cleanspex.stats.compare import Design

PALETTES = {
    "npg": ["#E64B35", "#4DBBD5", "#00A087", "#3C5488", "#F39B7F", "#8491B4", "#91D1C2",
            "#DC0000", "#7E6148", "#B09C85"],
    "okabe": ["#E69F00", "#56B4E9", "#009E73", "#F0E442", "#0072B2", "#D55E00", "#CC79A7",
              "#999999"],
}
PALETTE_NAMES = {"npg": N_("NPG"), "okabe": N_("Okabe-Ito (colour-blind safe)"),
                 "gray": N_("Grayscale")}
DEFAULT_PALETTE = "npg"
ALPHA = 0.8
ERROR_BARS = {"se": N_("SE"), "sd": N_("SD"), "ci": N_("95 % CI"), "none": N_("no error bars")}
LINESTYLES = ["-", "--", ":", "-."]
MARKERS = ["o", "s", "^", "D", "v", "P"]
HATCHES = ["", "///", "...", "xxx", "\\\\\\", "+++"]
INK = "#1A1A1A"
MAX_PANELS = 40


def gray_colors(n: int, start: float = 0.2, end: float = 0.7, gamma: float = 2.2) -> list[str]:
    """R's ``gray.colors(n, start, end)``."""
    if n <= 1:
        levels = [start]
    else:
        levels = np.linspace(start ** gamma, end ** gamma, n) ** (1 / gamma)
    # rounded half up, as R's gray(): 0.7 -> 179 (B3)
    return ["#" + f"{int(v * 255 + 0.5):02X}" * 3 for v in levels]


def palette_colors(name: str, n: int) -> list[tuple]:
    """``n`` colours of the palette (RGBA, 80 % opaque); npg and okabe start again after
    their last colour."""
    base = gray_colors(max(n, 1)) if name == "gray" else PALETTES.get(name, PALETTES[DEFAULT_PALETTE])
    return [to_rgba(base[i % len(base)], ALPHA) for i in range(n)]


def group_colors(order: list[str], palette: str = DEFAULT_PALETTE,
                 custom: dict[str, str] | None = None, design: Design | None = None,
                 color_by: int = 0) -> dict[str, tuple]:
    """Colour of each group. With a ``design`` the colour belongs to the level of factor
    ``color_by`` (0: treatment), and ``custom`` is by level."""
    order = [str(t) for t in dict.fromkeys(order)]
    if design is not None:
        levels = design.levels_of(order, color_by)
        by_level = group_colors(levels, palette, custom)
        return {t: by_level.get(design.level(t)[color_by], to_rgba("#888888", ALPHA)) for t in order}
    cols = palette_colors(palette, len(order))
    out = dict(zip(order, cols))
    for t, c in (custom or {}).items():
        if t in out and c:
            out[t] = to_rgba(c, ALPHA)
    return out


def group_styles(order: list[str], design: Design | None, color_by: int = 0) -> dict[str, tuple]:
    """(line style, marker, hatch) of each group: by level of the other factor."""
    out = {}
    other = 1 - color_by
    levels = design.levels_of(list(order), other) if design is not None else []
    for t in order:
        k = levels.index(design.level(t)[other]) if design is not None else 0
        out[str(t)] = (LINESTYLES[k % len(LINESTYLES)], MARKERS[k % len(MARKERS)],
                       HATCHES[k % len(HATCHES)])
    return out


def label_color(col, bg: str = "#FFFFFF") -> str:
    """Readable text on a (semi-transparent) colour: dark on light colours."""
    r, g, b, a = to_rgba(col)
    br, bgc, bb, _a = to_rgba(bg)
    v = np.array([r, g, b]) * a + np.array([br, bgc, bb]) * (1 - a)
    lin = np.where(v <= 0.03928, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)
    return INK if float(np.dot([0.2126, 0.7152, 0.0722], lin)) > 0.45 else "#FFFFFF"


@dataclass
class ChartOptions:
    kind: str = "time"  # time, day, growth, corr, pca
    group_kind: str = "boxplot"  # day and growth charts: bars, boxplot, points
    palette: str = DEFAULT_PALETTE
    error: str = "se"  # se, sd, ci, none
    ribbon: bool = True  # time course: a band instead of error bars
    show_points: bool = True  # plants over bars and boxes
    show_plants: bool = False  # time course: a thin line per plant
    show_letters: bool = True
    show_stars: bool = True  # time course: stars over the days that differ
    columns: int = 2
    title: str = ""
    font_size: int = 9
    label_angle: str = "auto"  # auto, 0, 45, 90
    zero: bool = False  # boxplots and points also start at zero (bars always do)
    show_n: bool = True
    grid: bool = True
    colors: dict[str, str] = field(default_factory=dict)
    panel_letters: bool = False
    design: Design | None = None
    color_by: int = 0  # with two factors: 0 colour by treatment, 1 by genotype
    letter_size: int = 0  # 0: automatic, larger than the text
    letter_bold: bool = True
    corr_method: str = "pearson"
    pca_axes: tuple[int, int] = (1, 2)
    ellipses: bool = True
    ylabel: str = ""  # e.g. "Mean value"; "" -> the parameter


def active_design(order: list[str], opts: ChartOptions) -> Design | None:
    d = opts.design
    return d if d is not None and d.usable(list(order)) else None


def chart_colors(order: list[str], opts: ChartOptions) -> dict[str, tuple]:
    return group_colors(order, opts.palette, opts.colors, active_design(order, opts), opts.color_by)


def font(opts: ChartOptions) -> int:
    return max(4, int(opts.font_size))


def letter_points(opts: ChartOptions, grouped: bool = False) -> float:
    if opts.letter_size > 0:
        return float(opts.letter_size)
    return float(font(opts) + (1 if grouped else 3))


def panel_letter(k: int) -> str:
    """A, B, ..., Z, AA, AB, ... for panel number ``k`` (from 0)."""
    text = ""
    k += 1
    while k > 0:
        k, r = divmod(k - 1, 26)
        text = chr(65 + r) + text
    return text


def put_panel_letter(ax, k: int, opts: ChartOptions) -> None:
    if opts.panel_letters:
        ax.set_title(panel_letter(k), loc="left", fontweight="bold", fontsize=font(opts) + 3)


def error_values(vals: list[np.ndarray], kind: str) -> np.ndarray:
    """Half-length of the error bar of each group (NaN when it cannot be computed)."""
    out = []
    for v in vals:
        n = len(v)
        if n < 2 or kind == "none":
            out.append(np.nan)
            continue
        sd = float(np.std(v, ddof=1))
        if kind == "sd":
            out.append(sd)
        elif kind == "ci":
            out.append(float(stats.t.ppf(0.975, n - 1)) * sd / np.sqrt(n))
        else:
            out.append(sd / np.sqrt(n))
    return np.asarray(out, float)


def message(fig: Figure, text: str) -> None:
    fig.clear()
    ax = fig.add_subplot(111)
    ax.axis("off")
    ax.text(0.5, 0.5, text, ha="center", va="center", color="#666666", wrap=True)


def grid_shape(n: int, columns: int) -> tuple[int, int]:
    ncol = max(1, min(columns, n))
    return int(np.ceil(n / ncol)), ncol


def panels_error(params: list[str]) -> str:
    if not params:
        return _("Select at least one parameter.")
    if len(params) > MAX_PANELS:
        return _("At most {n} parameters per chart.").format(n=MAX_PANELS)
    return ""


def fit_letters(ax) -> None:
    """Room for the significance letters over the highest element, whatever their size
    and the height of the panel. Called again when the layout has changed the height."""
    stored = getattr(ax, "_csx_letters", None)
    if stored is None:
        return
    lo, hi, top, size = stored
    height = max(30.0, ax.get_window_extent().height * 72.0 / ax.figure.dpi)
    share = min(0.6, (size * 1.2 + 4.0) / height)
    ax.set_ylim(lo, max(hi, lo + (top - lo) / (1 - share)))


def tight(fig: Figure) -> None:
    """Fit the panels to the figure; a figure too small for its content stays as it is."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            fig.tight_layout()
    except Exception:
        pass
    for ax in fig.axes:
        fit_letters(ax)
        fit = getattr(ax, "_csx_fit", None)
        if fit is not None:
            fit()


def save_figure(fig: Figure, path: str, dpi: int = 300, exact_size: bool = False) -> None:
    """Save a figure (PNG, PDF or SVG from the extension). With ``exact_size`` the file has
    exactly the size of the figure; otherwise the margins are trimmed around the content."""
    fig.savefig(path, dpi=dpi, bbox_inches=None if exact_size else "tight", facecolor="white")


def error_name(kind: str) -> str:
    return _(ERROR_BARS.get(kind, "SE"))
