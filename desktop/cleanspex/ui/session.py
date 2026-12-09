"""The experiment being worked on, shared by every page.

The pipeline of the web app: the PlantEye file, the parameters kept, the daily means
per plant, the pots excluded on the bench map (with a reason), the grouping, and the
options of the pages; everything a project file saves.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from PySide6.QtCore import QObject, Signal

from cleanspex import project as prj
from cleanspex.charts.style import group_colors
from cleanspex.core import daily as dl
from cleanspex.core.planteye import PlantEyeData, example_path, read_planteye
from cleanspex.i18n import _
from cleanspex.stats.compare import Design, default_order

def group_by_label(by: str) -> str:
    return {"treatment": _("Treatment"), "genotype": _("Genotype"),
            "both": _("Treatment × genotype")}.get(by, by)


class Session(QObject):
    dataChanged = Signal()  # another file or project: everything changes
    dailyChanged = Signal()  # the parameters changed, so did the daily means
    selectionChanged = Signal()  # pots excluded or included
    groupingChanged = Signal()  # grouping, order of the groups, palette, colours
    modifiedChanged = Signal(bool)
    stateLoaded = Signal()  # a project was opened: the pages restore their options

    def __init__(self, prefs):
        super().__init__()
        self.prefs = prefs
        self.data: PlantEyeData | None = None
        self.csv_bytes = b""
        self.is_example = False
        self.params: list[str] = []
        self.daily: pd.DataFrame | None = None
        self.excluded: dict[str, str] = {}
        self.group_by = "treatment"
        self.custom_order: list[str] = []
        self.palette = prefs.get("palette")
        self.colors: dict[str, str] = {}
        self.page_states: dict[str, dict] = {}
        self.project_path = ""
        self.modified = False
        self.loading = False
        self._undo: list[dict] = []
        self._redo: list[dict] = []
        self._grouped: pd.DataFrame | None = None
        self._pots: pd.DataFrame | None = None
        self._units: frozenset[str] = frozenset()  # every pot of the file (asked at every click)
        # changes whenever the data, the pots or the grouping change (keys of cached results);
        # connected first, so it is up to date when the pages hear the same signals
        self.version = 0
        for sig in (self.dataChanged, self.dailyChanged, self.selectionChanged, self.groupingChanged):
            sig.connect(self._bump)

    def _bump(self) -> None:
        self.version += 1

    # ------------------------------------------------------------------ files
    def has_data(self) -> bool:
        return self.data is not None

    def has_daily(self) -> bool:
        return self.daily is not None and not self.daily.empty

    def load_csv(self, path: str | Path) -> None:
        path = Path(path)
        raw = path.read_bytes()
        self._load(raw, path.name, is_example=False)

    def load_example(self) -> None:
        p = example_path()
        self._load(p.read_bytes(), p.name, is_example=True)

    def _load(self, raw: bytes, name: str, is_example: bool, state: dict | None = None,
              project_path: str = "") -> None:
        data = read_planteye(raw, name)  # raises before anything changes
        self.data = data
        self._units = frozenset(data.units)
        self.csv_bytes = raw
        self.is_example = is_example
        self.excluded = {}
        self.custom_order = []
        self.colors = {}
        self.page_states = {}
        self._undo.clear()
        self._redo.clear()
        self.group_by = "treatment"
        self.palette = self.prefs.get("palette")
        self.params = list(data.main)
        self.project_path = project_path  # known before the pages hear of the new data
        if state:
            self._apply_state(state)
        self._recompute()
        self.modified = False
        self.modifiedChanged.emit(False)
        # while the pages hear of the new data they must not overwrite the options read
        # from the project: they restore them on stateLoaded
        self.loading = True
        try:
            self.dataChanged.emit()
        finally:
            self.loading = False
        if state:
            self.stateLoaded.emit()
            self.set_modified(False)

    def open_project(self, path: str | Path) -> None:
        p = prj.load(path)
        self._load(p.csv, p.source_name, bool(p.state.get("example")), p.state, str(path))

    def save_project(self, path: str | Path) -> None:
        prj.save(path, prj.Project(self.csv_bytes, self.state()))
        self.project_path = str(path)
        self.set_modified(False)

    def close(self) -> None:
        self.data = None
        self.daily = None
        self.csv_bytes = b""
        self.params = []
        self.excluded = {}
        self.page_states = {}
        self.project_path = ""
        self._grouped = self._pots = None
        self._units = frozenset()
        self._undo.clear()
        self._redo.clear()
        self.set_modified(False)
        self.dataChanged.emit()

    def state(self) -> dict:
        return {"source_name": self.data.name if self.data else "", "example": self.is_example,
                "parameters": list(self.params), "excluded": dict(self.excluded),
                "group_by": self.group_by, "group_order": list(self.custom_order),
                "palette": self.palette, "colors": dict(self.colors),
                "pages": {k: dict(v) for k, v in self.page_states.items()}}

    def _apply_state(self, state: dict) -> None:
        """The choices saved in a project; a value of the wrong kind (a damaged or edited
        file) is ignored, so the experiment is never left half loaded."""
        def as_dict(key: str) -> dict:
            v = state.get(key)
            return v if isinstance(v, dict) else {}

        def as_list(key: str) -> list:
            v = state.get(key)
            return v if isinstance(v, list) else []

        known = set(self.data.parameters)
        params = [p for p in as_list("parameters") if isinstance(p, str) and p in known]
        saved = isinstance(state.get("parameters"), list)  # an empty list: none kept
        self.params = params if params or saved else list(self.data.main)
        units = self._units
        self.excluded = {str(u): str(r or "") for u, r in as_dict("excluded").items()
                         if str(u) in units}
        by = state.get("group_by", "treatment")
        self.group_by = by if by in dl.GROUP_BY else "treatment"
        if self.group_by != "treatment" and not dl.has_genotypes(self.data.raw):
            self.group_by = "treatment"
        self.custom_order = [str(g) for g in as_list("group_order")]
        pal = state.get("palette", self.palette)
        self.palette = pal if pal in ("npg", "okabe", "gray") else self.palette
        self.colors = {str(k): str(v) for k, v in as_dict("colors").items()}
        self.page_states = {str(k): dict(v) for k, v in as_dict("pages").items() if isinstance(v, dict)}

    @property
    def title_name(self) -> str:
        if self.project_path:
            return Path(self.project_path).name
        return self.data.name if self.data else ""

    def set_modified(self, value: bool = True) -> None:
        if self.data is None:
            value = False
        if value != self.modified:
            self.modified = value
            self.modifiedChanged.emit(value)

    # ------------------------------------------------------------------ parameters
    def set_params(self, params: list[str]) -> None:
        if self.data is None:
            return
        params = [p for p in self.data.parameters if p in set(params)]
        if params == self.params:
            return
        self.params = params
        self._recompute()
        self.set_modified()
        self.dailyChanged.emit()

    def _recompute(self) -> None:
        self._grouped = None
        self._pots = None
        if self.data is None:
            self.daily = None
            return
        self.daily = dl.daily_mean_per_plant(self.data.raw, self.params)

    # ------------------------------------------------------------------ grouping
    def set_group_by(self, by: str) -> None:
        if by not in dl.GROUP_BY or by == self.group_by:
            return
        self.group_by = by
        self.custom_order = []
        self._grouped = None
        self._pots = None
        self.set_modified()
        self.groupingChanged.emit()

    def set_order(self, order: list[str]) -> None:
        if list(order) == self.order():
            return
        self.custom_order = list(order)
        self.set_modified()
        self.groupingChanged.emit()

    def set_palette(self, name: str) -> None:
        if name != self.palette:
            self.palette = name
            self.set_modified()
            self.groupingChanged.emit()

    def set_colors(self, colors: dict[str, str]) -> None:
        if colors != self.colors:
            self.colors = dict(colors)
            self.set_modified()
            self.groupingChanged.emit()

    @property
    def grouped(self) -> pd.DataFrame | None:
        """Daily means with the ``group`` column of the chosen grouping."""
        if self.daily is None:
            return None
        if self._grouped is None:
            self._grouped = dl.with_groups(self.daily, self.group_by)
        return self._grouped

    @property
    def pots(self) -> pd.DataFrame:
        """One row per pot with its group (for the bench map)."""
        if self.data is None:
            return pd.DataFrame(columns=["unit", "group", "posA", "posX", "posY"])
        if self._pots is None:
            self._pots = dl.with_groups(self.data.pot_table(), self.group_by)
        return self._pots

    def all_groups(self) -> list[str]:
        return list(dict.fromkeys(self.pots["group"].astype(str))) if self.data is not None else []

    def order(self) -> list[str]:
        """The groups in the chosen order (control-like names first by default)."""
        present = self.all_groups()
        base = [g for g in self.custom_order if g in present]
        return base + [g for g in default_order(present) if g not in base]

    def selected_order(self) -> list[str]:
        """The groups that still have selected pots."""
        sel = self.selected
        pots = self.pots
        have = set(pots.loc[pots["unit"].isin(sel), "group"].astype(str))
        return [g for g in self.order() if g in have]

    def design(self) -> Design | None:
        if self.group_by != "both" or self.data is None:
            return None
        d = Design(_("Treatment"), _("Genotype"), dl.group_levels(self.data.raw, "both"))
        return d if d.usable(self.selected_order()) else None

    def factor_name(self) -> str:
        return {"treatment": _("Treatment"), "genotype": _("Genotype")}.get(self.group_by, _("Group"))

    def map_colors(self) -> dict:
        """One colour per group, as in the web app (also for treatment x genotype)."""
        return group_colors(self.order(), self.palette, self.colors)

    def has_genotypes(self) -> bool:
        return self.data is not None and dl.has_genotypes(self.data.raw)

    # ------------------------------------------------------------------ pots
    @property
    def selected(self) -> set[str]:
        if self.data is None:
            return set()
        return set(self._units.difference(self.excluded))

    def _push_undo(self) -> None:
        self._undo.append(dict(self.excluded))
        del self._undo[:-200]
        self._redo.clear()

    def set_excluded(self, unit: str, excluded: bool, reason: str = "") -> None:
        if self.data is None or unit not in self._units:
            return
        if excluded == (unit in self.excluded):
            return
        self._push_undo()
        if excluded:
            self.excluded[unit] = reason
        else:
            self.excluded.pop(unit, None)
        self.set_modified()
        self.selectionChanged.emit()

    def toggle_pot(self, unit: str) -> None:
        self.set_excluded(unit, unit not in self.excluded)

    def set_reason(self, unit: str, reason: str) -> None:
        if unit in self.excluded and self.excluded[unit] != reason:
            self.excluded[unit] = reason
            self.set_modified()

    def include_all(self) -> None:
        if self.excluded:
            self._push_undo()
            self.excluded = {}
            self.set_modified()
            self.selectionChanged.emit()

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> None:
        if self._undo:
            self._redo.append(dict(self.excluded))
            self.excluded = self._undo.pop()
            self.set_modified()
            self.selectionChanged.emit()

    def redo(self) -> None:
        if self._redo:
            self._undo.append(dict(self.excluded))
            self.excluded = self._redo.pop()
            self.set_modified()
            self.selectionChanged.emit()

    # ------------------------------------------------------------------ page options
    def page_state(self, page: str) -> dict:
        return dict(self.page_states.get(page, {}))

    def set_page_state(self, page: str, state: dict) -> None:
        if self.data is None or self.loading or self.page_states.get(page) == state:
            return
        first = page not in self.page_states  # the defaults of a page just opened: no change
        self.page_states[page] = dict(state)
        if not first:
            self.set_modified()
