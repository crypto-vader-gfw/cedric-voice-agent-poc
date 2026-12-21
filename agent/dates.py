"""Birthdays: stored as ISO (YYYY-MM-DD, what EspoCRM's API returns), typed in the demo's
MM/DD/YYYY format, and read aloud as "April 12, 1990"."""

from __future__ import annotations

import re
from datetime import date

_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
           "september", "october", "november", "december"]
_ORDINAL = re.compile(r"(\d+)(st|nd|rd|th)\b")


def _month(word: str) -> int | None:
    w = word.lower().strip(".,")
    for i, m in enumerate(_MONTHS, 1):
        if len(w) >= 3 and m.startswith(w):
            return i
    return None


def normalise_date(text: str) -> tuple[str, bool]:
    """Return (YYYY-MM-DD, needs_confirmation). Accepts ISO, M/D/YYYY and spoken forms."""
    s = _ORDINAL.sub(r"\1", text.strip().lower()).replace(" of ", " ")
    y = m = d = None
    if mt := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s):
        y, m, d = map(int, mt.groups())
    elif mt := re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", s):
        m, d, y = map(int, mt.groups())  # the demo is US-format
    else:
        words = re.findall(r"[a-z]+|\d+", s)
        nums = [int(w) for w in words if w.isdigit()]
        months = [_month(w) for w in words if not w.isdigit()]
        months = [x for x in months if x]
        years = [n for n in nums if n > 31]
        days = [n for n in nums if 1 <= n <= 31]
        if months and years and days:
            m, y, d = months[0], years[0], days[0]
    try:
        return date(y, m, d).isoformat(), False  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return text.strip(), True


def iso_to_ui(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{m}/{d}/{y}"


def ui_to_iso(ui: str) -> str:
    mt = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", (ui or "").strip())
    if not mt:
        return ui or ""
    m, d, y = map(int, mt.groups())
    return f"{y:04d}-{m:02d}-{d:02d}"


def spoken_date(iso: str) -> str:
    try:
        y, m, d = map(int, iso.split("-"))
        return f"{_MONTHS[m - 1].capitalize()} {d}, {y}"
    except (ValueError, IndexError):
        return iso
