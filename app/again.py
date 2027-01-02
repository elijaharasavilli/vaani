"""The next visit: the boxes on the slip, the message some days before, the answer, and who has to be called.

No message ever says an illness or a tablet. Everybody who answers 1 gets the token at once.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session as Db

from . import messages, service
from .models import Clinic, Patient, Person, Visit
from .service import Problem, conf, doc_conf
from .settings import minutes, sessions_on

# visit.answer: "" nothing sent yet, asked / asked2 the message went out once or twice, call the counter has to call, late "do you want a new date?" went out,
# latecall did not come and has no WhatsApp, booked, no, called,
# nophone: nobody can be told. The date is on the slip, and the doctor sees who did not come
ASKED, CLOSED = ("asked", "asked2", "late"), ("booked", "no", "called")


# ---------------------------------------------------------------- days
def open_on(s: Db, clinic: Clinic, doctor: Person, day: date) -> list:
    """The sessions of this doctor on that day which are not over. None on a holiday or on leave."""
    now = service.now_at(clinic)
    if day < now.date() or service.on_leave(s, doctor, day):
        return []
    return [x for x in sessions_on(day, conf(clinic), doc_conf(doctor)) if day > now.date() or now.hour * 60 + now.minute < minutes(x.end)]


def next_open(s: Db, clinic: Clinic, doctor: Person, day: date, look: int = 45) -> date | None:
    return next((d for d in (day + timedelta(days=n) for n in range(look)) if open_on(s, clinic, doctor, d)), None)


def said(day: date) -> str:
    return f"{day.strftime('%a')} {day.day} {day.strftime('%b')}"


def expected(s: Db, clinic: Clinic, doctor: Person, day: date) -> int:
    """Everybody who should come on that day: tokens, and next visits without a token yet."""
    has = set(s.scalars(select(Visit.patient_id).where(Visit.doctor_id == doctor.id, Visit.day == day, Visit.state.in_(service.OPEN))))
    has |= set(s.scalars(select(Visit.patient_id).where(Visit.doctor_id == doctor.id, Visit.next_visit == day, Visit.state == "done", Visit.answer.not_in(CLOSED))))
    return len(has)


def suggest_for(s: Db, clinic: Clinic, v: Visit, days: int | None, on: date | None) -> dict:
    want = on or v.day + timedelta(days=days or 1)
    if want <= v.day:
        raise Problem("The next visit must be after today")
    d = s.get_one(Person, v.doctor_id)
    day = next_open(s, clinic, d, want) or want
    n = expected(s, clinic, d, day)
    return {"want": said(want), "day": day.isoformat(), "said": said(day), "moved": day != want, "days": (day - v.day).days, "count": n,
            "full": n >= (doc_conf(d).most or conf(clinic).booking.most) * 2 // 3}


# ---------------------------------------------------------------- what the camera read
class Boxes(BaseModel):
    kind: Literal["tick", "number", "empty", "unclear"]
    days: Annotated[int, Field(ge=1, le=365)] | None = None
    crop: Annotated[str, Field(max_length=80000, pattern=r"^data:image/jpeg;base64,[A-Za-z0-9+/=]+$")] = ""


def keep_boxes(v: Visit, text: str) -> None:
    """A guess of the browser. A person always says yes to it, so nothing else happens here."""
    if not text:
        return
    try:
        x = Boxes.model_validate_json(text)
    except ValidationError:
        return                          # the photo is saved, only the guess is lost
    if x.kind in ("tick", "number") and x.days is None:
        x.kind = "unclear"
    if v.read and v.read["kind"] != "empty" and x.kind == "empty":
        return                          # a second page without a tick
    v.read = x.model_dump()


# ---------------------------------------------------------------- messages
def ask(s: Db, clinic: Clinic, v: Visit, kind: str, now: datetime) -> None:
    lang = conf(clinic).lang(v.patient.lang)
    service.tell(s, clinic, v, kind, now, date=service.say_day(v.next_visit), more=messages.CHOICES[kind][lang] if conf(clinic).booking.whatsapp else "")


def has_token(s: Db, v: Visit, since: date) -> bool:
    return s.scalar(select(Visit.id).where(Visit.patient_id == v.patient_id, Visit.doctor_id == v.doctor_id, Visit.day >= since, Visit.id != v.id,
                                           Visit.state != "cancelled").limit(1)) is not None


def newest(s: Db, v: Visit) -> bool:
    """Only the last visit counts. Somebody who came again meanwhile has a newer date, or none."""
    return s.scalar(select(Visit.id).where(Visit.patient_id == v.patient_id, Visit.doctor_id == v.doctor_id, Visit.state == "done", Visit.day > v.day).limit(1)) is None


def waiting(clinic: Clinic) -> tuple:
    return Visit.clinic_id == clinic.id, Visit.state == "done", Visit.next_visit.is_not(None)


def some_days_before(s: Db, clinic: Clinic, now: datetime, days: int) -> int:
    today, n = now.date(), 0
    for v in s.scalars(select(Visit).where(*waiting(clinic), Visit.reminded.is_(False), Visit.next_visit >= today, Visit.next_visit <= today + timedelta(days=days))):
        v.reminded = True
        if has_token(s, v, max(today, v.day + timedelta(days=1))):     # somebody who already has a token needs no reminder
            v.answer = "booked"
        elif service.reached(v.patient):
            ask(s, clinic, v, "reminder", now)
            v.answer = "asked2" if v.next_visit <= today + timedelta(days=1) else "asked"
            n += 1
        else:
            v.answer = "call" if v.patient.phone else "nophone"
    return n


def the_day_before(s: Db, clinic: Clinic, now: datetime) -> int:
    today, n = now.date(), 0
    for v in s.scalars(select(Visit).where(*waiting(clinic), Visit.answer == "asked", Visit.next_visit == today + timedelta(days=1))):
        v.answer = "asked2"
        if has_token(s, v, today):
            v.answer = "booked"
        else:
            ask(s, clinic, v, "reminder", now)
            n += 1
    return n


def after_missing(s: Db, clinic: Clinic, now: datetime) -> int:
    today, n = now.date(), 0
    for v in s.scalars(select(Visit).where(*waiting(clinic), Visit.answer.in_(("asked", "asked2", "call")), Visit.next_visit <= today - timedelta(days=2),
                                           Visit.next_visit >= today - timedelta(days=9))):
        if has_token(s, v, v.day + timedelta(days=1)):
            v.answer = "booked"
        elif service.reached(v.patient):
            ask(s, clinic, v, "new_date", now)
            v.answer = "late"
            n += 1
        else:
            v.answer = "latecall"
    return n


def reminders(s: Db, clinic: Clinic, now: datetime) -> int:
    """From the clinic's reminder time on: the message some days before, once more on the day before, and one after somebody did not come."""
    c = conf(clinic).visit
    if now.strftime("%H:%M") < c.reminder_time:
        return 0
    n = some_days_before(s, clinic, now, c.reminder_days)
    if c.remind_again:
        n += the_day_before(s, clinic, now)
    if c.ask_missed:
        n += after_missing(s, clinic, now)
    return n


