"""Work that happens by itself: reminders, people who did not come, the daily numbers, and sending messages."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

import httpx
from sqlalchemy import delete, select, update

from . import again, backup, calls, clock, config, db, live, photos, records, reports, sample, service, whatsapp
from .models import Camera, Clinic, Code, Device, Forget, Log, Message, Patient, Person, PrintJob, Visit
from .settings import minutes, sessions_on

log = logging.getLogger("app.jobs")


def reminders(s, clinic: Clinic, now: datetime) -> int:
    return again.reminders(s, clinic, now)


def birthdays(s, clinic: Clinic, now: datetime) -> None:
    """An age that was written a year ago is one year more today."""
    today, rows = now.date(), (Patient.clinic_id == clinic.id, Patient.age.is_not(None))
    s.execute(update(Patient).where(*rows, Patient.aged.is_(None)).values(aged=today))
    for p in s.scalars(select(Patient).where(*rows, Patient.aged <= today - timedelta(days=365)).limit(500)):
        years = (today - p.aged).days // 365
        day = p.aged + timedelta(days=365 * years)
        p.age = min(120, p.age + years)
        p.aged = day


def close_sessions(s, clinic: Clinic, now: datetime) -> int:
    """Three hours after a session, whoever did not come is marked, and gets one message."""
    n = 0
    c = service.conf(clinic)
    for v in s.scalars(select(Visit).where(Visit.clinic_id == clinic.id, Visit.state.in_(service.OPEN), Visit.day <= now.date())):
        if v.day == now.date():
            d = s.get_one(Person, v.doctor_id)
            x = next((y for y in sessions_on(v.day, c, service.doc_conf(d)) if y.id == v.session), None)
            if x is None or now.hour * 60 + now.minute < minutes(x.end) + 180:
                continue
        was, v.state = v.state, "missed" if v.state in ("booked", "waiting") else "done"
        if was == "booked" and v.day >= now.date() - timedelta(days=1):
            service.tell(s, clinic, v, "missed", now)
        n += 1
    return n


def daily_numbers(s, clinic: Clinic, now: datetime) -> int:
    at = service.conf(clinic).screen.report_time
    if at is None or now.strftime("%H:%M") < at:
        return 0
    start = datetime.combine(now.date(), datetime.min.time())
    if s.scalar(select(Log.id).where(Log.clinic_id == clinic.id, Log.what == "report", Log.at >= start).limit(1)):
        return 0
    service.log(s, clinic.id, "report", now)
    n = 0
    for d in service.doctors_of(s, clinic):
        x = reports.numbers(reports.rows_of(s, clinic, now.date(), now.date(), d.id))
        if x["booked"] and d.phone:
            s.add(Message(clinic_id=clinic.id, phone=d.phone, kind="report", state="test" if service.testing(clinic) else "waiting", at=now,
                          text=f"{clinic.name}, {service.say_day(now.date())}\nBooked {x['booked']}, came {x['came']}, did not come {x['missed']}\n"
                               f"Collected ₹{x['collected']:,} (cash ₹{x['cash']:,}, UPI ₹{x['upi']:,})"))
            n += 1
    return n


def once() -> int:
    """One round for every clinic. A problem in one clinic never stops the others."""
    with db.work() as s:
        ids = list(s.scalars(select(Clinic.id).where(Clinic.active, Clinic.kind == "")))
    total = tidy()
    for cid in ids:
        try:
            with db.work() as s:
                clinic = s.get_one(Clinic, cid)
                now = service.now_at(clinic)
                closed = close_sessions(s, clinic, now)
                n = closed + reminders(s, clinic, now) + daily_numbers(s, clinic, now)
                birthdays(s, clinic, now)
                calls.forget_old(s, clinic, now)
                s.execute(delete(Camera).where(Camera.clinic_id == cid, Camera.ends < now))
                s.execute(delete(PrintJob).where(PrintJob.clinic_id == cid, PrintJob.at < now - timedelta(days=1)))
                s.execute(delete(Device).where(Device.clinic_id == cid, Device.seen < now - timedelta(days=180)))
                s.execute(delete(Code).where(Code.ends < now - timedelta(days=1)))
            n += forget(cid, now)
            total += n
            if closed:
                live.ring(cid)
        except Exception:
            log.exception("the background work of clinic %s failed", cid)
    return total


def tidy() -> int:
    """Demo and practice clinics whose time is over disappear, with every photo."""
    with db.work() as s:
        gone = [sample.remove(s, c) for c in list(s.scalars(select(Clinic).where(Clinic.kind != "", Clinic.ends < clock.now())))]
    for cid in gone:
        sample.forget_files(cid)
    return len(gone)


def forget(cid: int, now: datetime) -> int:
    """Patients whose data a doctor asked to delete, after the week of waiting."""
    with db.work() as s:
        due = list(s.scalars(select(Forget).join(Person, Forget.doctor_id == Person.id).where(Person.clinic_id == cid, Forget.on <= now.date())))
        files = [name for f in due for name in records.forget_now(s, f)]
    photos.remove(files)                # only after the database is saved
    return len(due)


async def forever() -> None:
    last = 0.0
    with httpx.Client(timeout=15) as client:
        while True:
            try:
                now = asyncio.get_running_loop().time()
                if now - last > 45:
                    last = now
                    await asyncio.to_thread(once)
                    await asyncio.to_thread(backup.make)
                if config.MESSAGE_MODE == "live":
                    await asyncio.to_thread(whatsapp.send_waiting, client)
            except Exception:
                log.exception("background work failed")
            await asyncio.sleep(3)
