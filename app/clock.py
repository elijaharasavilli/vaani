"""The time at the clinic. Tests and the demo can set their own time."""
from __future__ import annotations

import os
from contextvars import ContextVar
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

fixed: datetime | None = None
playing: ContextVar[datetime | None] = ContextVar("playing", default=None)     # while a sample evening is made, only for that one task
shift = timedelta(minutes=int(os.environ.get("APP_CLOCK_SHIFT", "0")))      # only the demo uses this, to show another time of day


def now(zone: str = "Asia/Kolkata") -> datetime:
    """Clinic local time without a zone. Every time in the database is the clinic's own time."""
    if playing.get() is not None:
        return playing.get()
    return fixed if fixed is not None else datetime.now(ZoneInfo(zone)).replace(tzinfo=None, microsecond=0) + shift
