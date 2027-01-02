"""The clinic owner: doctors and staff, slip design, reports, poster, and trying WhatsApp and calls."""
from __future__ import annotations

import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Annotated, Literal

import segno
from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select, update

from . import branches, chat, config, db, guard, messages, photos, reports, security, service
from .api import COOKIE, Me, Who, card, changed, let_in, same_site
from .models import Clinic, Counter, Device, Feedback, Log, Message, Patient, Person, Visit
from .public import check_code, send_code
from .service import Problem
from .settings import DoctorSettings, SlipDesign, sessions_on

owner = APIRouter(prefix="/api", dependencies=[Depends(same_site)])


# ---------------------------------------------------------------- people
def full(w: Who, p: Person) -> dict:
    last = w.s.scalar(select(func.max(Log.at)).where(Log.about_id == p.id, Log.what == "pin_in"))
    wrong = w.s.scalar(select(func.count()).where(Log.about_id == p.id, Log.what == "pin_wrong", Log.at > w.now - timedelta(days=7)))
    out = card(p, service.conf(w.clinic)) | {"names": p.names or {}, "degree": p.degree, "reg_no": p.reg_no, "phone": p.phone, "active": p.active, "waiting_start": bool(p.start), "needs_code": not p.pin and not p.start,
                     "last": f"{service.say_day(last.date())}, {service.say_time(last)}" if last else None, "wrong": wrong}
    if p.role == "doctor":
        out["settings"] = service.doc_conf(p).model_dump(mode="json")
    return out


@owner.get("/people")
def people(w: Me):
    w.need("owner")
    rows = w.s.scalars(select(Person).where(Person.clinic_id == w.clinic.id).order_by(Person.id))
    devices = w.s.scalars(select(Device).where(Device.clinic_id == w.clinic.id).order_by(Device.seen.desc()))
    return {"people": [full(w, p) for p in rows], "devices": [{"id": d.id, "name": d.name, "seen": f"{service.say_day(d.seen.date())}, {service.say_time(d.seen)}",
                                                              "this": d.id == w.device.id} for d in devices],
            "clinic": {"name": w.clinic.name, "names": w.clinic.names or {}, "area": w.clinic.area, "phone": w.clinic.phone,
                       "username": w.clinic.username}}


class PersonIn(BaseModel):
    role: Literal["doctor", "desk", "owner"] = "doctor"
    name: Annotated[str, Field(min_length=2, max_length=80)]
    names: dict[Literal["ta", "te"], Annotated[str, Field(max_length=80)]] = {}
    treats: Annotated[str, Field(max_length=60)] = ""
    degree: Annotated[str, Field(max_length=80)] = ""
    reg_no: Annotated[str, Field(max_length=40)] = ""
    room: Annotated[str, Field(max_length=20)] = ""
    phone: Annotated[str, Field(max_length=20)] = ""
    letter: Annotated[str, Field(max_length=2, pattern=r"^[A-Za-z]{0,2}$")] | None = None


def free_letter(w: Who, want: str | None, me: int | None = None) -> str:
    """Each doctor has a letter, so two doctors never have the same token. One doctor alone can use plain numbers."""
    others = {p.letter for p in w.s.scalars(select(Person).where(Person.clinic_id == w.clinic.id, Person.role == "doctor",
                                                                 Person.active, Person.id != (me or 0)))}
    if want is not None:
        want = want.upper()
        if want in others or (want == "" and others):
            raise Problem("Another doctor already uses this token letter" if want else "With more than one doctor, each doctor needs a token letter")
        return want
    return next(x for x in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if x not in others)


def start_code(w: Who, p: Person) -> str:
    code = f"{secrets.randbelow(900000) + 100000}"
    p.start, p.pin, p.fails, p.locked_until = security.hide(code), None, 0, None
    branches.same_pin(w.s, p)
    w.log("pin_reset", about=p.id)
    return code


