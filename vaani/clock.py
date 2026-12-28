"""The time at the clinic. Tests and the demo can set their own time."""
from __future__ import annotations

import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

fixed: datetime | None = None
shift = timedelta(minutes=int(os.environ.get("VAANI_CLOCK_SHIFT", "0")))      # only the demo uses this, to show another time of day


def now(zone: str = "Asia/Kolkata") -> datetime:
    """Clinic local time without a zone. Every time in the database is the clinic's own time."""
    return fixed if fixed is not None else datetime.now(ZoneInfo(zone)).replace(tzinfo=None, microsecond=0) + shift
