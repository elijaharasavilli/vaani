"""The All clinics page, for the person who runs the service: every clinic, its health and its price. Never a patient's name."""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Cookie, Depends, File, Request, Response, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import event, func, select

from . import backup, branches, brand, calls, clock, config, db, guard, photos, sample, security, service
from .api import COOKIE, qr_svg, same_site
from .models import Admin, Bill, Clinic, Device, Log, Message, Meta, Person, Visit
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
        s.info["admin"] = a.id
        yield s


def me_of(s) -> Admin:
    return s.get_one(Admin, s.info["admin"])


Boss = Annotated[object, Depends(boss, scope="function")]


class Login(BaseModel):
    username: Annotated[str, Field(max_length=60)]
    password: Annotated[str, Field(max_length=200)]
    code: Annotated[str, Field(max_length=10)] = ""


@admin.post("/login")
def login(body: Login, request: Request, response: Response):
    guard.slow_down(request, 20, 600, "boss")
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
        elif a.second and not body.code:
            return {"ok": False, "need": "code"}
        elif a.second and (step := security.second_ok(a.second, body.code, a.second_step)) is None:
            a.fails += 1
            a.locked_until = security.after_wrong(a.fails, now, 5)
            wrong = Problem("The second code is not right. Wait for the next one", 401)
        else:
            a.second_step = step if a.second else 0
            key, a.key = security.new_key()
            a.fails, a.locked_until, a.key_ends = 0, None, now + timedelta(hours=12)
            response.set_cookie(ACOOKIE, key, httponly=True, samesite="strict", secure=config.SECURE_COOKIES, max_age=12 * 3600, path="/")
    if wrong:
        if wrong.code == 429:
            guard.alarm("boss", "Somebody typed wrong passwords for your All clinics page. It is locked for some minutes.")
        raise wrong
    guard.alarm("bossin", "Your All clinics page was opened just now. If it was not you, change the password: sudo clinturn password")
    return {"ok": True}


class SecondIn(BaseModel):
    code: Annotated[str, Field(max_length=10)]


@admin.get("/second")
def second_state(s: Boss):
    return {"on": bool(me_of(s).second)}


@admin.post("/second/new")
def second_new(s: Boss):
    """A new secret for the authenticator app. It counts only after one right code."""
    a = me_of(s)
    if a.second:
        raise Problem("The second code is already on", 409)
    a.second_new = security.second_secret()
    link = f"otpauth://totp/{quote(brand.NAME)}:{quote(a.username)}?secret={a.second_new}&issuer={quote(brand.NAME)}"
    return {"qr": qr_svg(link), "secret": a.second_new}


@admin.post("/second/on")
def second_on(body: SecondIn, s: Boss):
    a = me_of(s)
    step = security.second_ok(a.second_new, body.code) if a.second_new else None
    if step is None:
        raise Problem("This code is not right. Look at the app again")
    a.second, a.second_new, a.second_step = a.second_new, "", step
    return {"on": True}


@admin.post("/second/off")
def second_off(body: SecondIn, s: Boss):
    a = me_of(s)
    if a.second and security.second_ok(a.second, body.code, a.second_step) is None:
        raise Problem("This code is not right. Look at the app again")
    a.second, a.second_step = "", 0
    return {"on": False}


@admin.post("/logout")
def logout(s: Boss, response: Response):
    for a in s.scalars(select(Admin)):
        a.key = None
    response.delete_cookie(ACOOKIE, path="/")
    return {"ok": True}


