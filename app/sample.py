"""Fills a clinic with invented patients and one running session, so somebody can try the app.

Used by the demo clinic, by a demo with a doctor's own clinic name, and by practice for new staff.
Every name here is made up.
"""
from __future__ import annotations

import io
import random
import shutil
from datetime import date, datetime, timedelta

from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import delete, select
from sqlalchemy.orm import Session as Db

from . import clock, config, photos, security, service
from .models import Base, Call, Clinic, Patient, Person, Slip, Visit
from .settings import Session

NAMES = [("Karthik", 34, "M"), ("Suresh", 52, "M"), ("Lakshmi", 29, "F"), ("Imran", 38, "M"), ("Meena", 61, "F"), ("Joseph", 45, "M"),
         ("Divya", 24, "F"), ("Divakar", 41, "M"), ("Fathima", 36, "F"), ("Prakash", 57, "M"), ("Venkatasubramanian", 68, "M"),
         ("Revathi", 33, "F"), ("Stephen", 50, "M"), ("Anitha", 27, "F"), ("Gopal", 59, "M"), ("Shanthi", 48, "F"), ("Peter", 31, "M"),
         ("Yamuna", 43, "F"), ("Rahim", 65, "M"), ("Kavya", 22, "F"), ("Selvam", 44, "M"), ("Rani", 39, "F"), ("Basheer", 55, "M"),
         ("Geetha", 30, "F"), ("Victor", 47, "M"), ("Kala", 52, "F"), ("Arun", 36, "M"), ("Nirmala", 58, "F"), ("Mani", 63, "M"),
         ("Ramesh", 47, "M"), ("Deepa", 35, "F"), ("Murugan", 60, "M"), ("Salma", 28, "F"), ("David", 40, "M")]
REASONS = ["Itching on both arms for 4 days", "Fever since yesterday", "Review of last visit", "Cough for one week", "Back pain", "Rash on the neck"]


def paper(clinic: str, doctor: str, name: str, age: str, day: str, rnd: random.Random, colour: str = "#0F5A48") -> bytes:
    """A made up handwritten slip, so the doctor's page has something to show."""
    im = Image.new("RGB", (1000, 1414), "#fffefa")
    d = ImageDraw.Draw(im)
    soft = "#" + "".join(f"{(int(colour[i:i + 2], 16) + 255) // 2:02X}" for i in (1, 3, 5))

    def font(size: int):
        return ImageFont.load_default(size)
    d.text((60, 50), clinic.upper(), colour, font(54))
    d.text((60, 122), doctor, "#3a4a44", font(26))
    d.line((60, 175, 940, 175), colour, 4)
    d.text((60, 200), name, "#13211C", font(38))
    d.text((60, 250), age, "#13211C", font(26))
    d.text((720, 206), day, "#13211C", font(28))
    for i in range(9):
        d.line((60, 330 + i * 100, 940, 330 + i * 100), soft, 2)
    for x in (60, 120, 600, 690, 780, 870, 940):
        d.line((x, 330, x, 1130), soft, 2)
    for x, t in ((135, "Medicine"), (612, "Morn"), (702, "Noon"), (792, "Night"), (884, "Qty")):
        d.text((x, 365), t, colour, font(24))
    for i in range(rnd.randint(2, 4)):                      # pen strokes, on purpose not readable as a real tablet
        y, pts = 480 + i * 100, []
        for k in range(rnd.randint(26, 44)):
            pts.append((140 + k * 10, y + rnd.randint(-17, 17)))
        d.line(pts, "#23408f", 4, joint="curve")
        for x in (640, 730, 820, 900):
            d.text((x, y - 18), rnd.choice("011"), "#23408f", font(36))
    d.line([(690 + k * 12, 1230 + rnd.randint(-26, 26)) for k in range(18)], "#23408f", 5, joint="curve")
    d.text((770, 1290), "Sign", colour, font(24))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=86)
    return out.getvalue()


