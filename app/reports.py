"""Numbers of one day, and the monthly proof. Counts and money only, never an illness."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as Db

from . import service
from .models import Clinic, Person, Slip, Visit

SOURCES = ("whatsapp", "call", "online", "walkin")


def rows_of(s: Db, clinic: Clinic, first: date, last: date, doctor: int | None = None) -> list[Visit]:
    q = select(Visit).where(Visit.clinic_id == clinic.id, Visit.day >= first, Visit.day <= last)
    return list(s.scalars(q.where(Visit.doctor_id == doctor) if doctor else q))


def numbers(rows: list[Visit]) -> dict:
    live = [v for v in rows if v.state != "cancelled"]
    came = [v for v in live if v.arrived_at]
    seen = [v for v in live if v.out_at or v.state == "done"]
    waits = [(v.called_at - v.arrived_at).total_seconds() / 60 for v in seen if v.called_at and v.arrived_at and v.called_at >= v.arrived_at]
    done = [v for v in live if v.state == "done"]
    cash = sum(v.fee or 0 for v in done if v.paid_by == "cash")
    upi = sum(v.fee or 0 for v in done if v.paid_by == "upi")
    return {"booked": len(live), "came": len(came), "missed": len([v for v in live if v.state == "missed"]), "seen": len(seen),
            "cancelled": len(rows) - len(live), "wait": round(sum(waits) / len(waits)) if waits else None, "cash": cash, "upi": upi,
            "collected": cash + upi, "free": len([v for v in done if v.paid_by == "free"]), "filled": len([v for v in live if v.filled]),
            "source": {k: len([v for v in live if v.source == k]) for k in SOURCES}}


def day_report(s: Db, clinic: Clinic, day: date, doctor: int | None, names: bool) -> dict:
    """`names` only for the front desk and the doctor. The owner gets numbers."""
    rows = rows_of(s, clinic, day, day, doctor)
    out = {"day": service.say_day(day), "iso": day.isoformat(), "total": numbers(rows), "week": [], "doctors": []}
    for d in service.doctors_of(s, clinic):
        if doctor in (None, d.id):
            out["doctors"].append({"id": d.id, "name": d.name, "letter": d.letter} | numbers([v for v in rows if v.doctor_id == d.id]))
    back, n = day, 0
    past = rows_of(s, clinic, day - timedelta(days=27), day, doctor)
    while n < 28 and len(out["week"]) < 7:
        x = [v for v in past if v.day == back and v.state != "cancelled"]
        if x or back == day:
            out["week"].insert(0, {"day": f"{back.strftime('%a')} {back.day}", "came": len([v for v in x if v.arrived_at]),
                                   "missed": len([v for v in x if v.state == "missed"])})
        back, n = back - timedelta(days=1), n + 1
    if names:
        ds = {d.id: d for d in s.scalars(select(Person).where(Person.clinic_id == clinic.id))}
        photo = set(s.scalars(select(Slip.visit_id).where(Slip.clinic_id == clinic.id, Slip.kind == "slip", Slip.day == day)))
        later = set(s.scalars(select(Visit.patient_id).where(Visit.clinic_id == clinic.id, Visit.day > day, Visit.state.in_(service.ALIVE))))

        def show(v: Visit) -> dict:
            return {"id": v.id, "token": service.token(ds[v.doctor_id], v.number), "name": v.patient.name, "phone": v.patient.phone,
                    "again": v.patient_id in later}
        out["missed"] = [show(v) for v in rows if v.state == "missed"]
        out["no_photo"] = [show(v) for v in rows if v.state in ("done", "counter") and v.id not in photo]
        out["no_tablets"] = [show(v) for v in rows if v.state == "done" and v.tablets == "left"]
        out["open"] = [show(v) for v in rows if v.state in ("counter", "test")]
    return out


def proof(s: Db, clinic: Clinic, month: date) -> dict:
    """What the app did for the clinic in one month."""
    first = month.replace(day=1)
    last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    rows = rows_of(s, clinic, first, last)
    before = rows_of(s, clinic, first - timedelta(days=400), last)
    asked: dict[int, list[date]] = {}
    for v in before:
        if v.reminded and v.next_visit:
            asked.setdefault(v.patient_id, []).append(v.next_visit)
    back = {v.patient_id for v in rows if v.arrived_at and any(-3 <= (v.day - d).days <= 14 for d in asked.get(v.patient_id, []))}
    n = numbers(rows)
    auto = n["source"]["whatsapp"] + n["source"]["call"] + n["source"]["online"]
    days = {v.day for v in rows if v.arrived_at}
    patients = {v.patient_id for v in rows if v.arrived_at}
    seen_before = {v.patient_id for v in before if v.arrived_at and v.day < first}
    return {"month": first.strftime("%B %Y"), "iso": first.isoformat()[:7], "auto": auto, "back": len(back), "clinic_days": len(days),
            "patients": len(patients), "new": len(patients - seen_before)} | n