class Plan(BaseModel):
    """His price for one clinic. Nothing is fixed: every clinic can have its own."""
    stage: Literal["setup", "trial", "live", "paused"] = "setup"
    tier: Literal["normal", "premium"] = "normal"               # premium: the assistant talks on the phone, see calls.py
    calls_most: Annotated[int, Field(ge=1, le=100_000)] | None = 1000      # answered calls in a month. Then callers get the link
    call_number: Annotated[str, Field(max_length=20)] = ""      # the clinic's number at the phone company
    monthly: Annotated[int, Field(ge=0, le=10_000_000)] | None = None
    setup_fee: Annotated[int, Field(ge=0, le=10_000_000)] | None = None
    extra_doctor: Annotated[int, Field(ge=0, le=10_000_000)] | None = None
    trial_ends: date | None = None
    paid_until: date | None = None
    extra_branch: Annotated[int, Field(ge=0, le=10_000_000)] | None = None      # on the main clinic: for each branch, each month
    share: bool = False                                         # a branch: uses the WhatsApp and call number of the main clinic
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
    answered = calls.used(s, c, now) if plan.tier == "premium" else 0
    if plan.tier == "premium" and plan.calls_most and answered >= plan.calls_most:
        alerts.append("The calls of this month are used up. Callers get the link now")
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
            "failed": failed, "alerts": alerts, "calls": answered, "missed_calls": calls.missed(s, c, now), "today": s.scalar(select(func.count()).where(Visit.clinic_id == c.id, Visit.day == start.date(), Visit.state != "cancelled")),
            "month": s.scalar(select(func.count()).where(Visit.clinic_id == c.id, Visit.day >= start.date().replace(day=1), Visit.state != "cancelled",
                                                         Visit.arrived_at.is_not(None)))}


