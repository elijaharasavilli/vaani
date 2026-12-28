"""The queue rules, with no database, so they can be tested alone.

Elijah's rule: a person who comes after their number was passed goes next, right after the
patient who is inside. When many are late, one late and one on time person take turns.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

ONTIME, LATE = "ontime", "late"


@dataclass(frozen=True)
class Waiting:
    id: int
    number: int
    arrived: float
    lane: str = ONTIME          # late, or back from a test, waits in the late lane
    urgent: bool = False


def order(waiting: Iterable[Waiting], last_lane: str = ONTIME, rule: str = "alternate") -> list[Waiting]:
    """Who goes in, in order. `last_lane` is the lane of the last person who was called."""
    people = list(waiting)
    urgent = sorted((w for w in people if w.urgent), key=lambda w: (w.arrived, w.number))
    late = sorted((w for w in people if not w.urgent and w.lane == LATE), key=lambda w: (w.arrived, w.number))
    ontime = sorted((w for w in people if not w.urgent and w.lane != LATE), key=lambda w: w.number)
    if rule == "next":
        return urgent + late + ontime
    if rule == "end":
        return urgent + ontime + late
    out, turn_late = list(urgent), last_lane != LATE
    while late or ontime:
        if late and (turn_late or not ontime):
            out.append(late.pop(0))
            turn_late = False
        else:
            out.append(ontime.pop(0))
            turn_late = True
    return out


def speed(done_minutes: list[float], start: float, learn: bool = True) -> float:
    """Minutes per patient. Begins with the clinic's own number and moves to today's real speed."""
    good = [m for m in done_minutes if 0.5 <= m <= 90][-8:]
    if not learn or len(good) < 3:
        return start
    good.sort()
    mid = good[len(good) // 2] if len(good) % 2 else (good[len(good) // 2 - 1] + good[len(good) // 2]) / 2
    trust = min(len(good), 8) / 8
    return round(min(60.0, max(1.0, mid * trust + start * (1 - trust))), 1)
