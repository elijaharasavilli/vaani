"""Everything that happens in a clinic, from booking to going home."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as lite_insert
from sqlalchemy.orm import Session as Db

from . import brand, clock, config, line, messages, security
from .models import (
    Clinic,
    Counter,
    Leave,
    Log,
    Message,
    Patient,
    Person,
    Slip,
    Visit,
    Waiting,
)
from .settings import ClinicSettings, DoctorSettings, Session, minutes, sessions_on

OPEN = ("booked", "waiting", "inside", "test", "counter")
ALIVE = (*OPEN, "done")
SPARE = 900                              # tokens above this were given without internet


class Problem(Exception):
    """Something the person can fix. The text is shown to them."""

    def __init__(self, text: str, code: int = 400, kind: str = "", more: dict | None = None):
        super().__init__(text)
        self.text, self.code, self.kind, self.more = text, code, kind, more or {}


# ---------------------------------------------------------------- small helpers
def conf(clinic: Clinic) -> ClinicSettings:
    return ClinicSettings.model_validate(clinic.settings or {})


def doc_conf(doctor: Person) -> DoctorSettings:
    return DoctorSettings.model_validate(doctor.settings or {})


def now_at(clinic: Clinic) -> datetime:
    return clock.now((clinic.settings or {}).get("timezone", "Asia/Kolkata"))


def clean_phone(phone: str) -> str:
    n = re.sub(r"\D", "", phone or "")
    if len(n) == 12 and n.startswith("91"):
        n = n[2:]
    if len(n) == 11 and n.startswith("0"):
        n = n[1:]
    return n


def landline(phone: str) -> bool:
    """An Indian number that cannot have WhatsApp. Mobile numbers have ten digits and begin with 6 to 9."""
    return len(phone) < 10 or (len(phone) == 10 and phone[0] < "6")


def scanned(s: Db, clinic: Clinic, text: str, now: datetime) -> Visit:
    """The QR of a booking, or of an old printed slip: today's visit of that patient."""
    code = text.strip().rsplit("/", 1)[-1].upper()
    v = s.scalar(select(Visit).where(Visit.code == code, Visit.clinic_id == clinic.id))
    if v is None:
        raise Problem("This QR is not from this clinic", 404)
    if v.day != now.date():
        nxt = s.scalar(select(Visit).where(Visit.patient_id == v.patient_id, Visit.clinic_id == clinic.id, Visit.day == now.date(), Visit.state.in_(OPEN)))
        if nxt is None:
            raise Problem(f"{v.patient.name} has no token today. This slip is from {say_day(v.day)}", 409, "old", {"old": old_slip(s, clinic, v, now)})
        return nxt
    return v


def pno(p: Patient) -> str:
    return f"P-{p.number}" if p.number else ""


def old_slip(s: Db, clinic: Clinic, v: Visit, now: datetime) -> dict:
    """Whose old slip this is, and whether the same doctor can take this patient today. So nobody types a name again."""
    p, d = v.patient, s.get_one(Person, v.doctor_id)
    x, _ = session_now(clinic, d, now)
    here = bool(x) and d.active and not on_leave(s, d, now.date()) and now < datetime.combine(now.date(), datetime.strptime(x.end, "%H:%M").time())
    return {"visit": v.id, "patient": p.id, "pno": pno(p), "name": p.name, "age": p.age, "area": p.area, "day": say_day(v.day), "doctor": d.id, "doctor_name": d.name,
            "session": x.id if here else None}


def token(doctor: Person, number: int) -> str:
    return f"{doctor.letter}{number}"


def say_time(t: datetime) -> str:
    return t.strftime("%I:%M %p").lstrip("0")


def say_day(d: date) -> str:
    return f"{d.day} {d.strftime('%b %Y')}"


def log(s: Db, clinic_id: int, what: str, now: datetime, person: int | None = None, about: int | None = None,
        device: str = "", note: str = "") -> None:
    s.add(Log(clinic_id=clinic_id, what=what, at=now, person_id=person, about_id=about,
              device=device[:80], note=note[:160]))


def doctors_of(s: Db, clinic: Clinic) -> list[Person]:
    return list(s.scalars(select(Person).where(Person.clinic_id == clinic.id, Person.role == "doctor",
                                               Person.active).order_by(Person.id)))


def doctor_of(s: Db, clinic: Clinic, doctor_id: int) -> Person:
    d = s.get(Person, doctor_id)
    if d is None or d.clinic_id != clinic.id or d.role != "doctor" or not d.active:
        raise Problem("This doctor is not in the clinic", 404)
    return d


def visit_of(s: Db, clinic: Clinic, visit_id: int) -> Visit:
    v = s.get(Visit, visit_id)
    if v is None or v.clinic_id != clinic.id:
        raise Problem("This token was not found", 404)
    return v


