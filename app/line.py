"""The queue rules, with no database, so they can be tested alone.

Elijah's rule: a person who comes after their number was passed lets one more person go in, and
goes after that one. Token 1 comes while 2 is inside: 3, then 1, then 4. A clinic can change it to
nobody or two people. When many are late, one late and one on time person take turns.

Somebody who may not wait long (`soon`) goes in after so many others, and never later than without it.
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
    owed: int = 0               # a late person lets so many others go in first
    soon: int | None = None     # a person who cannot wait long goes in after so many others


def order(waiting: Iterable[Waiting], last_lane: str = ONTIME, rule: str = "alternate") -> list[Waiting]:
    """Who goes in, in order. `last_lane` is the lane of the last person who was called."""
    people = list(waiting)
    line = turns(people, last_lane, rule)
    soon = sorted((w for w in people if w.soon is not None and not w.urgent), key=lambda w: (w.soon, w.arrived, w.number))
    if not soon:
        return line
    out: list[Waiting] = []
    while line:
        pick = line[0] if line[0].urgent else next((w for w in soon if w.soon <= len(out)), line[0])
        line.remove(pick)
        if pick in soon:
            soon.remove(pick)
        out.append(pick)
    return out


def turns(people: list[Waiting], last_lane: str, rule: str) -> list[Waiting]:
    """The order without anybody who cannot wait long."""
    urgent = sorted((w for w in people if w.urgent), key=lambda w: (w.arrived, w.number))
    late = sorted((w for w in people if not w.urgent and w.lane == LATE), key=lambda w: (w.arrived, w.number))
    ontime = sorted((w for w in people if not w.urgent and w.lane != LATE), key=lambda w: w.number)
    if rule == "next":
        return urgent + late + ontime
    if rule == "end":
        return urgent + ontime + late
    out, turn_late = list(urgent), last_lane != LATE
    gone = 0
    while late or ontime:
        due = next((w for w in late if w.owed <= gone), None)
        if late and (not ontime or (turn_late and due)):
            pick = due or late[0]
            late.remove(pick)
            turn_late = False
        else:
            pick = ontime.pop(0)
            turn_late = True
        out.append(pick)
        gone += 1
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
