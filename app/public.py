"""Pages for patients: online booking from the poster, and the live queue link. No login, so nothing private."""
from __future__ import annotations

import secrets
from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session as Db

from . import config, db, guard, live, photos, security, service
from .api import qr_svg, same_site
from .guard import slow_down
from .models import Clinic, Code, Feedback, Message, Person, Visit
from .service import Problem
from .settings import sessions_on

open_api = APIRouter(prefix="/api/open", dependencies=[Depends(same_site)])
FEEDBACK_DAYS = 14
CODES_AN_HOUR = 200


def clinic_by(s: Db, code: str) -> Clinic:
    c = s.scalar(select(Clinic).where(Clinic.code == code.upper(), Clinic.active))
    if c is None:
        raise Problem("This clinic was not found", 404)
    return c


def ring_later(s: Db, clinic_id: int) -> None:
    from sqlalchemy import event
    event.listen(s, "after_commit", lambda _: live.ring(clinic_id), once=True)


# ---------------------------------------------------------------- booking from the poster
@open_api.get("/clinic/{code}")
def clinic_page(code: str, c: str = ""):
    link = c
    with db.work() as s:
        clinic = clinic_by(s, code)
        c, now = service.conf(clinic), service.now_at(clinic)
        caller = pass_of(s, clinic, link, now) if link else None
        out = {"name": clinic.name, "names": c.names(clinic.names), "langs": c.langs, "area": clinic.area, "look": service.look(clinic), "now": now.isoformat(), "doctors": [],
               "branches": [{"code": b.code, "name": b.name, "area": b.area, "here": b.id == clinic.id} for b in (s.get_one(Clinic, i) for i in caller.data.get("branches", [])) if b.active] if caller else [],
               "on": (c.booking.calls if caller else c.booking.online) and not c.booking.paused, "caller": caller.phone if caller else None, "show_count": c.booking.show_count, "confirm": c.booking.confirm_online}
        for d in service.doctors_of(s, clinic):
            rows = []
            for n in range(c.booking.open_days_before + 8):
                day = now.date() + timedelta(days=n)
                if service.on_leave(s, d, day):
                    continue
                for x in sessions_on(day, c, service.doc_conf(d)):
                    p = service.places(s, clinic, d, day, x)
                    if now >= p["closes"] or len(rows) >= 4:
                        continue
                    free = p["most"] - c.booking.keep_walkin - p["booked"]
                    if c.booking.online_most is not None and not caller:
                        used = s.scalar(select(func.count()).where(Visit.doctor_id == d.id, Visit.day == day, Visit.session == x.id,
                                                                   Visit.source == "online", Visit.state.in_(service.ALIVE))) or 0
                        free = min(free, c.booking.online_most - used)
                    state = "early" if now < p["opens"] else "full" if free <= 0 else "open"
                    rows.append({"day": day.isoformat(), "date": service.say_day(day), "today": n == 0, "session": x.id, "name": x.name,
                                 "start": x.start, "end": x.end, "state": state, "opens": p["opens"].isoformat(),
                                 "booked": p["booked"] if c.booking.show_count else None, "most": p["most"] if c.booking.show_count else None,
                                 "come": service.say_time(p["come_at"])})
            out["doctors"].append({"id": d.id, "name": d.name, "names": c.names(d.names), "treats": d.treats, "sessions": rows})
        return out


def pass_of(s: Db, clinic: Clinic, key: str, now: datetime) -> Code | None:
    """The link that went to a caller. The phone company told us the number, so no code is needed. For one day and one family."""
    row = s.get(Code, key[:64])
    return row if row and row.kind == "call" and (row.data.get("clinic") == clinic.id or clinic.id in row.data.get("branches", [])) and row.ends > now and row.tries < 8 else None


class Ask(BaseModel):
    link: Annotated[str, Field(max_length=64)] = ""
    doctor: int
    day: date
    session: Annotated[str, Field(max_length=12)]
    name: Annotated[str, Field(min_length=2, max_length=80)]
    phone: Annotated[str, Field(min_length=7, max_length=20)]
    age: Annotated[int, Field(ge=0, le=120)]
    sex: Literal["", "M", "F", "O"] = ""
    lang: Literal["en", "ta", "te"] = "en"
    wait: bool = False


CODE_TEXT = {"en": "{code} is your code for {clinic}. Do not share it.", "ta": "{clinic}: உங்கள் குறியீடு {code}. யாரிடமும் பகிர வேண்டாம்.",
             "te": "{clinic}: మీ కోడ్ {code}. ఎవరికీ చెప్పకండి."}