def history(s, clinic: Clinic, doctors: list[Person], pats: list[Patient], real: datetime, rnd: random.Random) -> None:
    """Five weeks of finished sessions, so the reports have something to show."""
    for back in range(35, 0, -1):
        day = (real - timedelta(days=back)).date()
        if day.weekday() in (3, 6):             # this sample clinic had holidays
            continue
        for d in doctors:
            for n, p in enumerate(rnd.sample(pats, rnd.randint(9, 15)), 1):
                came = rnd.random() > .1
                at = datetime.combine(day, datetime.min.time()) + timedelta(hours=18, minutes=5 * n)
                called = at + timedelta(minutes=rnd.randint(8, 34))
                v = Visit(code=security.code(), clinic_id=clinic.id, doctor_id=d.id, patient=p, day=day, session="s1", number=n,
                          source=rnd.choice(["whatsapp", "whatsapp", "whatsapp", "call", "call", "online", "walkin"]), state="done" if came else "missed",
                          booked_at=at - timedelta(hours=3), come_at=at, marks=[], told_come=True, reminded=True, paid_by="", tablets="", filled=rnd.random() < .05)
                if came:
                    v.arrived_at, v.called_at, v.out_at, v.done_at = at, called, called + timedelta(minutes=6), called + timedelta(minutes=11)
                    v.fee, v.paid_by, v.tablets = service.doc_conf(d).fee, rnd.choice(["cash", "upi", "upi"]), "given"
                    v.next_visit = day + timedelta(days=14) if rnd.random() < .5 else None
                s.add(v)
    s.flush()


def sitting(real: datetime) -> Session:
    """One session that began 50 minutes ago, whatever the time is now, and stays inside today."""
    midnight = datetime.combine(real.date(), datetime.min.time())
    start = max(midnight, (real - timedelta(minutes=50)).replace(second=0))
    end = min(midnight + timedelta(hours=23, minutes=59), start + timedelta(hours=3))
    return Session(id="s1", name="Session 1", start=start.strftime("%H:%M"), end=end.strftime("%H:%M"))


class Drawings:
    """The same few drawings are used again, each photo is still its own file."""

    def __init__(self, clinic: Clinic, rnd: random.Random):
        self.clinic, self.rnd, self.sheets = clinic, rnd, {}

    def picture(self, doc: Person, p: Patient, day) -> str:
        k = (doc.id, p.id, day)
        if k not in self.sheets:
            self.sheets[k] = paper(self.clinic.name, doc.name, p.name, f"{p.age} / {p.sex}", service.say_day(day), self.rnd, service.conf(self.clinic).look.colour)
        return photos.save(self.sheets[k], self.clinic.id)[0]


def old_visits(s: Db, clinic: Clinic, first: Person, second: Person | None, pats: list[Patient], real: datetime, draw: Drawings) -> None:
    for i, p in enumerate(pats[:20]):
        doc = first if i % 3 or second is None or p.name == "Karthik" else second
        for k in range(5 if p.name == "Karthik" else draw.rnd.randint(0, 3)):
            day = (real - timedelta(days=21 + k * 74 + i)).date()
            s.add(Slip(clinic_id=clinic.id, doctor_id=doc.id, patient_id=p.id, visit_id=None, kind="slip" if k < 3 else "old", day=day,
                       page=1, file=draw.picture(doc, p, day), added=datetime.combine(day, real.time()), from_patient=k == 3, star=False))


def old_weeks(s: Db, clinic: Clinic, doctors: list[Person], real: datetime, rnd: random.Random) -> None:
    past = [Patient(clinic_id=clinic.id, name=f"{i} {n}", age=rnd.randint(4, 78), sex=x, phone=f"97900{k * 97 + j:05d}", lang="ta", created=real - timedelta(days=60))
            for k, (n, _, x) in enumerate(NAMES) for j, i in enumerate(("S.", "M.", "P.", "V.", "J."))]
    s.add_all(past)
    s.flush()
    history(s, clinic, doctors[:2], past, real, rnd)


def tokens(s: Db, clinic: Clinic, doctors: list[Person], pats: list[Patient], day, sid: str) -> dict[int, list[Visit]]:
    """Everybody books today, by all ways."""
    first, second = doctors[0], doctors[1] if len(doctors) > 1 else None
    order: dict[int, list[Visit]] = {d.id: [] for d in doctors[:2]}
    for i, p in enumerate(pats):
        doc = first if second is None or (i < 20 and p.name != "Mani") else second
        v, _ = service.book(s, clinic, doc.id, day, sid, ("whatsapp", "call", "whatsapp", "online")[i % 4], patient=p)
        v.reason = REASONS[i % len(REASONS)]
        order[doc.id].append(v)
    order[first.id][0].reason = REASONS[0]
    return order


