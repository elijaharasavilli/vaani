"""The waiting room screen, and joining a TV with a short code, so nobody types the clinic password on it."""
from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import clock, config, db, saying, security, service
from .api import COOKIE, Me, changed, same_site
from .models import Clinic, Code, Device, Person, Visit
from .guard import slow_down
from .service import Problem

tv = APIRouter(prefix="/api/tv", dependencies=[Depends(same_site)])
MINUTES = 15                             # a code that nobody typed is thrown away


@tv.get("")
def screen(w: Me):
    """Only tokens, and names if the clinic wants them. Any signed in screen of the clinic may show it."""
    c, day = service.conf(w.clinic), w.now.date()
    names = c.features.say_names
    out = {"clinic": w.clinic.name, "names": c.names(w.clinic.names), "look": service.look(w.clinic), "now": w.now.isoformat(), "say_names": names, "tv": c.tv.model_dump(), "rooms": []}

    def show(v: Visit, d: Person) -> dict:
        return {"id": v.id, "token": service.token(d, v.number), "number": v.number, "letter": d.letter,
                "slow": v.soon_at is not None or service.is_senior(c, v.patient.age),       # say it slower. The TV never shows or says why
                "name": v.patient.name if names else None, "say": saying.in_english(v.patient.name) if names else None}
    for d in service.doctors_of(w.s, w.clinic):
        x, running = service.session_now(w.clinic, d, w.now)
        if x is None or service.on_leave(w.s, d, day):
            continue
        todays = service.visits(w.s, d, day, x.id)
        cur = service.inside(todays)
        if not running and cur is None and not any(v.state == "waiting" for v in todays):
            continue
        row = service.counter_row(w.s, d, day, x.id)
        out["rooms"].append({"id": d.id, "doctor": d.name, "say": saying.doctor(d.name), "room": d.room, "current": show(cur, d) if cur else None,
                             "called": cur.called_at.isoformat() if cur else None, "again": row.again,
                             "late": row.late_minutes if not cur and not row.came_at else 0, "back": service.back_words(row, w.now) if not cur else None,
                             "next": [show(v, d) for v in service.the_line(w.s, w.clinic, d, todays)[:4]]})
    return out


@tv.post("/code")
def code(request: Request):
    """A TV that belongs to nobody yet asks for a code to show."""
    slow_down(request, 40, 600, "tv")
    key, hashed = security.new_key()
    now = clock.now()
    with db.work() as s:
        taken = set(s.scalars(select(Code.phone).where(Code.kind == "tv", Code.ends > now)))
        number = next(n for n in iter(lambda: f"{secrets.randbelow(1_000_000):06d}", None) if n not in taken)
        s.add(Code(key=hashed, kind="tv", phone=number, hidden="", data={}, ends=now + timedelta(minutes=MINUTES)))
    return {"key": key, "code": number, "minutes": MINUTES}


class Key(BaseModel):
    key: Annotated[str, Field(max_length=100)]


@tv.post("/wait")
def wait(body: Key, response: Response):
    """The TV asks every few seconds if somebody typed its code."""
    with db.work() as s:
        x = s.get(Code, security.key_hash(body.key))
        if x is None or x.kind != "tv" or x.ends < clock.now():
            raise Problem("This code is over", 410, "gone")
        clinic = s.get(Clinic, x.data.get("clinic", 0))
        if clinic is None or not clinic.active:
            return {"ok": False}
        key, hashed = security.new_key()
        s.add(Device(key=hashed, clinic_id=clinic.id, name=x.data["name"], seen=service.now_at(clinic), keep=True, only="tv"))
        s.delete(x)
    response.set_cookie(COOKIE, key, httponly=True, samesite="lax", secure=config.SECURE_COOKIES, max_age=180 * 86400, path="/")
    return {"ok": True}


class Join(BaseModel):
    code: Annotated[str, Field(max_length=20)]


@tv.post("/join")
def join(body: Join, w: Me, request: Request):
    """The owner or the front desk types the code that the TV shows."""
    w.need("owner", "desk")
    slow_down(request, 30, 600, "tvjoin")
    number = "".join(c for c in body.code if c.isdigit())
    x = w.s.scalar(select(Code).where(Code.kind == "tv", Code.phone == number, Code.ends > clock.now())) if len(number) == 6 else None
    if x is None:
        raise Problem("This code is not right, or it is too old. Look at the TV again", 404)
    x.data = {"clinic": w.clinic.id, "name": "Waiting room TV"}
    w.log("tv_joined")
    changed(w)
    return {"ok": True}
