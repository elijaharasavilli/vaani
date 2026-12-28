import hashlib
import hmac
import io
import json
from datetime import date, datetime, timedelta

import httpx
import pytest
from conftest import DAY, Screen, at
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_app import book, change, photo_bytes

from vaani import admin, chat, config, db, jobs, service, whatsapp
from vaani.main import app
from vaani.models import Clinic, Message, Patient, Person, Slip, Visit, Waiting


def hear(ids, phone, *texts, via="whatsapp", file=None):
    out = []
    for t in texts:
        with db.work() as s:
            out = chat.hear(s, s.get(Clinic, ids["one"]), phone, t, via, file)
    return out


def rows(kind=None):
    with db.work() as s:
        return [m.text for m in s.scalars(select(Message).order_by(Message.id)) if kind in (None, m.kind)]


# ---------------------------------------------------------------- WhatsApp
def test_booking_by_whatsapp_step_by_step(clinic):
    r = hear(clinic, "9840012345", "hi")
    assert r[0].startswith("Which doctor?\n1. Dr. A\n2. Dr. B")
    r = hear(clinic, "9840012345", "1")
    assert "1. 5 Jan 2027, 7:10 AM (0 booked)" in r[0] and "2. 5 Jan 2027, 12:00 PM" in r[0]
    assert "name and age" in hear(clinic, "9840012345", "1")[0]
    hear(clinic, "9840012345", "Karthik 34 male")
    assert "Token A1, Karthik" in rows("booked")[-1]
    assert "doctor will see" in hear(clinic, "9840012345", "Itching on both arms for 4 days")[0]
    with db.work() as s:
        v = s.scalar(select(Visit))
        assert (v.reason, v.patient.age, v.patient.sex, v.source) == ("Itching on both arms for 4 days", 34, "M", "whatsapp")
    assert all("Itching" not in t for t in rows("booked"))


def test_one_message_with_everything_in_tamil(clinic):
    with db.work() as s:
        s.get(Person, clinic["one.Dr. B"]).active = False
    change(clinic, lambda c: setattr(c, "sessions", c.sessions[1:]))
    hear(clinic, "9840012345", "கார்த்திக் 34")               # one doctor, one session: the token comes at once
    assert "டோக்கன் A1, கார்த்திக்" in rows("booked")[-1]
    assert "12:00 PM" in rows("booked")[-1]


def test_a_family_from_one_number(clinic):
    for who in ("Mala 40 female", "Son 9"):
        hear(clinic, "9840012345", "book", "1", "1")
        if who == "Son 9":
            hear(clinic, "9840012345", "2")                 # 1 is Mala, 2 is somebody new
        hear(clinic, "9840012345", who)
    with db.work() as s:
        assert [(v.number, v.patient.name) for v in s.scalars(select(Visit).order_by(Visit.id))] == [(1, "Mala"), (2, "Son")]
    r = hear(clinic, "9840012345", "MORE", "1", "1")
    assert "1. Mala\n2. Son\n3. Somebody new" in r[0]
    r = hear(clinic, "9840012345", "1")
    assert "already have token A1" in r[0]


def test_status_and_cancel(clinic, screens):
    hear(clinic, "9840012345", "book", "1", "1", "Mala 40")
    assert "come at 7:10 AM" in hear(clinic, "9840012345", "status")[0]
    others = [book(clinic, i) for i in range(1, 4)]
    at("07:12")
    for v in others:
        screens["desk"].post(f"/api/visit/{v}/arrive")
    screens["a"].post("/api/doctor/next", {"expect": None})
    r = hear(clinic, "9840012345", "status")[0]
    assert "Token A1: 0 people" in r and "Inside now: A2" in r
    assert "1. A1, Mala" in hear(clinic, "9840012345", "cancel")[0]
    hear(clinic, "9840012345", "1")
    assert "Token A1 on 5 Jan 2027 is cancelled" in rows("cancelled")[-1]
    assert "no token" in hear(clinic, "9840012345", "status")[0]


