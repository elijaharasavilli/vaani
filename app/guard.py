"""Limits for sign in and booking, and one line to Elijah's Telegram when something looks wrong.

The counters live in memory: the app is one process on purpose (see server/units/clinturn.service).
"""
from __future__ import annotations

import ipaddress
import logging
import threading
import time
from collections import defaultdict, deque

from fastapi import Request

from .service import Problem

log = logging.getLogger("app.guard")
hits: dict[str, deque] = defaultdict(deque)
told: dict[str, float] = {}
QUIET = 30 * 60                          # the same alarm comes at most every half hour
BODY, UPLOAD = 1024 * 1024, 300 * 1024 * 1024      # an upload can be 80 photos of old papers


def address(request: Request) -> str:
    """The internet address. A home or a phone gets a whole block of the new long addresses, so the block counts as one."""
    host = request.client.host if request.client else ""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host
    return str(ipaddress.ip_network(f"{ip}/64", strict=False).network_address) if ip.version == 6 else host


def _many(key: str, seconds: int, add: bool = True) -> int:
    now, q = time.monotonic(), hits[key]
    while q and now - q[0] > seconds:
        q.popleft()
    if add:
        q.append(now)
    if len(hits) > 20000:
        for k in [k for k, v in hits.items() if not v or now - v[-1] > 3600]:
            del hits[k]
        if len(hits) > 20000:
            hits.clear()
    return len(q)


def slow_down(request: Request, most: int, seconds: int, what: str) -> None:
    """A clinic's whole waiting room can share one internet address, so the limit is generous."""
    key = f"{what}:{address(request)}"
    if _many(key, seconds, add=False) >= most:
        raise Problem("Too many tries. Please wait a minute", 429)
    _many(key, seconds)


def full(what: str, most: int, seconds: int) -> bool:
    """Counts one for the whole app, not for one address. True when it is too many."""
    if _many("all:" + what, seconds, add=False) >= most:
        return True
    _many("all:" + what, seconds)
    return False


def wrong_password(where: str) -> None:
    """Thirty wrong passwords in ten minutes, from anywhere, is not a tired nurse."""
    if _many("all:wrong:" + where, 600) == 30:
        alarm("wrong:" + where, f"Many wrong passwords on the {where} sign in. Nobody got in with them.")


def alarm(kind: str, text: str) -> bool:
    """One line to the private Telegram chat, never a patient's data. The page does not wait for it."""
    now = time.monotonic()
    if now - told.get(kind, -QUIET) < QUIET:
        return False
    told[kind] = now

    def send() -> None:
        from . import offsite
        try:
            offsite.say(text)
        except Exception as e:
            log.warning("the alarm was not sent: %s", type(e).__name__)
    log.warning("alarm: %s", text)
    threading.Thread(target=send, daemon=True).start()
    return True
