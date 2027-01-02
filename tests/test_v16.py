"""1.6: locked names, the second code, limits, own paper, phone scan and print, branches."""
import re
import time

import pytest
from conftest import DAY, Screen, at
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from test_app import book, change
from test_v11 import phone

from app import admin as admin_page
from app import branches, calls, db, guard, security, service, upgrade, vault, whatsapp
from app.main import app
from app.models import Clinic, Message, Patient, Person, Slip, Visit

A = "9840012345"


@pytest.fixture
def screens(clinic):
    return {"desk": Screen("one", clinic["one.Desk"]), "a": Screen("one", clinic["one.Dr. A"]), "owner": Screen("one", clinic["one.Owner"]), "other": Screen("two", clinic["two.Desk"])}


# ---------------------------------------------------------------- names and phones are locked in the database
def test_names_and_phones_cannot_be_read_in_the_database(clinic, screens):
    book(clinic, 1, name="Kamala Devi", phone=A)
    with db.engine.begin() as con:
        everything = str([con.execute(text(f"SELECT * FROM {t}")).all() for t in ("patients", "messages", "chats", "visits", "calls", "codes")])
    assert "Kamala" not in everything and A not in everything and vault.WORD in everything
    desk = screens["desk"]
    for q in ("kamala", "DEVI", "0012", A):                 # searching for a part still works
        assert [r["name"] for r in desk.get(f"/api/patients?q={q}")["rows"]] == ["Kamala Devi"], q
    assert desk.get("/api/patients?q=nobody")["rows"] == []


def test_old_data_is_locked_by_the_upgrade(clinic):
    book(clinic, 1, name="Mala", phone=A)
    with db.engine.begin() as con:                          # as version 1.5 wrote it
        con.execute(text("UPDATE patients SET name = 'Mala', phone = :p"), {"p": A})
        con.execute(text("UPDATE visits SET marks = '[]', reason = 'fever'"))
        con.execute(text("DELETE FROM meta WHERE key = 'data'"))
        con.execute(text("INSERT INTO meta (key, value) VALUES ('data', '2')"))
    upgrade.run(db.engine)
    with db.engine.begin() as con:
        assert con.execute(text("SELECT name FROM patients")).scalar().startswith(vault.WORD)
    with db.work() as s:
        p = s.scalar(select(Patient).where(Patient.phone == A))
        v = s.scalar(select(Visit))
        assert p.name == "Mala" and v.reason == "fever" and v.marks == []


# ---------------------------------------------------------------- the All clinics login
def admin(password="a-long-password", code="", want=200):
    c = TestClient(app, headers={"X-App": "1"})
    r = c.post("/api/admin/login", json={"username": "elijah", "password": password, "code": code})
    assert r.status_code == want, r.text
    return c, r.json()


