"""Vaani's own page, for the person who runs the service: every clinic, its health and its price. Never a patient's name."""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Cookie, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from . import backup, clock, config, db, security, service
from .api import same_site
from .models import Admin, Clinic, Device, Log, Message, Person, Visit
from .service import Problem

admin = APIRouter(prefix="/api/admin", dependencies=[Depends(same_site)])
ACOOKIE = "vaani_admin"


def boss(vaani_admin: Annotated[str | None, Cookie()] = None):
    with db.work() as s:
        a = s.scalar(select(Admin).where(Admin.key == security.key_hash(vaani_admin))) if vaani_admin else None
        if a is None or a.key_ends is None or a.key_ends < clock.now():
            raise Problem("Please sign in", 401, "signin")
        yield s


Boss = Annotated[object, Depends(boss, scope="function")]


class Login(BaseModel):
    username: Annotated[str, Field(max_length=60)]
    password: Annotated[str, Field(max_length=200)]


@admin.post("/login")
def login(body: Login, response: Response):
    now, wrong = clock.now(), None
    with db.work() as s:
        a = s.scalar(select(Admin).where(Admin.username == body.username.strip().lower()))
        if a and a.locked_until and a.locked_until > now:
            wrong = Problem("Too many wrong tries. Please wait a few minutes", 429)
        elif not security.matches(body.password, a.password if a else None):
            if a:
                a.fails += 1
                a.locked_until = security.after_wrong(a.fails, now, 5)
            wrong = Problem("The username or password is not right", 401)
        else:
            key, a.key = security.new_key()
            a.fails, a.locked_until, a.key_ends = 0, None, now + timedelta(hours=12)
            response.set_cookie(ACOOKIE, key, httponly=True, samesite="strict", secure=config.SECURE_COOKIES, max_age=12 * 3600, path="/")
    if wrong:
        raise wrong
    return {"ok": True}


@admin.post("/logout")
def logout(s: Boss, response: Response):
    for a in s.scalars(select(Admin)):
        a.key = None
    response.delete_cookie(ACOOKIE, path="/")
    return {"ok": True}


class Plan(BaseModel):
    """His price for one clinic. Nothing is fixed: every clinic can have its own."""
    stage: Literal["setup", "trial", "live", "paused"] = "setup"
    monthly: Annotated[int, Field(ge=0, le=10_000_000)] | None = None
    setup_fee: Annotated[int, Field(ge=0, le=10_000_000)] | None = None
    extra_doctor: Annotated[int, Field(ge=0, le=10_000_000)] | None = None
    trial_ends: date | None = None
    paid_until: date | None = None
    wa_number_id: Annotated[str, Field(max_length=40)] = ""
    note: Annotated[str, Field(max_length=500)] = ""


def health(s, c: Clinic) -> dict:
    now = service.now_at(c)
    start = now.replace(hour=0, minute=0, second=0)
    seen = s.scalar(select(func.max(Device.seen)).where(Device.clinic_id == c.id))
    printed = s.scalar(select(Log).where(Log.clinic_id == c.id, Log.what.in_(("print_ok", "print_bad"))).order_by(Log.id.desc()).limit(1))
    failed = s.scalar(select(func.count()).where(Message.clinic_id == c.id, Message.state == "failed", Message.at >= now - timedelta(days=2)))
    plan = Plan.model_validate(c.plan or {})
    alerts = []
    if printed and printed.what == "print_bad":
        alerts.append("The test slip did not print right")
    if failed:
        alerts.append(f"{failed} messages were not sent")
    if plan.stage == "live" and (seen is None or now - seen > timedelta(days=2)):
        alerts.append("Nobody used it for 2 days")
    if plan.stage == "trial" and plan.trial_ends and plan.trial_ends <= now.date() + timedelta(days=1):
        alerts.append("The trial ends now")
    if plan.stage == "live" and plan.paid_until and plan.paid_until < now.date():
        alerts.append("The payment is late")
    return {"seen": f"{service.say_day(seen.date())}, {service.say_time(seen)}" if seen else None, "print": None if printed is None else printed.what == "print_ok",
            "failed": failed, "alerts": alerts, "today": s.scalar(select(func.count()).where(Visit.clinic_id == c.id, Visit.day == start.date(), Visit.state != "cancelled")),
            "month": s.scalar(select(func.count()).where(Visit.clinic_id == c.id, Visit.day >= start.date().replace(day=1), Visit.state != "cancelled",
                                                         Visit.arrived_at.is_not(None)))}


