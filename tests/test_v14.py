"""1.4: missed calls, the talking assistant, Normal and Premium, and bills."""
import hashlib
import hmac
import json
import re
from datetime import date, timedelta
from pathlib import Path

import pytest
from conftest import DAY, Screen, at
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_app import change

from app import admin as admin_page
from app import calls, chat, config, db, jobs, sample, service
from app.main import app
from app.models import Call, Clinic, Code, Message, Patient, Visit

A, B = "9840012345", "9840012346"


def plan(clinic, **k):
    with db.work() as s:
        c = s.get(Clinic, clinic["one"])
        c.plan = (c.plan or {}) | k


def english(clinic, **booking):
    def f(c):
        c.langs = ["en"]
        for k, v in booking.items():
            setattr(c.booking, k, v)
    change(clinic, f)


def ev(clinic, ref, kind, text="", phone=A):
    with db.work() as s:
        return calls.event(s, s.get(Clinic, clinic["one"]), ref, phone, kind, text)


def talk(clinic, ref, *texts, phone=A):
    out = ev(clinic, ref, "start", phone=phone)
    for t in texts:
        out = ev(clinic, ref, "heard", t, phone)
    return out


def msgs(kind):
    with db.work() as s:
        return [(m.phone, m.text) for m in s.scalars(select(Message).where(Message.kind == kind).order_by(Message.id))]


def call(ref):
    with db.work() as s:
        c = s.scalar(select(Call).where(Call.ref == ref))
        s.expunge(c)
        return c


@pytest.fixture
def boss(clinic):
    admin_page.make("elijah", "a-long-password")
    c = TestClient(app, headers={"X-App": "1"})
    assert c.post("/api/admin/login", json={"username": "elijah", "password": "a-long-password"}).status_code == 200
    return c


# ---------------------------------------------------------------- normal: a missed call
def test_missed_call_sends_the_link_and_it_books_without_a_code(clinic):
    english(clinic, online=False)                       # even when the poster is switched off
    out = ev(clinic, "r1", "start")
    assert out["action"] == "reject" and out["state"] == "link"
    (phone, text), = msgs("link")
    assert phone == A and "Clinic one" in text
    path = re.search(r"/b/(\w+)\?c=([\w-]+)", text)
    web = TestClient(app, headers={"X-App": "1"})
    page = web.get(f"/api/open/clinic/{path[1]}?c={path[2]}").json()
    assert page["on"] and page["caller"] == A
    assert not web.get(f"/api/open/clinic/{path[1]}?c=wrong").json()["on"]
    d = page["doctors"][0]
    x = d["sessions"][0]
    ask = {"doctor": d["id"], "day": x["day"], "session": x["session"], "name": "Karthik", "age": 34, "phone": "9999999999", "link": path[2]}
    r = web.post(f"/api/open/clinic/{path[1]}/ask", json=ask)
    assert r.status_code == 200 and r.json()["new"]
    with db.work() as s:
        v = s.scalar(select(Visit))
        assert v.source == "call" and v.patient.phone == A            # the number of the call, not the typed one
    other = web.get("/api/open/clinic/" + _code(clinic["two"]) + f"?c={path[2]}").json()
    assert other["caller"] is None                      # the link of one clinic opens nothing in another one


def _code(cid):
    with db.work() as s:
        return s.get(Clinic, cid).code


def test_link_ends_after_a_day_and_after_eight_people(clinic):
    english(clinic, online=False)
    ev(clinic, "r1", "start")
    key = re.search(r"c=([\w-]+)", msgs("link")[0][1])[1]
    web, url = TestClient(app, headers={"X-App": "1"}), f"/api/open/clinic/{_code(clinic['one'])}"
    with db.work() as s:
        s.get(Code, key).tries = 8
    assert web.get(f"{url}?c={key}").json()["caller"] is None
    with db.work() as s:
        s.get(Code, key).tries = 0
    assert web.get(f"{url}?c={key}").json()["caller"] == A
    at("07:30", DAY + timedelta(days=1))
    assert web.get(f"{url}?c={key}").json()["caller"] is None


