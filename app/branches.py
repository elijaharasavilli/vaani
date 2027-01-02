"""Branches: one business, several clinics. Each branch is a clinic of its own, with its own login, counter, doctors, queue, TV and reports.

What they share:
- An owner of the main clinic can look into every branch, and comes home when the screen locks. An owner of a branch sees only that branch.
- A doctor who sits in two branches is one row in each (Person.same_id). Same PIN, and the old slips of a patient are there in both.
- When they share the numbers (plan "share"), WhatsApp asks "Which branch?" and a missed call gets a link that asks the same.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session as Db

from . import live, reports, service
from .models import Chat, Clinic, Message, Patient, Person, Visit
from .service import Problem

REMEMBER, ASKING = timedelta(hours=3), timedelta(minutes=30)
CHANGE = {"branch", "change branch", "branches"}


def main_of(s: Db, clinic: Clinic) -> Clinic:
    return s.get_one(Clinic, clinic.main_id) if clinic.main_id else clinic


def family(s: Db, clinic: Clinic, every: bool = False) -> list[Clinic]:
    """The main clinic first, then its branches. A demo or practice clinic is always alone."""
    if clinic.kind == "practice":
        return [clinic]
    main = clinic.main_id or clinic.id
    rows = s.scalars(select(Clinic).where(or_(Clinic.id == main, Clinic.main_id == main)).order_by(Clinic.id))
    return sorted((c for c in rows if every or c.active), key=lambda c: (c.id != main, c.id))


def sharing(s: Db, clinic: Clinic) -> list[Clinic]:
    """The clinics behind one WhatsApp or call number."""
    main = main_of(s, clinic)
    return [c for c in family(s, clinic) if c.id == main.id or (c.plan or {}).get("share")]


def wa_number(s: Db, clinic: Clinic) -> str:
    source = main_of(s, clinic) if (clinic.plan or {}).get("share") else clinic
    return (source.plan or {}).get("wa_number_id") or ""


def place(c: Clinic) -> str:
    return ", ".join(x for x in (c.name, c.area) if x)


# ---------------------------------------------------------------- one doctor in two branches
def twins(s: Db, p: Person) -> list[Person]:
    if p.same_id is None:
        return [p]
    return list(s.scalars(select(Person).where(Person.same_id == p.same_id).order_by(Person.id)))


def same_pin(s: Db, p: Person) -> None:
    """The PIN is the person's, not the branch's."""
    for x in twins(s, p):
        x.pin, x.start = p.pin, p.start


def same_patient(s: Db, doctor: Person, p: Patient) -> list[Patient]:
    """This patient in every branch where this doctor sits: the same phone and the same name."""
    if doctor.same_id is None or not p.phone:
        return [p]
    places = [x.clinic_id for x in twins(s, doctor)]
    rows = s.scalars(select(Patient).where(Patient.clinic_id.in_(places), Patient.phone == p.phone, Patient.id != p.id).order_by(Patient.id))
    return [p, *(x for x in rows if x.name.casefold() == p.name.casefold())]


# ---------------------------------------------------------------- looking into another branch
def seen_as(s: Db, home: Clinic, person: Person, there_id: int) -> tuple[Clinic, Person] | None:
    """Who this person is in the other branch. None when it is not allowed."""
    there = s.get(Clinic, there_id)
    if there is None or not there.active or there.id == home.id:
        return None
    if person.role == "owner" and home.main_id is None and there.main_id == home.id:
        return there, person
    if person.role == "doctor" and person.same_id is not None:
        twin = next((x for x in twins(s, person) if x.clinic_id == there.id and x.active), None)
        return (there, twin) if twin else None
    return None


def choices(s: Db, home: Clinic, person: Person | None, now_at: Clinic) -> dict | None:
    """For the page: the branches this person may open."""
    if person is None or home.kind == "practice" or person.role == "desk":
        return None
    rows = [c for c in family(s, home) if c.id == home.id or seen_as(s, home, person, c.id)]
    return {"at": now_at.id, "home": home.id, "rows": [{"id": c.id, "name": c.name, "area": c.area} for c in rows]} if len(rows) > 1 else None


from .api import Me, same_site  # noqa: E402  (api.py uses this file too)

pages = APIRouter(prefix="/api/branches", dependencies=[Depends(same_site)])


def boss(w) -> Clinic:
    """The owner of the main clinic, wherever he looks now."""
    w.need("owner")
    if w.home.main_id is not None:
        raise Problem("Only the owner of the main clinic can open this", 403)
    return w.home


@pages.get("")
def overview(w: Me):
    """Today and this month in every branch. Numbers and money, never a patient."""
    home = boss(w)
    rows = []
    for c in family(w.s, home):
        now = service.now_at(c)
        month = reports.rows_of(w.s, c, now.date().replace(day=1), now.date())
        today = [v for v in month if v.day == now.date()]
        rows.append({"id": c.id, "name": c.name, "area": c.area, "main": c.id == home.id, "here": c.id == w.clinic.id, "look": service.look(c),
                     "waiting": len([v for v in today if v.state == "waiting"]), "today": reports.numbers(today), "month": reports.numbers(month),
                     "doctors": [{"id": d.id, "name": d.name, "same": d.same_id} for d in service.doctors_of(w.s, c)]})
    return {"now": w.now.isoformat(), "rows": rows}


@pages.post("/{cid}/open")
def look_into(cid: int, w: Me):
    p = w.need("owner", "doctor")
    who = w.s.get_one(Person, w.device.person_id)
    if cid != w.home.id and seen_as(w.s, w.home, who, cid) is None:
        raise Problem("Not found", 404)
    w.device.at_id = None if cid == w.home.id else cid
    service.log(w.s, cid, "branch_open", w.now, p.id, device=w.device.name)
    return {"ok": True}


class AlsoIn(BaseModel):
    person: int


@pages.post("/{cid}/doctor")
def also_here(cid: int, body: AlsoIn, w: Me):
    """A doctor of one branch also sits in this one."""
    home = boss(w)
    all_of = {c.id: c for c in family(w.s, home)}
    p = w.s.get(Person, body.person)
    if cid not in all_of or p is None or p.clinic_id not in all_of or p.role != "doctor":
        raise Problem("Not found", 404)
    twin = add_doctor(w.s, all_of[cid], p)
    service.log(w.s, cid, "branch_doctor", w.now, w.person.id, twin.id)
    from sqlalchemy import event
    event.listen(w.s, "after_commit", lambda _: live.ring(cid), once=True)
    return {"id": twin.id}


def add_doctor(s: Db, there: Clinic, p: Person) -> Person:
    p.same_id = p.same_id or p.id
    s.flush()
    twin = next((x for x in twins(s, p) if x.clinic_id == there.id), None)
    if twin is not None:
        twin.active = True
        return twin
    used = {x.letter for x in service.doctors_of(s, there)}
    letter = p.letter if p.letter and p.letter not in used else next(x for x in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if x not in used)
    own = service.doc_conf(p).model_copy(update={"sessions": None})      # the timings there are different
    twin = Person(clinic_id=there.id, role="doctor", name=p.name, names=p.names or {}, treats=p.treats, degree=p.degree, reg_no=p.reg_no, room="", letter=letter, phone=p.phone,
                  pin=p.pin, start=p.start, same_id=p.same_id, settings=own.model_dump(mode="json"), active=True, fails=0)
    s.add(twin)
    s.flush()
    return twin


# ---------------------------------------------------------------- one WhatsApp number for all
def named(rows: list[Clinic], said: str) -> Clinic | None:
    """The branch the patient means: its number in the question, or a part of its name."""
    return next((x for i, x in enumerate(rows, 1) if said == str(i) or (len(said) > 3 and said.casefold() in place(x).casefold())), None)


def only_token(s: Db, clinics: list[int], phone: str, said: str, now: datetime) -> int | None:
    """The one branch with an open token, when the patient wants to cancel it or asks about it."""
    from .chat import CANCEL, STATUS
    opened = set(s.scalars(select(Visit.clinic_id).join(Patient, Visit.patient_id == Patient.id).where(
        Visit.clinic_id.in_(clinics), Patient.phone == phone, Visit.day >= now.date(), Visit.state.in_(("booked", "waiting")))))
    return opened.pop() if len(opened) == 1 and set(said.casefold().split()) & (CANCEL | STATUS) else None


def asked_here(s: Db, clinics: list[int], phone: str, last: int, now: datetime) -> int | None:
    """The branch that asked this phone about a next visit. Nobody, while another talk is still open."""
    from . import again
    talk = s.get(Chat, (last, phone, "whatsapp"))
    busy = talk is not None and talk.step not in ("", "why") and now - talk.at < timedelta(minutes=30)
    return None if busy else again.by_phone(s, clinics, phone, now)


def choose(s: Db, main: Clinic, phone: str, text: str, now: datetime) -> tuple[Clinic | None, str, str]:
    """(the branch, what to tell it, or the question back to the patient)."""
    rows = sharing(s, main)
    if len(rows) == 1:
        return main, text, ""
    phone, said = service.clean_phone(phone), " ".join(text.split())
    c = s.get(Chat, (main.id, phone, "branch"))
    if c is None:
        c = Chat(clinic_id=main.id, phone=phone, via="branch", lang="", step="", data={}, at=now)
        s.add(c)
    by_id, kept = {x.id: x for x in rows}, c.data or {}
    if said in ("1", "2", "3") and not (c.step == "ask" and now - c.at < ASKING):       # the answer to "your next visit is on ..."
        hit = asked_here(s, list(by_id), phone, kept.get("clinic") or 0, now)
        if hit:
            c.step, c.data, c.at = "", {"clinic": hit}, now
            return by_id[hit], text, ""
    if said.casefold() in CHANGE:
        c.step, kept = "", {}
    elif c.step == "ask" and now - c.at < ASKING:
        hit = named(rows, said)
        if hit:
            first = kept.get("text", "")
            c.step, c.data, c.at = "", {"clinic": hit.id}, now
            return hit, first or "BOOK", ""
    elif kept.get("clinic") in by_id and now - c.at < REMEMBER:
        c.at = now
        return by_id[kept["clinic"]], text, ""
    elif not c.step:                    # one open token in one branch: they mean that one, unless they want a new token
        hit = only_token(s, list(by_id), phone, said, now)
        if hit:
            return by_id[hit], text, ""
    first = "" if said.casefold() in CHANGE or said.isdigit() else said or kept.get("text", "")
    c.step, c.data, c.at = "ask", {"text": kept.get("text") or first}, now
    return None, "", "\n".join([f"{main.name}. Which branch?", *(f"{i}. {place(x) if x.name != main.name else x.area or x.name}" for i, x in enumerate(rows, 1)), "Reply with the number."])


def ask_back(s: Db, main: Clinic, phone: str, text: str, question: str, now: datetime) -> None:
    phone = service.clean_phone(phone)
    s.add(Message(clinic_id=main.id, phone=phone, kind="in", text=text, state="got", at=now))
    s.add(Message(clinic_id=main.id, phone=phone, kind="reply", text=question, state="test" if service.testing(main) else "waiting", at=now))