def send_code(s: Db, clinic: Clinic, kind: str, phone: str, lang: str, data: dict, now: datetime) -> dict:
    """A six number code goes to the phone. The browser only gets a random key."""
    s.execute(delete(Code).where(Code.ends < now - timedelta(hours=1)))
    recent = s.scalar(select(func.count()).where(Code.phone == phone, Code.kind == kind, Code.ends > now + timedelta(minutes=5)))
    if recent and recent >= 3:
        raise Problem("We already sent codes to this phone. Please wait 5 minutes", 429)
    if guard.full(f"code:{clinic.id}", CODES_AN_HOUR, 3600):      # each code costs money and rings a real phone
        guard.alarm(f"code:{clinic.id}", f"{clinic.name}: {CODES_AN_HOUR} booking codes in one hour. New ones wait. WhatsApp booking goes on.")
        raise Problem("Too many people ask for a code now. Please try again in some minutes, or call the clinic", 429)
    number, key = f"{secrets.randbelow(900000) + 100000}", secrets.token_urlsafe(24)
    s.add(Code(key=key, kind=kind, phone=phone, hidden=security.hide(number), data=data, tries=0, ends=now + timedelta(minutes=10)))
    s.add(Message(clinic_id=clinic.id, phone=phone, kind="code", text=CODE_TEXT[lang].replace("{code}", number).replace("{clinic}", clinic.name),
                  state="test" if service.testing(clinic) else "waiting", at=now))
    return {"key": key, "demo_code": number if service.is_demo(clinic) else None}


def check_code(s: Db, kind: str, key: str, number: str, now: datetime) -> Code | None:
    """The row when the code is right. None when it is wrong, and the wrong try stays counted."""
    row = s.get(Code, key)
    if row is None or row.kind != kind or row.ends < now or row.tries >= 5:
        raise Problem("This code is too old. Please ask for a new one", 410, "gone")
    if not security.matches(number.strip(), row.hidden):
        row.tries += 1
        return None
    return row


def ticket(s: Db, clinic: Clinic, d: dict, source: str = "online") -> dict:
    if d.get("wait"):
        n = service.join_waiting(s, clinic, d["doctor"], date.fromisoformat(d["day"]), d["session"], source, name=d["name"], phone=d["phone"],
                                 age=d["age"], sex=d["sex"], lang=d["lang"])
        ring_later(s, clinic.id)
        return {"waiting": n}
    v, new = service.book(s, clinic, d["doctor"], date.fromisoformat(d["day"]), d["session"], source, name=d["name"], phone=d["phone"],
                          age=d["age"], sex=d["sex"], lang=d["lang"])
    ring_later(s, clinic.id)
    return {"code": v.code, "new": new}


@open_api.post("/clinic/{code}/ask")
def ask(code: str, body: Ask, request: Request):
    slow_down(request, 40, 600, "ask")
    with db.work() as s:
        clinic = clinic_by(s, code)
        c, now = service.conf(clinic), service.now_at(clinic)
        caller = pass_of(s, clinic, body.link, now) if body.link else None
        if caller:
            caller.tries += 1
            return ticket(s, clinic, body.model_dump(mode="json") | {"phone": caller.phone, "lang": c.lang(body.lang)}, "call")
        if not c.booking.online or c.booking.paused:
            raise Problem("Online booking is closed now. Please ask the clinic", 409, "off")
        data = body.model_dump(mode="json") | {"phone": service.clean_phone(body.phone), "lang": c.lang(body.lang)}
        if not 7 <= len(data["phone"]) <= 15:
            raise Problem("This phone number is not complete")
        if c.booking.confirm_online:
            return send_code(s, clinic, "book", data["phone"], data["lang"], data, now)
        return ticket(s, clinic, data)


class Confirm(BaseModel):
    key: Annotated[str, Field(max_length=64)]
    number: Annotated[str, Field(max_length=10)]


@open_api.post("/clinic/{code}/confirm")
def confirm(code: str, body: Confirm, request: Request):
    slow_down(request, 80, 600, "confirm")
    with db.work() as s:
        clinic = clinic_by(s, code)
        row = check_code(s, "book", body.key, body.number, service.now_at(clinic))
        if row is not None:
            out = ticket(s, clinic, row.data)
            s.delete(row)
            return out
    raise Problem("This code is not right", 400, "wrong")


# ---------------------------------------------------------------- the patient's own link
def visit_by(s: Db, code: str) -> tuple[Visit, Clinic]:
    v = s.scalar(select(Visit).where(Visit.code == code.upper()))
    clinic = s.get(Clinic, v.clinic_id) if v else None
    if v is None or clinic is None or not clinic.active:
        raise Problem("This token was not found", 404)
    return v, clinic


def said(s: Db, clinic: Clinic, v: Visit, now: datetime) -> dict | None:
    """None: do not ask now. Else what this patient said, with 0 stars when nothing yet."""
    if not service.conf(clinic).features.feedback or v.state not in ("counter", "done") or now.date() > v.day + timedelta(days=FEEDBACK_DAYS):
        return None
    f = s.scalar(select(Feedback).where(Feedback.visit_id == v.id))
    return {"stars": f.stars if f else 0}


