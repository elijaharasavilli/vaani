"""The All clinics page, for the person who runs the service: every clinic, its health and its price. Never a patient's name."""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Cookie, Depends, File, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import event, func, select

from . import backup, clock, config, db, photos, sample, security, service
from .api import COOKIE, qr_svg, same_site
from .models import Admin, Clinic, Device, Log, Message, Person, Visit
from .owner import put_logo
from .service import Problem
from .settings import (
    COLOUR,
    ClinicSettings,
    DoctorSettings,
    Look,
    Session,
    SlipDesign,
)

admin = APIRouter(prefix="/api/admin", dependencies=[Depends(same_site)])
ACOOKIE = "clinic_boss"


def boss(clinic_boss: Annotated[str | None, Cookie()] = None):
    with db.work() as s:
        a = s.scalar(select(Admin).where(Admin.key == security.key_hash(clinic_boss))) if clinic_boss else None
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
    if plan.stage == "live" and now - c.created > timedelta(days=2) and (seen is None or now - seen > timedelta(days=2)):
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
    for c in s.scalars(select(Clinic).where(Clinic.kind == "").order_by(Clinic.id)):
        docs = s.scalar(select(func.count()).where(Person.clinic_id == c.id, Person.role == "doctor", Person.active))
        out.append({"id": c.id, "name": c.name, "area": c.area, "phone": c.phone, "username": c.username, "active": c.active, "doctors": docs, "look": service.look(c),
                    "created": service.say_day(c.created.date()), "plan": Plan.model_validate(c.plan or {}).model_dump(mode="json"), "health": health(s, c),
                    "week": [s.scalar(select(func.count()).where(Visit.clinic_id == c.id, Visit.day == service.now_at(c).date() - timedelta(days=n), Visit.arrived_at.is_not(None)))
                             for n in range(13, -1, -1)]})
    return {"clinics": out, "demos": [demo_row(c) for c in s.scalars(select(Clinic).where(Clinic.kind == "demo").order_by(Clinic.id.desc()))], "testing": service.testing(), "backup": backup.state(s), "url": config.PUBLIC_URL}


class NewDoctor(BaseModel):
    name: Annotated[str, Field(min_length=2, max_length=80)]
    treats: Annotated[str, Field(max_length=60)] = ""
    degree: Annotated[str, Field(max_length=80)] = ""
    reg_no: Annotated[str, Field(max_length=40)] = ""
    room: Annotated[str, Field(max_length=20)] = ""
    fee: Annotated[int, Field(ge=0, le=100000)] = 0


class NewClinic(BaseModel):
    """Only the name and the username are needed. The rest can be filled in now, or later by the owner."""
    name: Annotated[str, Field(min_length=2, max_length=80)]
    look: Look = Field(default_factory=Look)
    doctors: Annotated[list[NewDoctor], Field(max_length=26)] = []
    sessions: Annotated[list[Session], Field(max_length=6)] = []
    slip: SlipDesign | None = None
    whatsapp: bool = True
    calls: bool = False
    online: bool = True
    say_names: bool = True
    trial_days: Annotated[int, Field(ge=0, le=90)] = 0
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
    try:
        conf = ClinicSettings(sessions=body.sessions, look=body.look, slip=body.slip or SlipDesign())
    except ValueError as e:
        raise Problem(e.errors()[0]["msg"].removeprefix("Value error, "), 422) from e
    conf.booking.whatsapp, conf.booking.calls, conf.booking.online, conf.features.say_names = body.whatsapp, body.calls, body.online, body.say_names
    plan = Plan(stage="trial", trial_ends=clock.now().date() + timedelta(days=body.trial_days)) if body.trial_days else Plan()
    c = Clinic(username=body.username, password=security.hide(password), name=" ".join(body.name.split()), names={}, area=body.area,
               phone=service.clean_phone(body.phone), settings=conf.model_dump(mode="json"), plan=plan.model_dump(mode="json"), created=clock.now(), active=True, fails=0)
    s.add(c)
    s.flush()
    for i, d in enumerate(body.doctors):    # no start codes here: the clinic owner gives them, so nobody else can open a doctor's page
        s.add(Person(clinic_id=c.id, role="doctor", name=" ".join(d.name.split()), names={}, treats=d.treats, degree=d.degree, reg_no=d.reg_no, room=d.room,
                     letter=chr(65 + i), settings=DoctorSettings(fee=d.fee).model_dump(mode="json"), active=True, fails=0))
    if body.slip:
        service.log(s, c.id, "slip_design", clock.now())
    s.add(Person(clinic_id=c.id, role="owner", name="Clinic owner", names={}, settings={}, start=security.hide(code), active=True, fails=0))
    return {"id": c.id, "username": c.username, "password": password, "start_code": code}


