"""An invented clinic with invented patients, to try the app: python -m vaani.demo

Every name here is made up. The timings are only this sample clinic's settings.
"""
from __future__ import annotations

import io
import random
import sys
from datetime import datetime, timedelta

from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import select

from . import clock, config, db, photos, security, service
from .models import Clinic, Patient, Person, Slip, Visit
from .settings import ClinicSettings, DoctorSettings, Session

NAMES = [("Karthik", 34, "M"), ("Suresh", 52, "M"), ("Lakshmi", 29, "F"), ("Imran", 38, "M"), ("Meena", 61, "F"), ("Joseph", 45, "M"),
         ("Divya", 24, "F"), ("Divakar", 41, "M"), ("Fathima", 36, "F"), ("Prakash", 57, "M"), ("Venkatasubramanian", 68, "M"),
         ("Revathi", 33, "F"), ("Stephen", 50, "M"), ("Anitha", 27, "F"), ("Gopal", 59, "M"), ("Shanthi", 48, "F"), ("Peter", 31, "M"),
         ("Yamuna", 43, "F"), ("Rahim", 65, "M"), ("Kavya", 22, "F"), ("Selvam", 44, "M"), ("Rani", 39, "F"), ("Basheer", 55, "M"),
         ("Geetha", 30, "F"), ("Victor", 47, "M"), ("Kala", 52, "F"), ("Arun", 36, "M"), ("Nirmala", 58, "F"), ("Mani", 63, "M"),
         ("Ramesh", 47, "M"), ("Deepa", 35, "F"), ("Murugan", 60, "M"), ("Salma", 28, "F"), ("David", 40, "M")]
REASONS = ["Itching on both arms for 4 days", "Fever since yesterday", "Review of last visit", "Cough for one week", "Back pain", "Rash on the neck"]


def paper(clinic: str, doctor: str, name: str, age: str, day: str, rnd: random.Random) -> bytes:
    """A made up handwritten slip, so the doctor's page has something to show."""
    im = Image.new("RGB", (1000, 1414), "#fffefa")
    d = ImageDraw.Draw(im)

    def font(size: int):
        return ImageFont.load_default(size)
    d.text((60, 50), clinic.upper(), "#0F5A48", font(54))
    d.text((60, 122), doctor, "#3a4a44", font(26))
    d.line((60, 175, 940, 175), "#0F5A48", 4)
    d.text((60, 200), name, "#13211C", font(38))
    d.text((60, 250), age, "#13211C", font(26))
    d.text((720, 206), day, "#13211C", font(28))
    for i in range(9):
        d.line((60, 330 + i * 100, 940, 330 + i * 100), "#7FA598", 2)
    for x in (60, 120, 600, 690, 780, 870, 940):
        d.line((x, 330, x, 1130), "#7FA598", 2)
    for x, t in ((135, "Medicine"), (612, "Morn"), (702, "Noon"), (792, "Night"), (884, "Qty")):
        d.text((x, 365), t, "#0F5A48", font(24))
    for i in range(rnd.randint(2, 4)):                      # pen strokes, on purpose not readable as a real tablet
        y, pts = 480 + i * 100, []
        for k in range(rnd.randint(26, 44)):
            pts.append((140 + k * 10, y + rnd.randint(-17, 17)))
        d.line(pts, "#23408f", 4, joint="curve")
        for x in (640, 730, 820, 900):
            d.text((x, y - 18), rnd.choice("011"), "#23408f", font(36))
    d.line([(690 + k * 12, 1230 + rnd.randint(-26, 26)) for k in range(18)], "#23408f", 5, joint="curve")
    d.text((770, 1290), "Sign", "#0F5A48", font(24))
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


