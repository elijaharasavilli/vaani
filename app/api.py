"""The doors of the app. Every door checks who is asking, on the server."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Annotated, Literal

import segno
from fastapi import (
    APIRouter,
    Cookie,
    Depends,
    File,
    Form,
    Header,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session as Db

from . import again, branches, config, db, guard, live, photos, saying, security, service
from .models import Clinic, Device, Log, Patient, Person, Slip, Visit, Waiting
from .service import Problem
from .settings import (
    ClinicSettings,
    DoctorSettings,
    StaffSettings,
    sessions_on,
)

api = APIRouter(prefix="/api")
COOKIE = "clinic_key"


def same_site(request: Request, x_app: Annotated[str | None, Header()] = None) -> None:
    """Another website cannot send this header, so it cannot press buttons for a signed in clinic."""
    if request.method not in ("GET", "HEAD") and x_app != "1":
        raise Problem("Please open this from the app", 403)


api.dependencies.append(Depends(same_site))


@dataclass
class Who:
    s: Db
    clinic: Clinic
    device: Device
    person: Person | None
    now: datetime
    home: Clinic | None = None           # the clinic this device belongs to, when somebody looks into another branch

    def __post_init__(self):
        self.home = self.home or self.clinic

    def need(self, *roles: str) -> Person:
        if self.person is None:
            raise Problem("Locked. Enter your PIN", 401, "locked")
        if self.person.role not in roles:
            raise Problem("This login cannot open this", 403)
        return self.person

    def log(self, what: str, note: str = "", about: int | None = None) -> None:
        service.log(self.s, self.clinic.id, what, self.now, self.person.id if self.person else None, about,
                    self.device.name, note)


def lock_after(clinic: Clinic, person: Person) -> int:
    own = service.doc_conf(person).lock_minutes if person.role == "doctor" else None
    return own or service.conf(clinic).screen.lock_minutes


TV_DOORS = {"/api/me", "/api/tv", "/api/live", "/api/clinic/logout"}      # all that a TV joined with a code may open


def practice_key(request: Request) -> str | None:
    """A practice tab sends its own key with every request (pictures and the live line in the address).
    The clinic's real sign in on the same computer is not touched."""
    return request.headers.get("x-practice") or request.query_params.get("practice")


def who(request: Request, clinic_key: Annotated[str | None, Cookie()] = None, x_quiet: Annotated[str | None, Header()] = None):
    trying = practice_key(request)
    clinic_key = trying or clinic_key
    if not clinic_key:
        raise Problem("Please sign in to your clinic", 401, "signin")
    with db.work() as s:
        d = s.scalar(select(Device).where(Device.key == security.key_hash(clinic_key)))
        clinic = s.get(Clinic, d.clinic_id) if d else None
        if trying and (clinic is None or clinic.kind != "practice"):
            raise Problem("The practice is over", 410, "practice")
        if d is None or clinic is None or not clinic.active:
            raise Problem("Please sign in to your clinic", 401, "signin")
        if d.only == "tv" and request.url.path not in TV_DOORS:
            raise Problem("This screen can only show the waiting room", 403)
        now = service.now_at(clinic)
        person = s.get(Person, d.person_id) if d.person_id else None
        if person and clinic.kind != "practice" and (not person.active or now - d.seen > timedelta(minutes=lock_after(clinic, person))):
            d.person_id = d.at_id = person = None
        home = clinic
        if d.at_id:                                   # an owner or a doctor looks into another branch
            from . import branches
            found = branches.seen_as(s, home, person, d.at_id) if person else None
            if found:
                clinic, person = found
            else:
                d.at_id = None
        if x_quiet != "1" or d.only == "tv":          # a screen refreshing by itself is not a person working
            d.seen = now
        yield Who(s, clinic, d, person, now, home)


# scope="function": the work is saved before the answer leaves, so the next request always sees it
Me = Annotated[Who, Depends(who, scope="function")]


def changed(w: Who) -> None:
    """After the work is saved, every screen of this clinic refreshes."""
    from sqlalchemy import event
    event.listen(w.s, "after_commit", lambda _: live.ring(w.clinic.id), once=True)


# ---------------------------------------------------------------- sign in
class ClinicLogin(BaseModel):
    username: Annotated[str, Field(max_length=60)]
    password: Annotated[str, Field(max_length=200)]
    device: Annotated[str, Field(max_length=80)] = ""
    keep: bool = True


@api.post("/clinic/login")
def clinic_login(body: ClinicLogin, request: Request, response: Response):
    guard.slow_down(request, 40, 600, "login")
    wrong = None
    with db.work() as s:
        clinic = s.scalar(select(Clinic).where(Clinic.username == body.username.strip().lower()))
        now = service.now_at(clinic) if clinic else None
        if clinic and clinic.locked_until and clinic.locked_until > now:
            wrong = Problem("Too many wrong tries. Please wait a few minutes", 429)
        elif not security.matches(body.password, clinic.password if clinic and clinic.active else None):
            if clinic:
                clinic.fails += 1
                clinic.locked_until = security.after_wrong(clinic.fails, now, 8)
                service.log(s, clinic.id, "clinic_wrong", now, device=body.device)
            wrong = Problem("The username or password is not right", 401)
        else:
            key, hashed = security.new_key()
            clinic.fails, clinic.locked_until = 0, None
            s.add(Device(key=hashed, clinic_id=clinic.id, name=body.device or "New device", seen=now, keep=body.keep))
            service.log(s, clinic.id, "clinic_in", now, device=body.device)
            response.set_cookie(COOKIE, key, httponly=True, samesite="lax", secure=config.SECURE_COOKIES,
                                max_age=180 * 86400 if body.keep else None, path="/")
    if wrong:                       # raised after the wrong try is saved
        guard.wrong_password("clinic")
        raise wrong
    return {"ok": True}


@api.post("/clinic/logout")
def clinic_logout(w: Me, response: Response):
    w.s.delete(w.device)
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


def card(p: Person, c: ClinicSettings) -> dict:
    return {"id": p.id, "role": p.role, "name": p.name, "names": c.names(p.names), "treats": p.treats, "room": p.room,
            "letter": p.letter, "initials": "".join(x[0] for x in p.name.replace("Dr.", "").replace(".", " ").split()[:2]).upper(),
            "has_pin": bool(p.pin)}


