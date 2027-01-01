"""The pages behind again.py: the date at the counter, who has to be called, and who did not come."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from . import again, service
from .api import Me, changed, same_site
from .models import Person, Visit
from .service import Problem

nexts = APIRouter(prefix="/api", dependencies=[Depends(same_site)])


@nexts.get("/visit/{vid}/next")
def suggest(vid: int, w: Me, days: Annotated[int | None, Field(ge=1, le=400)] = None, on: date | None = None):
    """The date for "in 15 days". A closed day gives the next open one, and it says how many are expected there."""
    w.need("desk")
    return again.suggest_for(w.s, w.clinic, service.visit_of(w.s, w.clinic, vid), days, on)


@nexts.get("/next-calls")
def next_calls(w: Me):
    w.need("desk", "owner")
    who = {d.id: d for d in w.s.scalars(select(Person).where(Person.clinic_id == w.clinic.id, Person.role == "doctor"))}
    return {"rows": [{"id": v.id, "name": v.patient.name, "age": v.patient.age, "pno": service.pno(v.patient), "area": v.patient.area, "phone": v.patient.phone,
                      "doctor": who[v.doctor_id].name, "date": again.said(v.next_visit), "missed": v.answer == "latecall", "full": v.answer == "call" and service.reached(v.patient)}
                     for v in again.to_call(w.s, w.clinic, w.now)]}


class Called(BaseModel):
    do: Literal["book", "no", "called", "undo"]
    was: Literal["call", "latecall"] = "call"
    on: date | None = None


@nexts.post("/next-calls/{vid}")
def next_called(vid: int, body: Called, w: Me):
    w.need("desk")
    v = service.visit_of(w.s, w.clinic, vid)
    if v.state != "done" or v.next_visit is None:
        raise Problem("Not found", 404)
    out: dict = {"ok": True}
    if body.do == "undo":
        if v.answer not in ("no", "called"):
            raise Problem("This cannot be taken back here. Cancel the token instead", 409)
        v.answer = body.was
    elif body.do == "book":
        new, _ = again.give(w.s, w.clinic, v, body.on, "walkin")
        out |= {"token": service.token(w.s.get_one(Person, new.doctor_id), new.number), "date": again.said(new.day), "time": service.say_time(new.come_at)}
    else:
        v.answer = body.do
    changed(w)
    return out


@nexts.get("/doctor/missed")
def missed(w: Me):
    """For the doctor: who was asked to come again in the last 30 days, and did not."""
    d = w.need("doctor")
    today = w.now.date()
    rows = [v for v in w.s.scalars(select(Visit).where(Visit.doctor_id == d.id, Visit.state == "done", Visit.next_visit < today, Visit.next_visit >= today - timedelta(days=30))
                                   .order_by(Visit.next_visit.desc()).limit(300))
            if v.patient.consent != "del" and not w.s.scalar(select(func.count()).where(Visit.patient_id == v.patient_id, Visit.doctor_id == d.id, Visit.day > v.day, Visit.arrived_at.is_not(None)))]
    return {"rows": [{"id": v.patient_id, "name": v.patient.name, "age": v.patient.age, "date": again.said(v.next_visit), "said_no": v.answer == "no"} for v in rows]}