def session_now(clinic: Clinic, doctor: Person, now: datetime) -> tuple[Session | None, bool]:
    """The session that is running, else the next one today, else today's last one. True when running."""
    todays = sessions_on(now.date(), conf(clinic), doc_conf(doctor))
    at = now.hour * 60 + now.minute
    for x in todays:
        if at < minutes(x.end) + 180 and not any(minutes(y.start) - 60 <= at for y in todays if minutes(y.start) > minutes(x.start)):
            return x, at >= minutes(x.start)
    return (todays[-1], True) if todays else (None, False)


def visits(s: Db, doctor: Person, day: date, session: str | None = None) -> list[Visit]:
    q = select(Visit).where(Visit.doctor_id == doctor.id, Visit.day == day)
    if session:
        q = q.where(Visit.session == session)
    return list(s.scalars(q.order_by(Visit.number)))


def on_leave(s: Db, doctor: Person, day: date) -> bool:
    return s.get(Leave, (doctor.id, day)) is not None


def counter_row(s: Db, doctor: Person, day: date, session: str) -> Counter:
    key = dict(doctor_id=doctor.id, day=day, session=session)
    make = pg_insert if s.get_bind().dialect.name == "postgresql" else lite_insert
    s.execute(make(Counter).values(**key, last=0, late_minutes=0).on_conflict_do_nothing())
    return s.get_one(Counter, (doctor.id, day, session), populate_existing=True)


# ---------------------------------------------------------------- messages
def testing(clinic: Clinic | None = None) -> bool:
    """True: every message stays in the outbox. Always so for a demo or a practice clinic, their patients are invented."""
    return config.MESSAGE_MODE != "live" or bool(clinic and clinic.kind)


def is_demo(clinic: Clinic) -> bool:
    """Codes are shown on the screen instead of being sent."""
    return testing(clinic) and (config.DEMO or bool(clinic.kind))


def look(clinic: Clinic) -> dict:
    """How this clinic looks: its own logo and colour. Our name is only a small line, if the clinic allows it."""
    x = conf(clinic).look
    return {"logo": f"/api/open/logo/{clinic.code}.png?v={clinic.logo}" if clinic.logo else None, "colour": x.colour, "runs_on": brand.NAME if x.runs_on else None}


HOW_WAS_IT = {"en": "How was your visit? Only the clinic owner reads it: {link}", "ta": "உங்கள் வருகை எப்படி இருந்தது? கிளினிக் உரிமையாளர் மட்டுமே படிப்பார்: {link}",
              "te": "మీ విజిట్ ఎలా ఉంది? క్లినిక్ ఓనర్ మాత్రమే చదువుతారు: {link}"}


def reached(p: Patient) -> bool:
    """A WhatsApp message can go to this patient."""
    return bool(p.phone) and not p.no_wa and not landline(p.phone)


def tell(s: Db, clinic: Clinic, v: Visit, kind: str, now: datetime, media: str = "", **values) -> None:
    p = v.patient
    if not reached(p):
        return
    doctor = s.get_one(Person, v.doctor_id)
    lang = conf(clinic).lang(p.lang)
    text = messages.write(
        kind, lang, conf(clinic).texts, clinic=(clinic.names or {}).get(lang) or clinic.name, name=p.name,
        doctor=(doctor.names or {}).get(lang) or doctor.name, token=token(doctor, v.number),
        **({"date": say_day(v.day), "time": say_time(v.come_at), "link": f"{config.PUBLIC_URL}/t/{v.code}"} | values))
    if values.get("more"):                  # the choices stay, also when the clinic writes its own words
        text += "\n" + values["more"]
    if kind == "slip" and conf(clinic).features.feedback:
        text += "\n" + HOW_WAS_IT[lang].replace("{link}", f"{config.PUBLIC_URL}/t/{v.code}")
    s.add(Message(clinic_id=clinic.id, patient_id=p.id, visit_id=v.id, phone=p.phone, kind=kind, text=text, media=media,
                  state="test" if testing(clinic) else "waiting", at=now))


# ---------------------------------------------------------------- booking
def booking_opens(day: date, clinic: ClinicSettings) -> datetime:
    b = clinic.booking
    return datetime.combine(day - timedelta(days=b.open_days_before), datetime.strptime(b.open_time, "%H:%M").time())