@owner.post("/people")
def person_add(body: PersonIn, w: Me):
    w.need("owner")
    p = Person(clinic_id=w.clinic.id, role=body.role, name=" ".join(body.name.split()), names=body.names, treats=body.treats, degree=body.degree,
               reg_no=body.reg_no, room=body.room, phone=service.clean_phone(body.phone),
               letter=free_letter(w, body.letter) if body.role == "doctor" else "", settings={}, active=True, fails=0)
    w.s.add(p)
    w.s.flush()
    code = start_code(w, p)
    changed(w)
    return {"id": p.id, "start_code": code}


def person_of(w: Who, pid: int) -> Person:
    p = w.s.get(Person, pid)
    if p is None or p.clinic_id != w.clinic.id:
        raise Problem("Not found", 404)
    return p


class PersonEdit(BaseModel):
    name: Annotated[str, Field(min_length=2, max_length=80)] | None = None
    names: dict[Literal["ta", "te"], Annotated[str, Field(max_length=80)]] | None = None
    treats: Annotated[str, Field(max_length=60)] | None = None
    degree: Annotated[str, Field(max_length=80)] | None = None
    reg_no: Annotated[str, Field(max_length=40)] | None = None
    room: Annotated[str, Field(max_length=20)] | None = None
    phone: Annotated[str, Field(max_length=20)] | None = None
    letter: Annotated[str, Field(max_length=2, pattern=r"^[A-Za-z]{0,2}$")] | None = None
    active: bool | None = None
    settings: dict | None = None
    confirm: bool = False


OWNER_MAY_SET = {"sessions", "minutes_per_patient", "most", "fee", "follow_up_fee", "free_days", "slip"}


def owner_settings(p: Person, settings: dict) -> DoctorSettings:
    extra = set(settings) - OWNER_MAY_SET
    if extra:
        raise Problem(f"Only the doctor can change this: {', '.join(sorted(extra))}", 403)
    try:
        return DoctorSettings.model_validate((p.settings or {}) | settings)
    except ValidationError as e:
        raise Problem(e.errors()[0]["msg"].removeprefix("Value error, "), 422) from e


def not_the_last_owner(w, p: Person) -> None:
    owners = w.s.scalar(select(func.count()).where(Person.clinic_id == w.clinic.id, Person.role == "owner", Person.active))
    if p.role == "owner" and owners == 1:
        raise Problem("The clinic needs one owner")


def another_letter(w, p: Person, letter: str, booked: bool) -> None:
    if letter.upper() == p.letter:
        return
    if booked:
        raise Problem("Patients already have tokens with the old letter. Change it when no tokens are booked", 409)
    p.letter = free_letter(w, letter, p.id)


@owner.patch("/people/{pid}")
def person_edit(pid: int, body: PersonEdit, w: Me):
    w.need("owner")
    p = person_of(w, pid)
    moved = 0
    booked = list(w.s.scalars(select(Visit).where(Visit.doctor_id == p.id, Visit.day >= w.now.date(), Visit.state == "booked")))
    if body.settings is not None and p.role == "doctor":
        new = owner_settings(p, body.settings)
        c = service.conf(w.clinic)
        moved = len([v for v in booked if v.session not in {x.id for x in sessions_on(v.day, c, new)}])
        if moved and not body.confirm:
            return {"saved": False, "patients": moved}
        p.settings = new.model_dump(mode="json")
    if body.active is False:
        not_the_last_owner(w, p)
        if booked and not body.confirm:
            return {"saved": False, "patients": len(booked)}
        for d in w.s.scalars(select(Device).where(Device.person_id == p.id)):
            d.person_id = None
    if body.letter is not None and p.role == "doctor":
        another_letter(w, p, body.letter, bool(booked))
    for k in ("name", "names", "treats", "degree", "reg_no", "room", "active"):
        val = getattr(body, k)
        if val is not None:
            setattr(p, k, val)
    if body.phone is not None:
        p.phone = service.clean_phone(body.phone)
    changed(w)
    return {"saved": True, "patients": moved}


