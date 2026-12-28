"""Tells every open screen of a clinic to refresh. It carries no patient data."""
from __future__ import annotations

import asyncio

loop: asyncio.AbstractEventLoop | None = None
rooms: dict[int, set[asyncio.Queue]] = {}


def join(clinic_id: int) -> asyncio.Queue:
    q: asyncio.Queue = asyncio.Queue(maxsize=8)
    rooms.setdefault(clinic_id, set()).add(q)
    return q


def leave(clinic_id: int, q: asyncio.Queue) -> None:
    rooms.get(clinic_id, set()).discard(q)


def _ring(clinic_id: int) -> None:
    for q in rooms.get(clinic_id, set()):
        if not q.full():
            q.put_nowait("change")


def ring(clinic_id: int) -> None:
    if loop and loop.is_running():
        loop.call_soon_threadsafe(_ring, clinic_id)
