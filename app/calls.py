"""Phone calls. What happens depends on the clinic's plan.

normal:  nobody picks up. The caller gets the booking link on WhatsApp. One missed call is enough.
premium: the assistant asks name and age, reads them back, and gives the token. When the month's calls are used up,
         or the caller hangs up before there is a token, the booking link goes out as in the normal plan.

No phone company is connected yet. The page "Try it" and the door /hook/call below use the same function.
The voice is never stored, only what was understood.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session as Db

from . import branches, chat, config, db, live, messages, service
from .api import Me, changed
from .models import Call, Clinic, Code, Message, Patient, Person, Visit
from .service import Problem

calls = APIRouter(prefix="/api")
door = APIRouter()
AGAIN, LINKS, PASS_HOURS = timedelta(minutes=10), 3, 24      # people press redial: one message is enough
NEEDS = ("person", "urgent", "landline")                     # somebody at the counter has to call back


def month_start(now: datetime) -> datetime:
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def used(s: Db, clinic: Clinic, now: datetime) -> int:
    """Calls the assistant answered this month."""
    return s.scalar(select(func.count()).where(Call.clinic_id == clinic.id, Call.way == "talk", Call.at >= month_start(now))) or 0


def missed(s: Db, clinic: Clinic, now: datetime) -> int:
    """Missed calls this month that got a message."""
    return s.scalar(select(func.count()).where(Call.clinic_id == clinic.id, Call.way == "missed", Call.sent, Call.at >= month_start(now))) or 0


def plan_of(clinic: Clinic) -> tuple[bool, int | None]:
    p = clinic.plan or {}
    return p.get("tier") == "premium", p.get("calls_most", 1000)


def way(s: Db, clinic: Clinic, now: datetime) -> str:
    if not service.conf(clinic).booking.calls:
        return "off"
    if len(branches.sharing(s, clinic)) > 1:      # the assistant cannot know the branch, the link asks for it
        return "link"
    premium, most = plan_of(clinic)
    return "talk" if premium and (most is None or used(s, clinic, now) < most) else "link"


def card(s: Db, clinic: Clinic, now: datetime) -> dict:
    """For the clinic's own pages. Never a price."""
    premium, most = plan_of(clinic)
    return {"way": way(s, clinic, now), "premium": premium, "used": used(s, clinic, now) if premium else 0, "most": most if premium else None}


def open_visits(s: Db, clinic: Clinic, phone: str, now: datetime) -> list[Visit]:
    return list(s.scalars(select(Visit).join(Patient, Visit.patient_id == Patient.id).where(
        Visit.clinic_id == clinic.id, Patient.phone == phone, Visit.day >= now.date(), Visit.state.in_(("booked", "waiting"))).order_by(Visit.day, Visit.id).limit(3)))


def send_link(s: Db, clinic: Clinic, row: Call, now: datetime) -> None:
    """The booking link on WhatsApp. Whoever already has a token gets that token again instead."""
    if service.landline(row.phone):
        row.state = "landline"
        return
    last = s.scalars(select(Call).where(Call.clinic_id == clinic.id, Call.phone == row.phone, Call.id != row.id, Call.sent,
                                        Call.at >= now - timedelta(days=1)).order_by(Call.id.desc())).all()
    if last and (now - last[0].at < AGAIN or len(last) >= LINKS):
        row.state = "again"
        return
    row.sent = True
    all_here = branches.sharing(s, clinic)
    mine = [v for c in all_here for v in open_visits(s, c, row.phone, now)]
    if mine:
        for v in mine:
            service.tell(s, s.get_one(Clinic, v.clinic_id), v, "booked", now)
        row.state, row.visit_id, row.name = "has", mine[0].id, mine[0].patient.name
        return
    known = s.scalar(select(Patient).where(Patient.clinic_id == clinic.id, Patient.phone == row.phone, Patient.joined_id.is_(None)).order_by(Patient.id.desc()).limit(1))
    c = service.conf(clinic)
    lang, key = c.lang(known.lang if known else "en"), secrets.token_urlsafe(18)
    s.add(Code(key=key, kind="call", phone=row.phone, hidden="", data={"clinic": clinic.id, "branches": [c.id for c in all_here] if len(all_here) > 1 else []}, tries=0, ends=now + timedelta(hours=PASS_HOURS)))
    s.add(Message(clinic_id=clinic.id, phone=row.phone, kind="link", state="test" if service.testing(clinic) else "waiting", at=now,
                  text=messages.write("link", lang, c.texts, clinic=(clinic.names or {}).get(lang) or clinic.name,
                                      link=f"{config.PUBLIC_URL}/b/{clinic.code}?c={key}")))
    row.state = "link"


