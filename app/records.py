"""The doctor's own patients: search, open old slips, give the patient a copy, delete."""
from __future__ import annotations

import io
import zipfile
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session as Db

from . import branches, merge, photos, service
from .api import Me, Who, same_site, slips_for, try_secret
from .models import Call, Chat, Feedback, Forget, Join, Message, Patient, Person, Slip, Visit, Waiting
from .service import Problem

records = APIRouter(prefix="/api/doctor", dependencies=[Depends(same_site)])
WAIT_DAYS = 7
NOBODY = "del"                          # marks the nameless patient


def mine(d: Person):
    """Patients who have a visit or a slip with this doctor."""
    return (Patient.consent != NOBODY) & or_(Patient.id.in_(select(Visit.patient_id).where(Visit.doctor_id == d.id, Visit.state != "cancelled")),
               Patient.id.in_(select(Slip.patient_id).where(Slip.doctor_id == d.id)))


def own(w: Who, d: Person, pid: int) -> Patient:
    p = w.s.scalar(select(Patient).where(Patient.id == pid, Patient.clinic_id == w.clinic.id, mine(d)))
    if p is None:
        raise Problem("Not found", 404)
    return p


@records.get("/patients")
def search(w: Me, q: str = ""):
    d = w.need("doctor")
    people = service.search(w.s, (Patient.clinic_id == w.clinic.id) & mine(d), q, 30)
    ids = [p.id for p in people]
    last = dict(w.s.execute(select(Visit.patient_id, func.max(Visit.day)).where(Visit.doctor_id == d.id, Visit.patient_id.in_(ids), Visit.arrived_at.is_not(None))
                            .group_by(Visit.patient_id)).all())
    count = dict(w.s.execute(select(Slip.patient_id, func.count()).where(Slip.doctor_id == d.id, Slip.patient_id.in_(ids)).group_by(Slip.patient_id)).all())
    rows = [{"id": p.id, "name": p.name, "age": p.age, "sex": p.sex, "phone": p.phone, "pno": service.pno(p), "area": p.area, "slips": count.get(p.id, 0),
             "last": service.say_day(last[p.id]) if p.id in last else None, "_": last.get(p.id, date.min)} for p in people]
    rows.sort(key=lambda r: r.pop("_"), reverse=True)
    return {"rows": rows}


@records.get("/patients/{pid}")
def open_file(pid: int, w: Me):
    d = w.need("doctor")
    p = own(w, d, pid)
    w.log("file_open", note=f"patient {p.id}")
    going = w.s.get(Forget, (d.id, p.id))
    nxt = w.s.scalar(select(func.min(Visit.day)).where(Visit.patient_id == p.id, Visit.doctor_id == d.id, Visit.day >= w.now.date(), Visit.state == "booked"))
    return {"id": p.id, "name": p.name, "age": p.age, "sex": p.sex, "phone": p.phone, "pno": service.pno(p), "area": p.area, "allergy": p.allergy, "slips": slips_for(w, d, p),
            "joined": merge.joined(w, p),
            "missing": photo_missing(w, d, p), "booked": service.say_day(nxt) if nxt else None, "forget": service.say_day(going.on) if going else None}


def photo_missing(w: Who, d: Person, p: Patient) -> list[str]:
    """Visits of the last year without a photo, so a hole in the history is never a surprise."""
    have = select(Slip.visit_id).where(Slip.patient_id == p.id, Slip.kind == "slip", Slip.visit_id.is_not(None))
    days = w.s.scalars(select(Visit.day).where(Visit.patient_id == p.id, Visit.doctor_id == d.id, Visit.state == "done", Visit.out_at.is_not(None),
                                               Visit.day < w.now.date(), Visit.day > w.now.date() - timedelta(days=365), Visit.id.not_in(have))
                       .order_by(Visit.day.desc()).limit(3))
    return [service.say_day(x) for x in days]


