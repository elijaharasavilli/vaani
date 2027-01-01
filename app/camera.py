"""The staff phone. The laptop shows a QR once, the phone opens it. Then the phone can do two things, only for today:
add the photo of a slip, and scan the QR of a patient so that the laptop prints the slip."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated

import segno
from fastapi import APIRouter, Depends, File, Form, Header, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session as Db

from . import again, config, db, live, security, service
from .api import Me, Who, add_photo, changed, lock_after, same_site, slip_data
from .models import Camera, Clinic, Device, Patient, Person, PrintJob, Slip, Visit
from .guard import slow_down
from .service import Problem
from .settings import StaffSettings

camera = APIRouter(prefix="/api", dependencies=[Depends(same_site)])
HOURS = 14                              # one working day, then the phone has to scan again


@camera.post("/camera")
def camera_on(w: Me):
    p = w.need("desk")
    w.s.execute(delete(Camera).where(Camera.device_id == w.device.id))
    key, hashed = security.new_key()
    w.s.add(Camera(key=hashed, clinic_id=w.clinic.id, device_id=w.device.id, person_id=p.id, ends=w.now + timedelta(hours=HOURS)))
    w.log("camera_on")
    url = f"{config.PUBLIC_URL}/cam#{key}"          # after the # it is never sent in the address, so no log keeps it
    return {"url": url, "qr": segno.make(url, error="m", micro=False).svg_inline(scale=1, border=0, omitsize=True)}


@camera.get("/camera")
def camera_state(w: Me):
    w.need("desk")
    c = w.s.scalar(select(Camera).where(Camera.device_id == w.device.id, Camera.ends > w.now))
    return {"on": c is not None, "used": bool(c and c.used)}


@camera.post("/camera/off")
def camera_off(w: Me):
    w.need("desk")
    w.s.execute(delete(Camera).where(Camera.clinic_id == w.clinic.id, Camera.device_id == w.device.id))
    return {"ok": True}


class Target(BaseModel):
    visit: int | None


@camera.post("/camera/target")
def camera_target(body: Target, w: Me):
    """The patient who is open on the laptop is first on the phone."""
    w.need("desk")
    target = service.visit_of(w.s, w.clinic, body.visit).id if body.visit else None
    c = w.s.scalar(select(Camera).where(Camera.device_id == w.device.id))
    if c:
        c.target = target
        changed(w)
    return {"on": c is not None}


def paired(s: Db, key: str | None) -> tuple[Camera, Clinic]:
    c = s.scalar(select(Camera).where(Camera.key == security.key_hash(key))) if key else None
    clinic = s.get(Clinic, c.clinic_id) if c else None
    person = s.get(Person, c.person_id) if c else None
    if c is None or not clinic.active or not person.active or c.ends < service.now_at(clinic):
        raise Problem("This phone is no longer connected. Scan the code on the laptop again", 401, "unpaired")
    return c, clinic


Key = Annotated[str | None, Header(alias="X-Cam")]


def connected(x_cam: Key = None) -> None:
    """Asked first, before anything that the phone sent is looked at."""
    with db.work() as s:
        paired(s, x_cam)


PHONE = [Depends(connected)]


@camera.get("/cam")
def cam_list(x_cam: Key = None):
    """Token and name of those who need a photo today. Never an old slip, never the illness."""
    with db.work() as s:
        c, clinic = paired(s, x_cam)
        c.used = True
        now = service.now_at(clinic)
        letters = {d.id: d for d in s.scalars(select(Person).where(Person.clinic_id == clinic.id))}
        have = set(s.scalars(select(Slip.visit_id).where(Slip.clinic_id == clinic.id, Slip.day == now.date(), Slip.kind == "slip")))
        rows = [{"id": v.id, "token": service.token(letters[v.doctor_id], v.number), "name": v.patient.name, "photo": v.id in have,
                 "first": v.id == c.target}
                for v in s.scalars(select(Visit).where(Visit.clinic_id == clinic.id, Visit.day == now.date(),
                                                       Visit.state.in_(("counter", "done"))).order_by(Visit.out_at.desc()))
                if v.patient.consent != "no" and (v.state == "counter" or v.id not in have)]
        rows.sort(key=lambda r: (not r["first"], r["photo"]))
        return {"clinic": clinic.name, "print": service.conf(clinic).screen.phone_print, "boxes": service.conf(clinic).visit.boxes, "lang": service.conf(clinic).lang(StaffSettings.model_validate(s.get_one(Person, c.person_id).settings or {}).lang), "rows": rows}


@camera.post("/cam/photo")
def cam_photo(request: Request, file: Annotated[UploadFile, File()], visit: Annotated[int, Form()], boxes: Annotated[str, Form(max_length=90000)] = "", x_cam: Key = None):
    slow_down(request, 120, 600, "cam")
    raw = file.file.read(config.MAX_UPLOAD_MB * 1024 * 1024 + 1)
    with db.work() as s:
        c, clinic = paired(s, x_cam)
        v = service.visit_of(s, clinic, visit)
        out = add_photo(s, clinic, v, raw, "slip", None, service.now_at(clinic))
        again.keep_boxes(v, boxes)
        if v.state == "counter" and v.read and v.read["kind"] == "tick":
            out["next"] = again.suggest_for(s, clinic, v, v.read["days"], None)
        cid = clinic.id
    live.ring(cid)
    return out


class CamNext(BaseModel):
    visit: int
    day: date


@camera.post("/cam/next", dependencies=PHONE)
def cam_next(body: CamNext, x_cam: Key = None):
    """The staff looked at the slip and said yes. The laptop has this date ready when the visit is finished."""
    with db.work() as s:
        _, clinic = paired(s, x_cam)
        v = service.visit_of(s, clinic, body.visit)
        if v.state != "counter" or not v.read:
            raise Problem("This visit is already finished", 409)
        if body.day <= v.day:
            raise Problem("The next visit must be after today")
        v.read = v.read | {"ok": body.day.isoformat()}
        cid = clinic.id
    live.ring(cid)
    return {"ok": True}


# ---------------------------------------------------------------- the phone scans, the laptop prints
PRINTABLE, KEEP = ("booked", "missed"), timedelta(minutes=30)


class CamScan(BaseModel):
    code: Annotated[str, Field(max_length=200)]


def wake(s: Db, c: Camera, clinic: Clinic) -> None:
    """Somebody works at this counter, only not on the laptop itself. So it does not lock."""
    d, now = s.get_one(Device, c.device_id), service.now_at(clinic)
    p = s.get(Person, d.person_id) if d.person_id else None
    if p and now - d.seen <= timedelta(minutes=lock_after(clinic, p)):
        d.seen = now


def ask_for(s: Db, c: Camera, clinic: Clinic, v: Visit, state: str) -> PrintJob:
    now = service.now_at(clinic)
    j = s.scalar(select(PrintJob).where(PrintJob.visit_id == v.id, PrintJob.state.in_(("ask", "wait", "printing")), PrintJob.at > now - timedelta(minutes=2)).limit(1))
    if j is None:
        j = PrintJob(clinic_id=clinic.id, device_id=c.device_id, visit_id=v.id, state=state, at=now)
        s.add(j)
        s.flush()
    elif j.state == "ask":
        j.state = state
    return j


@camera.post("/cam/scan", dependencies=PHONE)
def cam_scan(body: CamScan, request: Request, x_cam: Key = None):
    slow_down(request, 400, 600, "camscan")
    with db.work() as s:
        c, clinic = paired(s, x_cam)
        c.used = True
        now, how = service.now_at(clinic), service.conf(clinic).screen.phone_print
        v = service.scanned(s, clinic, body.code, now)
        d, new = s.get_one(Person, v.doctor_id), v.state in PRINTABLE
        wake(s, c, clinic)
        j = ask_for(s, c, clinic, v, "wait" if how == "direct" else "ask") if new and how != "phone" else None
        out = {"id": v.id, "token": service.token(d, v.number), "name": v.patient.name, "age": v.patient.age, "sex": v.patient.sex, "doctor": d.name, "state": v.state, "new": new,
               "at": service.say_time(v.arrived_at) if v.arrived_at else None, "print": how, "job": j.id if j else None}
        cid = clinic.id
    live.ring(cid)
    return out


class CamPrint(BaseModel):
    visit: int
    again: bool = False


@camera.post("/cam/give", dependencies=PHONE)
def cam_give(body: CamScan, request: Request, x_cam: Key = None):
    """An old slip was scanned, and the patient has no token today. The same doctor, a new token."""
    slow_down(request, 200, 600, "camgive")
    with db.work() as s:
        c, clinic = paired(s, x_cam)
        now = service.now_at(clinic)
        try:
            v = service.scanned(s, clinic, body.code, now)
        except Problem as e:
            old = e.more.get("old")
            if not old:
                raise
            if not old["session"]:
                raise Problem(f"{old['doctor_name']} is not here today", 409, "closed") from None
            v, _ = service.book(s, clinic, old["doctor"], now.date(), old["session"], "walkin", patient=s.get_one(Patient, old["patient"]))
        wake(s, c, clinic)
        out, cid = {"token": service.token(s.get_one(Person, v.doctor_id), v.number)}, clinic.id
    live.ring(cid)
    return out


@camera.post("/cam/print", dependencies=PHONE)
def cam_print(body: CamPrint, x_cam: Key = None):
    with db.work() as s:
        c, clinic = paired(s, x_cam)
        v = service.visit_of(s, clinic, body.visit)
        if v.day != service.now_at(clinic).date() or v.state == "cancelled":
            raise Problem("This token is not for today", 409)
        if v.state not in PRINTABLE and not body.again:
            raise Problem("This slip is already printed", 409, "again")
        wake(s, c, clinic)
        jid, cid = ask_for(s, c, clinic, v, "wait").id, clinic.id
    live.ring(cid)
    return {"job": jid}


def job_of(s: Db, clinic: Clinic, jid: int) -> PrintJob:
    j = s.get(PrintJob, jid, with_for_update=True)
    if j is None or j.clinic_id != clinic.id:
        raise Problem("Not found", 404)
    return j


@camera.get("/cam/job/{jid}", dependencies=PHONE)
def cam_job(jid: int, x_cam: Key = None):
    with db.work() as s:
        _, clinic = paired(s, x_cam)
        return {"state": job_of(s, clinic, jid).state}


@camera.post("/cam/job/{jid}/stop", dependencies=PHONE)
def cam_stop(jid: int, x_cam: Key = None):
    """The slip waits because the laptop is off, and the staff wrote it by hand."""
    with db.work() as s:
        _, clinic = paired(s, x_cam)
        j = job_of(s, clinic, jid)
        if j.state in ("ask", "wait"):
            j.state = "no"
        out, cid = {"state": j.state}, clinic.id
    live.ring(cid)
    return out


def jobs_of(w: Who) -> list[dict]:
    """What the phones of this laptop want from its printer now."""
    rows = w.s.scalars(select(PrintJob).where(PrintJob.clinic_id == w.clinic.id, PrintJob.device_id == w.device.id, PrintJob.state.in_(("ask", "wait")),
                                              PrintJob.at > w.now - KEEP).order_by(PrintJob.id))
    out = []
    for j in rows:
        v = w.s.get_one(Visit, j.visit_id)
        out.append({"id": j.id, "ask": j.state == "ask", "visit": v.id, "token": service.token(w.s.get_one(Person, v.doctor_id), v.number), "name": v.patient.name, "age": v.patient.age})
    return out


@camera.post("/print-jobs/{jid}/take")
def job_take(jid: int, w: Me):
    """The laptop prints it now. The patient is in the queue from this moment. Only one page of the laptop can take a job."""
    w.need("desk")
    j = job_of(w.s, w.clinic, jid)
    if j.device_id != w.device.id or j.state not in ("ask", "wait"):
        raise Problem("This slip is already printed", 409, "again")
    v = service.visit_of(w.s, w.clinic, j.visit_id)
    new = v.state in PRINTABLE
    if new:
        service.arrive(w.s, w.clinic, v)
    j.state = "printing"
    changed(w)
    return {"slip": slip_data(w, v), "new": new, "visit": v.id}


class JobEnd(BaseModel):
    ok: bool


@camera.post("/print-jobs/{jid}/end")
def job_end(jid: int, body: JobEnd, w: Me):
    w.need("desk")
    j = job_of(w.s, w.clinic, jid)
    if j.device_id == w.device.id:
        j.state, j.done_at = "done" if body.ok else "no", w.now
    changed(w)
    return {"ok": True}