def play(s: Db, clinic: Clinic, doc: Person, busy: bool, mine: list[Visit], hours: tuple[datetime, datetime], rnd: random.Random, at) -> None:
    """The line of one doctor until now: people arrive, go in and come out."""
    day, sid, (start, real) = mine[0].day, mine[0].session, hours
    for i, v in enumerate(mine[:13 if busy else 9]):
        if i == (4 if busy else 0):             # one person is missing in each line, to try the late rule
            continue
        at(start - timedelta(minutes=12) + timedelta(minutes=2 * i))
        service.arrive(s, clinic, v)
    t = start
    for _ in range(7 if busy else 0):
        t += min(timedelta(minutes=rnd.randint(4, 7)), (real - start) / 7)
        t = t.replace(microsecond=0)
        at(t)
        cur = service.inside(service.visits(s, doc, day, sid))
        service.call_next(s, clinic, doc, cur.id if cur else None)
        s.flush()
    out = [v for v in service.visits(s, doc, day, sid) if v.state == "counter"]
    for v in out:                               # the last one is still at the counter
        if not (busy and v.number == max(x.number for x in out)):
            at(v.out_at + timedelta(minutes=3))
            service.finish(s, clinic, v, service.fee_for(s, v), rnd.choice(["cash", "upi", "upi"]), day + timedelta(days=14) if v.id % 2 else None, "given")


def photographed(s: Db, clinic: Clinic, first: Person, second: Person | None, seen: list[Visit], real: datetime, draw: Drawings) -> None:
    day = real.date()
    for n, v in enumerate(seen):                    # all photographed except two, to show the reminder
        v.patient.consent, v.patient.consent_at = "yes", real
        if n % 5:
            doc = first if v.doctor_id == first.id else second
            s.add(Slip(clinic_id=clinic.id, doctor_id=doc.id, patient_id=v.patient_id, visit_id=v.id, kind="slip", day=day, page=1, file=draw.picture(doc, v.patient, day), added=real))


def fill(s: Db, clinic: Clinic, doctors: list[Person], real: datetime, past_weeks: bool = True) -> None:
    """Old visits, slips and a session that runs since 50 minutes, played through the real rules.

    With two doctors the first one is busy, and the second one has not arrived yet.
    """
    rnd = random.Random(7)
    midnight = datetime.combine(real.date(), datetime.min.time())
    start = datetime.combine(real.date(), datetime.strptime(service.conf(clinic).sessions[0].start, "%H:%M").time())
    first, second = doctors[0], doctors[1] if len(doctors) > 1 else None
    draw = Drawings(clinic, rnd)
    pats = [Patient(clinic_id=clinic.id, name=n, age=a, sex=x, phone=f"98400{10000 + i * 137:05d}", lang=("ta", "ta", "te", "en")[i % 4],
                    created=real - timedelta(days=200), allergy="Penicillin" if n == "Karthik" else "", old_done=i % 3 == 0) for i, (n, a, x) in enumerate(NAMES)]
    s.add_all(pats)
    s.flush()
    old_visits(s, clinic, first, second, pats, real, draw)
    if past_weeks:
        old_weeks(s, clinic, doctors, real, rnd)
    day, sid = real.date(), "s1"

    def at(t: datetime) -> None:                        # never yesterday and never the future, even at midnight
        clock.playing.set(max(midnight, min(t, real)))
    before = clock.playing.get()
    try:
        at(start - timedelta(minutes=40))
        order = tokens(s, clinic, doctors, pats, day, sid)
        for doc in doctors[:2]:
            play(s, clinic, doc, doc is first, order[doc.id], (start, real), rnd, at)
        clock.playing.set(real)
        seen = [v for doc in doctors[:2] for v in service.visits(s, doc, day, sid) if v.state == "done"]
        photographed(s, clinic, first, second, seen, real, draw)
        service.arrive(s, clinic, next(v for v in order[first.id] if v.state == "booked"))
        some_new_things(s, clinic, first, pats, order[first.id], real)
        phone_calls(s, clinic, [v for v in order[first.id] if v.source == "call"], start - timedelta(minutes=48))
        s.flush()
    finally:
        clock.playing.set(before)


