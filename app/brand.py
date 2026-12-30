"""The name of the product. Change it here, and every page, message and title follows.

The logo is in static/img: mark.svg (symbol), logo.svg (symbol and name), logo-light.svg (for dark places), icon.svg (app icon).
A clinic's own name is never here: that is in the clinic's row in the database.
"""
from __future__ import annotations

import html
from functools import lru_cache
from pathlib import Path

from . import config

NAME = "Clinturn"
LINE = "tokens and slips for clinics"
MAKER = "Elijah Arasavilli"
CITY = "Chennai"
EMAIL = "elijaharasavilli@gmail.com"

STATIC = Path(__file__).parent / "static"
PHONE_FILE = Path(__file__).parent.parent / "phone.txt"          # git leaves this file out, so the number is never on GitHub


def phone() -> str:
    """The number for doctors: APP_PHONE on a server, or the first line of phone.txt. Empty: only the email is shown."""
    try:
        return (config.env("PHONE") or PHONE_FILE.read_text(encoding="utf-8-sig").splitlines()[0]).strip()
    except (OSError, IndexError):
        return ""


def contact() -> str:
    """Links that open the phone, WhatsApp or the mail app."""
    rows, n = [f'<a href="mailto:{html.escape(EMAIL)}">{html.escape(EMAIL)}</a>'] if EMAIL else [], phone()
    digits = "".join(x for x in n if x.isdigit())
    if digits:
        rows = [f'<a href="tel:+{digits}">{html.escape(n)}</a>', f'<a href="https://wa.me/{digits}" rel="noopener">WhatsApp</a>', *rows]
    return "".join(rows)


def fill(text: str) -> str:
    """Puts the name into a page. {{contact}} disappears when there is none."""
    for key, value in (("name", NAME), ("line", LINE), ("maker", MAKER), ("city", CITY), ("contact", contact())):
        text = text.replace("{{" + key + "}}", value)
    return text


@lru_cache(maxsize=16)
def page(name: str, changed: float) -> str:
    return fill((STATIC / name).read_text(encoding="utf-8"))


def read(name: str) -> str:
    """A page with the name filled in. It is read again only when the file changes."""
    return page(name, (STATIC / name).stat().st_mtime)