@owner.post("/people/{pid}/reset")
def person_reset(pid: int, w: Me):
    """The old PIN stops working. A doctor with a phone number gets the start code there, so the owner never sees it."""
    w.need("owner")
    p = person_of(w, pid)
    code = start_code(w, p)
    for d in w.s.scalars(select(Device).where(Device.person_id == p.id)):
        d.person_id = None
    if p.role == "doctor" and p.phone and not service.testing(w.clinic):
        w.s.add(Message(clinic_id=w.clinic.id, phone=p.phone, kind="code", text=f"{code} is your start code for {w.clinic.name}", state="waiting", at=w.now))
        return {"sent": True, "start_code": None}
    return {"sent": False, "start_code": code}


@owner.post("/devices/{did}/out")
def device_out(did: int, w: Me):
    w.need("owner")
    d = w.s.get(Device, did)
    if d is None or d.clinic_id != w.clinic.id:
        raise Problem("Not found", 404)
    w.s.delete(d)
    w.log("device_out", note=d.name)
    return {"ok": True}


class ClinicEdit(BaseModel):
    name: Annotated[str, Field(min_length=2, max_length=80)] | None = None
    names: dict[Literal["ta", "te"], Annotated[str, Field(max_length=80)]] | None = None
    area: Annotated[str, Field(max_length=80)] | None = None
    phone: Annotated[str, Field(max_length=20)] | None = None
    old_password: Annotated[str, Field(max_length=200)] | None = None
    new_password: Annotated[str, Field(min_length=8, max_length=200)] | None = None


@owner.patch("/clinic")
def clinic_edit(body: ClinicEdit, w: Me):
    w.need("owner")
    if body.new_password:
        if not security.matches(body.old_password or "", w.clinic.password):
            raise Problem("The old password is not right")
        w.clinic.password = security.hide(body.new_password)
        for d in w.s.scalars(select(Device).where(Device.clinic_id == w.clinic.id, Device.id != w.device.id)):
            w.s.delete(d)               # every other device has to sign in again
        w.log("password")
    for k in ("name", "names", "area", "phone"):
        val = getattr(body, k)
        if val is not None:
            setattr(w.clinic, k, val)
    changed(w)
    return {"ok": True}


@owner.post("/logo")
def logo_put(w: Me, file: Annotated[UploadFile, File()]):
    """The new logo, and a colour from it that the owner may take."""
    w.need("owner")
    out = put_logo(w.clinic, file.file.read(config.MAX_UPLOAD_MB * 1024 * 1024 + 1))
    w.log("logo")
    changed(w)
    return out


def put_logo(clinic: Clinic, raw: bytes) -> dict:
    try:
        clinic.logo, colour = photos.save_logo(raw, clinic.id)
    except ValueError as e:
        raise Problem(str(e)) from e
    return {"colour": colour, "look": service.look(clinic)}


@owner.delete("/logo")
def logo_out(w: Me):
    w.need("owner")
    w.clinic.logo = ""
    photos.remove([photos.logo_name(w.clinic.id)])
    changed(w)
    return {"look": service.look(w.clinic)}


# ---------------------------------------------------------------- what patients say after the visit
@owner.get("/feedback")
def feedback(w: Me):
    """Without a name, unless the patient allowed a call."""
    w.need("owner")
    since = w.now - timedelta(days=30)
    mine = (Feedback.clinic_id == w.clinic.id, Feedback.at >= since)
    n, mean = w.s.execute(select(func.count(), func.avg(Feedback.stars)).where(*mine)).one()
    names = {d.id: d.name for d in w.s.scalars(select(Person).where(Person.clinic_id == w.clinic.id))}
    rows = []
    for f in w.s.scalars(select(Feedback).where(Feedback.clinic_id == w.clinic.id).order_by(Feedback.seen, Feedback.id.desc()).limit(60)):
        p = w.s.get_one(Visit, f.visit_id).patient if f.call else None
        rows.append({"id": f.id, "stars": f.stars, "text": f.text, "doctor": names.get(f.doctor_id, ""), "at": service.say_day(f.at.date()), "seen": f.seen,
                     "name": p.name if p else None, "phone": p.phone if p else None})
    return {"rows": rows, "count": n, "mean": round(float(mean), 1) if n else None, "on": service.conf(w.clinic).features.feedback,
            "new": w.s.scalar(select(func.count()).where(Feedback.clinic_id == w.clinic.id, Feedback.seen.is_(False)))}