@admin.get("/clinics")
def clinics(s: Boss):
    out = []
    for c in s.scalars(select(Clinic).order_by(Clinic.id)):
        docs = s.scalar(select(func.count()).where(Person.clinic_id == c.id, Person.role == "doctor", Person.active))
        out.append({"id": c.id, "name": c.name, "area": c.area, "phone": c.phone, "username": c.username, "active": c.active, "doctors": docs,
                    "created": service.say_day(c.created.date()), "plan": Plan.model_validate(c.plan or {}).model_dump(mode="json"), "health": health(s, c),
                    "week": [s.scalar(select(func.count()).where(Visit.clinic_id == c.id, Visit.day == service.now_at(c).date() - timedelta(days=n), Visit.arrived_at.is_not(None)))
                             for n in range(13, -1, -1)]})
    return {"clinics": out, "testing": service.testing(), "backup": backup.state(s), "url": config.PUBLIC_URL}


class NewClinic(BaseModel):
    name: Annotated[str, Field(min_length=2, max_length=80)]
    area: Annotated[str, Field(max_length=80)] = ""
    phone: Annotated[str, Field(max_length=20)] = ""
    username: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{2,38}$")]


def easy_password() -> str:
    import secrets
    words = "river mango cloud tiger lotus stone paper green silver train ocean garden rocket window monsoon pepper".split()
    return "-".join(secrets.choice(words) for _ in range(3)) + f"-{secrets.randbelow(9000) + 1000}"


@admin.post("/clinics")
def clinic_new(body: NewClinic, s: Boss):
    """Makes the clinic with one owner. The password and the owner's start code are shown once."""
    if s.scalar(select(Clinic.id).where(Clinic.username == body.username)):
        raise Problem("This username is already used")
    password, code = easy_password(), f"{security.secrets.randbelow(900000) + 100000}"
    c = Clinic(username=body.username, password=security.hide(password), name=" ".join(body.name.split()), names={}, area=body.area,
               phone=service.clean_phone(body.phone), settings={}, plan=Plan().model_dump(mode="json"), created=clock.now(), active=True, fails=0)
    s.add(c)
    s.flush()
    s.add(Person(clinic_id=c.id, role="owner", name="Clinic owner", names={}, settings={}, start=security.hide(code), active=True, fails=0))
    return {"id": c.id, "username": c.username, "password": password, "start_code": code}


class ClinicPatch(BaseModel):
    active: bool | None = None
    plan: Plan | None = None


@admin.patch("/clinics/{cid}")
def clinic_change(cid: int, body: ClinicPatch, s: Boss):
    c = s.get(Clinic, cid)
    if c is None:
        raise Problem("Not found", 404)
    if body.active is not None:
        c.active = body.active
    if body.plan is not None:
        c.plan = body.plan.model_dump(mode="json")
    return {"ok": True}


@admin.post("/clinics/{cid}/password")
def clinic_password(cid: int, s: Boss):
    c = s.get(Clinic, cid)
    if c is None:
        raise Problem("Not found", 404)
    password = easy_password()
    c.password, c.fails, c.locked_until = security.hide(password), 0, None
    for d in s.scalars(select(Device).where(Device.clinic_id == c.id)):
        s.delete(d)
    return {"password": password}


def make(username: str, password: str) -> None:
    if not re.fullmatch(r"[a-z0-9-]{3,40}", username) or len(password) < 10:
        raise SystemExit("The username needs 3 or more small letters, and the password 10 or more characters.")
    with db.work() as s:
        a = s.scalar(select(Admin).where(Admin.username == username))
        if a:
            a.password, a.key = security.hide(password), None
        else:
            s.add(Admin(username=username, password=security.hide(password), fails=0))