def asked(s: Db, clinic: Clinic, people: list[int], now: datetime) -> list[Visit]:
    """The questions that wait for an answer of this phone."""
    rows = s.scalars(select(Visit).where(Visit.clinic_id == clinic.id, Visit.patient_id.in_(people), Visit.answer.in_(ASKED), Visit.state == "done",
                                         Visit.next_visit >= now.date() - timedelta(days=12)).order_by(Visit.next_visit, Visit.id))
    return [v for v in rows if v.answer == "late" or v.next_visit >= now.date()]


def give(s: Db, clinic: Clinic, v: Visit, day: date | None, source: str) -> tuple[Visit, bool]:
    """The token of the next visit, in the same kind of session as last time, evening again."""
    d = s.get_one(Person, v.doctor_id)
    day = next_open(s, clinic, d, day or max(v.next_visit, service.now_at(clinic).date()))
    if day is None:
        raise Problem("No open day was found", 409, "closed")
    rows = open_on(s, clinic, d, day)
    x = next((y for y in rows if y.id == v.session), rows[0])
    out = service.book(s, clinic, d.id, day, x.id, source, patient=v.patient, early=True)
    v.answer = "booked"
    return out


# ---------------------------------------------------------------- the counter calls those without WhatsApp
def to_call(s: Db, clinic: Clinic, now: datetime) -> list[Visit]:
    rows = s.scalars(select(Visit).where(Visit.clinic_id == clinic.id, Visit.answer.in_(("call", "latecall")), Visit.state == "done",
                                         Visit.next_visit >= now.date() - timedelta(days=9)).order_by(Visit.next_visit, Visit.id))
    return [v for v in rows if not (v.answer == "call" and v.next_visit < now.date())]


def by_phone(s: Db, clinics: list[int], phone: str, now: datetime) -> int | None:
    """Which branch asked this phone last. For clinics that share one WhatsApp number."""
    row = s.execute(select(Visit.clinic_id).join(Patient, Visit.patient_id == Patient.id).where(
        Visit.clinic_id.in_(clinics), Patient.phone == phone, Visit.answer.in_(ASKED), Visit.state == "done", Visit.next_visit >= now.date() - timedelta(days=12))
        .order_by(Visit.next_visit.desc(), Visit.id.desc()).limit(1)).scalar()
    return row