def places(s: Db, clinic: Clinic, doctor: Person, day: date, x: Session) -> dict:
    """What a person sees before booking: open or not, how many booked, about what time."""
    c, now = conf(clinic), now_at(clinic)
    per = doc_conf(doctor).minutes_per_patient or c.queue.minutes_per_patient
    most = doc_conf(doctor).most or c.booking.most
    alive = s.scalar(select(func.count()).where(Visit.doctor_id == doctor.id, Visit.day == day, Visit.session == x.id,
                                                Visit.state.in_((*ALIVE, "missed")))) or 0
    start = datetime.combine(day, datetime.strptime(x.start, "%H:%M").time())
    end = datetime.combine(day, datetime.strptime(x.end, "%H:%M").time())
    row = s.get(Counter, (doctor.id, day, x.id))
    late = row.late_minutes if row else 0
    come = max(start + timedelta(minutes=late + alive * per), now)
    come -= timedelta(minutes=come.minute % 5, seconds=come.second)
    return {"booked": alive, "most": most, "opens": booking_opens(day, c),
            "closes": end - timedelta(minutes=c.booking.close_before_end), "come_at": max(come, start), "ends": end}


def find_patient(s: Db, clinic: Clinic, name: str, phone: str, age: int | None, sex: str, lang: str,
                 now: datetime) -> Patient:
    name = " ".join(name.split())[:80]
    if not name:
        raise Problem("Please give the patient's name")
    phone = clean_phone(phone)
    if phone and not 7 <= len(phone) <= 15:
        raise Problem("This phone number is not complete")
    if phone:
        for p in s.scalars(select(Patient).where(Patient.clinic_id == clinic.id, Patient.phone == phone)):
            if p.name.casefold() == name.casefold():
                p = s.get_one(Patient, p.joined_id) if p.joined_id else p
                p.age, p.sex = age if age is not None else p.age, sex or p.sex
                return p
    p = Patient(clinic_id=clinic.id, name=name, phone=phone, age=age, sex=sex, lang=lang, created=now)
    s.add(p)
    s.flush()
    return p


def search(s: Db, where, text: str = "", most: int = 40) -> list[Patient]:
    """By name, phone or patient number (P-1042 or 1042). Names and phones are locked in the database, so they are compared here."""
    name, ids = " ".join(text.split()).casefold()[:80], []
    said = re.fullmatch(r"(p\s*-?\s*)?(\d{1,9})", name)
    number, digits = int(said[2]) if said else None, "" if said and said[1] else clean_phone(name)
    digits = digits if len(digits) >= 3 else ""
    for pid, n, phone, no in s.execute(select(Patient.id, Patient.name, Patient.phone, Patient.number).where(where, Patient.joined_id.is_(None)).order_by(Patient.id.desc())):
        if not name or (number is not None and no == number) or (digits and digits in phone) or name in n.casefold():
            ids.append(pid)
            if len(ids) == most:
                break
    return list(s.scalars(select(Patient).where(Patient.id.in_(ids)).order_by(Patient.id.desc())))


def way_open(b, source: str) -> None:
    if not {"whatsapp": b.whatsapp, "call": b.calls, "online": b.online}.get(source, False):
        raise Problem("This way of booking is switched off", 409, "off")
    if b.paused:
        raise Problem("Booking is paused now. Please ask the clinic", 409, "paused")


def time_open(p: dict, now: datetime, early: bool) -> None:
    if now < p["opens"] and not early:
        raise Problem(f"Booking opens on {say_day(p['opens'].date())} at {say_time(p['opens'])}", 409, "early")
    if now >= p["closes"]:
        raise Problem("Booking is closed for this session", 409, "over")


def token_left(s: Db, b, p: dict, source: str, doctor: Person, day: date, session_id: str) -> None:
    """Some tokens are kept for people who walk in, and online may have its own limit."""
    if p["booked"] >= p["most"] - b.keep_walkin:
        raise Problem("All tokens are booked for this session", 409, "full")
    if source == "online" and b.online_most is not None:
        online = s.scalar(select(func.count()).where(Visit.doctor_id == doctor.id, Visit.day == day, Visit.session == session_id,
                                                     Visit.source == "online", Visit.state.in_(ALIVE))) or 0
        if online >= b.online_most:
            raise Problem("All online tokens are booked for this session", 409, "full")