def some_new_things(s: Db, clinic: Clinic, doctor: Person, pats: list[Patient], line: list[Visit], real: datetime) -> None:
    """To try: two people with one name and no phone, a patient without WhatsApp who has to be called, and next visits that are asked for."""
    today, old = real.date(), real - timedelta(days=40)

    def was(p: Patient, back: int, nxt: date | None, number: int) -> Visit:
        at = datetime.combine(today - timedelta(days=back), datetime.min.time()) + timedelta(hours=18, minutes=number % 50)
        v = Visit(code=security.code(), clinic_id=clinic.id, doctor_id=doctor.id, patient=p, day=at.date(), session="s1", number=number, source="walkin", state="done", booked_at=at,
                  come_at=at, arrived_at=at, called_at=at, out_at=at + timedelta(minutes=6), done_at=at + timedelta(minutes=9), marks=[], told_come=True, paid_by="cash",
                  fee=service.doc_conf(doctor).fee, tablets="given", next_visit=nxt)
        s.add(v)
        return v
    a, b = (Patient(clinic_id=clinic.id, name="Murugan", age=age, sex="M", phone="", area=area, lang="ta", created=old, consent="yes") for age, area in ((71, "Anna Nagar"), (58, "Perambur")))
    c = Patient(clinic_id=clinic.id, name="Pushpa", age=66, sex="F", phone="9840022114", no_wa=True, area="Ayanavaram", lang="ta", created=old, consent="yes")
    s.add_all([a, b, c])
    s.flush()
    was(a, 22, None, 801)
    was(b, 15, None, 802)
    v = was(c, 28, today + timedelta(days=2), 803)
    v.reminded, v.answer = True, "call"
    v = was(pats[-1], 27, today + timedelta(days=3), 804)
    pats[-1].area = "Kolathur"
    for x in [v for v in line if v.state == "waiting"][-2:-1]:
        x.patient.age, x.patient.area = 74, "Villivakkam"           # a senior who waits


def remove(s: Db, clinic: Clinic) -> int:
    """Deletes a demo or a practice clinic with everything in it. A real clinic can never be deleted here.

    Returns the number of its folder, to be cleared with forget_files after the work is saved."""
    if not clinic.kind:
        raise RuntimeError("Only a demo or a practice clinic can be deleted")
    cid, people = clinic.id, select(Person.id).where(Person.clinic_id == clinic.id).scalar_subquery()
    s.flush()
    for t in reversed(Base.metadata.sorted_tables):
        if t.name == "clinics":
            continue
        if "clinic_id" in t.c:
            s.execute(delete(t).where(t.c.clinic_id == cid))
        elif "doctor_id" in t.c:
            s.execute(delete(t).where(t.c.doctor_id.in_(people)))
    s.expunge(clinic)
    s.execute(delete(Clinic).where(Clinic.id == cid))
    return cid


def phone_calls(s: Db, clinic: Clinic, booked: list[Visit], at: datetime) -> None:
    """The calls that led to these tokens, one caller who wants a person, and one missed call."""
    rows = [{"phone": v.patient.phone, "way": "talk", "state": "token", "visit_id": v.id, "name": v.patient.name, "check": i == 3} for i, v in enumerate(booked[:6])]
    rows[2:2] = [{"phone": "9840088801", "way": "talk", "state": "person"}, {"phone": "9840088802", "way": "missed", "state": "link", "sent": True}]
    for i, x in enumerate(rows):
        s.add(Call(clinic_id=clinic.id, ref=f"sample:{i}", at=at + timedelta(minutes=2 * i), **x))


def forget_files(cid: int) -> None:
    for place in (config.FILES, config.BACKUP_DIR / "files" if config.BACKUP_DIR else None):
        if place:
            shutil.rmtree(place / str(cid), ignore_errors=True)
