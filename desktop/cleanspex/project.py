"""The project file (``.cleanspex``): one experiment, to reopen later or hand to a colleague.

A zip archive with

- ``data.csv``: the PlantEye file exactly as it was read (its bytes);
- ``project.json``: every choice made on it (parameters, excluded pots and why, grouping,
  order and colours of the groups, chart, statistics and report options, captions
  written by hand).

Opening a project reads ``data.csv`` again with the same code, so everything computed
from it (daily means, tests, charts) comes out the same.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import stat
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from cleanspex import APP_NAME, __version__
from cleanspex.i18n import _

FORMAT = 1
SUFFIX = ".cleanspex"
DATA = "data.csv"
STATE = "project.json"


class ProjectError(Exception):
    pass


@dataclass
class Project:
    csv: bytes
    state: dict = field(default_factory=dict)

    @property
    def source_name(self) -> str:
        return str(self.state.get("source_name") or "planteye.csv")


def _file_mode(path: Path) -> int:
    try:
        return stat.S_IMODE(path.stat().st_mode)
    except OSError:
        mask = os.umask(0)
        os.umask(mask)
        return 0o666 & ~mask


def save(path: str | Path, project: Project) -> None:
    """Write the project; the old file is replaced only once the new one is complete."""
    path = Path(path)
    state = dict(project.state)
    state.update({"format": FORMAT, "app": APP_NAME, "app_version": __version__,
                  "saved": _dt.datetime.now().isoformat(timespec="seconds")})
    fd, tmp = tempfile.mkstemp(suffix=SUFFIX, dir=str(path.parent))
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr(DATA, project.csv)
            z.writestr(STATE, json.dumps(state, ensure_ascii=False, indent=1, default=str))
        # the temporary file is private (0600): the project gets the permissions of the file
        # it replaces, or those of any new file, so that a colleague can open it
        os.chmod(tmp, _file_mode(path))
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def load(path: str | Path) -> Project:
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            if DATA not in names or STATE not in names:
                raise ProjectError(_("This is not a CleanSpeX project (data or settings "
                                     "missing)."))
            csv = z.read(DATA)
            state = json.loads(z.read(STATE).decode("utf-8"))
    except (zipfile.BadZipFile, json.JSONDecodeError, UnicodeDecodeError) as e:
        raise ProjectError(_("The project file is damaged ({error}).").format(error=e)) from e
    if not isinstance(state, dict):
        raise ProjectError(_("The project settings are damaged."))
    try:
        version = int(state.get("format", 1))
    except (TypeError, ValueError):
        raise ProjectError(_("The project settings are damaged.")) from None
    if version > FORMAT:
        raise ProjectError(_("This project was saved by a newer version of CleanSpeX: "
                             "update the app to open it."))
    return Project(csv, state)