@admin.get("/clinics")
def clinics(s: Boss):
    out = []
    for c in s.scalars(select(Clinic).where(Clinic.kind == "").order_by(Clinic.id)):
        docs = s.scalar(select(func.count()).where(Person.clinic_id == c.id, Person.role == "doctor", Person.active))
        out.append({"id": c.id, "name": c.name, "area": c.area, "phone": c.phone, "username": c.username, "active": c.active, "main": c.main_id, "doctors": docs, "look": service.look(c),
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
    calls: bool = True
    tier: Literal["normal", "premium"] = "normal"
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
    plan.tier = body.tier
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


class NewBranch(BaseModel):
    area: Annotated[str, Field(min_length=2, max_length=80)]
    name: Annotated[str, Field(max_length=80)] = ""              # empty: the same name as the main clinic
    phone: Annotated[str, Field(max_length=20)] = ""
    username: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{2,38}$")]
    doctors: Annotated[list[int], Field(max_length=26)] = []     # those of the main clinic who also sit here
    share: bool = True


@admin.post("/clinics/{cid}/branch")
def branch_new(cid: int, body: NewBranch, s: Boss):
    """A clinic of its own, with the look, the slip and the rules of the main one. Its password and start code are shown once."""
    main = one(s, cid)
    if main.main_id:
        raise Problem("This is a branch already. Add the new one at the main clinic")
    if s.scalar(select(Clinic.id).where(Clinic.username == body.username)):
        raise Problem("This username is already used")
    old = Plan.model_validate(main.plan or {})
    conf = service.conf(main).model_copy(deep=True)
    conf.changes, conf.slip.reference = [], False
    password, code = easy_password(), f"{security.secrets.randbelow(900000) + 100000}"
    c = Clinic(username=body.username, password=security.hide(password), name=" ".join(body.name.split()) or main.name, names=(main.names or {}) if not body.name.strip() else {}, area=body.area.strip(),
               phone=service.clean_phone(body.phone) or main.phone, settings=conf.model_dump(mode="json"), created=clock.now(), active=True, fails=0, main_id=main.id,
               plan=Plan(stage=old.stage, tier=old.tier, calls_most=old.calls_most, trial_ends=old.trial_ends, share=body.share).model_dump(mode="json"))
    s.add(c)
    s.flush()
    if main.logo:
        photos.copy_logo(main.id, c.id)
        c.logo = main.logo
    for pid in dict.fromkeys(body.doctors):
        p = s.get(Person, pid)
        if p is None or p.clinic_id != main.id or p.role != "doctor":
            raise Problem("Not found", 404)
        branches.add_doctor(s, c, p)
    s.add(Person(clinic_id=c.id, role="owner", name="Branch head", names={}, settings={}, start=security.hide(code), active=True, fails=0))
    return {"id": c.id, "username": c.username, "password": password, "start_code": code}


@admin.get("/clinics/{cid}/doctors")
def clinic_doctors(cid: int, s: Boss):
    return {"doctors": [{"id": d.id, "name": d.name, "treats": d.treats} for d in service.doctors_of(s, one(s, cid))]}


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
               settings={}, plan={"password": password, "tier": "premium", "calls_most": None}, created=clock.now(), active=True, fails=0, kind="demo", ends=clock.now() + timedelta(days=DEMO_DAYS))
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
        for x in branches.family(s, c, every=True) if c.main_id is None else [c]:       # the main clinic takes its branches along
            x.active = body.active
    if body.plan is not None:
        body.plan.call_number = service.clean_phone(body.plan.call_number)
        if body.plan.call_number and any((x.plan or {}).get("call_number") == body.plan.call_number for x in s.scalars(select(Clinic).where(Clinic.id != c.id))):
            raise Problem("Another clinic already uses this number for calls")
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


# ---------------------------------------------------------------- the monthly bill. It is printed or saved as a PDF by the browser
class Pay(BaseModel):
    """Who is paid. The UPI address is typed on this page and stays in the database."""
    payee: Annotated[str, Field(max_length=60)] = ""
    upi: Annotated[str, Field(max_length=80)] = ""
    phone: Annotated[str, Field(max_length=20)] = ""

    @field_validator("upi")
    @classmethod
    def looks_right(cls, v):
        v = v.strip()
        if v and not re.fullmatch(r"[A-Za-z0-9._-]{2,60}@[A-Za-z][A-Za-z0-9]{1,30}", v):
            raise ValueError("This UPI ID does not look right. Example: name@bank")
        return v


def pay_now(s) -> Pay:
    row = s.get(Meta, "pay")
    return Pay.model_validate_json(row.value) if row else Pay()


@admin.get("/papers")
def papers(s: Boss):
    """What the printed papers need: the phone number and a QR that opens a WhatsApp chat."""
    phone = brand.phone()
    digits = "".join(x for x in phone if x.isdigit())
    return {"phone": phone, "email": brand.EMAIL, "qr": qr_svg(f"https://wa.me/{digits}") if digits else None}


@admin.get("/pay")
def pay_get(s: Boss):
    return pay_now(s).model_dump()


@admin.put("/pay")
def pay_put(body: Pay, s: Boss):
    row = s.get(Meta, "pay") or Meta(key="pay")
    row.value = body.model_dump_json()
    s.add(row)
    return {"ok": True}


def later(month: str, n: int) -> date:
    """The first day of the month that is n months later."""
    y, m = divmod(int(month[:4]) * 12 + int(month[5:]) - 1 + n, 12)
    return date(y, m + 1, 1)


def bill_row(s, b: Bill, pay: Pay) -> dict:
    c, last = s.get_one(Clinic, b.clinic_id), later(b.month, b.months) - timedelta(days=1)
    first = later(b.month, 0)
    link = f"upi://pay?pa={pay.upi}&pn={quote(pay.payee)}&am={b.total}.00&cu=INR&tn={quote(f'Bill {b.number}')}"
    return {"id": b.id, "number": b.number, "clinic": c.name, "area": c.area, "lines": b.lines, "total": b.total, "made": service.say_day(b.made), "months": b.months,
            "period": first.strftime("%B %Y") if b.months == 1 else f"{first.strftime('%b %Y')} to {last.strftime('%b %Y')}",
            "paid": service.say_day(b.paid_on) if b.paid_on else None, "qr": qr_svg(link) if pay.upi and not b.paid_on else None, "pay": pay.model_dump()}


@admin.get("/clinics/{cid}/bills")
def bills(cid: int, s: Boss):
    c, pay = one(s, cid), pay_now(s)
    return {"bills": [bill_row(s, b, pay) for b in s.scalars(select(Bill).where(Bill.clinic_id == c.id).order_by(Bill.id.desc()))]}


class NewBill(BaseModel):
    month: Annotated[str, Field(pattern=r"^20\d\d-(0[1-9]|1[0-2])$")]
    months: Annotated[int, Field(ge=1, le=12)] = 1
    pay_months: Annotated[int, Field(ge=1, le=12)] | None = None         # a year for the price of ten months
    setup: bool = False
    extra_doctors: Annotated[int, Field(ge=0, le=25)] = 0
    branches: Annotated[int, Field(ge=0, le=50)] | None = None           # empty: as many as there are now


def bill_ready(s, c: Clinic, body: NewBill, p: Plan, more: int) -> None:
    """Every price is written down, and no other bill covers this time."""
    if more and p.extra_branch is None:
        raise Problem("Write the price of each branch first, and save it")
    if not p.monthly:
        raise Problem("Write the price for each month first, and save it")
    if body.setup and not p.setup_fee:
        raise Problem("Write the setup price first, and save it")
    if body.extra_doctors and not p.extra_doctor:
        raise Problem("Write the price of an extra doctor first, and save it")
    for b in s.scalars(select(Bill).where(Bill.clinic_id == c.id)):
        if b.month < later(body.month, body.months).isoformat()[:7] and body.month < later(b.month, b.months).isoformat()[:7]:
            raise Problem(f"Bill {b.number} already covers this time")


def bill_lines(body: NewBill, p: Plan, n: int, more: int) -> list[list]:
    of = "" if n == 1 else f", {n} months" + (f" (for {body.months})" if n != body.months else "")
    lines = [[f"{'Premium' if p.tier == 'premium' else 'Normal'} plan{of}", p.monthly * n]]
    if body.extra_doctors:
        lines.append([f"Extra doctors: {body.extra_doctors}{of}", p.extra_doctor * body.extra_doctors * n])
    if more and p.extra_branch:
        lines.append([f"More branches: {more}{of}", p.extra_branch * more * n])
    if body.setup:
        lines.append(["Setting up, once", p.setup_fee])
    return lines


@admin.post("/clinics/{cid}/bills")
def bill_new(cid: int, body: NewBill, s: Boss):
    c = one(s, cid)
    p, n = Plan.model_validate(c.plan or {}), min(body.pay_months or body.months, body.months)
    if c.main_id:
        raise Problem("A branch has no bill of its own. It is a line on the bill of the main clinic")
    more = len(branches.family(s, c)) - 1 if body.branches is None else body.branches
    bill_ready(s, c, body, p, more)
    lines = bill_lines(body, p, n, more)
    b = Bill(clinic_id=c.id, number=(s.scalar(select(func.max(Bill.number))) or 100) + 1, month=body.month, months=body.months, lines=lines, total=sum(x[1] for x in lines),
             made=service.now_at(c).date())
    s.add(b)
    s.flush()
    return bill_row(s, b, pay_now(s))


def bill_of(s, bid: int) -> Bill:
    b = s.get(Bill, bid)
    if b is None:
        raise Problem("Not found", 404)
    return b


@admin.post("/bills/{bid}/paid")
def bill_paid(bid: int, s: Boss):
    b = bill_of(s, bid)
    c = s.get_one(Clinic, b.clinic_id)
    b.paid_on = b.paid_on or service.now_at(c).date()
    p, until = Plan.model_validate(c.plan or {}), later(b.month, b.months) - timedelta(days=1)
    p.paid_until = max(until, p.paid_until or until)
    c.plan = p.model_dump(mode="json")
    return {"ok": True}


@admin.delete("/bills/{bid}")
def bill_delete(bid: int, s: Boss):
    b = bill_of(s, bid)
    if b.paid_on:
        raise Problem("A paid bill stays", 409)
    s.delete(b)
    return {"ok": True}


def make(username: str, password: str) -> None:
    if not re.fullmatch(r"[a-z0-9-]{3,40}", username) or len(password) < 10:
        raise SystemExit("The username needs 3 or more small letters, and the password 10 or more characters.")
    with db.work() as s:
        a = s.scalar(select(Admin).where(Admin.username == username))
        if a:
            a.password, a.key, a.fails, a.locked_until = security.hide(password), None, 0, None
            a.second, a.second_new, a.second_step = "", "", 0        # whoever is on the server may start again without the lost phone
        else:
            s.add(Admin(username=username, password=security.hide(password), fails=0))