def test_redial_gets_one_message(clinic):
    english(clinic)
    ev(clinic, "r1", "start")
    ev(clinic, "r1", "start")                           # the phone company tells it twice
    assert ev(clinic, "r2", "start")["state"] == "again" and len(msgs("link")) == 1
    for i, t in enumerate(("07:20", "07:40", "08:00", "08:20")):
        at(t)
        ev(clinic, f"s{i}", "start")
    assert len(msgs("link")) == calls.LINKS             # never more than three in a day


def test_who_has_a_token_gets_it_again(clinic):
    english(clinic)
    with db.work() as s:
        chat.hear(s, s.get(Clinic, clinic["one"]), A, "Karthik 34")
        chat.hear(s, s.get(Clinic, clinic["one"]), A, "1")
        chat.hear(s, s.get(Clinic, clinic["one"]), A, "1")
    assert len(msgs("booked")) == 1
    assert ev(clinic, "r1", "start")["state"] == "has"
    assert len(msgs("booked")) == 2 and not msgs("link") and call("r1").name == "Karthik"


def test_landline_hidden_and_switched_off(clinic, screens=None):
    english(clinic)
    assert ev(clinic, "r1", "start", phone="04426161234")["state"] == "landline" and not msgs("link")
    assert ev(clinic, "r2", "start", phone="")["state"] == "hidden"
    desk = Screen("one", clinic["one.Desk"])
    assert desk.get("/api/desk")["callers"] == 1
    row = next(r for r in desk.get("/api/calls")["rows"] if r["todo"])
    desk.post(f"/api/calls/{row['id']}/done", {})
    assert desk.get("/api/desk")["callers"] == 0
    desk.post(f"/api/calls/{row['id']}/done/undo")
    assert desk.get("/api/desk")["callers"] == 1
    Screen("two", clinic["two.Desk"]).post(f"/api/calls/{row['id']}/done", {}, code=404)
    english(clinic, calls=False)
    assert ev(clinic, "r3", "start")["action"] == "none" and desk.get("/api/desk")["callers"] == 0


# ---------------------------------------------------------------- premium: the assistant
def test_assistant_asks_reads_back_and_gives_the_token(clinic):
    english(clinic)
    plan(clinic, tier="premium")
    r = ev(clinic, "c1", "start")
    assert r["action"] == "say" and "automatic booking assistant" in r["say"][0] and "press 0" in r["say"][0] and r["say"][1].startswith("Which doctor?")
    assert ev(clinic, "c1", "heard", "one")["say"][0].startswith("Which time?")
    assert ev(clinic, "c1", "heard", "1")["say"] == ["What is the patient's name?"]
    assert "age" in ev(clinic, "c1", "heard", "my name is karthik")["say"][0]
    assert ev(clinic, "c1", "heard", "thirty four")["say"][0].startswith("Karthik, 34. Is that right?")
    r = ev(clinic, "c1", "heard", "yes")
    assert r["action"] == "end" and r["state"] == "token" and r["say"][0].startswith("Token A1,") and "WhatsApp" in r["say"][1]
    assert "Token A1, Karthik" in msgs("booked")[0][1]
    c = call("c1")
    assert (c.name, c.check, c.way) == ("Karthik", False, "talk")
    assert ev(clinic, "c1", "heard", "hello")["action"] == "end"        # nothing more after the token
    ev(clinic, "c1", "end")
    assert not msgs("link")
    r = talk(clinic, "c2", "1", "1", "1")                               # the same person again: known by the number, same token
    assert r["state"] == "token" and "already have token A1" in r["say"][0]


def test_assistant_never_gets_stuck(clinic):
    english(clinic)
    plan(clinic, tier="premium")
    r = talk(clinic, "c1", "1", "1", "???", "...", "what", "hmm", "hmm", "hmm")
    assert r["state"] == "token"
    c = call("c1")
    assert c.check and c.name == "Caller 2345"
    desk = Screen("one", clinic["one.Desk"])
    row = desk.get("/api/calls")["rows"][0]
    assert row["check"] and row["token"] == "A1"
    desk.post(f"/api/calls/{row['id']}/done", {"name": "Karthik  Raja", "age": 34})
    row = desk.get("/api/calls")["rows"][0]
    assert not row["todo"] and (row["name"], row["age"]) == ("Karthik Raja", 34)