def one(s, cid: int, kind: str = "") -> Clinic:
    c = s.get(Clinic, cid)
    if c is None or c.kind != kind:
        raise Problem("Not found", 404)
    return c


@admin.post("/clinics/{cid}/logo")
def clinic_logo(cid: int, s: Boss, file: Annotated[UploadFile, File()]):
    c = s.get(Clinic, cid)
    if c is None or c.kind == "practice":
        raise Problem("Not found", 404)
    return put_logo(c, file.file.read(config.MAX_UPLOAD_MB * 1024 * 1024 + 1))


@admin.post("/clinics/{cid}/reference")
def clinic_reference(cid: int, s: Boss, file: Annotated[UploadFile, File()]):
    """A photo of the clinic's own empty slip, so the owner can copy the places from it."""
    c = one(s, cid)
    try:
        photos.save(photos.pages(file.file.read(4 * config.MAX_UPLOAD_MB * 1024 * 1024 + 1))[0], c.id, "reference-0")
    except ValueError as e:
        raise Problem(str(e)) from e
    return {"ok": True}


@admin.post("/logo-colour")
def logo_colour(s: Boss, file: Annotated[UploadFile, File()]):
    """The colour that fits a logo, before the clinic exists."""
    try:
        return {"colour": photos.colour_for(file.file.read(config.MAX_UPLOAD_MB * 1024 * 1024 + 1))}
    except ValueError as e:
        raise Problem(str(e)) from e


@admin.get("/sample-qr")
def sample_qr(s: Boss):
    return {"qr": qr_svg("VTEST23456789")}


# ---------------------------------------------------------------- a demo with a doctor's own clinic name
DEMO_PIN, DEMO_DAYS, MOST_DEMOS = "2580", 2, 12


class DemoIn(BaseModel):
    name: Annotated[str, Field(min_length=2, max_length=80)]
    area: Annotated[str, Field(max_length=80)] = ""
    colour: Annotated[str, Field(max_length=7)] = COLOUR
    doctors: Annotated[list[NewDoctor], Field(min_length=1, max_length=2)]


def demo_row(c: Clinic) -> dict:
    return {"id": c.id, "name": c.name, "area": c.area, "username": c.username, "password": (c.plan or {}).get("password", ""), "pin": DEMO_PIN, "look": service.look(c),
            "poster": f"{config.PUBLIC_URL}/b/{c.code}", "ends": f"{service.say_day(c.ends.date())}, {service.say_time(c.ends)}", "old": clock.now() - c.created > timedelta(hours=2)}


@admin.post("/demos")
def demo_new(body: DemoIn, s: Boss):
    """The whole app in this clinic's name, with invented patients. No message leaves it, and it is deleted after two days."""
    if (s.scalar(select(func.count()).where(Clinic.kind == "demo")) or 0) >= MOST_DEMOS:
        raise Problem("There are already many demos. Please delete an old one first", 409)
    try:
        look = Look(colour=body.colour)
    except ValueError as e:
        raise Problem(e.errors()[0]["msg"].removeprefix("Value error, "), 422) from e
    slug = re.sub(r"[^a-z0-9]+", "-", body.name.lower()).strip("-")[:24] or "clinic"
    password = easy_password()
    c = Clinic(username=f"demo-{slug}-{security.secrets.randbelow(900) + 100}", password=security.hide(password), name=" ".join(body.name.split()), names={}, area=body.area.strip(),
               settings={}, plan={"password": password}, created=clock.now(), active=True, fails=0, kind="demo", ends=clock.now() + timedelta(days=DEMO_DAYS))
    s.add(c)
    s.flush()
    evening(s, c, body.doctors, look)
    return demo_row(c)