def book(s: Db, clinic: Clinic, doctor_id: int, day: date, session_id: str, source: str, *, name: str = "",
         phone: str = "", age: int | None = None, sex: str = "", lang: str = "ta", reason: str = "",
         patient: Patient | None = None, early: bool = False) -> tuple[Visit, bool]:
    """Gives the next token. Returns (visit, new). The same patient asking twice gets the same token.
    `early`: a next visit that the doctor asked for. It may be booked before the booking opens for everybody."""
    c, now = conf(clinic), now_at(clinic)
    doctor = doctor_of(s, clinic, doctor_id)
    x = next((y for y in sessions_on(day, c, doc_conf(doctor)) if y.id == session_id), None)
    if x is None:
        raise Problem("The doctor is not here at that time", 409, "closed")
    if on_leave(s, doctor, day):
        raise Problem(f"{doctor.name} is on leave on {say_day(day)}", 409, "leave")
    staff = source == "walkin"
    b = c.booking
    if not staff and not early:
        way_open(b, source)
    row = counter_row(s, doctor, day, x.id)     # also locks this line until we are finished (Postgres)
    if s.get_bind().dialect.name == "postgresql":
        s.execute(select(Counter).where(Counter.doctor_id == doctor.id, Counter.day == day,
                                        Counter.session == x.id).with_for_update())
        s.refresh(row)
    p = places(s, clinic, doctor, day, x)
    if p["ends"] <= now:
        raise Problem("This session is over", 409, "over")
    if not staff:
        time_open(p, now, early)
    if patient is None:
        patient = find_patient(s, clinic, name, phone, age, sex, lang, now)
    same = s.scalar(select(Visit).where(Visit.patient_id == patient.id, Visit.doctor_id == doctor.id, Visit.day == day,
                                        Visit.session == x.id, Visit.state.in_(OPEN)))
    if same:
        return same, False
    if not staff:
        token_left(s, b, p, source, doctor, day, x.id)
    number = s.execute(update(Counter).where(Counter.doctor_id == doctor.id, Counter.day == day, Counter.session == x.id)
                       .values(last=Counter.last + 1).returning(Counter.last)).scalar_one()
    v = Visit(code=security.code(), clinic_id=clinic.id, doctor_id=doctor.id, patient=patient, day=day, session=x.id,
              number=number, source=source, state="booked", lane=line.ONTIME, urgent=False, reason=reason[:300], marks=[],
              booked_at=now, come_at=p["come_at"], told_come=False, paid_by="", tablets="", reminded=False)
    s.add(v)
    s.flush()
    tell(s, clinic, v, "booked", now)
    return v, True


def cancel(s: Db, clinic: Clinic, v: Visit, tell_patient: bool = True) -> None:
    if v.state not in ("booked", "waiting"):
        raise Problem("This token can no longer be cancelled", 409)
    v.state = "cancelled"
    if tell_patient:
        tell(s, clinic, v, "cancelled", now_at(clinic))
    s.flush()
    fill_place(s, clinic, v)


def join_waiting(s: Db, clinic: Clinic, doctor_id: int, day: date, session: str, source: str, *, name: str, phone: str,
                 age: int | None, sex: str, lang: str) -> int:
    """Puts a person on the waiting list and returns the place in it."""
    now = now_at(clinic)
    doctor = doctor_of(s, clinic, doctor_id)
    if session not in {x.id for x in sessions_on(day, conf(clinic), doc_conf(doctor))}:
        raise Problem("The doctor is not here at that time", 409, "closed")
    p = find_patient(s, clinic, name, phone, age, sex, lang, now)
    rows = list(s.scalars(select(Waiting).where(Waiting.doctor_id == doctor.id, Waiting.day == day, Waiting.session == session,
                                                Waiting.given.is_(False)).order_by(Waiting.id)))
    for n, w in enumerate(rows, 1):
        if w.patient_id == p.id:
            return n
    s.add(Waiting(clinic_id=clinic.id, doctor_id=doctor.id, patient_id=p.id, day=day, session=session, source=source, at=now, given=False))
    s.flush()
    return len(rows) + 1


def fill_place(s: Db, clinic: Clinic, v: Visit) -> Visit | None:
    """Somebody cancelled: the first person on the waiting list gets a token, and a message."""
    rows = s.scalars(select(Waiting).where(Waiting.doctor_id == v.doctor_id, Waiting.day == v.day, Waiting.session == v.session,
                                           Waiting.given.is_(False)).order_by(Waiting.id))
    for w in rows:
        try:
            got, new = book(s, clinic, w.doctor_id, w.day, w.session, w.source, patient=s.get_one(Patient, w.patient_id))
        except Problem:
            return None                 # still full, over, or on leave
        w.given = True
        if new:
            got.filled = True
            return got
    return None


def where(s: Db, clinic: Clinic, v: Visit) -> dict:
    """What one patient may know about the queue: tokens only, never another person's name."""
    now = now_at(clinic)
    d = s.get_one(Person, v.doctor_id)
    x, running = session_now(clinic, d, now)
    here = v.day == now.date() and x is not None and x.id == v.session
    out = {"token": token(d, v.number), "state": v.state, "running": False, "before": 0, "inside": None, "time": say_time(v.come_at), "back": None}
    if not here or v.state not in ("booked", "waiting"):
        return out
    todays = visits(s, d, v.day, v.session)
    ahead, cur, per = the_line(s, clinic, d, todays), inside(todays), pace(clinic, d, todays)
    if v.state == "waiting":
        before = next(i for i, w in enumerate(ahead) if w.id == v.id)
    else:                               # not here yet: everybody who is here and before, and people who still come before
        before = len([w for w in ahead if w.number < v.number or w.lane == line.LATE]) + \
            len([w for w in todays if w.state == "booked" and w.number < v.number and w.come_at >= now])
    row = s.get(Counter, (d.id, v.day, v.session))
    left = minutes_left(cur, per, row, now)
    out |= {"running": running and bool(cur or ahead), "before": before, "inside": token(d, cur.number) if cur else None}
    out["back"] = back_words(row, now) if not cur else None
    if out["running"]:
        out["time"] = say_time(now + timedelta(minutes=left + before * per))
    return out