def test_assistant_changes_the_name_once(clinic):
    english(clinic)
    plan(clinic, tier="premium")
    r = talk(clinic, "c1", "1", "1", "Karthi", "30", "no")
    assert r["say"] == ["What is the patient's name?"]
    r = ev(clinic, "c1", "heard", "Keerthi 31")
    assert r["say"][0].startswith("Keerthi, 31.")
    assert ev(clinic, "c1", "heard", "1")["state"] == "token" and call("c1").name == "Keerthi" and not call("c1").check


@pytest.mark.parametrize("said,state", [("0", "person"), ("I want to talk to the front desk", "person"), ("he has chest pain", "urgent"), ("emergency", "urgent")])
def test_person_and_emergency_at_any_moment(clinic, said, state):
    english(clinic)
    plan(clinic, tier="premium")
    for ref, before in (("c1", ()), ("c2", ("1", "1")), ("c3", ("1", "1", "Karthik"))):
        if said == "0" and ref == "c3":
            continue                                    # a baby can be 0 years old
        r = talk(clinic, ref, *before, said)
        assert r["action"] == "end" and r["state"] == state
        assert ("108" in r["say"][0]) == (state == "urgent")
    assert Screen("one", clinic["one.Desk"]).get("/api/desk")["callers"] >= 2
    with db.work() as s:
        assert not s.scalar(select(func.count()).select_from(Visit))


def test_hanging_up_early_sends_the_link(clinic):
    english(clinic)
    plan(clinic, tier="premium")
    talk(clinic, "c1", "1", "1", "Karthik")
    ev(clinic, "c1", "end")
    assert call("c1").state == "link" and len(msgs("link")) == 1
    r = talk(clinic, "c2", phone=B)
    assert r["say"][1].startswith("Which doctor?")


def test_landline_is_asked_for_a_mobile(clinic):
    english(clinic)
    plan(clinic, tier="premium")
    r = talk(clinic, "c1", "1", "1", "Meena", "61", phone="04426161234")
    assert "mobile number" in r["say"][0]
    r = ev(clinic, "c1", "heard", "9840099999")
    assert r["say"][0].startswith("Meena, 61.")
    assert ev(clinic, "c1", "heard", "1")["state"] == "token" and msgs("booked")[0][0] == "9840099999"
    r = talk(clinic, "c2", "1", "1", "Ravi", "50", "I have none", "no mobile", "1", phone="04426161235")
    assert r["state"] == "token" and "write the token down" in r["say"][1] and len(msgs("booked")) == 1


def test_a_new_call_starts_from_the_beginning(clinic):
    english(clinic)
    plan(clinic, tier="premium")
    talk(clinic, "c1", "1", "1", "Karthik")
    r = ev(clinic, "c2", "start")
    assert r["say"][1].startswith("Which doctor?")


def test_calls_of_the_month_run_out(clinic):
    english(clinic)
    plan(clinic, tier="premium", calls_most=1)
    talk(clinic, "c1")
    out = ev(clinic, "c2", "start", phone=B)
    assert out["action"] == "reject" and out["state"] == "link"         # nobody is turned away
    at("07:00", date(2027, 2, 1))
    with db.work() as s:
        assert calls.way(s, s.get(Clinic, clinic["one"]), service.now_at(s.get(Clinic, clinic["one"]))) == "talk"


def test_numbers_in_words():
    assert chat.in_numbers("Karthik thirty four") == "Karthik 34" and chat.in_numbers("sixty-one") == "61" and chat.in_numbers("nine") == "9"
    assert chat.in_numbers("Oneida Antony Tenzin") == "Oneida Antony Tenzin"


def test_words_of_a_call_are_forgotten_after_a_week(clinic):
    english(clinic)
    plan(clinic, tier="premium")
    talk(clinic, "c1", "1", "1", "Karthik")
    assert msgs("heard")
    at("07:00", DAY + timedelta(days=8))
    jobs.once()
    assert not msgs("heard") and not msgs("voice") and call("c1")


