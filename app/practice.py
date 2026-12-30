"""Practice for staff: a copy of the clinic's rules with invented patients, in its own browser tab.

The real queue, the real TV and the real patients are never touched: a practice is a clinic of its own (Clinic.kind),
its key lives only in that tab, no message leaves it, and it is deleted when it ends.
"""
from __future__ import annotations

import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select

from . import live, photos, sample, security, service
from .api import Me, Who, card, same_site
from .models import Clinic, Device, Person
from .service import Problem
from .settings import DoctorSettings

practice = APIRouter(prefix="/api/practice", dependencies=[Depends(same_site)])
HOURS, MOST = 6, 4                       # it ends by itself, and a clinic has only a few at the same time


@practice.post("")
def start(w: Me):
    p = w.need("desk", "doctor", "owner")
    if w.clinic.kind == "practice":
        raise Problem("You are already in practice")
    old = list(w.s.scalars(select(Clinic).where(Clinic.parent == w.clinic.id, Clinic.kind == "practice").order_by(Clinic.id.desc())))
    gone = [sample.remove(w.s, c) for c in old[MOST - 1:]]
    c = service.conf(w.clinic).model_copy(deep=True)
    c.sessions, c.changes = [sample.sitting(w.now)], []
    c.booking.paused, c.booking.most, c.booking.keep_walkin, c.booking.open_days_before = False, max(60, c.booking.most), min(5, c.booking.keep_walkin), 0
    c.booking.open_time, c.screen.report_time = "00:00", None
    copy = Clinic(username=f"practice-{secrets.token_hex(8)}", password=security.hide(secrets.token_urlsafe(24)), name=w.clinic.name, names=w.clinic.names or {},
                  area=w.clinic.area, settings=c.model_dump(mode="json"), plan={"tier": (w.clinic.plan or {}).get("tier", "normal"), "calls_most": None}, created=w.now, kind="practice", parent=w.clinic.id, ends=w.now + timedelta(hours=HOURS), active=True)
    w.s.add(copy)
    w.s.flush()
    if w.clinic.logo:
        photos.copy_logo(w.clinic.id, copy.id)
        copy.logo = w.clinic.logo
    real = service.doctors_of(w.s, w.clinic)
    real.sort(key=lambda d: d.id != p.id)                   # a doctor practises with the own name
    docs = []
    for d in real[:2]:
        own = service.doc_conf(d).model_copy(update={"sessions": None, "most": None})
        docs.append(Person(clinic_id=copy.id, role="doctor", name=d.name, names=d.names or {}, treats=d.treats, degree=d.degree, reg_no=d.reg_no, room=d.room,
                           letter=d.letter, settings=own.model_dump(mode="json")))
    if not docs:
        docs = [Person(clinic_id=copy.id, role="doctor", name="Dr. Sample", names={}, room="1", letter="A", settings=DoctorSettings(fee=300).model_dump(mode="json"))]
    desk = Person(clinic_id=copy.id, role="desk", name=p.name if p.role == "desk" else "Front desk", names={}, settings=p.settings if p.role == "desk" else {})
    w.s.add_all([*docs, desk])
    w.s.flush()
    service.log(w.s, copy.id, "print_ok", w.now, desk.id)
    sample.fill(w.s, copy, docs, w.now, past_weeks=False)
    key, hashed = security.new_key()
    w.s.add(Device(key=hashed, clinic_id=copy.id, person_id=docs[0].id if p.role == "doctor" else desk.id, name="Practice", seen=w.now, keep=False))
    w.log("practice")
    for cid in gone:
        sample.forget_files(cid)
    return {"key": key}


def inside(w: Who) -> Clinic:
    w.need("desk", "doctor", "owner")
    if w.clinic.kind != "practice":
        raise Problem("This is only for practice", 409)
    return w.clinic


@practice.get("")
def people(w: Me):
    """Who the learner can be: the counter, or one of the doctors. No PIN, because nobody here is real."""
    c = inside(w)
    rows = w.s.scalars(select(Person).where(Person.clinic_id == c.id).order_by(Person.role, Person.id))
    return {"people": [card(p, service.conf(c)) for p in rows], "now": w.person.id if w.person else None}


class As(BaseModel):
    person: int


@practice.post("/as")
def become(body: As, w: Me):
    c = inside(w)
    p = w.s.get(Person, body.person)
    if p is None or p.clinic_id != c.id:
        raise Problem("Not found", 404)
    w.device.person_id = p.id
    return {"ok": True}


@practice.post("/end")
def end(w: Me):
    cid = sample.remove(w.s, inside(w))
    from sqlalchemy import event
    event.listen(w.s, "after_commit", lambda _: (sample.forget_files(cid), live.ring(cid)), once=True)
    return {"ok": True}
