import os
import tempfile

os.environ["APP_DATA"] = tempfile.mkdtemp(prefix="vaani-test-")
os.environ.pop("APP_PUBLIC_URL", None)

from datetime import date, datetime  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import clock, db, guard, security  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, Clinic, Person  # noqa: E402
from app.settings import ClinicSettings, DoctorSettings, Session  # noqa: E402

DAY = date(2027, 1, 5)                  # a Tuesday
PIN = security.hide("2580")
PASSWORD = security.hide("open-sesame-9")


def at(clock_text: str, day: date = DAY) -> None:
    clock.fixed = datetime.combine(day, datetime.strptime(clock_text, "%H:%M").time())


@pytest.fixture
def clinic():
    """One clinic with odd timings on purpose, so nothing can depend on an evening clinic."""
    db.setup(os.environ.get("TEST_DATABASE_URL"))
    with db.engine.begin() as c:
        for t in reversed(Base.metadata.sorted_tables):
            c.execute(text(f"DELETE FROM {t.name}"))
    guard.hits.clear()
    guard.told.clear()
    at("07:00")
    ids = {}
    with db.work() as s:
        for n, user in enumerate(("one", "two")):
            conf = ClinicSettings(sessions=[Session(id="m", name="Morning", start="07:10", end="09:40", days=[1, 3]),
                                            Session(id="n", name="Noon", start="12:00", end="14:00")])
            conf.langs = ["en", "ta", "te"]
            conf.queue.minutes_per_patient = 6
            conf.booking.calls = True
            c = Clinic(username=user, password=PASSWORD, name=f"Clinic {user}", names={}, settings=conf.model_dump(mode="json"),
                       plan={}, created=clock.now())
            s.add(c)
            s.flush()
            for role, name, letter in (("doctor", "Dr. A", "A"), ("doctor", "Dr. B", "B"), ("desk", "Desk", ""), ("owner", "Owner", "")):
                p = Person(clinic_id=c.id, role=role, name=name, names={}, letter=letter, pin=PIN,
                           settings=DoctorSettings(fee=300, follow_up_fee=200, free_days=7).model_dump(mode="json") if role == "doctor" else {})
                s.add(p)
                s.flush()
                ids[f"{user}.{name}"] = p.id
            ids[user] = c.id
    yield ids
    clock.fixed = None


class Screen:
    """A laptop signed in to a clinic, and unlocked by one person."""

    def __init__(self, clinic: str, person: int | None):
        self.c = TestClient(app, headers={"X-App": "1"})
        assert self.c.post("/api/clinic/login", json={"username": clinic, "password": "open-sesame-9", "device": "test"}).status_code == 200
        if person:
            r = self.c.post("/api/pin", json={"person": person, "pin": "2580"})
            assert r.json()["ok"], r.text

    def get(self, url, code=200, **k):
        r = self.c.get(url, **k)
        assert r.status_code == code, r.text
        return r.json() if r.headers["content-type"].startswith("application/json") else r

    def post(self, url, json=None, code=200, **k):
        r = self.c.post(url, json=json if json is not None or k else {}, **k)
        assert r.status_code == code, r.text
        return r.json()


@pytest.fixture
def screens(clinic):
    return {"desk": Screen("one", clinic["one.Desk"]), "a": Screen("one", clinic["one.Dr. A"]), "b": Screen("one", clinic["one.Dr. B"]),
            "owner": Screen("one", clinic["one.Owner"]), "other": Screen("two", clinic["two.Desk"]), "other_a": Screen("two", clinic["two.Dr. A"])}
