"""The name of the product. Change it here, and every page, message and title follows.

The logo is in static/img: mark.svg (symbol), logo.svg (symbol and name), logo-light.svg (for dark places), icon.svg (app icon).
A clinic's own name is never here: that is in the clinic's row in the database.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

NAME = "Clinlane"
LINE = "tokens and slips for clinics"
MAKER = "Elijah Arasavilli"
CITY = "Chennai"
CONTACT = ""                             # an email address or phone number for doctors, shown on the home page when it is set

STATIC = Path(__file__).parent / "static"


def fill(text: str) -> str:
    """Puts the name into a page. {{contact}} disappears when there is none."""
    for key, value in (("name", NAME), ("line", LINE), ("maker", MAKER), ("city", CITY), ("contact", CONTACT)):
        text = text.replace("{{" + key + "}}", value)
    return text


@lru_cache(maxsize=16)
def page(name: str, changed: float) -> str:
    return fill((STATIC / name).read_text(encoding="utf-8"))


def read(name: str) -> str:
    """A page with the name filled in. It is read again only when the file changes."""
    return page(name, (STATIC / name).stat().st_mtime)