def seed(password: str = "malar-demo-1", pin: str = "2580", quiet: bool = False) -> None:
    rnd = random.Random(7)
    real = clock.now()
    with db.work() as s:
        if s.scalar(select(Clinic).where(Clinic.username == "malar-clinic")):
            print("The demo clinic is already there.")
            return
        # the sample session began 50 minutes ago, whatever the time is now, and stays inside today
        midnight = datetime.combine(real.date(), datetime.min.time())
        start = max(midnight, (real - timedelta(minutes=50)).replace(second=0))
        end = min(midnight + timedelta(hours=23, minutes=59), start + timedelta(hours=3))
        c = ClinicSettings(sessions=[Session(id="s1", name="Session 1", start=start.strftime("%H:%M"), end=end.strftime("%H:%M"))])
        c.booking.calls, c.queue.minutes_per_patient, c.booking.keep_walkin = True, 6, 5
        c.slip.warning = "Bring this slip every time."
        clinic = Clinic(username="malar-clinic", password=security.hide(password), name="Malar Clinic",
                        names={"ta": "மலர் கிளினிக்", "te": "మలర్ క్లినిక్"}, area="T. Nagar", settings=c.model_dump(mode="json"),
                        plan={"stage": "live"}, created=real)
        s.add(clinic)
        s.flush()
        hidden = security.hide(pin)
        people = [Person(clinic_id=clinic.id, role="doctor", name="Dr. A. Kavitha", names={"ta": "டாக்டர் அ. கவிதா", "te": "డాక్టర్ ఎ. కవిత"},
                         treats="Skin", degree="M.B.B.S.", reg_no="SAMPLE-1", room="1", letter="A", pin=hidden,
                         settings=DoctorSettings(fee=300, follow_up_fee=200, free_days=7).model_dump(mode="json")),
                  Person(clinic_id=clinic.id, role="doctor", name="Dr. R. Senthil", names={"ta": "டாக்டர் ர. செந்தில்", "te": "డాక్టర్ ఆర్. సెంథిల్"},
                         treats="General", degree="M.B.B.S.", reg_no="SAMPLE-2", room="2", letter="B", pin=hidden,
                         settings=DoctorSettings(fee=200, minutes_per_patient=5).model_dump(mode="json")),
                  Person(clinic_id=clinic.id, role="desk", name="Selvi", names={}, pin=hidden, settings={}),
                  Person(clinic_id=clinic.id, role="desk", name="Raja", names={}, pin=hidden, settings={}),
                  Person(clinic_id=clinic.id, role="owner", name="Clinic owner", names={}, pin=hidden, settings={})]
        s.add_all(people)
        s.flush()
        kavitha, senthil = people[0], people[1]
        service.log(s, clinic.id, "slip_design", real, people[4].id)
        pats = []
        for i, (n, a, x) in enumerate(NAMES):
            p = Patient(clinic_id=clinic.id, name=n, age=a, sex=x, phone=f"98400{10000 + i * 137:05d}", lang=("ta", "ta", "te", "en")[i % 4],
                        created=real - timedelta(days=200), allergy="Penicillin" if n == "Karthik" else "", old_done=i % 3 == 0)
            pats.append(p)
        s.add_all(pats)
        s.flush()
        for i, p in enumerate(pats[:20]):                   # old visits
            doc = kavitha if i % 3 else senthil
            if p.name == "Karthik":
                doc = kavitha
            for k in range(5 if p.name == "Karthik" else rnd.randint(0, 3)):
                day = (real - timedelta(days=21 + k * 74 + i)).date()
                name, _ = photos.save(paper(clinic.name, doc.name, p.name, f"{p.age} / {p.sex}", service.say_day(day), rnd), clinic.id)
                s.add(Slip(clinic_id=clinic.id, doctor_id=doc.id, patient_id=p.id, visit_id=None, kind="slip" if k < 3 else "old", day=day,
                           page=1, file=name, added=datetime.combine(day, real.time()), from_patient=k == 3, star=False))
        past = [Patient(clinic_id=clinic.id, name=f"{i} {n}", age=rnd.randint(4, 78), sex=x, phone=f"97900{k * 97 + j:05d}", lang="ta", created=real - timedelta(days=60))
                for k, (n, _, x) in enumerate(NAMES) for j, i in enumerate(("S.", "M.", "P.", "V.", "J."))]
        s.add_all(past)
        s.flush()
        history(s, clinic, people[:2], past, real, rnd)
        # today, played through the real rules minute by minute
        day, sid = start.date(), "s1"

        def at(t: datetime) -> datetime:                    # never yesterday and never the future, even at midnight
            return max(midnight, min(t, real))
        clock.fixed = at(start - timedelta(minutes=40))
        made: dict[int, list[Visit]] = {kavitha.id: [], senthil.id: []}
        for i, p in enumerate(pats):
            doc = kavitha if (i < 20 and p.name != "Mani") else senthil
            src = ("whatsapp", "call", "whatsapp", "online")[i % 4]
            v, _ = service.book(s, clinic, doc.id, day, sid, src, patient=p)
            v.reason = REASONS[i % len(REASONS)]
            made[doc.id].append(v)
        k0 = made[kavitha.id][0]
        k0.reason = REASONS[0]
        order = {d: list(v) for d, v in made.items()}
        # Karthik gets a later token so he is inside when the demo opens
        for d, doc in ((kavitha.id, kavitha), (senthil.id, senthil)):
            queue = order[d]
            here = 13 if d == kavitha.id else 9
            skip = {4} if d == kavitha.id else {0}      # B1 is missing, and Dr. Senthil has not arrived: press "Doctor arrived"
            for i, v in enumerate(queue[:here]):
                if i in skip:
                    continue
                clock.fixed = at(start - timedelta(minutes=12) + timedelta(minutes=2 * i))
                service.arrive(s, clinic, v)
            t = start
            for _ in range(7 if d == kavitha.id else 0):
                t += min(timedelta(minutes=rnd.randint(4, 7)), (real - start) / 7)
                clock.fixed = t = t.replace(microsecond=0)
                todays = service.visits(s, doc, day, sid)
                cur = service.inside(todays)
                service.call_next(s, clinic, doc, cur.id if cur else None)
                s.flush()
            for v in service.visits(s, doc, day, sid):
                if v.state == "counter" and not (d == kavitha.id and v.number == max(x.number for x in service.visits(s, doc, day, sid) if x.state == "counter")):
                    clock.fixed = at(v.out_at + timedelta(minutes=3))
                    fee = service.fee_for(s, v)
                    service.finish(s, clinic, v, fee, rnd.choice(["cash", "upi", "upi"]), day + timedelta(days=14) if v.id % 2 else None, "given")
        clock.fixed = real
        seen = [v for d, doc in ((kavitha.id, kavitha), (senthil.id, senthil)) for v in service.visits(s, doc, day, sid) if v.state == "done"]
        for n, v in enumerate(seen):                        # all photographed except two, to show the reminder
            v.patient.consent, v.patient.consent_at = "yes", real
            if n % 5:
                doc = kavitha if v.doctor_id == kavitha.id else senthil
                name, _ = photos.save(paper(clinic.name, doc.name, v.patient.name, f"{v.patient.age} / {v.patient.sex}", service.say_day(day), rnd), clinic.id)
                s.add(Slip(clinic_id=clinic.id, doctor_id=doc.id, patient_id=v.patient_id, visit_id=v.id, kind="slip", day=day, page=1, file=name, added=real))
        late = next(v for v in order[kavitha.id] if v.state == "booked")
        service.arrive(s, clinic, late)
        clock.fixed = None
    if not quiet:
        print(f"Demo clinic ready.\n  Clinic username: malar-clinic\n  Password: {password}\n  PIN for everyone in the demo: {pin}")


if __name__ == "__main__":
    db.setup()
    seed(*(sys.argv[1:3]))
    print("  Open", config.PUBLIC_URL)