def back_words(row: Counter | None, now: datetime) -> str | None:
    """When the doctor comes back from a break. Rounded up to 5 minutes, "soon" when that time is over."""
    if row is None or row.back_at is None:
        return None
    if row.back_at <= now:
        return "soon"
    t = row.back_at + timedelta(minutes=-row.back_at.minute % 5)
    return say_time(t)


# ---------------------------------------------------------------- at the counter
def arrive(s: Db, clinic: Clinic, v: Visit) -> None:
    """The slip prints, and the patient joins the queue."""
    now = now_at(clinic)
    if v.state == "waiting":
        raise Problem("Already arrived", 409, "already")
    if v.state not in ("booked", "missed"):
        raise Problem("This token is already used", 409, "used")
    if v.day != now.date():
        raise Problem(f"This token is for {say_day(v.day)}", 409, "day")
    todays = visits(s, s.get_one(Person, v.doctor_id), v.day, v.session)
    v.lane = line.LATE if v.misses or v.number < passed(todays) else line.ONTIME
    v.due = calls(todays) + conf(clinic).queue.late_after if v.lane == line.LATE else 0
    v.state, v.arrived_at = "waiting", now
    sooner_alone(clinic, v, todays)


def is_senior(c: ClinicSettings, age: int | None) -> bool:
    return age is not None and age >= c.queue.senior_age


def soon_at(clinic: Clinic, v: Visit, todays: list[Visit]) -> int:
    """After how many calls this person goes in: a few others first. With more people like this: a few others, then one, by turns."""
    after = conf(clinic).queue.soon_after
    return max([calls(todays) + after, *(x.soon_at + after + 1 for x in todays if x.state == "waiting" and x.soon_at is not None and not x.urgent and x is not v)])


def sooner_alone(clinic: Clinic, v: Visit, todays: list[Visit]) -> None:
    c = conf(clinic)
    if c.queue.senior_auto and is_senior(c, v.patient.age):
        v.soon_at = soon_at(clinic, v, todays)


def sooner(s: Db, clinic: Clinic, v: Visit, on: bool) -> None:
    """An old person, a small baby, a pregnant woman: somebody who cannot sit long. Pressed by the staff."""
    if v.state != "waiting":
        raise Problem("This patient is not waiting", 409)
    v.soon_at = soon_at(clinic, v, visits(s, s.get_one(Person, v.doctor_id), v.day, v.session)) if on else None


def passed(all_visits: list[Visit]) -> int:
    """The highest token that was called. Somebody who was called and not there still counts."""
    return max((v.number for v in all_visits if (v.called_at or v.misses) and v.number <= SPARE), default=0)


def calls(all_visits: list[Visit]) -> int:
    return sum(v.calls for v in all_visits)


def go_in(v: Visit, at: datetime) -> None:
    v.state, v.called_at, v.out_at = "inside", at, None
    v.calls, v.due = v.calls + 1, 0


def step_back(v: Visit) -> None:
    """The call did not count: the patient waits again at the same place."""
    v.state, v.called_at, v.calls, v.due = "waiting", None, max(0, v.calls - 1), 0


def spare_walkin(s: Db, clinic: Clinic, doctor: int, session: str, number: int, code: str, name: str, phone: str, age: int | None,
                 sex: str, lang: str, at: datetime, area: str = "", no_wa: bool = False) -> tuple[Visit, bool]:
    """A walk in who got a spare token while there was no internet. Sent twice, it still counts once."""
    now = now_at(clinic)
    same = s.scalar(select(Visit).where(Visit.code == code))
    if same:
        if same.clinic_id != clinic.id:
            raise Problem("This QR is not from this clinic", 409)
        return same, False
    d = doctor_of(s, clinic, doctor)
    at = min(at.replace(tzinfo=None), now)
    if at.date() != now.date():
        raise Problem("This day is over", 409)
    counter_row(s, d, now.date(), session)
    if s.get_bind().dialect.name == "postgresql":
        s.execute(select(Counter).where(Counter.doctor_id == d.id, Counter.day == now.date(), Counter.session == session).with_for_update())
    taken = set(s.scalars(select(Visit.number).where(Visit.doctor_id == d.id, Visit.day == now.date(), Visit.session == session, Visit.number > SPARE)))
    while number in taken:              # two laptops gave the same spare number
        number += 1
    if len(clean_phone(phone)) not in range(7, 16):
        phone = ""                      # a wrong number must not lose the patient
    v = Visit(code=code, clinic_id=clinic.id, doctor_id=d.id, patient=find_patient(s, clinic, name, phone, age, sex, lang, now), day=now.date(),
              session=session, number=number, source="walkin", state="waiting", lane=line.ONTIME, urgent=False, reason="", marks=[], booked_at=at,
              come_at=at, arrived_at=at, told_come=True, paid_by="", tablets="", reminded=False)
    v.patient.area, v.patient.no_wa = " ".join(area.split()) or v.patient.area, no_wa if phone else v.patient.no_wa
    s.add(v)
    s.flush()
    sooner_alone(clinic, v, visits(s, d, now.date(), session))
    return v, True