class FeedbackIn(BaseModel):
    stars: Annotated[int, Field(ge=1, le=5)]
    text: Annotated[str, Field(max_length=500)] = ""
    call: bool = False


@open_api.post("/visit/{code}/feedback")
def visit_feedback(code: str, body: FeedbackIn, request: Request):
    """Goes to the clinic owner only. The name is shown only when the patient allows a call."""
    slow_down(request, 60, 600, "feedback")
    with db.work() as s:
        v, clinic = visit_by(s, code)
        now = service.now_at(clinic)
        if said(s, clinic, v, now) is None:
            raise Problem("This can no longer be changed", 409)
        f = s.scalar(select(Feedback).where(Feedback.visit_id == v.id))
        if f is None:
            f = Feedback(clinic_id=clinic.id, doctor_id=v.doctor_id, visit_id=v.id, stars=body.stars, at=now)
            s.add(f)
        f.stars, f.text, f.call, f.seen, f.at = body.stars, " ".join(body.text.split()), body.call, False, now
        ring_later(s, clinic.id)
    return {"ok": True}


@open_api.get("/logo/{code}.png")
def logo(code: str):
    with db.work() as s:
        c = clinic_by(s, code)
        raw = photos.read(photos.logo_name(c.id)) if c.logo else None
    if raw is None:
        raise Problem("This clinic has no logo", 404)
    return Response(raw, media_type="image/png", headers={"Cache-Control": "public, max-age=31536000, immutable"})


@open_api.get("/visit/{code}")
def visit_page(code: str):
    with db.work() as s:
        v, clinic = visit_by(s, code)
        now, c, d = service.now_at(clinic), service.conf(clinic), s.get_one(Person, v.doctor_id)
        if now.date() > v.day + timedelta(days=30):
            raise Problem("This link is too old", 410)
        x = service.where(s, clinic, v)
        early = v.state == "booked"
        return x | {"clinic": clinic.name, "names": c.names(clinic.names), "langs": c.langs, "area": clinic.area, "look": service.look(clinic), "phone": clinic.phone, "doctor": d.name,
                    "doctor_names": c.names(d.names), "room": d.room, "name": v.patient.name, "lang": c.lang(v.patient.lang), "day": service.say_day(v.day),
                    "today": v.day == now.date(), "over": v.day < now.date(), "come": service.say_time(v.come_at), "qr": qr_svg(v.code) if early else None,
                    "form": c.features.first_form and v.state in ("booked", "waiting"), "body_map": c.features.body_map and v.state in ("booked", "waiting"),
                    "feedback": said(s, clinic, v, now), "form_done": v.form_done, "next_visit": service.say_day(v.next_visit) if v.next_visit and v.state == "done" else None}


class Mark(BaseModel):
    side: Literal["F", "B"]
    x: Annotated[float, Field(ge=0, le=100)]
    y: Annotated[float, Field(ge=0, le=100)]


class PatientForm(BaseModel):
    consent: Literal[True]
    reason: Annotated[str, Field(max_length=300)] = ""
    allergy: Annotated[str, Field(max_length=200)] = ""
    marks: Annotated[list[Mark], Field(max_length=8)] = []


@open_api.post("/visit/{code}/form")
def visit_form(code: str, body: PatientForm, request: Request):
    slow_down(request, 60, 600, "form")
    with db.work() as s:
        v, clinic = visit_by(s, code)
        c = service.conf(clinic)
        if v.state not in ("booked", "waiting") or not (c.features.first_form or c.features.body_map):
            raise Problem("This can no longer be changed", 409)
        v.reason = " ".join(body.reason.split()) or v.reason
        if c.features.body_map:
            v.marks = [m.model_dump() for m in body.marks]
        if body.allergy.strip():        # a patient can add an allergy, but never remove one from the file
            new = " ".join(body.allergy.split())
            old = v.patient.allergy
            if new.casefold() not in old.casefold():
                v.patient.allergy = f"{old}, {new}".strip(", ")[:200]
        v.form_done = True
        v.patient.consent, v.patient.consent_at = "yes", service.now_at(clinic)
        ring_later(s, clinic.id)
    return {"ok": True}


@open_api.post("/visit/{code}/cancel")
def visit_cancel(code: str, request: Request):
    slow_down(request, 20, 600, "cancel")
    with db.work() as s:
        v, clinic = visit_by(s, code)
        if v.state != "booked":
            raise Problem("This token can no longer be cancelled", 409)
        service.cancel(s, clinic, v)
        ring_later(s, clinic.id)
    return {"ok": True}