def evening(s, c: Clinic, doctors: list[NewDoctor], look: Look) -> None:
    now, pin = service.now_at(c), security.hide(DEMO_PIN)
    conf = ClinicSettings(sessions=[sample.sitting(now)], look=look)
    conf.booking.calls, conf.queue.minutes_per_patient, conf.booking.keep_walkin = True, 6, 5
    conf.slip.warning = "Bring this slip every time."
    c.settings = conf.model_dump(mode="json")
    docs = [Person(clinic_id=c.id, role="doctor", name=" ".join(d.name.split()), names={}, treats=d.treats, degree=d.degree, reg_no=d.reg_no or "SAMPLE", room=d.room or str(i + 1),
                   letter=chr(65 + i), pin=pin, settings=DoctorSettings(fee=d.fee or 300, follow_up_fee=200, free_days=7).model_dump(mode="json")) for i, d in enumerate(doctors)]
    owner = Person(clinic_id=c.id, role="owner", name="Clinic owner", names={}, pin=pin, settings={})
    s.add_all([*docs, Person(clinic_id=c.id, role="desk", name="Front desk", names={}, pin=pin, settings={}), owner])
    s.flush()
    service.log(s, c.id, "slip_design", now, owner.id)
    sample.fill(s, c, docs, now)


@admin.post("/demos/{cid}/again")
def demo_again(cid: int, s: Boss):
    """A new evening that begins now, with the same name, doctors, colour and logo."""
    c = one(s, cid, "demo")
    docs = [NewDoctor(name=d.name, treats=d.treats, degree=d.degree, reg_no=d.reg_no, room=d.room, fee=service.doc_conf(d).fee) for d in service.doctors_of(s, c)]
    logo = photos.read(photos.logo_name(c.id)) if c.logo else None
    colour = service.conf(c).look.colour
    out = demo_new(DemoIn(name=c.name, area=c.area, colour=colour, doctors=docs), s)
    new = s.get_one(Clinic, out["id"])
    if logo:
        put_logo(new, logo)
    new.password, new.plan, name = c.password, dict(c.plan), c.username
    gone = sample.remove(s, c)
    new.username = name
    event.listen(s, "after_commit", lambda _: sample.forget_files(gone), once=True)
    return demo_row(new)


@admin.post("/demos/{cid}/open")
def demo_open(cid: int, s: Boss, response: Response):
    """Signs this browser in to the demo, so nothing has to be typed in front of the doctor."""
    c = one(s, cid, "demo")
    key, hashed = security.new_key()
    s.add(Device(key=hashed, clinic_id=c.id, name="Demo laptop", seen=clock.now(), keep=True))
    response.set_cookie(COOKIE, key, httponly=True, samesite="lax", secure=config.SECURE_COOKIES, max_age=DEMO_DAYS * 86400, path="/")
    return {"ok": True}


@admin.delete("/demos/{cid}")
def demo_delete(cid: int, s: Boss):
    gone = sample.remove(s, one(s, cid, "demo"))
    event.listen(s, "after_commit", lambda _: sample.forget_files(gone), once=True)
    return {"ok": True}


class ClinicPatch(BaseModel):
    active: bool | None = None
    plan: Plan | None = None


@admin.patch("/clinics/{cid}")
def clinic_change(cid: int, body: ClinicPatch, s: Boss):
    c = one(s, cid)
    if body.active is not None:
        c.active = body.active
    if body.plan is not None:
        c.plan = body.plan.model_dump(mode="json")
    return {"ok": True}


@admin.post("/clinics/{cid}/password")
def clinic_password(cid: int, s: Boss):
    c = one(s, cid)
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
