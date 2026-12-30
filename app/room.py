"""The buttons for one doctor's room. The doctor may press them on the own page, and the staff at the counter for every doctor."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from . import service
from .api import Me, Who, changed, same_site
from .models import Person
from .service import Problem

room = APIRouter(prefix="/api/room", dependencies=[Depends(same_site)])


def doctor_in(w: Who, doctor: int) -> Person:
    p = w.need("desk", "doctor")
    if p.role == "doctor" and p.id != doctor:
        raise Problem("This is another doctor's room", 403)
    return service.doctor_of(w.s, w.clinic, doctor)


class Expect(BaseModel):
    expect: int | None = None            # the visit that is inside on the screen where the button was pressed


@room.post("/{doctor}/here")
def here(doctor: int, w: Me):
    """The doctor has arrived."""
    d = doctor_in(w, doctor)
    v = service.doctor_came(w.s, w.clinic, d)
    w.log("doctor_came", about=d.id)
    changed(w)
    return {"token": service.token(d, v.number) if v else None}


@room.post("/{doctor}/here/undo")
def here_undo(doctor: int, w: Me):
    service.doctor_came_undo(w.s, w.clinic, doctor_in(w, doctor))
    changed(w)
    return {"ok": True}


@room.post("/{doctor}/next")
def next_in(doctor: int, body: Expect, w: Me):
    d = doctor_in(w, doctor)
    v = service.call_next(w.s, w.clinic, d, body.expect)
    changed(w)
    return {"token": service.token(d, v.number) if v else None}


@room.post("/{doctor}/bring-back")
def bring_back(doctor: int, w: Me):
    d = doctor_in(w, doctor)
    v = service.bring_back(w.s, w.clinic, d)
    changed(w)
    return {"token": service.token(d, v.number)}


@room.post("/{doctor}/again")
def again(doctor: int, w: Me):
    """The TV calls the same patient once more."""
    d = doctor_in(w, doctor)
    v = service.call_again(w.s, w.clinic, d)
    changed(w)
    return {"token": service.token(d, v.number)}


@room.post("/{doctor}/not-here")
def not_here(doctor: int, body: Expect, w: Me):
    d = doctor_in(w, doctor)
    v, nxt = service.not_here(w.s, w.clinic, d, body.expect or 0)
    w.log("not_here", note=f"visit {v.id}")
    changed(w)
    return {"visit": v.id, "waits": v.state == "waiting", "token": service.token(d, nxt.number) if nxt else None}


class Which(BaseModel):
    visit: int


@room.post("/{doctor}/not-here/undo")
def not_here_undo(doctor: int, body: Which, w: Me):
    d = doctor_in(w, doctor)
    v = service.not_here_undo(w.s, w.clinic, d, body.visit)
    changed(w)
    return {"token": service.token(d, v.number)}


class Break(BaseModel):
    minutes: Annotated[int, Field(ge=0, le=240)]


@room.post("/{doctor}/break")
def take_break(doctor: int, body: Break, w: Me):
    """0 minutes means that the doctor is back."""
    d = doctor_in(w, doctor)
    service.take_break(w.s, w.clinic, d, body.minutes)
    changed(w)
    return {"ok": True}