def event(s: Db, clinic: Clinic, ref: str, phone: str, kind: str, text: str = "") -> dict:
    """One thing that happened on a call. Returns what the phone line does now: reject, say, end or nothing."""
    now = service.now_at(clinic)
    row = s.scalar(select(Call).where(Call.clinic_id == clinic.id, Call.ref == ref))
    if kind == "start":
        if row is not None:                 # the phone company told us twice
            return {"action": "say" if row.way == "talk" and row.state == "open" else "reject", "say": [], "lang": "en", "state": row.state}
        how = way(s, clinic, now)
        if how == "off":
            return {"action": "none", "say": [], "lang": "en", "state": "off"}
        row = Call(clinic_id=clinic.id, ref=ref, phone=service.clean_phone(phone), way="talk" if how == "talk" else "missed", state="open", at=now)
        s.add(row)
        s.flush()
        if not 7 <= len(row.phone) <= 15:
            row.phone, row.state = "", "hidden"
            return {"action": "end" if how == "talk" else "reject", "say": [chat.say("hidden", "en")] if how == "talk" else [], "lang": "en", "state": "hidden"}
        if how == "link":
            send_link(s, clinic, row, now)
            return {"action": "reject", "say": [], "lang": "en", "state": row.state}
        t = chat.talk(s, clinic, row.phone, "", "call")
        hello = chat.say("hello_call", t.lang, clinic=t.clinic_name())
        return answer(row, t, [hello, *(t.replies[1:] if t.c.step == "lang" else t.replies)])
    if row is None or row.way != "talk":
        return {"action": "none", "say": [], "lang": "en", "state": row.state if row else "off"}
    if kind == "end":
        row.seconds = max(0, int((now - row.at).total_seconds()))
        if row.state == "open":             # hung up before there was a token
            send_link(s, clinic, row, now)
        return {"action": "none", "say": [], "lang": "en", "state": row.state}
    if row.state != "open":
        return {"action": "end", "say": [], "lang": "en", "state": row.state}
    t = chat.talk(s, clinic, row.phone, text, "call")
    return answer(row, t, t.replies)


def answer(row: Call, t: chat.Talk, words: list[str]) -> dict:
    if t.outcome:
        row.state, row.check = t.outcome, t.check
        if t.visit:
            row.visit_id, row.name = t.visit.id, t.visit.patient.name
    elif not t.c.step:
        row.state = "none"
    over = row.state != "open"
    return {"action": "end" if over else "say", "say": words or [chat.say("bye", t.lang)], "lang": t.lang, "state": row.state}


# ---------------------------------------------------------------- the front desk
def todo(clinic_id: int):
    return (Call.clinic_id == clinic_id, Call.done.is_(False), Call.state.in_(NEEDS) | Call.check)


def waiting(s: Db, clinic: Clinic, now: datetime) -> int:
    return s.scalar(select(func.count()).where(*todo(clinic.id), Call.at >= now - timedelta(days=2))) or 0


@calls.get("/calls")
def call_list(w: Me):
    w.need("desk", "owner")
    rows = []
    for c in w.s.scalars(select(Call).where(Call.clinic_id == w.clinic.id, Call.at >= w.now - timedelta(days=2)).order_by(Call.id.desc()).limit(200)):
        v = w.s.get(Visit, c.visit_id) if c.visit_id else None
        rows.append({"id": c.id, "phone": c.phone, "way": c.way, "state": c.state, "at": service.say_time(c.at), "today": c.at.date() == w.now.date(), "day": service.say_day(c.at.date()),
                     "name": v.patient.name if v else c.name, "age": v.patient.age if v else None, "token": service.token(w.s.get_one(Person, v.doctor_id), v.number) if v else None,
                     "check": c.check and not c.done, "todo": not c.done and (c.check or c.state in NEEDS)})
    return {"rows": rows, "phone": card(w.s, w.clinic, w.now)}


class DoneIn(BaseModel):
    name: Annotated[str, Field(max_length=80)] = ""
    age: Annotated[int, Field(ge=0, le=120)] | None = None