def test_strange_messages_never_break_the_chat(clinic):
    for t in ("", "🙏", "?" * 300, "1", "999999999999999999", "'; drop table visits;--", "{token}", "book book", "2 2 2", "0", "-1", "CANCEL", "9", "\n\n", "0 0 0"):
        for start in ([], ["book"], ["book", "1"], ["book", "1", "1"]):
            hear(clinic, "9840012345", *start, t)


def test_full_session_waiting_list_and_filled_place(clinic):
    def small(c):
        c.booking.most, c.booking.keep_walkin = 2, 0
    change(clinic, small)
    first = book(clinic, 1)
    book(clinic, 2)
    r = hear(clinic, "9840012345", "book", "1", "1", "Mala 40")
    assert "Reply WAIT" in r[0]
    assert "number 1" in hear(clinic, "9840012345", "wait")[0]
    with db.work() as s:
        service.cancel(s, s.get(Clinic, clinic["one"]), s.get(Visit, first))
    with db.work() as s:
        v = s.scalar(select(Visit).order_by(Visit.id.desc()))
        assert (v.patient.name, v.number, v.filled, v.state) == ("Mala", 3, True, "booked")
        assert s.scalar(select(Waiting)).given
    assert "Token A3, Mala" in rows("booked")[-1]


def test_call_asks_language_once(clinic):
    r = hear(clinic, "9840012345", "", via="call")
    assert "1" in r[1] and "தமிழுக்கு" in r[1]
    hear(clinic, "9840012345", "3", "1", "1", via="call")
    r = hear(clinic, "9840012345", "Mala 40", via="call")
    assert r[0] == "Token A1, 5 Jan 2027, come at 7:10 AM."
    r = hear(clinic, "9840012345", "", via="call")
    assert r[0].startswith("Which doctor?")                 # remembered
    change(clinic, lambda c: setattr(c.booking, "calls", False))
    assert "switched off" in hear(clinic, "9840012345", "", via="call")[0]


def test_old_slip_on_whatsapp_goes_to_the_right_person(clinic, screens):
    assert "book a token first" in hear(clinic, "9840012345", "", file="1/x.jpg")[0]
    for n in ("Mala", "Son"):
        book(clinic, 1, phone="9840012345", name=n)
    assert "1. Mala\n2. Son" in hear(clinic, "9840012345", "", file="1/a.jpg")[0]
    assert hear(clinic, "9840012345", "", file="1/b.jpg") == []
    assert "file of Son" in hear(clinic, "9840012345", "2")[0]
    with db.work() as s:
        assert [(x.file, s.get(Patient, x.patient_id).name, x.from_patient) for x in s.scalars(select(Slip).order_by(Slip.id))] == [("1/a.jpg", "Son", True), ("1/b.jpg", "Son", True)]


def test_name_reader():
    for text, want in {"Karthik 34": ("Karthik", 34, ""), "book token for Priya, age 27 female": ("Priya", 27, "F"), "கார்த்திக் 34 ஆண்": ("கார்த்திக்", 34, "M"),
                       "R. Mohan M 61": ("R Mohan", 61, "M"), "Meena": ("Meena", None, ""), "కార్తీక్ వయసు 34": ("కార్తీక్", 34, "")}.items():
        assert chat.name_age(text) == want


