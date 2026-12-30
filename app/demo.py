"""The demo clinic on this computer: python start.py demo

Malar Clinic and everybody in it are invented. The timings are only this sample clinic's settings.
"""
from __future__ import annotations

import sys

from sqlalchemy import select

from . import clock, config, db, sample, security, service
from .models import Clinic, Person
from .settings import ClinicSettings, DoctorSettings


def seed(password: str = "malar-demo-1", pin: str = "2580", quiet: bool = False) -> None:
    real = clock.now()
    with db.work() as s:
        if s.scalar(select(Clinic).where(Clinic.username == "malar-clinic")):
            print("The demo clinic is already there.")
            return
        c = ClinicSettings(sessions=[sample.sitting(real)])
        c.booking.calls, c.queue.minutes_per_patient, c.booking.keep_walkin = True, 6, 5
        c.slip.warning = "Bring this slip every time."
        clinic = Clinic(username="malar-clinic", password=security.hide(password), name="Malar Clinic",
                        names={"ta": "மலர் கிளினிக்", "te": "మలర్ క్లినిక్"}, area="T. Nagar", settings=c.model_dump(mode="json"),
                        plan={"stage": "live", "tier": "premium", "calls_most": 1000}, created=real)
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
        service.log(s, clinic.id, "slip_design", real, people[4].id)
        sample.fill(s, clinic, people[:2], real)
    if not quiet:
        print(f"Demo clinic ready.\n  Clinic username: malar-clinic\n  Password: {password}\n  PIN for everyone in the demo: {pin}")


if __name__ == "__main__":
    db.setup()
    seed(*(sys.argv[1:3]))
    print("  Open", config.PUBLIC_URL)
