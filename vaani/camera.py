"""The staff phone as the slip camera. The laptop shows a QR, the phone opens it, and can only add photos of today."""
from __future__ import annotations

from datetime import timedelta
from typing import Annotated

import segno
from fastapi import APIRouter, Depends, File, Form, Header, Request, UploadFile
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session as Db

from . import config, db, live, security, service
from .api import Me, add_photo, changed, same_site
from .models import Camera, Clinic, Person, Slip, Visit
from .public import slow_down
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
        return {"clinic": clinic.name, "lang": service.conf(clinic).lang(StaffSettings.model_validate(s.get_one(Person, c.person_id).settings or {}).lang), "rows": rows}


@camera.post("/cam/photo")
def cam_photo(request: Request, file: Annotated[UploadFile, File()], visit: Annotated[int, Form()], x_cam: Key = None):
    slow_down(request, 120, 600, "cam")
    raw = file.file.read(config.MAX_UPLOAD_MB * 1024 * 1024 + 1)
    with db.work() as s:
        c, clinic = paired(s, x_cam)
        out = add_photo(s, clinic, service.visit_of(s, clinic, visit), raw, "slip", None, service.now_at(clinic))
        cid = clinic.id
    live.ring(cid)
    return out