@api.get("/me")
def me(w: Me):
    tv, c = w.device.only == "tv", service.conf(w.clinic)
    people = [] if tv else w.s.scalars(select(Person).where(Person.clinic_id == w.clinic.id, Person.active).order_by(Person.id))
    return {"tv": tv, "clinic": {"name": w.clinic.name, "names": service.conf(w.clinic).names(w.clinic.names), "area": w.clinic.area},
            "people": [card(p, c) for p in people], "person": card(w.person, c) if w.person else None, "langs": c.langs,
            "prefs": own_prefs(w.person, c) if w.person else {"lang": "en", "text_size": 0},
            "features": c.features.model_dump(), "demo": service.is_demo(w.clinic), "testing": service.testing(w.clinic), "look": service.look(w.clinic), "kind": w.clinic.kind, "branch": branches.choices(w.s, w.home, w.s.get(Person, w.device.person_id) if w.person else None, w.clinic),
            "phone": None if tv else phone_card(w), "now": w.now.isoformat()}


def phone_card(w: Who) -> dict:
    from . import calls                 # calls.py uses this file too
    return calls.card(w.s, w.clinic, w.now)


def own_prefs(p: Person, c: ClinicSettings) -> dict:
    x = service.doc_conf(p) if p.role == "doctor" else StaffSettings.model_validate(p.settings or {})
    return {"lang": c.lang(x.lang), "text_size": x.text_size}


class StaffPrefs(BaseModel):
    text_size: Annotated[int, Field(ge=0, le=2)] | None = None
    lang: Literal["en", "ta", "te"] | None = None


@api.patch("/prefs")
def staff_prefs(body: StaffPrefs, w: Me):
    p = w.need("desk", "owner")
    p.settings = StaffSettings.model_validate((p.settings or {}) | body.model_dump(exclude_none=True)).model_dump(mode="json")
    return {"ok": True}


class PinIn(BaseModel):
    person: int
    pin: Annotated[str, Field(max_length=10)]


@api.post("/pin")
def pin(body: PinIn, w: Me):
    p = w.s.get(Person, body.person)
    if p is None or p.clinic_id != w.clinic.id or not p.active:
        raise Problem("Not found", 404)
    return try_secret(w, p, body.pin, p.pin, "Wrong PIN") or let_in(w, p)