@records.get("/patients/{pid}/copy.zip")
def copy(pid: int, w: Me):
    """Everything this doctor keeps about one patient, to give to the patient."""
    d = w.need("doctor")
    p = own(w, d, pid)
    who, them = {x.id: x for x in branches.twins(w.s, d)}, [x.id for x in branches.same_patient(w.s, d, p)]
    visits = w.s.scalars(select(Visit).where(Visit.patient_id.in_(them), Visit.doctor_id.in_(who)).order_by(Visit.day))
    lines = [w.clinic.name, d.name, "", f"Name: {p.name}", f"Age: {p.age or '-'}", f"Sex: {p.sex or '-'}", f"Phone: {p.phone or '-'}", f"Patient number: {service.pno(p)}", f"Allergy: {p.allergy or '-'}", "", "Visits"]
    lines += [f"{service.say_day(v.day)}  token {service.token(who[v.doctor_id], v.number)}  {v.state}" + (f"  problem: {v.reason}" if v.reason else "")
              + (f"  fee: {v.fee}" if v.fee is not None else "") for v in visits]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        z.writestr("details.txt", "\ufeff" + "\r\n".join(lines))
        for n, x in enumerate(w.s.scalars(select(Slip).where(Slip.patient_id.in_(them), Slip.doctor_id.in_(who)).order_by(Slip.day, Slip.id)), 1):
            raw = photos.read(x.file)
            if raw:
                z.writestr(f"{n:03d} {x.day.isoformat()}.jpg", raw)
    w.log("file_copy", note=f"patient {p.id}")
    return Response(out.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="patient-{p.id}.zip"', "Cache-Control": "no-store"})


def both(w: Who, d: Person, p: Patient) -> list[tuple[int, int]]:
    """(doctor, patient) in every branch where this doctor sits."""
    rows = {x.clinic_id: x.id for x in branches.twins(w.s, d)}
    return [(rows[x.clinic_id], x.id) for x in branches.same_patient(w.s, d, p) if x.clinic_id in rows]


class ForgetIn(BaseModel):
    pin: Annotated[str, Field(max_length=10)]


@records.post("/patients/{pid}/forget")
def forget(pid: int, body: ForgetIn, w: Me):
    """Deleted after a week, so a mistake can be taken back. Needs the PIN again."""
    d = w.need("doctor")
    p = own(w, d, pid)
    wrong = try_secret(w, d, body.pin, d.pin, "Wrong PIN")
    if wrong:
        return wrong
    pairs = both(w, d, p)
    if any(w.s.scalar(select(Visit.id).where(Visit.patient_id == b, Visit.doctor_id == a, Visit.state.in_(service.OPEN)).limit(1)) for a, b in pairs):
        raise Problem("This patient still has a token. Finish or cancel it first", 409)
    on = w.now.date() + timedelta(days=WAIT_DAYS)
    new = [(a, b) for a, b in pairs if w.s.get(Forget, (a, b)) is None]
    if new:
        w.s.add_all([Forget(doctor_id=a, patient_id=b, on=on) for a, b in new])
        w.log("forget", note=f"patient {p.id}")
    return {"ok": True, "on": service.say_day(on)}


@records.post("/patients/{pid}/keep")
def keep(pid: int, w: Me):
    d = w.need("doctor")
    p = own(w, d, pid)
    for a, b in both(w, d, p):
        w.s.execute(delete(Forget).where(Forget.doctor_id == a, Forget.patient_id == b))
    w.log("forget_undone", note=f"patient {p.id}")
    return {"ok": True}


def forget_now(s: Db, f: Forget) -> list[str]:
    """Removes what this doctor kept. The person's name goes too, when no other doctor needs it.

    The numbers of the day stay, without a name. Returns the photo files, to be removed after the work is saved."""
    p = s.get_one(Patient, f.patient_id)
    if s.scalar(select(Visit.id).where(Visit.patient_id == p.id, Visit.doctor_id == f.doctor_id, Visit.state.in_(service.OPEN))):
        s.delete(f)                     # the patient came back meanwhile
        return []
    slips = list(s.scalars(select(Slip).where(Slip.patient_id == p.id, Slip.doctor_id == f.doctor_id)))
    files = [x.file for x in slips]
    for x in slips:
        s.delete(x)
    ids = list(s.scalars(select(Visit.id).where(Visit.patient_id == p.id, Visit.doctor_id == f.doctor_id)))
    nobody = s.scalar(select(Patient).where(Patient.clinic_id == p.clinic_id, Patient.consent == NOBODY))
    if nobody is None:                  # one nameless patient for each clinic, so counts and money stay right
        nobody = Patient(clinic_id=p.clinic_id, name="Deleted", phone="", consent=NOBODY, created=p.created)
        s.add(nobody)
        s.flush()
    s.execute(delete(Message).where(Message.visit_id.in_(ids)))
    s.execute(delete(Feedback).where(Feedback.visit_id.in_(ids)))
    s.execute(update(Call).where(Call.visit_id.in_(ids)).values(visit_id=None, name="", phone="", check=False))
    s.execute(delete(Waiting).where(Waiting.patient_id == p.id, Waiting.doctor_id == f.doctor_id))
    s.execute(update(Visit).where(Visit.id.in_(ids)).values(patient_id=nobody.id, answer="no", read=None, reason="", marks=[], reminded=True))
    s.delete(f)
    s.flush()
    others = s.scalar(select(Visit.id).where(Visit.patient_id == p.id, Visit.state != "cancelled")) or s.scalar(select(Slip.id).where(Slip.patient_id == p.id))
    if others is None:
        s.execute(delete(Message).where(Message.patient_id == p.id))
        s.execute(delete(Message).where(Message.visit_id.in_(select(Visit.id).where(Visit.patient_id == p.id))))
        s.execute(delete(Waiting).where(Waiting.patient_id == p.id))
        s.execute(delete(Forget).where(Forget.patient_id == p.id))
        s.execute(update(Visit).where(Visit.patient_id == p.id).values(patient_id=nobody.id, answer="no", read=None, reason="", marks=[]))
        every = [p, *s.scalars(select(Patient).where(Patient.joined_id == p.id))]      # a record that was joined into this one goes too
        them = [x.id for x in every]
        s.execute(delete(Join).where(or_(Join.keep_id.in_(them), Join.gone_id.in_(them))))
        for phone in {x.phone for x in every if x.phone}:
            if s.scalar(select(Patient.id).where(Patient.clinic_id == p.clinic_id, Patient.phone == phone, Patient.id.not_in(them)).limit(1)):
                continue                # somebody else of the family uses it
            s.execute(delete(Message).where(Message.clinic_id == p.clinic_id, Message.phone == phone))
            s.execute(delete(Chat).where(Chat.clinic_id == p.clinic_id, Chat.phone == phone))
            s.execute(delete(Call).where(Call.clinic_id == p.clinic_id, Call.phone == phone))
        s.execute(delete(Patient).where(Patient.id.in_(them)))
    return files