# ---------------------------------------------------------------- the door for a phone company
def test_door_needs_the_signature(clinic, monkeypatch):
    english(clinic)
    plan(clinic, call_number="4440001111")
    web = TestClient(app)

    def send(body, secret="s3cret"):
        raw = json.dumps(body).encode()
        return web.post("/hook/call", content=raw, headers={"X-Call-Signature": "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()})
    body = {"to": "+91 44400 01111", "from": "+91" + A, "id": "abc1", "event": "start"}
    assert send(body, "").status_code == 403            # no secret is set: shut
    monkeypatch.setattr(config, "CALL_SECRET", "s3cret")
    assert send(body, "wrong").status_code == 403
    assert send(body).json()["action"] == "reject" and msgs("link")[0][0] == A
    assert send(body | {"to": "4440002222", "id": "abc2"}).json()["action"] == "none"
    assert send({"to": "x"}).status_code == 422


# ---------------------------------------------------------------- plans, bills and prices
def test_only_the_owner_page_can_try_and_only_in_test_mode(clinic, monkeypatch):
    english(clinic)
    owner = Screen("one", clinic["one.Owner"])
    r = owner.post("/api/try/call", {"ref": "abcdef1", "phone": A, "event": "start", "missed": True})
    assert r["state"] == "link" and "/b/" in r["message"]
    Screen("one", clinic["one.Desk"]).post("/api/try/call", {"ref": "abcdef2", "phone": A, "event": "start"}, code=403)
    monkeypatch.setattr(config, "MESSAGE_MODE", "live")
    owner.post("/api/try/call", {"ref": "abcdef3", "phone": A, "event": "start"}, code=409)


def test_bill(clinic, boss):
    cid = clinic["one"]
    url = f"/api/admin/clinics/{cid}"
    row = next(c for c in boss.get("/api/admin/clinics").json()["clinics"] if c["id"] == cid)
    assert boss.post(f"{url}/bills", json={"month": "2027-01"}).status_code == 400              # no price yet
    p = row["plan"] | {"tier": "premium", "monthly": 777, "setup_fee": 333, "extra_doctor": 50, "stage": "live"}
    assert boss.patch(url, json={"plan": p}).status_code == 200
    assert boss.put("/api/admin/pay", json={"upi": "not right"}).status_code == 422
    assert boss.put("/api/admin/pay", json={"payee": "Some Body", "upi": "some.body@okbank", "phone": ""}).status_code == 200
    b = boss.post(f"{url}/bills", json={"month": "2027-01", "setup": True, "extra_doctors": 2}).json()
    assert (b["number"], b["total"], b["period"], b["paid"]) == (101, 777 + 333 + 100, "January 2027", None) and "<svg" in b["qr"]
    assert b["lines"][0] == ["Premium plan", 777]
    assert "already covers" in boss.post(f"{url}/bills", json={"month": "2027-01"}).json()["error"]
    assert boss.post(f"/api/admin/bills/{b['id']}/paid").status_code == 200
    assert boss.delete(f"/api/admin/bills/{b['id']}").status_code == 409
    y = boss.post(f"{url}/bills", json={"month": "2027-02", "months": 12, "pay_months": 10}).json()
    assert y["total"] == 7770 and y["period"] == "Feb 2027 to Jan 2028" and y["number"] == 102
    row = next(c for c in boss.get("/api/admin/clinics").json()["clinics"] if c["id"] == cid)
    assert row["plan"]["paid_until"] == "2027-01-31" and row["plan"]["monthly"] == 777
    assert boss.delete(f"/api/admin/bills/{y['id']}").status_code == 200
    for method, u in (("get", f"{url}/bills"), ("post", f"{url}/bills"), ("get", "/api/admin/pay"), ("put", "/api/admin/pay"), ("post", "/api/admin/bills/1/paid"), ("delete", "/api/admin/bills/1")):
        assert getattr(TestClient(app, headers={"X-App": "1"}), method)(u).status_code == 401, u


def test_two_clinics_cannot_share_a_call_number(clinic, boss):
    p = {"call_number": "+91 44400 01111"}
    assert boss.patch(f"/api/admin/clinics/{clinic['one']}", json={"plan": p}).status_code == 200
    assert boss.patch(f"/api/admin/clinics/{clinic['two']}", json={"plan": p}).status_code == 400


def test_no_price_is_ever_public(clinic, boss):
    """Elijah's rule: prices are told to the doctor in person. Never on the website, never on a clinic's page."""
    plan(clinic, tier="premium", monthly=98765, setup_fee=87654, extra_doctor=76543)
    web = TestClient(app)
    static = Path(service.__file__).parent / "static"
    for f in ("home.html", "patient.html", "app.html", "cam.html", "js/home.js", "js/patient.js"):
        text = (static / f).read_text(encoding="utf-8")
        assert not re.search(r"₹|\bRs\b\.?|INR|\bprice|per month|/month|monthly", text, re.I), f
    pages = [web.get("/").text, web.get(f"/api/open/clinic/{_code(clinic['one'])}").text]
    for who in ("one.Owner", "one.Desk", "one.Dr. A"):
        x = Screen("one", clinic[who])
        for u in ("/api/me", "/api/settings", "/api/calls", "/api/desk", "/api/doctor", "/api/people", "/api/poster"):
            pages.append(x.c.get(u).text)
    for t in pages:
        assert not re.search("98765|87654|76543|monthly|setup_fee", t)


def test_demo_has_calls_to_show_and_disappears(clinic, boss):
    d = boss.post("/api/admin/demos", json={"name": "Lotus Skin Clinic", "doctors": [{"name": "Dr. K. Rao"}]}).json()
    with db.work() as s:
        rows = list(s.scalars(select(Call).where(Call.clinic_id == d["id"])))
        assert {r.state for r in rows} >= {"token", "person", "link"} and any(r.check for r in rows)
        sample.remove(s, s.get(Clinic, d["id"]))
    with db.work() as s:
        assert not s.scalar(select(func.count()).where(Call.clinic_id == d["id"]))


def test_deleting_a_patient_deletes_the_calls(clinic):
    from app import records
    from app.models import Forget
    english(clinic)
    ev(clinic, "r1", "start")
    with db.work() as s:
        v, _ = service.book(s, s.get(Clinic, clinic["one"]), clinic["one.Dr. A"], DAY, "m", "whatsapp", name="Karthik", phone=A)
        v.state = "done"
        s.add(Forget(doctor_id=v.doctor_id, patient_id=v.patient_id, on=DAY))
    ev(clinic, "r2", "start")
    with db.work() as s:
        records.forget_now(s, s.scalar(select(Forget)))
    with db.work() as s:
        assert not s.scalar(select(func.count()).select_from(Call)) and not s.scalar(select(func.count()).where(Patient.name != "Deleted"))


# ---------------------------------------------------------------- 1.5: papers and the backup that leaves the server
def test_papers_have_no_price_and_need_the_login(clinic, boss, monkeypatch, tmp_path):
    from app import brand
    monkeypatch.setattr(brand, "PHONE_FILE", tmp_path / "phone.txt")
    assert boss.get("/api/admin/papers").json()["qr"] is None
    (tmp_path / "phone.txt").write_text("+91 98400 00000\n")
    assert "<svg" in boss.get("/api/admin/papers").json()["qr"]
    assert TestClient(app, headers={"X-App": "1"}).get("/api/admin/papers").status_code == 401
    text = (Path(service.__file__).parent / "static/js/papers.js").read_text(encoding="utf-8")
    assert not re.search(r"₹|\bRs\b|INR|per month|\bfree\b|₹", text, re.I)


def test_night_backup_goes_out_and_comes_back(clinic, monkeypatch, tmp_path):
    from app import backup, offsite, photos
    if db.engine.dialect.name != "sqlite":
        pytest.skip("only for SQLite")
    english(clinic)
    got = {}
    monkeypatch.setattr(offsite, "TOKEN", "t")
    monkeypatch.setattr(offsite, "CHAT", "1")
    monkeypatch.setattr(offsite, "call", lambda what, **k: got.update({k["files"]["document"][0]: k["files"]["document"][1]}) if "files" in k else None)
    offsite.night()                                               # the photos of the other tests go first
    got.clear()
    a, _ = photos.save(_jpg(), clinic["one"])
    assert "1 new photos" in offsite.night()
    pack = next(v for k, v in got.items() if k.endswith(".zip"))
    assert _jpg() not in pack and b"JFIF" not in pack            # locked before it leaves
    got.clear()
    assert "0 new photos" in offsite.night() and len(got) == 1    # only the database again
    monkeypatch.setattr(offsite, "PART", 1000)                    # big files are cut
    offsite.night()
    parts = sorted(k for k in got if ".vbk." in k)
    assert len(parts) > 1 and b"".join(got[k] for k in parts) == backup.ours(config.DATA / "backups")[-1].read_bytes()
    assert (config.FILES / a).exists()


def _jpg():
    import io

    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (900, 700), "#cfe6dd").save(b, "JPEG")
    return b.getvalue()