def test_second_code(clinic, monkeypatch):
    now = [1_800_000_000]
    monkeypatch.setattr(time, "time", lambda: now[0])
    admin_page.make("elijah", "a-long-password")
    c, _ = admin()
    new = c.post("/api/admin/second/new", json={}).json()
    assert c.post("/api/admin/second/on", json={"code": "000000"}).status_code == 400
    code = lambda: security.second_code(new["secret"], int(now[0]) // 30)
    assert c.post("/api/admin/second/on", json={"code": code()}).json()["on"]
    out, r = admin()
    assert r == {"ok": False, "need": "code"} and out.get("/api/admin/clinics").status_code == 401      # the password alone opens nothing
    now[0] += 30
    admin(code="000000", want=401)
    good = code()
    admin(code=good)
    admin(code=good, want=401)                              # the same code works only once
    now[0] += 60
    c, _ = admin(code=code())
    now[0] += 30
    assert c.post("/api/admin/second/off", json={"code": code()}).json()["on"] is False
    # the known example of the standard, so every authenticator app agrees
    assert security.second_code("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", 59 // 30) == "287082"


def test_lost_phone(clinic):
    admin_page.make("elijah", "a-long-password")
    c, _ = admin()
    s = c.post("/api/admin/second/new", json={}).json()["secret"]
    c.post("/api/admin/second/on", json={"code": security.second_code(s, int(time.time()) // 30)})
    admin_page.make("elijah", "another-password")           # sudo clinturn password
    assert admin("another-password")[1] == {"ok": True}


def test_too_many_sign_ins_wait_and_tell_elijah(clinic, monkeypatch):
    told = []
    monkeypatch.setattr(guard, "alarm", lambda kind, words: told.append(kind))
    c = TestClient(app, headers={"X-App": "1"})
    codes = [c.post("/api/clinic/login", json={"username": f"x{i}", "password": "no"}).status_code for i in range(42)]
    assert codes == [401] * 40 + [429] * 2 and told == ["wrong:clinic"]
    assert c.post("/api/clinic/login", content=b"x" * 2_000_000, headers={"content-type": "application/json"}).status_code == 413


def test_booking_codes_have_a_limit(clinic, monkeypatch):
    from app import public
    monkeypatch.setattr(public, "CODES_AN_HOUR", 2)
    c = TestClient(app, headers={"X-App": "1"})
    with db.work() as s:
        code = s.get(Clinic, clinic["one"]).code
    body = {"doctor": clinic["one.Dr. A"], "day": DAY.isoformat(), "session": "m", "name": "Mala", "age": 30}
    got = [c.post(f"/api/open/clinic/{code}/ask", json=body | {"phone": f"98400123{i:02d}"}).status_code for i in range(3)]
    assert got == [200, 200, 429]


# ---------------------------------------------------------------- the clinic's own paper
def test_own_paper(clinic, screens):
    o, desk = screens["owner"], screens["desk"]
    d = o.get("/api/print-test")["design"] | {"paper": "OWN", "own_w": 120, "own_h": 170, "scale": 90}
    o.c.put("/api/slip-design", json={"doctor": 0, "design": d})
    bad = o.c.put("/api/slip-design", json={"doctor": 0, "design": d})
    assert bad.status_code == 422                           # the QR and the warning hang over this paper
    for k, f in d["fields"].items():
        f["mode"] = "print" if k in ("name", "age") else "paper"
        f["x"], f["y"] = min(f["x"], 60), min(f["y"], 150)
    assert o.c.put("/api/slip-design", json={"doctor": 0, "design": d}).status_code == 200
    v = book(clinic, 1)
    got = desk.get(f"/api/visit/{v}/print")
    assert got["mm"] == [120, 170] and [k for k, f in got["design"]["fields"].items() if f["mode"] == "print"] == ["name", "age"]
    assert o.c.put("/api/slip-design", json={"doctor": 0, "design": d | {"own_w": 20}}).status_code == 422


# ---------------------------------------------------------------- the phone scans, the laptop prints
def scan(c, clinic, v):
    with db.work() as s:
        code = s.get(Visit, v).code
    return c.post("/api/cam/scan", json={"code": f"https://x/t/{code}"})


def test_phone_asks_then_the_laptop_prints_once(clinic, screens):
    desk, v = screens["desk"], book(clinic, 1)
    p = phone(desk.post("/api/camera")["url"])
    got = scan(p, clinic, v).json()
    assert (got["token"], got["new"], got["print"], got["job"]) == ("A1", True, "phone", None) and "phone" not in {k for k in got if k != "print"}
    assert desk.get("/api/desk")["jobs"] == []              # nothing prints before somebody pressed Print
    j = p.post("/api/cam/print", json={"visit": v}).json()["job"]
    assert p.post("/api/cam/print", json={"visit": v}).json()["job"] == j       # pressed twice: one slip
    assert [(x["id"], x["ask"], x["token"]) for x in desk.get("/api/desk")["jobs"]] == [(j, False, "A1")]
    second = Screen("one", clinic["one.Desk"])
    second.post(f"/api/print-jobs/{j}/take", code=409)      # another laptop of the clinic does not print it
    got = desk.post(f"/api/print-jobs/{j}/take")
    assert got["new"] and got["slip"]["token"] == "A1" and p.get(f"/api/cam/job/{j}").json()["state"] == "printing"
    desk.post(f"/api/print-jobs/{j}/take", code=409)
    desk.post(f"/api/print-jobs/{j}/end", {"ok": True})
    assert p.get(f"/api/cam/job/{j}").json()["state"] == "done" and desk.get("/api/desk")["jobs"] == []
    with db.work() as s:
        assert s.get(Visit, v).state == "waiting"
    again = scan(p, clinic, v).json()                       # the same QR again
    assert not again["new"] and again["at"] and p.post("/api/cam/print", json={"visit": v}).status_code == 409
    at("07:20")
    assert p.post("/api/cam/print", json={"visit": v, "again": True}).status_code == 200


@pytest.mark.parametrize("how, ask", [("direct", False), ("laptop", True)])
def test_other_ways_to_print(clinic, screens, how, ask):
    change(clinic, lambda c: setattr(c.screen, "phone_print", how))
    desk, v = screens["desk"], book(clinic, 1)
    p = phone(desk.post("/api/camera")["url"])
    j = scan(p, clinic, v).json()["job"]
    assert [(x["id"], x["ask"]) for x in desk.get("/api/desk")["jobs"]] == [(j, ask)]
    if ask:                                                 # "Not now" on the laptop
        desk.post(f"/api/print-jobs/{j}/end", {"ok": False})
        assert p.get(f"/api/cam/job/{j}").json()["state"] == "no"
        with db.work() as s:
            assert s.get(Visit, v).state == "booked"
    else:                                                   # the laptop is off, somebody wrote it by hand
        assert p.post(f"/api/cam/job/{j}/stop", json={}).json()["state"] == "no"
    assert desk.get("/api/desk")["jobs"] == []


def test_phone_scans_only_its_own_clinic(clinic, screens):
    p = phone(screens["other"].post("/api/camera")["url"])
    v = book(clinic, 1)
    assert scan(p, clinic, v).status_code == 404 and p.post("/api/cam/print", json={"visit": v}).status_code == 404
    mine = phone(screens["desk"].post("/api/camera")["url"])
    j = mine.post("/api/cam/print", json={"visit": v}).json()["job"]
    assert p.get(f"/api/cam/job/{j}").status_code == 404
    screens["other"].post(f"/api/print-jobs/{j}/take", code=404)


def test_the_laptop_does_not_lock_while_the_phone_works(clinic, screens):
    desk = screens["desk"]
    p, v = phone(desk.post("/api/camera")["url"]), book(clinic, 1)
    for t in ("07:12", "07:24", "07:36"):
        at(t)
        assert scan(p, clinic, v).status_code == 200
    desk.get("/api/desk")
    at("07:52")
    scan(p, clinic, v)
    desk.get("/api/desk", code=401)                         # nobody worked for more than 15 minutes: the PIN is asked


# ---------------------------------------------------------------- branches
@pytest.fixture
def both(clinic):
    """Clinic one gets a branch, and Dr. A sits in both."""
    admin_page.make("elijah", "a-long-password")
    c, _ = admin()
    r = c.post(f"/api/admin/clinics/{clinic['one']}/branch", json={"area": "Velachery", "username": "one-vel", "doctors": [clinic["one.Dr. A"]]})
    assert r.status_code == 200, r.text
    with db.work() as s:
        there = s.get(Clinic, r.json()["id"])
        there.password = s.get(Clinic, clinic["one"]).password
        twin = s.scalar(select(Person).where(Person.clinic_id == there.id, Person.role == "doctor"))
        desk = Person(clinic_id=there.id, role="desk", name="Priya", names={}, pin=twin.pin, settings={})
        s.add(desk)
        head = s.scalar(select(Person).where(Person.clinic_id == there.id, Person.role == "owner"))
        head.pin, head.start = twin.pin, None
        s.flush()
        return clinic | {"vel": there.id, "vel.A": twin.id, "vel.Desk": desk.id, "vel.Head": head.id, "boss": c}


def there(both, n=1, **k):
    with db.work() as s:
        v, _ = service.book(s, s.get(Clinic, both["vel"]), both["vel.A"], DAY, "m", "walkin", **({"name": "Mala", "phone": A} | k))
        return v.id


def test_each_branch_is_its_own_clinic(both):
    v1, v2 = book(both, 1, name="Mala", phone=A), there(both)
    here, away = Screen("one", both["one.Desk"]), Screen("one-vel", both["vel.Desk"])
    assert [x["id"] for x in here.get("/api/desk")["visits"]] == [v1] and [x["id"] for x in away.get("/api/desk")["visits"]] == [v2]
    away.get(f"/api/visit/{v1}/print", code=404)
    assert here.get("/api/me")["branch"] is None            # the counter does not see the other one at all
    here.post(f"/api/branches/{both['vel']}/open", code=403)
    here.get("/api/branches", code=403)


def test_the_owner_sees_all_and_comes_home(both):
    there(both)
    o = Screen("one", both["one.Owner"])
    assert [(r["area"], r["today"]["booked"]) for r in o.get("/api/branches")["rows"]] == [("", 0), ("Velachery", 1)]
    o.post(f"/api/branches/{both['two']}/open", code=404)   # a stranger's clinic
    o.post(f"/api/branches/{both['vel']}/open")
    me = o.get("/api/me")
    assert me["branch"]["at"] == both["vel"] and me["person"]["role"] == "owner"
    assert {p["name"] for p in o.get("/api/people")["people"]} == {"Dr. A", "Priya", "Branch head"}
    o.post("/api/lock")
    assert {p["name"] for p in o.get("/api/me")["people"]} == {"Dr. A", "Dr. B", "Desk", "Owner"}      # the laptop belongs to the main clinic again


def test_the_head_of_a_branch_sees_only_that_branch(both):
    h = Screen("one-vel", both["vel.Head"])
    assert h.get("/api/me")["branch"] is None
    h.get("/api/branches", code=403)
    h.post(f"/api/branches/{both['one']}/open", code=404)


def test_a_doctor_in_two_branches_has_every_old_slip(both, screens):
    v = there(both)
    with db.work() as s:
        s.add(Slip(clinic_id=both["vel"], doctor_id=both["vel.A"], patient_id=s.get(Visit, v).patient_id, visit_id=None, kind="slip", day=DAY, page=1, file="x.jpg", added=service.now_at(s.get(Clinic, both["vel"]))))
    x = book(both, 1, name="mala", phone=A)
    a, b = Screen("one", both["one.Dr. A"]), Screen("one", both["one.Dr. B"])
    with db.work() as s:
        pid = s.get(Visit, x).patient_id
    slips = a.get(f"/api/doctor/patients/{pid}")["slips"]
    assert [x["branch"] for x in slips] == ["Clinic one, Velachery"]
    assert "Not found" in a.get(f"/api/slip/{slips[0]['id']}.jpg", code=404)["error"]       # allowed, only this test has no file
    a.post(f"/api/doctor/star/{slips[0]['id']}", {"on": True})
    b.post(f"/api/doctor/star/{slips[0]['id']}", {"on": True}, code=404)       # another doctor never
    assert a.get("/api/me")["branch"]["rows"][1]["area"] == "Velachery" and b.get("/api/me")["branch"] is None
    a.post(f"/api/branches/{both['vel']}/open")
    assert a.get("/api/doctor")["me"]["id"] == both["vel.A"]
    a.post("/api/pin/change", {"old": "2580", "new": "4096"})
    a.post("/api/lock")
    assert a.post("/api/pin", {"person": both["one.Dr. A"], "pin": "4096"})["ok"]           # one PIN for the person


def test_whatsapp_asks_which_branch(both, monkeypatch):
    with db.work() as s:
        c = s.get(Clinic, both["one"])
        c.plan = (c.plan or {}) | {"wa_number_id": "77"}

    n = [0]

    def send(words):
        n[0] += 1
        whatsapp.one("77", {"id": f"m{n[0]}", "from": "91" + A, "type": "text", "text": {"body": words}})
        with db.work() as s:
            m = s.scalars(select(Message).where(Message.kind == "reply").order_by(Message.id.desc())).first()
            return m.clinic_id, m.text
    cid, words = send("book Mala 40")
    assert cid == both["one"] and "Which branch?" in words and "2. Velachery" in words
    assert "Which branch?" in send("what")[1]
    cid, words = send("2")
    assert cid == both["vel"] and "branch" not in words.lower()                 # it goes on there, with the first words
    assert send("status")[0] == both["vel"]                                     # and stays there
    assert "Which branch?" in send("branch")[1]
    with db.work() as s:
        assert branches.wa_number(s, s.get(Clinic, both["vel"])) == "77"       # the answer leaves from the shared number


def test_missed_call_link_lets_the_patient_choose(both):
    with db.work() as s:
        c = s.get(Clinic, both["one"])
        assert calls.event(s, c, "r1", A, "start")["state"] == "link"
        words = s.scalar(select(Message).where(Message.kind == "link")).text
    code, key = re.search(r"/b/(\w+)\?c=([\w-]+)", words).groups()
    c = TestClient(app, headers={"X-App": "1"})
    page = c.get(f"/api/open/clinic/{code}?c={key}").json()
    assert [(b["area"], b["here"]) for b in page["branches"]] == [("", True), ("Velachery", False)]
    other = page["branches"][1]["code"]
    assert c.get(f"/api/open/clinic/{other}?c={key}").json()["caller"] == A
    r = c.post(f"/api/open/clinic/{other}/ask", json={"link": key, "doctor": both["vel.A"], "day": DAY.isoformat(), "session": "m", "name": "Mala", "phone": "1234567", "age": 40})
    assert r.json()["new"]
    with db.work() as s:
        two = s.get(Clinic, both["two"]).code
    assert c.get(f"/api/open/clinic/{two}?c={key}").json()["caller"] is None     # not for a stranger's clinic


def test_one_bill_with_a_line_for_each_branch(both):
    c, one = both["boss"], both["one"]
    c.patch(f"/api/admin/clinics/{one}", json={"plan": {"monthly": 1000}})
    assert c.post(f"/api/admin/clinics/{one}/bills", json={"month": "2027-01"}).status_code == 400
    c.patch(f"/api/admin/clinics/{one}", json={"plan": {"monthly": 1000, "extra_branch": 700}})
    b = c.post(f"/api/admin/clinics/{one}/bills", json={"month": "2027-01"}).json()
    assert b["lines"] == [["Normal plan", 1000], ["More branches: 1", 700]] and b["total"] == 1700
    assert c.post(f"/api/admin/clinics/{both['vel']}/bills", json={"month": "2027-01"}).status_code == 400
    assert c.patch(f"/api/admin/clinics/{one}", json={"active": False}).status_code == 200
    with db.work() as s:
        assert not s.get(Clinic, both["vel"]).active        # the main clinic takes its branches along


def test_the_owner_adds_a_doctor_to_a_branch(both):
    o = Screen("one", both["one.Owner"])
    twin = o.post(f"/api/branches/{both['vel']}/doctor", {"person": both["one.Dr. B"]})["id"]
    assert o.post(f"/api/branches/{both['vel']}/doctor", {"person": both["one.Dr. B"]})["id"] == twin
    o.post(f"/api/branches/{both['vel']}/doctor", {"person": both["two.Dr. A"]}, code=404)
    assert o.get("/api/branches")["rows"][1]["doctors"][1]["name"] == "Dr. B"


def test_delete_a_patient_in_both_branches(both):
    v1, v2 = book(both, 1, name="Mala", phone=A), there(both)
    with db.work() as s:
        for v in (v1, v2):
            s.get(Visit, v).state = "done"
        pid = s.get(Visit, v1).patient_id
    a = Screen("one", both["one.Dr. A"])
    assert a.post(f"/api/doctor/patients/{pid}/forget", {"pin": "2580"})["ok"]
    from datetime import date

    from app import jobs
    at("10:00", date(2027, 1, 12))
    jobs.once()
    with db.work() as s:
        assert s.scalar(select(Patient).where(Patient.phone == A)) is None