def replay(s: Db, clinic: Clinic, doctor: Person, steps: list[tuple[int | None, int | None, datetime, bool]]) -> int:
    """Next, pressed without internet: who left, who went in, when, and True when the one who left was not there.

    The doctor and the counter may both have pressed for the same patients. A step that no longer fits is
    left out, never guessed, so everybody is called once and nobody is lost.
    """
    now, done = now_at(clinic), 0
    x, _ = session_now(clinic, doctor, now)
    if x is None:
        return 0
    row = lock_line(s, doctor, now.date(), x.id)
    todays = visits(s, doctor, now.date(), x.id)
    find = {v.id: v for v in todays}
    for gone, into, at, missing in sorted(steps, key=lambda t: t[2]):
        at = min(at, now)
        cur, nxt = inside(todays), find.get(into)
        if cur and at < cur.called_at - timedelta(seconds=2):
            continue                    # older than what is already saved, for example when the same steps arrive twice
        if cur and cur.id == gone:
            if missing:
                put_off(clinic, cur, todays, at)
            else:
                cur.state, cur.out_at = "counter", max(at, cur.called_at)
            done += 1
            cur = None
        if nxt and cur is None and nxt.state == "waiting" and at >= nxt.arrived_at - timedelta(seconds=2):
            go_in(nxt, max(at, nxt.arrived_at))
            row.came_at, row.back_at = row.came_at or at, None
    s.flush()
    come_now(s, clinic, doctor, todays, now)
    return done


def undo_arrive(v: Visit) -> None:
    if v.state != "waiting" or v.called_at:
        raise Problem("The doctor has already seen this patient", 409)
    v.state, v.arrived_at, v.lane, v.urgent, v.due, v.soon_at = "booked", None, line.ONTIME, False, 0, None


def fee_for(s: Db, v: Visit) -> int:
    d = doc_conf(s.get_one(Person, v.doctor_id))
    last = s.scalar(select(func.max(Visit.day)).where(Visit.patient_id == v.patient_id, Visit.doctor_id == v.doctor_id,
                                                      Visit.state == "done", Visit.id != v.id, Visit.day <= v.day))
    if last and d.free_days and (v.day - last).days <= d.free_days:
        return 0
    return d.follow_up_fee if last and d.follow_up_fee is not None else d.fee


def finish(s: Db, clinic: Clinic, v: Visit, fee: int, paid_by: str, next_visit: date | None, tablets: str) -> None:
    now = now_at(clinic)
    if v.state != "counter":
        raise Problem("The doctor has not finished with this patient", 409)
    if next_visit and next_visit <= v.day:
        raise Problem("The next visit must be after today")
    v.fee, v.paid_by, v.next_visit, v.tablets = fee, paid_by if fee else "free", next_visit, tablets
    v.state, v.done_at, v.reminded, v.answer, v.read = "done", now, False, "", None
    photo = s.scalar(select(Slip).where(Slip.visit_id == v.id, Slip.kind == "slip").order_by(Slip.id.desc()))
    if photo and conf(clinic).visit.patient_gets_slip:
        tell(s, clinic, v, "slip", now, media=photo.file)


def undo_finish(s: Db, v: Visit) -> None:
    if v.state != "done":
        raise Problem("This patient is not finished", 409)
    v.state, v.done_at, v.fee, v.paid_by, v.next_visit, v.tablets = "counter", None, None, "", None, ""
    v.answer = ""
    for m in s.scalars(select(Message).where(Message.visit_id == v.id, Message.kind == "slip", Message.state != "sent")):
        s.delete(m)


# ---------------------------------------------------------------- the line
def the_line(s: Db, clinic: Clinic, doctor: Person, all_visits: list[Visit]) -> list[Visit]:
    # someone who came back from a test waits again, so their old call does not count as the last turn
    seen = [v for v in all_visits if v.called_at and not v.urgent and v.state != "waiting"]
    last = max(seen, key=lambda v: v.called_at).lane if seen else line.ONTIME
    wait, total = {v.id: v for v in all_visits if v.state == "waiting"}, calls(all_visits)
    ids = line.order([line.Waiting(v.id, v.number, v.arrived_at.timestamp(), v.lane, v.urgent, max(0, v.due - total),
                                    None if v.soon_at is None else max(0, v.soon_at - total)) for v in wait.values()],
                     last, conf(clinic).queue.late_rule)
    return [wait[w.id] for w in ids]