class SeenIn(BaseModel):
    ids: Annotated[list[int], Field(max_length=100)]


@owner.post("/feedback/seen")
def feedback_seen(body: SeenIn, w: Me):
    w.need("owner")
    w.s.execute(update(Feedback).where(Feedback.clinic_id == w.clinic.id, Feedback.id.in_(body.ids)).values(seen=True))
    changed(w)
    return {"ok": True}


# ---------------------------------------------------------------- the clinic's own slip, as a photo to design against
def ref_path(w: Who, doctor: int):
    if doctor and person_of(w, doctor).role != "doctor":
        raise Problem("Not found", 404)
    return config.FILES / str(w.clinic.id) / f"reference-{doctor}.jpg"


@owner.post("/slip-reference")
def reference_put(w: Me, file: Annotated[UploadFile, File()], doctor: Annotated[int, Form()] = 0):
    w.need("owner")
    path = ref_path(w, doctor)
    try:
        photos.save(photos.pages(file.file.read(4 * config.MAX_UPLOAD_MB * 1024 * 1024 + 1))[0], w.clinic.id, path.stem)
    except ValueError as e:
        raise Problem(str(e)) from e
    return {"ok": True}


@owner.get("/slip-reference/{doctor}.jpg")
def reference_get(doctor: int, w: Me):
    w.need("owner")
    path = ref_path(w, doctor)
    if not path.exists():
        raise Problem("Not found", 404)
    return Response(photos.read(f"{w.clinic.id}/{path.name}"), media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


# ---------------------------------------------------------------- reports
@owner.get("/report")
def report(w: Me, day: date | None = None):
    p = w.need("doctor", "desk", "owner")
    day = min(day or w.now.date(), w.now.date())
    return reports.day_report(w.s, w.clinic, day, p.id if p.role == "doctor" else None, p.role != "owner")


@owner.get("/proof")
def proof(w: Me, month: str = ""):
    w.need("owner")
    try:
        first = date.fromisoformat(f"{month}-01") if month else w.now.date()
    except ValueError as e:
        raise Problem("Please choose a month") from e
    return reports.proof(w.s, w.clinic, min(first, w.now.date()))


@owner.get("/poster")
def poster(w: Me):
    w.need("owner")
    link = f"{config.PUBLIC_URL}/b/{w.clinic.code}"
    number = service.clean_phone(w.clinic.phone)
    use_wa = not service.testing(w.clinic) and number and service.conf(w.clinic).booking.whatsapp
    target = f"https://wa.me/{'91' + number if len(number) == 10 else number}?text=BOOK" if use_wa else link
    return {"link": link, "target": target, "qr": segno.make(target, error="m", micro=False).svg_inline(scale=1, border=0, omitsize=True),
            "whatsapp": bool(use_wa), "name": w.clinic.name, "names": service.conf(w.clinic).names(w.clinic.names), "langs": service.conf(w.clinic).langs, "area": w.clinic.area, "look": service.look(w.clinic),
            "doctors": [{"name": d.name, "treats": d.treats} for d in service.doctors_of(w.s, w.clinic)]}


@owner.get("/setup")
def setup_steps(w: Me):
    """The set up day list. Each line is ticked when it is really done."""
    w.need("owner")
    c = service.conf(w.clinic)
    docs = service.doctors_of(w.s, w.clinic)
    desk = w.s.scalar(select(func.count()).where(Person.clinic_id == w.clinic.id, Person.role == "desk", Person.active))
    logged = set(w.s.scalars(select(Log.what).where(Log.clinic_id == w.clinic.id).distinct()))
    return {"steps": [{"id": "timings", "done": bool(c.sessions) or any(service.doc_conf(d).sessions for d in docs)},
                      {"id": "doctors", "done": bool(docs)}, {"id": "desk", "done": bool(desk)},
                      {"id": "fees", "done": bool(docs) and all((d.settings or {}).get("fee") for d in docs)},
                      {"id": "slip", "done": "slip_design" in logged}, {"id": "print", "done": "print_ok" in logged}]}


@owner.get("/words")
def our_words(w: Me):
    """Our own wording, shown as the starting point in Settings."""
    w.need("owner")
    return messages.WORDS


class DesignIn(BaseModel):
    doctor: int = 0
    design: dict | None


@owner.put("/slip-design")
def design_put(body: DesignIn, w: Me):
    w.need("owner")
    try:
        design = SlipDesign.model_validate(body.design).model_dump(mode="json") if body.design is not None else None
    except ValidationError as e:
        raise Problem(e.errors()[0]["msg"].removeprefix("Value error, "), 422) from e
    if body.doctor:
        p = person_of(w, body.doctor)
        p.settings = DoctorSettings.model_validate((p.settings or {}) | {"slip": design}).model_dump(mode="json")
    elif design is not None:
        w.clinic.settings = service.conf(w.clinic).model_dump(mode="json") | {"slip": design}
    w.log("slip_design")
    changed(w)
    return {"ok": True}


# ---------------------------------------------------------------- try WhatsApp and calls, only in test mode
def only_testing(w: Who) -> None:
    w.need("owner")
    if not service.testing(w.clinic):
        raise Problem("Trying is only possible in test mode", 409)


class Say(BaseModel):
    phone: Annotated[str, Field(min_length=7, max_length=20)]
    text: Annotated[str, Field(max_length=400)] = ""


@owner.post("/try/say")
def try_say(body: Say, w: Me):
    only_testing(w)
    main = branches.main_of(w.s, w.clinic)
    clinic, text, question = branches.choose(w.s, main, body.phone, body.text, w.now)
    if clinic is None:
        branches.ask_back(w.s, main, body.phone, body.text, question, w.now)
        return {"replies": [question], "lang": "en"}
    replies = chat.hear(w.s, clinic, body.phone, text)
    changed(w)
    lang = service.conf(w.clinic).lang(w.s.get(chat.Chat, (clinic.id, service.clean_phone(body.phone), "whatsapp")).lang)
    return {"replies": replies, "lang": lang}


@owner.post("/try/photo")
def try_photo(w: Me, phone: Annotated[str, Form()], file: Annotated[UploadFile, File()]):
    only_testing(w)
    try:
        name, _ = photos.save(file.file.read(config.MAX_UPLOAD_MB * 1024 * 1024 + 1), w.clinic.id)
    except ValueError as e:
        raise Problem(str(e)) from e
    replies = chat.hear(w.s, w.clinic, phone, "", "whatsapp", name)
    changed(w)
    return {"replies": replies}


@owner.get("/try/chat")
def try_chat(w: Me, phone: str):
    only_testing(w)
    rows = w.s.scalars(select(Message).where(Message.clinic_id.in_([c.id for c in branches.sharing(w.s, w.clinic)] + [w.clinic.id]), Message.phone == service.clean_phone(phone), Message.kind.not_in(("voice", "heard", "ref", "code")))
                       .order_by(Message.id.desc()).limit(60))
    return {"rows": [{"id": m.id, "me": m.kind == "in", "text": m.text, "photo": bool(m.media), "at": service.say_time(m.at)} for m in reversed(list(rows))]}


@owner.post("/try/rush")
def try_rush(w: Me):
    """Sixty invented people book in the same moment, through the same code as real ones. Then they are cancelled again."""
    only_testing(w)
    if not service.is_demo(w.clinic):
        raise Problem("The rush test only runs in the demo clinic", 409)
    doctor = service.doctors_of(w.s, w.clinic)[0]
    found = None
    for n in range(1, 15):
        day = w.now.date() + timedelta(days=n)
        xs = sessions_on(day, service.conf(w.clinic), service.doc_conf(doctor))
        if xs and not service.on_leave(w.s, doctor, day):
            found = (day, xs[0].id)
            break
    if not found:
        raise Problem("No session in the next two weeks", 409)
    cid, did = w.clinic.id, doctor.id
    before = service.counter_row(w.s, doctor, *found).last
    w.s.commit()                        # let go of the database, the sixty need it
    kinds = ("whatsapp", "call", "online")
    tag = secrets.token_hex(3)

    def one(i: int) -> tuple[str, str, float]:
        t = time.perf_counter()
        with db.work() as s:
            clinic = s.get_one(Clinic, cid)
            v, _ = service.book(s, clinic, did, found[0], found[1], "walkin", name=f"Test {tag} {i}", phone="")
            v.source = kinds[i % 3]
            return service.token(s.get_one(Person, did), v.number), kinds[i % 3], (time.perf_counter() - t) * 1000
    t = time.perf_counter()
    with ThreadPoolExecutor(60) as pool:
        out = list(pool.map(one, range(60)))
    total = time.perf_counter() - t
    with db.work() as s:                # leave no test people behind
        ids = [p.id for p in service.search(s, Patient.clinic_id == cid, f"Test {tag} ", most=100)]
        for v in s.scalars(select(Visit).where(Visit.patient_id.in_(ids))):
            s.delete(v)
        s.flush()
        for p in s.scalars(select(Patient).where(Patient.id.in_(ids))):
            s.delete(p)
        s.get_one(Counter, (did, *found)).last = before
    return {"rows": sorted(({"token": a, "source": b, "ms": round(c)} for a, b, c in out), key=lambda r: int("".join(filter(str.isdigit, r["token"])))),
            "seconds": round(total, 2), "same": len(out) - len({a for a, _, _ in out})}


# ---------------------------------------------------------------- a doctor on an own phone
class PhoneIn(BaseModel):
    phone: Annotated[str, Field(min_length=7, max_length=20)]


phone_api = APIRouter(prefix="/api/phone", dependencies=[Depends(same_site)])


@phone_api.post("/ask")
def phone_ask(body: PhoneIn, request: Request):
    """The answer is the same for a known and an unknown number, so nobody can find out who is a doctor."""
    guard.slow_down(request, 20, 600, "phone")
    phone = service.clean_phone(body.phone)
    with db.work() as s:
        found = [p for p in s.scalars(select(Person).where(Person.phone == phone, Person.role == "doctor", Person.active)) if phone]
        clinics = [s.get_one(Clinic, p.clinic_id) for p in found]
        if not found or not clinics[0].active:
            return {"key": secrets.token_urlsafe(24), "demo_code": None}
        return send_code(s, clinics[0], "doctor", phone, "en", {"people": [p.id for p in found]}, service.now_at(clinics[0]))


class PhoneCode(BaseModel):
    key: Annotated[str, Field(max_length=64)]
    number: Annotated[str, Field(max_length=10)]
    person: int | None = None
    device: Annotated[str, Field(max_length=80)] = ""


@phone_api.post("/confirm")
def phone_confirm(body: PhoneCode, request: Request, response: Response):
    guard.slow_down(request, 40, 600, "phonecode")
    from . import clock
    with db.work() as s:
        row = check_code(s, "doctor", body.key, body.number, clock.now())
        if row is not None:
            people = [p for p in (s.get(Person, i) for i in row.data["people"]) if p and p.active]
            if len(people) > 1 and body.person is None:
                return {"choose": [{"person": p.id, "clinic": branches.place(s.get_one(Clinic, p.clinic_id))} for p in people]}
            p = next((x for x in people if x.id == (body.person or people[0].id)), None)
            if p is None:
                raise Problem("Not found", 404)
            clinic = s.get_one(Clinic, p.clinic_id)
            key, hashed = security.new_key()
            now = service.now_at(clinic)
            d = Device(key=hashed, clinic_id=clinic.id, name=body.device or "Doctor's phone", seen=now, keep=True)
            s.add(d)
            s.flush()
            let_in(Who(s, clinic, d, None, now), p)
            s.delete(row)
            response.set_cookie(COOKIE, key, httponly=True, samesite="lax", secure=config.SECURE_COOKIES, max_age=180 * 86400, path="/")
            return {"ok": True}
    raise Problem("This code is not right", 400, "wrong")