def try_secret(w: Who, p: Person, given: str, stored: str | None, words: str) -> dict | None:
    """None when it is right. Wrong tries are counted, and after five the person has to wait."""
    if p.locked_until and p.locked_until > w.now:
        return {"ok": False, "text": "Too many wrong tries", "wait": int((p.locked_until - w.now).total_seconds() // 60) + 1}
    if not security.matches(given, stored):
        p.fails += 1
        p.locked_until = security.after_wrong(p.fails, w.now, 5)
        w.log("pin_wrong", about=p.id)
        return {"ok": False, "text": words, "left": max(0, 5 - p.fails)}
    p.fails, p.locked_until = 0, None
    return None


def let_in(w: Who, p: Person) -> dict:
    w.device.person_id = p.id
    w.device.seen = w.now
    w.person = p
    w.log("pin_in", about=p.id)
    return {"ok": True, "role": p.role}


class FirstPin(BaseModel):
    person: int
    code: Annotated[str, Field(max_length=10)]
    new: Annotated[str, Field(max_length=10)]


@api.post("/pin/first")
def pin_first(body: FirstPin, w: Me):
    """A new person types the one time code from the owner, and chooses an own PIN."""
    p = w.s.get(Person, body.person)
    if p is None or p.clinic_id != w.clinic.id or not p.active:
        raise Problem("Not found", 404)
    bad = security.pin_problem(body.new)
    if bad:
        raise Problem(bad)
    wrong = try_secret(w, p, body.code.strip(), p.start, "Wrong start code")
    if wrong:
        return wrong
    p.pin, p.start = security.hide(body.new), None
    branches.same_pin(w.s, p)
    w.log("pin_changed", about=p.id)
    return let_in(w, p)


@api.post("/lock")
def lock(w: Me):
    w.device.person_id = w.device.at_id = None
    return {"ok": True}


class NewPin(BaseModel):
    old: str
    new: str


@api.post("/pin/change")
def pin_change(body: NewPin, w: Me):
    p = w.need("doctor", "desk", "owner")
    if not security.matches(body.old, p.pin):
        raise Problem("The old PIN is not right")
    bad = security.pin_problem(body.new)
    if bad:
        raise Problem(bad)
    p.pin = security.hide(body.new)
    branches.same_pin(w.s, p)
    w.log("pin_changed", about=p.id)
    return {"ok": True}


# ---------------------------------------------------------------- front desk
def visit_row(w: Who, v: Visit, doctor: Person) -> dict:
    p = v.patient
    return {"id": v.id, "token": service.token(doctor, v.number), "doctor": doctor.id, "state": v.state, "lane": v.lane,
            "urgent": v.urgent, "soon_at": v.soon_at, "senior": service.is_senior(service.conf(w.clinic), p.age), "pno": service.pno(p), "area": p.area, "no_wa": p.no_wa, "name": p.name, "age": p.age, "sex": p.sex, "phone": p.phone, "lang": p.lang, "allergy": p.allergy,
            "source": v.source, "come_at": service.say_time(v.come_at), "come": v.come_at.isoformat(), "fee": v.fee, "paid_by": v.paid_by,
            "next_visit": v.next_visit.isoformat() if v.next_visit else None, "tablets": v.tablets, "code": v.code,
            "number": v.number, "calls": v.calls, "due": v.due, "misses": v.misses, "say": saying.in_english(p.name),
            "arrived_at": v.arrived_at.isoformat() if v.arrived_at else None, "called_at": v.called_at.isoformat() if v.called_at else None,
            "arrived": service.say_time(v.arrived_at) if v.arrived_at else None, "old_done": p.old_done, "consent": p.consent}


@api.get("/desk")
def desk(w: Me):
    w.need("desk")
    c, day = service.conf(w.clinic), w.now.date()
    out = {"now": w.now.isoformat(), "day": service.say_day(day), "features": c.features.model_dump(),
           "visit": c.visit.model_dump(), "late_rule": c.queue.late_rule, "late_after": c.queue.late_after,
           "senior": {"age": c.queue.senior_age, "after": c.queue.soon_after, "auto": c.queue.senior_auto, "wait": c.queue.senior_wait},
           "late_choices": c.queue.late_choices, "tv": c.tv.model_dump(), "doctors": [], "visits": [],
           "check": print_check(w, c), "jobs": print_jobs(w), "wait_list": waiting_rows(w, day), "paused": c.booking.paused, "callers": callers(w) if c.booking.calls else 0,
           "to_call": len(again.to_call(w.s, w.clinic, w.now))}
    pictures: dict[int, list[int]] = {}
    for vid, sid in w.s.execute(select(Slip.visit_id, Slip.id).where(Slip.clinic_id == w.clinic.id, Slip.day == day, Slip.kind == "slip").order_by(Slip.id)):
        pictures.setdefault(vid, []).append(sid)
    for d in service.doctors_of(w.s, w.clinic):
        x, running = service.session_now(w.clinic, d, w.now)
        away = service.on_leave(w.s, d, day)
        info = card(d, c) | {"session": None, "leave": away, "running": running, "sessions":
                          [{"id": y.id, "name": y.name} for y in sessions_on(day, c, service.doc_conf(d))]}
        if x and not away:
            todays = service.visits(w.s, d, day, x.id)
            ids = {v.id: i for i, v in enumerate(service.the_line(w.s, w.clinic, d, todays))}
            per = service.pace(w.clinic, d, todays)
            cur, line_row = service.inside(todays), service.counter_row(w.s, d, day, x.id)
            left = service.minutes_left(cur, per, line_row, w.now)
            for v in todays:
                row = visit_row(w, v, d) | {"slips": pictures.get(v.id, [])}
                if v.id in ids:
                    row["place"] = ids[v.id]
                    row["about"] = service.say_time(w.now + timedelta(minutes=left + ids[v.id] * per))
                if v.state == "counter":
                    row["fee_ask"] = service.fee_for(w.s, v)
                    row["out"] = service.say_time(v.out_at)
                    row["read"] = v.read
                if v.state == "inside":
                    row["inside_minutes"] = int((w.now - v.called_at).total_seconds() // 60)
                out["visits"].append(row)
            waits = [(v.called_at - v.arrived_at).total_seconds() / 60 for v in todays if v.called_at and v.arrived_at and v.called_at >= v.arrived_at]
            came: dict[str, dict[str, int]] = {}
            for v in todays:
                if v.arrived_at:
                    k = v.arrived_at.strftime("%H:") + ("00" if v.arrived_at.minute < 30 else "30")
                    came.setdefault(k, {}).setdefault(v.source, 0)
                    came[k][v.source] += 1
            info |= {"session": {"id": x.id, "name": x.name, "start": x.start, "end": x.end}, "pace": per,
                     "waits": waits, "came": came, "here": service.say_time(line_row.came_at) if line_row.came_at else None,
                     "back": service.back_words(line_row, w.now), "again": line_row.again, "late": line_row.late_minutes}
        out["doctors"].append(info)
    return out


def print_jobs(w: Who) -> list[dict]:
    from . import camera
    return camera.jobs_of(w)


def callers(w: Who) -> int:
    from . import calls
    return calls.waiting(w.s, w.clinic, w.now)


def print_check(w: Who, c: ClinicSettings) -> dict:
    """Before patients come, the desk prints one test slip and says if it was right."""
    start = datetime.combine(w.now.date(), datetime.min.time())
    last = w.s.scalar(select(Log).where(Log.clinic_id == w.clinic.id, Log.what.in_(("print_ok", "print_bad")), Log.at >= start)
                      .order_by(Log.id.desc()).limit(1))
    at = c.screen.check_time
    due = last is None and (at is None or w.now.strftime("%H:%M") >= at)
    return {"due": due, "ok": None if last is None else last.what == "print_ok"}


class Check(BaseModel):
    ok: bool


@api.post("/print-check")
def print_check_save(body: Check, w: Me):
    w.need("desk")
    w.log("print_ok" if body.ok else "print_bad")
    changed(w)
    return {"ok": True}


def waiting_rows(w: Who, day: date) -> list[dict]:
    rows = w.s.execute(select(Waiting, Patient, Person).join(Patient, Waiting.patient_id == Patient.id).join(Person, Waiting.doctor_id == Person.id)
                       .where(Waiting.clinic_id == w.clinic.id, Waiting.day == day, Waiting.given.is_(False)).order_by(Waiting.id))
    return [{"id": x.id, "name": p.name, "phone": p.phone, "doctor": d.id, "source": x.source} for x, p, d in rows]


class BookIn(BaseModel):
    doctor: int
    session: str
    name: Annotated[str, Field(min_length=1, max_length=80)]
    phone: Annotated[str, Field(max_length=20)] = ""
    age: Annotated[int, Field(ge=0, le=120)] | None = None
    sex: Literal["", "M", "F", "O"] = ""
    lang: Literal["en", "ta", "te"] = "en"
    here: bool = True
    reason: Annotated[str, Field(max_length=300)] = ""
    patient: int | None = None                          # the staff chose this person from the list, or scanned the old slip
    area: Annotated[str, Field(max_length=80)] = ""
    no_wa: bool = False


def patient_of(w: Who, pid: int) -> Patient:
    p = w.s.get(Patient, pid)
    if p is None or p.clinic_id != w.clinic.id or p.consent == "del":
        raise Problem("Not found", 404)
    return w.s.get_one(Patient, p.joined_id) if p.joined_id else p


def right_phone(text: str) -> str:
    phone = service.clean_phone(text)
    if phone and not 7 <= len(phone) <= 15:
        raise Problem("This phone number is not complete")
    return phone


@api.post("/walkin")
def walkin(body: BookIn, w: Me):
    """A person at the counter without a token."""
    w.need("desk")
    phone, name = right_phone(body.phone), " ".join(body.name.split())
    p = patient_of(w, body.patient) if body.patient else None
    if p:                                               # the same person: keep what is on file, add what is new
        p.name, p.age, p.sex = name or p.name, body.age if body.age is not None else p.age, body.sex or p.sex
        p.phone = phone or p.phone
    else:
        p = service.find_patient(w.s, w.clinic, name, phone, body.age, body.sex, body.lang, w.now)
    p.area, p.no_wa = " ".join(body.area.split()) or p.area, body.no_wa if phone else p.no_wa
    v, new = service.book(w.s, w.clinic, body.doctor, w.now.date(), body.session, "walkin", patient=p, reason=body.reason)
    if body.here and v.state == "booked":
        service.arrive(w.s, w.clinic, v)
    changed(w)
    return {"id": v.id, "new": new}


class Scan(BaseModel):
    code: Annotated[str, Field(max_length=200)]


@api.post("/scan")
def scan(body: Scan, w: Me):
    """The QR of a booking, or of an old printed slip."""
    w.need("desk")
    v = service.scanned(w.s, w.clinic, body.code, w.now)
    return {"id": v.id, "state": v.state, "token": service.token(w.s.get_one(Person, v.doctor_id), v.number)}


@api.post("/visit/{vid}/arrive")
def arrive(vid: int, w: Me):
    w.need("desk")
    service.arrive(w.s, w.clinic, service.visit_of(w.s, w.clinic, vid))
    changed(w)
    return {"ok": True}


@api.post("/visit/{vid}/arrive/undo")
def arrive_undo(vid: int, w: Me):
    w.need("desk")
    service.undo_arrive(service.visit_of(w.s, w.clinic, vid))
    changed(w)
    return {"ok": True}


@api.post("/visit/{vid}/cancel")
def cancel(vid: int, w: Me):
    w.need("desk")
    service.cancel(w.s, w.clinic, service.visit_of(w.s, w.clinic, vid))
    changed(w)
    return {"ok": True}


class Urgent(BaseModel):
    on: bool


@api.post("/visit/{vid}/urgent")
def urgent(vid: int, body: Urgent, w: Me):
    w.need("desk", "doctor")
    v = service.visit_of(w.s, w.clinic, vid)
    if w.person.role == "doctor" and v.doctor_id != w.person.id:
        raise Problem("This is another doctor's patient", 403)
    if v.state != "waiting":
        raise Problem("This patient is not waiting", 409)
    v.urgent = body.on
    w.log("urgent" if body.on else "urgent_off", note=f"visit {v.id}")
    changed(w)
    return {"ok": True}


@api.post("/visit/{vid}/soon")
def soon(vid: int, body: Urgent, w: Me):
    """Somebody who cannot sit long goes in after the next few people, or waits at the normal place again."""
    w.need("desk", "doctor")
    v = service.visit_of(w.s, w.clinic, vid)
    if w.person.role == "doctor" and v.doctor_id != w.person.id:
        raise Problem("This is another doctor's patient", 403)
    service.sooner(w.s, w.clinic, v, body.on)
    w.log("soon" if body.on else "soon_off", note=f"visit {v.id}")
    changed(w)
    d = w.s.get_one(Person, v.doctor_id)
    return {"before": service.the_line(w.s, w.clinic, d, service.visits(w.s, d, v.day, v.session)).index(v)}


@api.post("/visit/{vid}/back")
def back(vid: int, w: Me):
    w.need("desk")
    service.back_from_test(w.clinic, service.visit_of(w.s, w.clinic, vid))
    changed(w)
    return {"ok": True}


class Finish(BaseModel):
    fee: Annotated[int, Field(ge=0, le=100000)]
    paid_by: Literal["cash", "upi", "free"]
    next_days: Annotated[int, Field(ge=1, le=400)] | None = None
    next_visit: date | None = None
    tablets: Literal["given", "left", "none"] = "given"


@api.post("/visit/{vid}/finish")
def finish(vid: int, body: Finish, w: Me):
    w.need("desk")
    v = service.visit_of(w.s, w.clinic, vid)
    nxt = body.next_visit or (v.day + timedelta(days=body.next_days) if body.next_days else None)
    service.finish(w.s, w.clinic, v, body.fee, body.paid_by, nxt, body.tablets)
    changed(w)
    return {"ok": True}


@api.post("/visit/{vid}/finish/undo")
def finish_undo(vid: int, w: Me):
    w.need("desk")
    service.undo_finish(w.s, service.visit_of(w.s, w.clinic, vid))
    changed(w)
    return {"ok": True}


class PatientIn(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=80)] | None = None
    phone: Annotated[str, Field(max_length=20)] | None = None
    age: Annotated[int, Field(ge=0, le=120)] | None = None
    sex: Literal["", "M", "F", "O"] | None = None
    lang: Literal["en", "ta", "te"] | None = None
    allergy: Annotated[str, Field(max_length=200)] | None = None
    old_done: bool | None = None
    area: Annotated[str, Field(max_length=80)] | None = None
    no_wa: bool | None = None


@api.patch("/visit/{vid}/patient")
def patient_edit(vid: int, body: PatientIn, w: Me):
    w.need("desk")
    p = service.visit_of(w.s, w.clinic, vid).patient
    for k, val in body.model_dump(exclude_none=True).items():
        setattr(p, k, right_phone(val) if k == "phone" else " ".join(val.split()) if k in ("name", "allergy", "area") else val)
    changed(w)
    return {"ok": True}


@api.get("/patients")
def patients(w: Me, q: str = ""):
    """Search by name, phone or patient number. Counts only: the desk never gets old slips."""
    w.need("desk")
    rows, who = [], {d.id: d.name for d in w.s.scalars(select(Person).where(Person.clinic_id == w.clinic.id, Person.role == "doctor"))}
    for p in service.search(w.s, (Patient.clinic_id == w.clinic.id) & (Patient.consent != "del"), q):
        n, last = w.s.execute(select(func.count(), func.max(Visit.day)).where(Visit.patient_id == p.id,
                                                                              Visit.state == "done")).one()
        by = w.s.scalar(select(Visit.doctor_id).where(Visit.patient_id == p.id, Visit.state == "done").order_by(Visit.day.desc(), Visit.id.desc()).limit(1))
        rows.append({"id": p.id, "name": p.name, "age": p.age, "sex": p.sex, "phone": p.phone, "pno": service.pno(p), "area": p.area, "no_wa": p.no_wa, "doctor": who.get(by), "visits": n,
                     "last": service.say_day(last) if last else None, "old_done": p.old_done})
    total = w.s.scalar(select(func.count()).where(Patient.clinic_id == w.clinic.id, Patient.consent != "del", Patient.joined_id.is_(None)))
    return {"rows": rows, "total": total}


@api.post("/visit/{vid}/photo")
def photo(vid: int, w: Me, file: Annotated[UploadFile, File()], kind: Annotated[Literal["slip", "old", "report"], Form()] = "slip",
          day: Annotated[date | None, Form()] = None, boxes: Annotated[str, Form(max_length=90000)] = ""):
    """Today's written slip, or one page of the old papers. `boxes`: what the browser read in the next visit boxes."""
    w.need("desk")
    v = service.visit_of(w.s, w.clinic, vid)
    out = add_photo(w.s, w.clinic, v, file.file.read(config.MAX_UPLOAD_MB * 1024 * 1024 + 1), kind, day, w.now)
    again.keep_boxes(v, boxes)
    changed(w)
    return out


def add_photo(s: Db, clinic: Clinic, v: Visit, raw: bytes, kind: str, day: date | None, now: datetime) -> dict:
    """One photo into the patient's file. A forgotten slip can still be added later the same day."""
    if kind == "slip" and not (v.state in ("counter", "inside", "test") or (v.state == "done" and v.day == now.date())):
        raise Problem("The doctor has not finished with this patient", 409)
    if v.patient.consent == "no":
        raise Problem("This patient did not allow photos", 409, "consent")
    try:
        name, blurred = photos.save(raw, clinic.id)
    except ValueError as e:
        raise Problem(str(e)) from e
    page = 1 + (s.scalar(select(func.count()).where(Slip.visit_id == v.id, Slip.kind == kind)) or 0)
    x = Slip(clinic_id=clinic.id, doctor_id=v.doctor_id, patient_id=v.patient_id, visit_id=v.id, kind=kind,
             day=v.day if kind == "slip" else min(day or v.day, v.day), page=page, file=name, added=now, from_patient=False, star=False)
    s.add(x)
    s.flush()
    if kind == "slip" and page == 1 and v.state == "done" and service.conf(clinic).visit.patient_gets_slip:
        service.tell(s, clinic, v, "slip", now, media=name)
    return {"id": x.id, "page": page, "blurred": blurred}


class Consent(BaseModel):
    yes: bool


@api.post("/visit/{vid}/consent")
def consent(vid: int, body: Consent, w: Me):
    """The patient says if the clinic may keep photos of the slips. Asked once, can be changed."""
    w.need("desk")
    p = service.visit_of(w.s, w.clinic, vid).patient
    p.consent, p.consent_at = "yes" if body.yes else "no", w.now
    w.log("consent_yes" if body.yes else "consent_no", note=f"patient {p.id}")
    changed(w)
    return {"ok": True}


@api.get("/slip/{sid}.jpg")
def slip_file(sid: int, w: Me):
    p = w.need("doctor", "desk")
    x = w.s.get(Slip, sid)
    if x is None or (p.role == "desk" and x.clinic_id != w.clinic.id):
        raise Problem("Not found", 404)
    if p.role == "doctor":
        if x.doctor_id not in {t.id for t in branches.twins(w.s, p)}:       # the same doctor in another branch
            raise Problem("Not found", 404)
    else:
        v = w.s.get(Visit, x.visit_id) if x.visit_id else None
        if x.kind != "slip" or v is None or v.state != "counter" or v.day != w.now.date():
            raise Problem("Only the doctor can open old slips", 403)
    raw = photos.read(x.file)
    if raw is None:
        raise Problem("Not found", 404)
    return Response(raw, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


def qr_svg(code: str) -> str:
    return segno.make(code, error="m", micro=False).svg_inline(scale=1, border=0, omitsize=True)


@api.get("/visit/{vid}/print")
def print_slip(vid: int, w: Me):
    """What the printer needs: the clinic's own slip design, filled with this patient."""
    w.need("desk")
    return slip_data(w, service.visit_of(w.s, w.clinic, vid))


def slip_data(w: Who, v: Visit) -> dict:
    d = w.s.get_one(Person, v.doctor_id)
    design = service.doc_conf(d).slip or service.conf(w.clinic).slip
    return {"design": design.model_dump(), "mm": design.size, "qr": qr_svg(v.code), "token": service.token(d, v.number),
            "clinic": w.clinic.name, "names": service.conf(w.clinic).names(w.clinic.names), "area": w.clinic.area, "look": service.look(w.clinic),
            "doctor": ", ".join(x for x in (d.name, d.degree) if x), "reg": d.reg_no, "name": v.patient.name,
            "age": " / ".join(str(x) for x in (v.patient.age, v.patient.sex) if x not in (None, "")),
            "date": service.say_day(v.day), "pno": service.pno(v.patient), "boxes": service.conf(w.clinic).visit.boxes,
            "big": service.conf(w.clinic).queue.senior_big and service.is_senior(service.conf(w.clinic), v.patient.age)}


@api.get("/print-test")
def print_test(w: Me, doctor: int = 0):
    """A sample slip in the clinic's own design, for the printer check and the design page."""
    w.need("desk", "owner")
    docs = service.doctors_of(w.s, w.clinic)
    d = next((x for x in docs if x.id == doctor), docs[0] if docs else None)
    design = (service.doc_conf(d).slip if d else None) or service.conf(w.clinic).slip
    return {"design": design.model_dump(), "mm": design.size, "qr": qr_svg("VTEST23456789"), "token": f"{d.letter if d else 'A'}14",
            "clinic": w.clinic.name, "names": service.conf(w.clinic).names(w.clinic.names), "area": w.clinic.area, "look": service.look(w.clinic), "doctor": ", ".join(x for x in (d.name, d.degree) if x) if d else "Dr. Sample",
            "reg": d.reg_no if d else "", "name": "Sample Patient", "age": "34 / M", "date": service.say_day(w.now.date()), "pno": "P-1042", "boxes": service.conf(w.clinic).visit.boxes,
            "reference": (config.FILES / str(w.clinic.id) / f"reference-{doctor}.jpg").exists()}


@api.get("/desk/pack")
def desk_pack(w: Me):
    """Everything the counter needs to print today's slips when the internet stops."""
    w.need("desk")
    rows = w.s.scalars(select(Visit).where(Visit.clinic_id == w.clinic.id, Visit.day == w.now.date(), Visit.state.in_(("booked", "waiting"))))
    return {"day": w.now.date().isoformat(), "slips": {v.id: slip_data(w, v) for v in rows}, "spare": spare_tokens(w)}


def spare_tokens(w: Who) -> list[dict]:
    """For walk ins while there is no internet: high numbers, so they never meet a normal token."""
    out = []
    for d in service.doctors_of(w.s, w.clinic):
        x, _ = service.session_now(w.clinic, d, w.now)
        if x is None or service.on_leave(w.s, d, w.now.date()):
            continue
        used = w.s.scalar(select(func.max(Visit.number)).where(Visit.doctor_id == d.id, Visit.day == w.now.date(), Visit.session == x.id)) or 0
        design = service.doc_conf(d).slip or service.conf(w.clinic).slip
        first, tokens = max(service.SPARE, used) + 1, []
        for n in range(first, first + 15):
            code = security.code()
            tokens.append({"number": n, "code": code, "qr": qr_svg(code), "token": service.token(d, n)})
        out.append({"doctor": d.id, "session": x.id, "tokens": tokens,
                    "slip": {"design": design.model_dump(), "mm": design.size, "clinic": w.clinic.name, "names": service.conf(w.clinic).names(w.clinic.names),
                             "area": w.clinic.area, "look": service.look(w.clinic), "doctor": ", ".join(t for t in (d.name, d.degree) if t), "reg": d.reg_no, "date": service.say_day(w.now.date()), "pno": "", "boxes": service.conf(w.clinic).visit.boxes}})
    return out


class Late1(BaseModel):
    id: int
    at: datetime


class SpareWalkin(BaseModel):
    doctor: int
    session: Annotated[str, Field(max_length=12)]
    number: Annotated[int, Field(gt=service.SPARE, le=service.SPARE + 999)]
    code: Annotated[str, Field(pattern=r"^V[2-9A-HJ-NP-Z]{12}$")]
    name: Annotated[str, Field(min_length=1, max_length=80)]
    phone: Annotated[str, Field(max_length=20)] = ""
    age: Annotated[int, Field(ge=0, le=120)] | None = None
    sex: Literal["", "M", "F", "O"] = ""
    lang: Literal["en", "ta", "te"] = "en"
    at: datetime
    area: Annotated[str, Field(max_length=80)] = ""
    no_wa: bool = False


class Step(BaseModel):
    """Next or Not here, pressed at the counter without internet. The codes are the ones in the QR."""
    doctor: int
    out: Annotated[str, Field(max_length=24)] | None = None      # who left the room
    into: Annotated[str, Field(max_length=24)] | None = None     # who went in
    missing: bool = False                                        # the one who left was not there at all
    at: datetime


class Sync(BaseModel):
    arrived: Annotated[list[Late1], Field(max_length=300)] = []
    walkins: Annotated[list[SpareWalkin], Field(max_length=100)] = []
    steps: Annotated[list[Step], Field(max_length=300)] = []


@api.post("/desk/sync")
def desk_sync(body: Sync, w: Me):
    """The internet is back: everything that happened meanwhile is played again, in the order it really happened."""
    w.need("desk")
    done, changes, seen = 0, [], {d.id: d for d in service.doctors_of(w.s, w.clinic)}
    for x in sorted([*body.arrived, *body.walkins, *body.steps], key=lambda a: (a.at.replace(tzinfo=None), isinstance(a, Step))):
        at = x.at.replace(tzinfo=None)
        if isinstance(x, Late1):
            v = w.s.get(Visit, x.id)
            if v is None or v.clinic_id != w.clinic.id or v.state not in ("booked", "missed") or v.day != w.now.date():
                continue
            service.arrive(w.s, w.clinic, v)
            v.arrived_at = at if v.booked_at <= at <= w.now else w.now
            done += 1
        elif isinstance(x, SpareWalkin):
            v, new = service.spare_walkin(w.s, w.clinic, **x.model_dump())
            done += new
            if v.number != x.number:
                d = w.s.get_one(Person, v.doctor_id)
                changes.append({"name": v.patient.name, "old": service.token(d, x.number), "new": service.token(d, v.number)})
        elif x.doctor in seen and at.date() == w.now.date():
            ids = dict(w.s.execute(select(Visit.code, Visit.id).where(Visit.clinic_id == w.clinic.id, Visit.code.in_([x.out or "", x.into or ""]))).all())
            service.replay(w.s, w.clinic, seen[x.doctor], [(ids.get(x.out), ids.get(x.into), at, x.missing)])
        w.s.flush()
    changed(w)
    return {"done": done, "changes": changes}


@api.post("/visit/{vid}/papers")
def papers(vid: int, w: Me, files: Annotated[list[UploadFile], File()], first: Annotated[date | None, Form()] = None,
           last: Annotated[date | None, Form()] = None, finished: Annotated[bool, Form()] = True):
    """The whole bundle of old papers, once: many photos or one scanned PDF, oldest page first."""
    w.need("desk")
    v = service.visit_of(w.s, w.clinic, vid)
    if v.state not in service.OPEN:
        raise Problem("This patient has already gone home", 409)
    if v.patient.consent == "no":
        raise Problem("This patient did not allow photos", 409, "consent")
    if len(files) > 80:
        raise Problem("Please add up to 80 pages at a time")
    last = min(last or v.day - timedelta(days=1), v.day)
    first = min(first or last, last)
    old = w.s.scalar(select(func.count()).where(Slip.patient_id == v.patient_id, Slip.kind == "old")) or 0
    names, blurred = [], []
    try:
        for f in files:
            for raw in photos.pages(f.file.read(4 * config.MAX_UPLOAD_MB * 1024 * 1024 + 1)):
                name, soft = photos.save(raw, w.clinic.id)
                names.append(name)
                if soft:
                    blurred.append(len(names))
    except ValueError as e:
        raise Problem(f"Page {len(names) + 1}: {e}") from e
    span = (last - first).days
    for i, name in enumerate(names):    # dates between the first and the last paper are spread evenly
        day = first + timedelta(days=round(span * i / max(1, len(names) - 1)))
        w.s.add(Slip(clinic_id=w.clinic.id, doctor_id=v.doctor_id, patient_id=v.patient_id, visit_id=v.id, kind="old", day=day,
                     page=old + i + 1, file=name, added=w.now, from_patient=False, star=False))
    v.patient.old_done = finished
    changed(w)
    return {"pages": len(names), "blurred": blurred}


# ---------------------------------------------------------------- the check in stand
class DoorIn(BaseModel):
    code: Annotated[str, Field(max_length=200)] = ""
    token: Annotated[str, Field(max_length=8)] = ""
    last4: Annotated[str, Field(max_length=4)] = ""


@api.post("/door")
def door(body: DoorIn, w: Me):
    """The check in stand at the door, only when the clinic switched it on."""
    if not service.conf(w.clinic).features.door_checkin:
        raise Problem("The door check in is switched off", 409, "off")
    v = None
    if body.code:
        v = w.s.scalar(select(Visit).where(Visit.code == body.code.strip().rsplit("/", 1)[-1].upper(), Visit.clinic_id == w.clinic.id))
    elif body.token and len(body.last4) == 4:
        for x in w.s.scalars(select(Visit).where(Visit.clinic_id == w.clinic.id, Visit.day == w.now.date(), Visit.state == "booked")):
            if service.token(w.s.get_one(Person, x.doctor_id), x.number).upper() == body.token.strip().upper() and x.patient.phone.endswith(body.last4):
                v = x
    if v is None:
        raise Problem("We could not find this token. Please ask at the counter", 404)
    service.arrive(w.s, w.clinic, v)
    w.log("door", note=f"visit {v.id}")
    changed(w)
    d = w.s.get_one(Person, v.doctor_id)
    return {"token": service.token(d, v.number), "room": d.room, "before": service.where(w.s, w.clinic, v)["before"]}


# ---------------------------------------------------------------- the doctor
def slips_for(w: Who, doctor: Person, patient: Patient) -> list[dict]:
    """The old slips, newest first. Those from another branch where the same doctor sits are there too."""
    mine, them = branches.twins(w.s, doctor), branches.same_patient(w.s, doctor, patient)
    rows = w.s.scalars(select(Slip).where(Slip.patient_id.in_([p.id for p in them]), Slip.doctor_id.in_([d.id for d in mine]))
                       .order_by(Slip.day.desc(), Slip.added.desc(), Slip.page))
    other = {c: branches.place(w.s.get_one(Clinic, c)) for c in {d.clinic_id for d in mine} - {w.clinic.id}}
    return [{"id": x.id, "branch": other.get(x.clinic_id), "day": service.say_day(x.day), "kind": x.kind, "page": x.page, "star": x.star,
             "from_patient": x.from_patient, "today": x.day == w.now.date() and x.kind == "slip"} for x in rows]


@api.get("/doctor")
def doctor_page(w: Me):
    d = w.need("doctor")
    c, day = service.conf(w.clinic), w.now.date()
    own = service.doc_conf(d)
    x, running = service.session_now(w.clinic, d, w.now)
    out = {"now": w.now.isoformat(), "me": card(d, c), "text_size": own.text_size, "lang": c.lang(own.lang), "clicker": own.clicker,
           "late_choices": c.queue.late_choices, "session": None, "current": None, "next": [], "leave": service.on_leave(w.s, d, day),
           "can_bring_back": None, "late": 0, "body_map": c.features.body_map}
    if x is None:
        return out
    todays = service.visits(w.s, d, day, x.id)
    ahead = service.the_line(w.s, w.clinic, d, todays)
    cur = service.inside(todays)
    outs = [v for v in todays if v.out_at]
    last = max(outs, key=lambda v: (v.out_at, v.called_at)) if outs else None
    row = service.counter_row(w.s, d, day, x.id)
    out |= {"session": {"id": x.id, "name": x.name, "start": x.start, "end": x.end, "running": running},
            "late": row.late_minutes, "back": service.back_words(row, w.now),
            "seen": len([v for v in todays if v.state in ("counter", "done", "test")]),
            "booked": len([v for v in todays if v.state in service.ALIVE]), "waiting": len(ahead),
            "away": len([v for v in todays if v.state == "booked"]),
            "tests": len([v for v in todays if v.state == "test"]),
            "can_bring_back": service.token(d, last.number) if last and last.state == "counter" else None,
            "next": [{"id": v.id, "token": service.token(d, v.number), "name": v.patient.name, "lane": v.lane, "urgent": v.urgent, "soon": v.soon_at is not None,
                      "arrived": service.say_time(v.arrived_at)} for v in ahead[:3]]}
    if cur:
        out["current"] = patient_view(w, d, cur) | {"since": cur.called_at.isoformat()}
    return out


def patient_view(w: Who, d: Person, v: Visit) -> dict:
    from .records import photo_missing
    p = v.patient
    return {"id": v.id, "token": service.token(d, v.number), "name": p.name, "age": p.age, "sex": p.sex, "allergy": p.allergy, "reason": v.reason,
            "marks": v.marks, "slips": slips_for(w, d, p), "missing": photo_missing(w, d, p)}


@api.get("/doctor/pack")
def doctor_pack(w: Me):
    """The people who wait now, with their slips, so the doctor can go on when the internet stops."""
    d = w.need("doctor")
    x, _ = service.session_now(w.clinic, d, w.now)
    if x is None:
        return {"line": []}
    ahead = service.the_line(w.s, w.clinic, d, service.visits(w.s, d, w.now.date(), x.id))
    return {"line": [patient_view(w, d, v) | {"lane": v.lane, "urgent": v.urgent, "soon": v.soon_at is not None, "arrived": service.say_time(v.arrived_at)} for v in ahead[:12]]}


class OfflineNext(BaseModel):
    out: int | None = None               # who left the room
    into: int | None = None              # who went in
    at: datetime


class DoctorSync(BaseModel):
    steps: Annotated[list[OfflineNext], Field(max_length=100)]


@api.post("/doctor/sync")
def doctor_sync(body: DoctorSync, w: Me):
    """The internet is back: every Next that the doctor pressed meanwhile, in order, at its real time."""
    d = w.need("doctor")
    done = service.replay(w.s, w.clinic, d, [(x.out, x.into, x.at.replace(tzinfo=None), False) for x in body.steps])
    changed(w)
    return {"done": done}


class Next(BaseModel):
    expect: int | None = None


@api.post("/doctor/next")
def doctor_next(body: Next, w: Me):
    d = w.need("doctor")
    v = service.call_next(w.s, w.clinic, d, body.expect)
    changed(w)
    return {"token": service.token(d, v.number) if v else None}


@api.post("/doctor/bring-back")
def doctor_back(w: Me):
    d = w.need("doctor")
    v = service.bring_back(w.s, w.clinic, d)
    changed(w)
    return {"token": service.token(d, v.number)}


@api.post("/doctor/test/{vid}")
def doctor_test(vid: int, w: Me):
    d = w.need("doctor")
    service.send_for_test(w.s, w.clinic, d, service.visit_of(w.s, w.clinic, vid))
    changed(w)
    return {"ok": True}


class Star(BaseModel):
    on: bool


@api.post("/doctor/star/{sid}")
def star(sid: int, body: Star, w: Me):
    """One star for each patient. The starred slip opens first."""
    d = w.need("doctor")
    x = w.s.get(Slip, sid)
    mine = [t.id for t in branches.twins(w.s, d)]
    if x is None or x.doctor_id not in mine:
        raise Problem("Not found", 404)
    them = branches.same_patient(w.s, d, w.s.get_one(Patient, x.patient_id))
    for y in w.s.scalars(select(Slip).where(Slip.patient_id.in_([p.id for p in them]), Slip.doctor_id.in_(mine), Slip.star)):
        y.star = False
    x.star = body.on
    changed(w)
    return {"ok": True}


class Late(BaseModel):
    minutes: Annotated[int, Field(ge=0, le=240)]


@api.post("/doctor/late")
def late(body: Late, w: Me):
    told = service.running_late(w.s, w.clinic, w.need("doctor"), body.minutes)
    changed(w)
    return {"told": told}


class LeaveIn(BaseModel):
    day: date
    confirm: bool = False


@api.post("/doctor/leave")
def leave(body: LeaveIn, w: Me):
    d = w.need("doctor")
    n = service.leave(w.s, w.clinic, d, body.day, body.confirm)
    if body.confirm:
        w.log("leave", note=body.day.isoformat())
        changed(w)
    return {"patients": n, "done": body.confirm}


class DoctorPrefs(BaseModel):
    text_size: Annotated[int, Field(ge=0, le=2)] | None = None
    lang: Literal["en", "ta", "te"] | None = None
    lock_minutes: Annotated[int, Field(ge=1, le=120)] | None = None
    clicker: bool | None = None


@api.get("/doctor/prefs")
def prefs(w: Me):
    d = w.need("doctor")
    logs = w.s.scalars(select(Log).where(Log.about_id == d.id, Log.what.in_(("pin_in", "pin_wrong")))
                       .order_by(Log.id.desc()).limit(12))
    return {"prefs": service.doc_conf(d).model_dump(include={"text_size", "clicker"}) | {"lang": service.conf(w.clinic).lang(service.doc_conf(d).lang), "langs": service.conf(w.clinic).langs, "lock_minutes": lock_after(w.clinic, d)},
            "opened": [{"at": f"{service.say_day(x.at.date())}, {service.say_time(x.at)}", "device": x.device,
                        "ok": x.what == "pin_in"} for x in logs]}


@api.patch("/doctor/prefs")
def prefs_save(body: DoctorPrefs, w: Me):
    d = w.need("doctor")
    d.settings = DoctorSettings.model_validate((d.settings or {}) | body.model_dump(exclude_none=True)).model_dump(mode="json")
    changed(w)
    return {"ok": True}


# ---------------------------------------------------------------- the clinic's own settings
def moved_visits(w: Who, new: ClinicSettings) -> int:
    """Booked patients whose session would disappear with these settings."""
    n = 0
    for v in w.s.scalars(select(Visit).where(Visit.clinic_id == w.clinic.id, Visit.day >= w.now.date(), Visit.state == "booked")):
        d = w.s.get_one(Person, v.doctor_id)
        if v.session not in {x.id for x in sessions_on(v.day, new, service.doc_conf(d))}:
            n += 1
    return n


@api.get("/settings")
def settings_get(w: Me):
    w.need("owner", "desk")
    return service.conf(w.clinic).model_dump(mode="json")


class SettingsIn(BaseModel):
    settings: dict
    confirm: bool = False


@api.put("/settings")
def settings_put(body: SettingsIn, w: Me):
    w.need("owner")
    try:
        new = ClinicSettings.model_validate(body.settings)
    except ValidationError as e:
        first = e.errors()[0]
        raise Problem(first["msg"].removeprefix("Value error, "), 422, ".".join(str(x) for x in first["loc"])) from e
    n = moved_visits(w, new)
    if n and not body.confirm:
        return {"saved": False, "patients": n}
    w.clinic.settings = new.model_dump(mode="json")
    w.log("settings")
    changed(w)
    return {"saved": True, "patients": n}


# ---------------------------------------------------------------- live
@api.get("/live")
async def live_updates(request: Request, clinic_key: Annotated[str | None, Cookie()] = None):
    import asyncio

    def clinic_id() -> int:
        with db.work() as s:
            d = s.scalar(select(Device).where(Device.key == security.key_hash(practice_key(request) or clinic_key or "")))
            if d is None:
                raise Problem("Please sign in to your clinic", 401, "signin")
            return d.at_id or d.clinic_id
    cid = await asyncio.to_thread(clinic_id)
    live.loop = asyncio.get_running_loop()
    q = live.join(cid)

    async def stream():
        try:
            yield "retry: 2000\n\n"
            while not await request.is_disconnected():
                try:
                    yield f"data: {await asyncio.wait_for(q.get(), 15)}\n\n"
                except TimeoutError:
                    yield ": still here\n\n"
        finally:
            live.leave(cid, q)
    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