def pace(clinic: Clinic, doctor: Person, all_visits: list[Visit]) -> float:
    q = conf(clinic).queue
    done = sorted((v for v in all_visits if v.out_at and v.called_at), key=lambda v: v.out_at)
    return line.speed([(v.out_at - v.called_at).total_seconds() / 60 for v in done],
                      doc_conf(doctor).minutes_per_patient or q.minutes_per_patient, q.learn_speed)


def inside(all_visits: list[Visit]) -> Visit | None:
    return next((v for v in all_visits if v.state == "inside"), None)


def minutes_left(cur: Visit | None, per: float, row: Counter | None, now: datetime) -> float:
    """How long until the next patient can go in: the one who is inside, or the doctor's break."""
    left = max(0.0, per - (now - cur.called_at).total_seconds() / 60) if cur else 0.0
    return max(left, (row.back_at - now).total_seconds() / 60) if row and row.back_at and not cur else left


def lock_line(s: Db, doctor: Person, day: date, session: str) -> Counter:
    """Nobody else can change this line until we are finished (Postgres. SQLite locks by itself)."""
    row = counter_row(s, doctor, day, session)
    if s.get_bind().dialect.name == "postgresql":
        s.execute(select(Counter).where(Counter.doctor_id == doctor.id, Counter.day == day, Counter.session == session).with_for_update())
        s.refresh(row)
    return row


def room_now(s: Db, clinic: Clinic, doctor: Person) -> tuple[datetime, Counter, list[Visit]]:
    now = now_at(clinic)
    x, _ = session_now(clinic, doctor, now)
    if x is None:
        raise Problem("There is no session today", 409)
    if on_leave(s, doctor, now.date()):
        raise Problem("The doctor is on leave today", 409)
    row = lock_line(s, doctor, now.date(), x.id)
    return now, row, visits(s, doctor, now.date(), x.id)


def call_next(s: Db, clinic: Clinic, doctor: Person, expect: int | None) -> Visit | None:
    """Current patient goes to the counter, the next one comes in.

    `expect` is the visit the doctor sees on the screen. A second press of the same button finds
    another patient inside and does nothing, so nobody is skipped by a double press.
    """
    now, row, todays = room_now(s, clinic, doctor)
    cur = inside(todays)
    if (cur.id if cur else None) != expect:
        return cur
    if cur:
        cur.state, cur.out_at = "counter", now
    return first_goes_in(s, clinic, doctor, now, row, todays)


def first_goes_in(s: Db, clinic: Clinic, doctor: Person, now: datetime, row: Counter, todays: list[Visit], but: int | None = None) -> Visit | None:
    n = next((v for v in the_line(s, clinic, doctor, todays) if v.id != but), None)
    row.came_at, row.back_at = row.came_at or now, None
    if n:
        go_in(n, now)
        s.flush()
        come_now(s, clinic, doctor, todays, now)
    return n


def doctor_came(s: Db, clinic: Clinic, doctor: Person) -> Visit | None:
    """The counter says that the doctor is here. The first one of those who are here goes in."""
    now, row, todays = room_now(s, clinic, doctor)
    cur = inside(todays)
    if cur or row.came_at:
        row.came_at = row.came_at or now
        return cur
    return first_goes_in(s, clinic, doctor, now, row, todays)


def doctor_came_undo(s: Db, clinic: Clinic, doctor: Person) -> None:
    _, row, todays = room_now(s, clinic, doctor)
    if calls(todays) > 1 or any(v.out_at for v in todays):
        raise Problem("The doctor has already seen a patient", 409)
    cur = inside(todays)
    if cur:
        step_back(cur)
    row.came_at = None


def call_again(s: Db, clinic: Clinic, doctor: Person) -> Visit:
    _, row, todays = room_now(s, clinic, doctor)
    cur = inside(todays)
    if cur is None:
        raise Problem("Nobody is inside", 409)
    row.again += 1
    return cur


def put_off(clinic: Clinic, v: Visit, todays: list[Visit], now: datetime) -> None:
    """Called, but not there. The first time the patient is called again after the others, the second time the counter waits."""
    step_back(v)
    v.misses, v.lane, v.urgent, v.soon_at = v.misses + 1, line.LATE, False, None
    if v.misses > 1:
        v.state, v.arrived_at = "booked", None
    else:
        v.arrived_at, v.due = now, calls(todays) + 1 + max(1, conf(clinic).queue.late_after)     # 1: somebody goes in now