# ---------------------------------------------------------------- the real WhatsApp door, against a stand in server
def test_whatsapp_door(clinic, monkeypatch):
    monkeypatch.setattr(config, "WA_SECRET", "s3")
    monkeypatch.setattr(config, "WA_VERIFY", "check")
    monkeypatch.setattr(config, "MESSAGE_MODE", "live")
    with db.work() as s:
        s.get(Clinic, clinic["one"]).plan = {"wa_number_id": "777"}
    c = TestClient(app)
    assert c.get("/hook/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "check", "hub.challenge": "42"}).text == "42"
    assert c.get("/hook/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "no", "hub.challenge": "42"}).status_code == 403
    raw = json.dumps({"entry": [{"changes": [{"value": {"metadata": {"phone_number_id": "777"}, "messages": [
        {"id": "m1", "from": "919840012345", "type": "text", "text": {"body": "hi"}}]}}]}]}).encode()
    assert c.post("/hook/whatsapp", content=raw, headers={"x-hub-signature-256": "sha256=bad"}).status_code == 403
    good = {"x-hub-signature-256": "sha256=" + hmac.new(b"s3", raw, hashlib.sha256).hexdigest()}
    for _ in range(2):                                      # delivered twice, answered once
        assert c.post("/hook/whatsapp", content=raw, headers=good).status_code == 200
    assert len(rows("in")) == 1 and len(rows("reply")) == 1
    sent = []

    def server(r: httpx.Request):
        sent.append((r.url.path, json.loads(r.content)))
        return httpx.Response(500 if len(sent) == 1 else 200, json={"messages": [{"id": "x"}]})
    client = httpx.Client(transport=httpx.MockTransport(server))
    assert whatsapp.send_waiting(client) == 0               # the first try fails, and stays in the outbox
    assert whatsapp.send_waiting(client) == 1
    assert whatsapp.send_waiting(client) == 0
    assert sent[1][0].endswith("/777/messages") and sent[1][1]["to"] == "919840012345" and sent[1][1]["type"] == "text"
    at("07:00", DAY + timedelta(days=2))
    with db.work() as s:
        s.add(Message(clinic_id=clinic["one"], phone="9840012345", kind="reminder", text="Hello\nthere", state="waiting", at=service.now_at(s.get(Clinic, clinic["one"]))))
    whatsapp.send_waiting(client)
    assert sent[-1][1]["type"] == "template" and sent[-1][1]["template"]["name"] == "vaani_reminder"


# ---------------------------------------------------------------- online booking
def web():
    return TestClient(app, headers={"X-Vaani": "1"})


def clinic_code(ids):
    with db.work() as s:
        return s.get(Clinic, ids["one"]).code


def test_online_booking_needs_the_code_from_the_phone(clinic, monkeypatch):
    c, code = web(), clinic_code(clinic)
    p = c.get(f"/api/open/clinic/{code}").json()
    x = p["doctors"][0]["sessions"][0]
    assert x["state"] == "open" and x["booked"] == 0
    assert "phone" not in str(p)
    ask = {"doctor": p["doctors"][0]["id"], "day": x["day"], "session": x["session"], "name": "Mala", "phone": "98400 12345", "age": 40, "sex": "F", "lang": "te"}
    r = c.post(f"/api/open/clinic/{code}/ask", json=ask).json()
    assert r["demo_code"] is None                           # only the demo shows it
    monkeypatch.setattr(config, "DEMO", True)
    r = c.post(f"/api/open/clinic/{code}/ask", json=ask).json()
    number = r["demo_code"]
    assert number in rows("code")[-1]
    wrong = "111111" if number != "111111" else "222222"
    assert c.post(f"/api/open/clinic/{code}/confirm", json={"key": r["key"], "number": wrong}).status_code == 400
    got = c.post(f"/api/open/clinic/{code}/confirm", json={"key": r["key"], "number": number}).json()
    assert c.post(f"/api/open/clinic/{code}/confirm", json={"key": r["key"], "number": number}).status_code == 410
    v = c.get(f"/api/open/visit/{got['code']}").json()
    assert v["token"] == "A1" and v["qr"].startswith("<svg") and v["lang"] == "te"
    assert "phone" in v and "9840012345" not in str(v)
    for _ in range(5):
        r2 = c.post(f"/api/open/clinic/{code}/confirm", json={"key": "nope", "number": "1"})
        assert r2.status_code == 410


def test_five_wrong_codes_end_it(clinic, monkeypatch):
    monkeypatch.setattr(config, "DEMO", True)
    c, code = web(), clinic_code(clinic)
    r = c.post(f"/api/open/clinic/{code}/ask", json={"doctor": clinic["one.Dr. A"], "day": DAY.isoformat(), "session": "m", "name": "Mala", "phone": "9840012345", "age": 4}).json()
    for _ in range(5):
        assert c.post(f"/api/open/clinic/{code}/confirm", json={"key": r["key"], "number": "000000"}).status_code == 400
    assert c.post(f"/api/open/clinic/{code}/confirm", json={"key": r["key"], "number": r["demo_code"]}).status_code == 410


def test_online_page_shows_early_and_full(clinic):
    def f(c):
        c.booking.open_time, c.booking.online_most, c.booking.confirm_online = "08:00", 1, False
    change(clinic, f)
    c, code = web(), clinic_code(clinic)
    x = c.get(f"/api/open/clinic/{code}").json()["doctors"][0]["sessions"][0]
    assert x["state"] == "early" and x["opens"].endswith("08:00:00")
    at("08:00")
    ask = {"doctor": clinic["one.Dr. A"], "day": DAY.isoformat(), "session": "m", "name": "Mala", "phone": "9840012345", "age": 4}
    assert c.post(f"/api/open/clinic/{code}/ask", json=ask).json()["new"]
    assert c.get(f"/api/open/clinic/{code}").json()["doctors"][0]["sessions"][0]["state"] == "full"
    assert c.post(f"/api/open/clinic/{code}/ask", json=ask | {"name": "Son"}).status_code == 409
    assert c.post(f"/api/open/clinic/{code}/ask", json=ask | {"name": "Son", "wait": True}).json() == {"waiting": 1}
    change(clinic, lambda c: setattr(c.booking, "online", False))
    assert not c.get(f"/api/open/clinic/{code}").json()["on"]
    assert c.post(f"/api/open/clinic/{code}/ask", json=ask).status_code == 409


def test_patients_own_link(clinic, screens):
    v = book(clinic, 1)
    with db.work() as s:
        code = s.get(Visit, v).code
        s.get(Visit, v).patient.allergy = "Penicillin"
    c = web()
    c.post(f"/api/open/visit/{code}/form", json={"consent": True, "reason": "Itching", "allergy": "Dust", "marks": [{"side": "F", "x": 20, "y": 40}]})
    at("07:10")
    screens["desk"].post(f"/api/visit/{v}/arrive")
    screens["a"].post("/api/doctor/next", {"expect": None})
    cur = screens["a"].get("/api/doctor")["current"]
    assert cur["reason"] == "Itching" and cur["allergy"] == "Penicillin, Dust" and cur["marks"][0]["side"] == "F"
    assert c.post(f"/api/open/visit/{code}/form", json={"consent": True}).status_code == 409
    assert c.post(f"/api/open/visit/{code}/form", json={"consent": False}).status_code == 422
    assert c.post(f"/api/open/visit/{code}/cancel").status_code == 409
    assert "Itching" not in str(c.get(f"/api/open/visit/{code}").json())


# ---------------------------------------------------------------- owner
def test_new_doctor_makes_an_own_pin(clinic, screens):
    o = screens["owner"]
    r = o.post("/api/people", {"role": "doctor", "name": "Dr. C", "room": "3"})
    s = Screen("one", None)
    s.post("/api/pin", {"person": r["id"], "pin": ""})
    assert not s.post("/api/pin", {"person": r["id"], "pin": "1111"})["ok"]     # no PIN yet: nothing opens
    assert not s.post("/api/pin/first", {"person": r["id"], "code": "000000", "new": "4096"})["ok"]
    s.post("/api/pin/first", {"person": r["id"], "code": r["start_code"], "new": "1234"}, code=400)
    assert s.post("/api/pin/first", {"person": r["id"], "code": r["start_code"], "new": "4096"})["ok"]
    assert s.get("/api/doctor")["me"]["letter"] == "C"
    assert not Screen("one", None).post("/api/pin/first", {"person": r["id"], "code": r["start_code"], "new": "4097"})["ok"]
    r2 = o.post(f"/api/people/{r['id']}/reset")
    s.get("/api/doctor", code=401)                          # the open screen closes too
    assert not s.post("/api/pin", {"person": r["id"], "pin": "4096"})["ok"] and r2["start_code"]


def test_owner_rules(clinic, screens):
    o = screens["owner"]
    a = clinic["one.Dr. A"]
    assert o.c.patch(f"/api/people/{a}", json={"settings": {"fee": 450}}).json()["saved"]
    assert o.c.patch(f"/api/people/{a}", json={"settings": {"lock_minutes": 120}}).status_code == 403
    assert o.c.patch(f"/api/people/{a}", json={"letter": "B"}).status_code == 400
    assert o.c.patch(f"/api/people/{clinic['two.Dr. A']}", json={"room": "9"}).status_code == 404
    book(clinic, 1)
    assert o.c.patch(f"/api/people/{a}", json={"letter": "K"}).status_code == 409
    assert o.c.patch(f"/api/people/{a}", json={"active": False}).json() == {"saved": False, "patients": 1}
    assert o.c.patch(f"/api/people/{a}", json={"settings": {"sessions": []}}).json() == {"saved": False, "patients": 1}
    assert o.c.patch(f"/api/people/{clinic['one.Owner']}", json={"active": False}).status_code == 400
    assert "P1" not in str(o.get("/api/report")) and "P1" not in str(o.get("/api/proof")) and "P1" not in str(o.get("/api/people"))


def test_password_change_signs_out_other_devices(clinic, screens):
    o = screens["owner"]
    assert o.c.patch("/api/clinic", json={"old_password": "wrong", "new_password": "a new long one"}).status_code == 400
    assert o.c.patch("/api/clinic", json={"old_password": "open-sesame-9", "new_password": "a new long one"}).status_code == 200
    screens["desk"].get("/api/desk", code=401)
    o.get("/api/people")


def test_doctor_on_an_own_phone(clinic, monkeypatch):
    with db.work() as s:
        s.get(Person, clinic["one.Dr. A"]).phone = "9811100000"
    monkeypatch.setattr(config, "DEMO", True)
    c = web()
    unknown = c.post("/api/phone/ask", json={"phone": "9822200000"}).json()
    assert set(unknown) == {"key", "demo_code"} and c.post("/api/phone/confirm", json={"key": unknown["key"], "number": "123456"}).status_code == 410
    r = c.post("/api/phone/ask", json={"phone": "+91 98111 00000"}).json()
    assert c.post("/api/phone/confirm", json={"key": r["key"], "number": r["demo_code"]}).json() == {"ok": True}
    assert c.get("/api/doctor").json()["me"]["name"] == "Dr. A"


def test_report_and_proof(clinic, screens):
    desk, a = screens["desk"], screens["a"]
    v = [book(clinic, i) for i in range(1, 5)]
    at("07:10")
    [desk.post(f"/api/visit/{x}/arrive") for x in v[:3]]
    a.post("/api/doctor/next", {"expect": None})
    at("07:20")
    a.post("/api/doctor/next", {"expect": v[0]})
    a.post("/api/doctor/next", {"expect": v[1]})
    desk.post(f"/api/visit/{v[0]}/finish", {"fee": 300, "paid_by": "cash", "tablets": "left"})
    desk.post(f"/api/visit/{v[1]}/finish", {"fee": 200, "paid_by": "upi"})
    r = desk.get("/api/report")
    t = r["total"]
    assert (t["booked"], t["came"], t["cash"], t["upi"], t["collected"], t["wait"]) == (4, 3, 300, 200, 500, 5)
    assert [x["token"] for x in r["no_tablets"]] == ["A1"] and len(r["no_photo"]) == 2
    assert a.get("/api/report")["total"]["collected"] == 500 and Screen("one", clinic["one.Dr. B"]).get("/api/report")["total"]["booked"] == 0
    p = Screen("one", clinic["one.Owner"]).get("/api/proof", params={"month": "2027-01"})
    assert p["auto"] == 4 and p["came"] == 3 and p["new"] == 3


# ---------------------------------------------------------------- work that happens by itself
def test_reminder_once_and_return_is_counted(clinic, screens):
    desk, a = screens["desk"], screens["a"]
    v = book(clinic, 1)
    at("07:10")
    desk.post(f"/api/visit/{v}/arrive")
    a.post("/api/doctor/next", {"expect": None})
    a.post("/api/doctor/next", {"expect": v})
    desk.post(f"/api/visit/{v}/finish", {"fee": 0, "paid_by": "free", "next_visit": "2027-01-14"})
    at("11:00", date(2027, 1, 11))
    jobs.once()
    assert rows("reminder") == []
    at("09:59", date(2027, 1, 12))
    jobs.once()
    assert rows("reminder") == []
    at("10:00", date(2027, 1, 12))
    jobs.once()
    jobs.once()
    assert len(rows("reminder")) == 1 and "14 Jan 2027" in rows("reminder")[0]
    at("07:00", date(2027, 1, 14))
    book(clinic, 1, day=date(2027, 1, 14))
    with db.work() as s:
        x = s.scalar(select(Visit).order_by(Visit.id.desc()))
        x.arrived_at = datetime(2027, 1, 14, 7, 5)
    assert Screen("one", clinic["one.Owner"]).get("/api/proof")["back"] == 1


def test_people_who_did_not_come(clinic):
    book(clinic, 1)
    at("12:39")
    jobs.once()
    assert rows("missed") == []
    at("12:41")
    jobs.once()
    jobs.once()
    assert len(rows("missed")) == 1
    with db.work() as s:
        assert s.scalar(select(Visit)).state == "missed"


def test_daily_numbers_go_once(clinic):
    change(clinic, lambda c: setattr(c.screen, "report_time", "21:00"))
    with db.work() as s:
        s.get(Person, clinic["one.Dr. A"]).phone = "9811100000"
    book(clinic, 1)
    at("21:05")
    jobs.once()
    jobs.once()
    assert len(rows("report")) == 1 and "Booked 1" in rows("report")[0] and "P1" not in rows("report")[0]


# ---------------------------------------------------------------- waiting room, door, papers, offline
def test_tv_shows_names_only_when_wanted(clinic, screens):
    v = book(clinic, 1, name="Mala")
    at("07:10")
    screens["desk"].post(f"/api/visit/{v}/arrive")
    screens["a"].post("/api/doctor/next", {"expect": None})
    s = Screen("one", None)                                 # a TV needs no PIN
    assert s.get("/api/tv")["rooms"][0]["current"]["name"] == "Mala"
    change(clinic, lambda c: setattr(c.features, "say_names", False))
    assert "Mala" not in str(s.get("/api/tv"))


def test_door_check_in(clinic):
    v = book(clinic, 1, phone="9840012345")
    at("07:05")
    s = Screen("one", None)
    s.post("/api/door", {"token": "A1", "last4": "2345"}, code=409)
    change(clinic, lambda c: setattr(c.features, "door_checkin", True))
    s.post("/api/door", {"token": "A1", "last4": "9999"}, code=404)
    assert s.post("/api/door", {"token": "a1", "last4": "2345"})["before"] == 0
    with db.work() as x:
        assert x.get(Visit, v).state == "waiting"


def test_old_papers_as_one_pdf(clinic, screens):
    from PIL import Image
    v = book(clinic, 1)
    b = io.BytesIO()
    Image.new("RGB", (600, 800), "white").save(b, "PDF", save_all=True, append_images=[Image.open(io.BytesIO(photo_bytes((600, 800)))) for _ in range(4)])
    r = screens["desk"].post(f"/api/visit/{v}/papers", files=[("files", ("old.pdf", b.getvalue(), "application/pdf"))], data={"first": "2025-01-01", "last": "2025-12-31"})
    assert r["pages"] == 5 and r["blurred"] == [1]
    with db.work() as s:
        assert [x.day for x in s.scalars(select(Slip).order_by(Slip.page))][::4] == [date(2025, 1, 1), date(2025, 12, 31)]
        assert s.scalar(select(Patient)).old_done
    screens["desk"].post(f"/api/visit/{v}/papers", files=[("files", ("x.pdf", b"%PDF-1.4 broken", "application/pdf"))], code=400)


def test_counter_without_internet(clinic, screens):
    v = [book(clinic, i) for i in range(1, 4)]
    desk = screens["desk"]
    pack = desk.get("/api/desk/pack")
    assert set(pack["slips"]) == {str(x) for x in v} and pack["slips"][str(v[0])]["qr"].startswith("<svg")
    at("07:40")
    desk = Screen("one", clinic["one.Desk"])                # it locked itself meanwhile
    r = desk.post("/api/desk/sync", {"arrived": [{"id": v[2], "at": "2027-01-05T07:12:00"}, {"id": v[0], "at": "2027-01-05T07:15:00"},
                                                 {"id": v[0], "at": "2027-01-05T07:15:00"}, {"id": 9999, "at": "2027-01-05T07:15:00"}]})
    assert r["done"] == 2
    with db.work() as s:
        assert s.get(Visit, v[2]).arrived_at == datetime(2027, 1, 5, 7, 12)


def test_print_check(clinic, screens):
    d = screens["desk"]
    assert d.get("/api/desk")["check"] == {"due": True, "ok": None}
    d.post("/api/print-check", {"ok": False})
    assert d.get("/api/desk")["check"] == {"due": False, "ok": False}


# ---------------------------------------------------------------- Vaani's own page
@pytest.fixture
def boss(clinic):
    admin.make("elijah", "a-very-long-password")
    c = web()
    assert c.post("/api/admin/login", json={"username": "elijah", "password": "a-very-long-password"}).status_code == 200
    return c


def test_admin_sees_counts_only(clinic, boss, screens):
    book(clinic, 1, name="Secretname")
    screens["desk"].post("/api/print-check", {"ok": False})
    r = boss.get("/api/admin/clinics").json()
    assert "Secretname" not in str(r) and r["clinics"][0]["health"]["alerts"] == ["The test slip did not print right"]
    assert r["clinics"][0]["health"]["today"] == 1
    assert screens["owner"].c.get("/api/admin/clinics").status_code == 401


def test_admin_makes_a_clinic_that_works(clinic, boss):
    r = boss.post("/api/admin/clinics", json={"name": "New Clinic", "username": "new-clinic"}).json()
    assert boss.post("/api/admin/clinics", json={"name": "New Clinic", "username": "new-clinic"}).status_code == 400
    c = web()
    assert c.post("/api/clinic/login", json={"username": "new-clinic", "password": r["password"]}).status_code == 200
    owner = c.get("/api/me").json()["people"][0]
    assert c.post("/api/pin/first", json={"person": owner["id"], "code": r["start_code"], "new": "4096"}).json()["ok"]
    assert [x["done"] for x in c.get("/api/setup").json()["steps"]] == [False] * 6
    boss.patch(f"/api/admin/clinics/{r['id']}", json={"active": False})
    assert c.get("/api/me").status_code == 401


def test_admin_prices_are_free_for_each_clinic(clinic, boss):
    p = {"stage": "trial", "monthly": 1, "trial_ends": "2027-01-05"}
    assert boss.patch(f"/api/admin/clinics/{clinic['one']}", json={"plan": p}).status_code == 200
    r = boss.get("/api/admin/clinics").json()["clinics"]
    assert r[0]["plan"]["monthly"] == 1 and r[1]["plan"]["monthly"] is None and "The trial ends now" in r[0]["health"]["alerts"]


def test_rush_in_the_demo(clinic, screens, monkeypatch):
    v = book(clinic, 1)
    screens["owner"].post("/api/try/rush", code=409)
    monkeypatch.setattr(config, "DEMO", True)
    r = screens["owner"].post("/api/try/rush")
    assert len(r["rows"]) == 60 and r["same"] == 0
    with db.work() as s:
        assert [x.id for x in s.scalars(select(Visit))] == [v]
    assert rows("booked") and all("Test " not in t for t in rows())


def test_backup_is_a_whole_database(clinic):
    import sqlite3

    if db.engine.dialect.name != "sqlite":
        pytest.skip("only for SQLite")
    book(clinic, 1)
    for f in (config.DATA / "backups").glob("*.db"):
        f.unlink()
    jobs.backup()
    jobs.backup()
    files = list((config.DATA / "backups").glob("*.db"))
    assert len(files) == 1
    con = sqlite3.connect(files[0])
    assert con.execute("select count(*) from visits").fetchone()[0] == 1
    con.close()