@calls.post("/calls/{cid}/done")
def call_done(cid: int, body: DoneIn, w: Me):
    """Called back, or the name was looked at and put right."""
    w.need("desk")
    c = w.s.get(Call, cid)
    if c is None or c.clinic_id != w.clinic.id:
        raise Problem("Not found", 404)
    name = " ".join(body.name.split())
    if c.check and c.visit_id and (name or body.age is not None):
        p = w.s.get_one(Visit, c.visit_id).patient
        p.name, p.age = name or p.name, body.age if body.age is not None else p.age
        c.name = p.name
    c.done = True
    changed(w)
    return {"ok": True}


@calls.post("/calls/{cid}/done/undo")
def call_done_undo(cid: int, w: Me):
    w.need("desk")
    c = w.s.get(Call, cid)
    if c is None or c.clinic_id != w.clinic.id:
        raise Problem("Not found", 404)
    c.done = False
    changed(w)
    return {"ok": True}


# ---------------------------------------------------------------- trying it, in test mode
class TryCall(BaseModel):
    ref: Annotated[str, Field(min_length=6, max_length=40)]
    phone: Annotated[str, Field(max_length=20)]
    event: Literal["start", "heard", "end"]
    text: Annotated[str, Field(max_length=400)] = ""
    missed: bool = False


@calls.post("/try/call")
def try_call(body: TryCall, w: Me):
    w.need("owner")
    if not service.testing(w.clinic):
        raise Problem("Trying is only possible in test mode", 409)
    ref = "try:" + body.ref
    if body.event == "start" and body.missed and way(w.s, w.clinic, w.now) == "talk":     # premium: the caller hangs up at once
        event(w.s, w.clinic, ref, body.phone, "start")
        out = event(w.s, w.clinic, ref, body.phone, "end")
        w.s.scalar(select(Call).where(Call.clinic_id == w.clinic.id, Call.ref == ref)).way = "missed"
    else:
        out = event(w.s, w.clinic, ref, body.phone, body.event, body.text)
    changed(w)
    text = w.s.scalar(select(Message).where(Message.clinic_id == w.clinic.id, Message.phone == service.clean_phone(body.phone), Message.kind.in_(("link", "booked")))
                      .order_by(Message.id.desc()).limit(1))
    return out | {"message": text.text if text and out["state"] in ("link", "has", "again", "token") else None}


# ---------------------------------------------------------------- the door for a phone company
class Hook(BaseModel):
    """A small bridge for the chosen company turns its own words into these. "to" is the clinic's number for calls."""
    to: Annotated[str, Field(max_length=20)]
    phone: Annotated[str, Field(max_length=20)] = Field("", alias="from")
    id: Annotated[str, Field(min_length=4, max_length=70)]
    event: Literal["start", "heard", "end"]
    text: Annotated[str, Field(max_length=400)] = ""


@door.post("/hook/call")
async def incoming(request: Request):
    raw = await request.body()
    good = "sha256=" + hmac.new(config.CALL_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    if not config.CALL_SECRET or not hmac.compare_digest(good, request.headers.get("x-call-signature", "")):
        return JSONResponse({"error": "no"}, 403)
    try:
        body = Hook.model_validate(json.loads(raw))
    except (ValueError, ValidationError):
        return JSONResponse({"error": "not understood"}, 422)
    return await run_in_threadpool(handle, body)


def handle(body: Hook) -> dict:
    to = service.clean_phone(body.to)
    with db.work() as s:
        clinic = next((c for c in s.scalars(select(Clinic).where(Clinic.active, Clinic.kind == "")) if to and (c.plan or {}).get("call_number") == to), None)
        if clinic is None:
            return {"action": "none", "say": [], "lang": "en"}
        out, cid = event(s, clinic, "tel:" + body.id, body.phone, body.event, body.text), clinic.id
    live.ring(cid)
    return out


def forget_old(s: Db, clinic: Clinic, now: datetime) -> None:
    """The words of a call are kept for a week, to find mistakes. The list of calls for three months."""
    s.execute(delete(Message).where(Message.clinic_id == clinic.id, Message.kind.in_(("heard", "voice")), Message.at < now - timedelta(days=7)))
    s.execute(delete(Call).where(Call.clinic_id == clinic.id, Call.at < now - timedelta(days=92)))