def not_here(s: Db, clinic: Clinic, doctor: Person, expect: int) -> tuple[Visit, Visit | None]:
    """The patient who was called is not there. The next one goes in at once."""
    now, row, todays = room_now(s, clinic, doctor)
    cur = inside(todays)
    if cur is None or cur.id != expect:
        raise Problem("This patient is not inside", 409)
    put_off(clinic, cur, todays, now)
    return cur, first_goes_in(s, clinic, doctor, now, row, todays, but=cur.id)


def not_here_undo(s: Db, clinic: Clinic, doctor: Person, visit: int) -> Visit:
    now, _, todays = room_now(s, clinic, doctor)
    v, cur = next((x for x in todays if x.id == visit), None), inside(todays)
    if v is None or not v.misses or v.state not in ("waiting", "booked"):
        raise Problem("This can no longer be changed", 409)
    if cur:
        step_back(cur)
    v.misses, v.arrived_at = v.misses - 1, v.arrived_at or now
    if not v.misses and v.number >= passed(todays):
        v.lane = line.ONTIME            # was not late before the wrong tap
    go_in(v, now)
    return v


def take_break(s: Db, clinic: Clinic, doctor: Person, mins: int) -> datetime | None:
    """0 means: the doctor is back. The patient who is inside is finished first."""
    now, row, todays = room_now(s, clinic, doctor)
    cur = inside(todays)
    if mins and cur:
        cur.state, cur.out_at = "counter", now
    row.back_at = now + timedelta(minutes=mins) if mins else None
    row.came_at = row.came_at or now
    return row.back_at


def come_now(s: Db, clinic: Clinic, doctor: Person, todays: list[Visit], now: datetime) -> None:
    n = conf(clinic).queue.come_now_before
    ahead = [v.id for v in the_line(s, clinic, doctor, todays)]
    top = passed(todays)
    away = [v for v in todays if v.state == "booked" and v.number > top]
    for i, v in enumerate(away):
        before = len([w for w in todays if w.id in ahead and (w.number < v.number or w.lane == line.LATE)]) + i
        if before > n:
            break
        if not v.told_come:
            v.told_come = True
            tell(s, clinic, v, "come_now", now, before=before)


def bring_back(s: Db, clinic: Clinic, doctor: Person) -> Visit:
    """Undo the last Next."""
    now = now_at(clinic)
    x, _ = session_now(clinic, doctor, now)
    todays = visits(s, doctor, now.date(), x.id) if x else []
    out = [v for v in todays if v.out_at]
    last = max(out, key=lambda v: (v.out_at, v.called_at)) if out else None
    if last is None or last.state != "counter":
        raise Problem("The last patient has already gone home", 409)
    cur = inside(todays)
    if cur:
        step_back(cur)
    last.state, last.out_at = "inside", None
    counter_row(s, doctor, now.date(), x.id).back_at = None
    return last


def send_for_test(s: Db, clinic: Clinic, doctor: Person, v: Visit) -> None:
    if v.state != "inside" or v.doctor_id != doctor.id:
        raise Problem("This patient is not inside", 409)
    v.state, v.out_at = "test", now_at(clinic)


def back_from_test(clinic: Clinic, v: Visit) -> None:
    if v.state != "test":
        raise Problem("This patient was not sent for a test", 409)
    v.state, v.arrived_at, v.lane, v.due = "waiting", now_at(clinic), line.LATE, 0     # was here all the time, so goes next
    v.soon_at = None


def running_late(s: Db, clinic: Clinic, doctor: Person, mins: int) -> int:
    """Sets how late the doctor is, and tells everybody who has not come yet."""
    now = now_at(clinic)
    x, _ = session_now(clinic, doctor, now)
    if x is None:
        raise Problem("There is no session today", 409)
    row = counter_row(s, doctor, now.date(), x.id)
    change = mins - row.late_minutes
    row.late_minutes = mins
    told = 0
    for v in visits(s, doctor, now.date(), x.id):
        if v.state == "booked":
            v.come_at += timedelta(minutes=change)
            if change > 0:
                tell(s, clinic, v, "late", now, minutes=mins)
                told += 1
    return told


def leave(s: Db, clinic: Clinic, doctor: Person, day: date, confirm: bool) -> int:
    """How many patients a leave touches. With confirm, the tokens are cancelled and everybody is told."""
    now = now_at(clinic)
    if day < now.date():
        raise Problem("This day is over")
    booked = [v for v in visits(s, doctor, day) if v.state == "booked"]
    if confirm and not on_leave(s, doctor, day):
        s.add(Leave(doctor_id=doctor.id, day=day))
        for v in booked:
            v.state = "cancelled"
            tell(s, clinic, v, "leave", now)
    return len(booked)
