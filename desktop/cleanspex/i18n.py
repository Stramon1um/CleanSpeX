"""Translations.

Every text shown to the user goes through ``_()`` (or ``ngettext()`` when it depends on a
number), also captions, warnings and the report. The source language is English; a
translation is a gettext catalogue in ``locale/<code>/LC_MESSAGES/cleanspex.mo``.
``pybabel extract -o cleanspex.pot cleanspex`` collects the texts to translate.

The language is chosen once, at start-up, before the pages are built.
Dates are formatted here and not by the operating system, so that a file or a report
does not change with the language of the computer.
"""

from __future__ import annotations

import datetime as _dt
import gettext
from pathlib import Path

import numpy as np
import pandas as pd

DOMAIN = "cleanspex"
LOCALE_DIR = Path(__file__).parent / "locale"
_translation: gettext.NullTranslations = gettext.NullTranslations()
_language = "en"


def set_language(code: str) -> None:
    global _translation, _language
    _language = code or "en"
    _translation = gettext.translation(DOMAIN, LOCALE_DIR, [_language], fallback=True)


def language() -> str:
    return _language


def available_languages() -> list[str]:
    found = sorted(p.parent.parent.name for p in LOCALE_DIR.glob(f"*/LC_MESSAGES/{DOMAIN}.mo"))
    return ["en"] + [c for c in found if c != "en"]


def _(text: str) -> str:
    return _translation.gettext(text)


def ngettext(singular: str, plural: str, n: int) -> str:
    return _translation.ngettext(singular, plural, n)


def N_(text: str) -> str:
    """Marks a constant for translation without translating it yet (it is translated
    where it is shown, with ``_()``)."""
    return text


MONTHS = [N_("Jan"), N_("Feb"), N_("Mar"), N_("Apr"), N_("May"), N_("Jun"), N_("Jul"),
          N_("Aug"), N_("Sep"), N_("Oct"), N_("Nov"), N_("Dec")]


def _as_date(d) -> _dt.date:
    if isinstance(d, pd.Timestamp):
        return d.date()
    if isinstance(d, np.datetime64):
        return pd.Timestamp(d).date()
    if isinstance(d, _dt.datetime):
        return d.date()
    return d


def format_date(d, style: str = "short") -> str:
    """``short``: 02 Mar; ``long``: 02 Mar 2026; ``iso``: 2026-03-02."""
    if d is None or (not isinstance(d, (_dt.date, str)) and pd.isna(d)):
        return ""
    d = _as_date(d)
    if style == "iso":
        return d.isoformat()
    text = f"{d.day:02d} {_(MONTHS[d.month - 1])}"
    return f"{text} {d.year}" if style == "long" else text


def format_number(v: float, digits: int = 3, signed: bool = False) -> str:
    """Short numbers for labels: ``digits`` significant digits, a true minus sign."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "NA"
    if not np.isfinite(v):
        return "NA"
    if v == 0:
        s = "0"
    else:
        magnitude = int(np.floor(np.log10(abs(v))))
        places = digits - 1 - magnitude  # negative: round to tens, hundreds ...
        s = f"{round(v, places):.{max(places, 0)}f}"
        if "." in s:
            s = s.rstrip("0").rstrip(".")
    if s.startswith("-"):
        s = "−" + s[1:]
    if signed and v > 0:
        s = "+" + s
    return s
