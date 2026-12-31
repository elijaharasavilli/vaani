import io
import os
import threading
from datetime import date, timedelta

import pytest
from conftest import DAY, Screen, at
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import select

from app import db, service
from app.main import app
from app.models import Clinic, Message, Person, Slip, Visit
from app.settings import ClinicSettings


def book(ids, n, source="whatsapp", doctor="one.Dr. A", session="m", phone=None, day=DAY, name=None):
    with db.work() as s:
        c = s.get(Clinic, ids["one"])
        v, new = service.book(s, c, ids[doctor], day, session, source, name=name or f"P{n}", phone=phone or f"90000{n:05d}", age=30, sex="F", lang="en")
        return v.id


def photo_bytes(size=(1200, 1600), fmt="JPEG", **k):
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    for y in range(40, size[1], 60):
        d.line((20, y, size[0] - 20, y), "black", 5)
    b = io.BytesIO()
    im.save(b, fmt, **k)
    return b.getvalue()


def change(ids, fn, clinic="one"):
    with db.work() as s:
        c = s.get(Clinic, ids[clinic])
        conf = ClinicSettings.model_validate(c.settings)
        fn(conf)
        c.settings = ClinicSettings.model_validate(conf.model_dump()).model_dump(mode="json")


def test_a_whole_session(clinic, screens):
    desk, a = screens["desk"], screens["a"]
    v = [book(clinic, i) for i in range(1, 7)]
    at("07:10")
    for i in (0, 1, 3, 4):                                  # token 3 (index 2) is missing
        desk.post(f"/api/visit/{v[i]}/arrive")
    assert a.post("/api/doctor/next", {"expect": None})["token"] == "A1"
    assert a.post("/api/doctor/next", {"expect": None})["token"] == "A1"      # the same button pressed twice
    at("07:16")
    assert a.post("/api/doctor/next", {"expect": v[0]})["token"] == "A2"
    at("07:22")
    assert a.post("/api/doctor/next", {"expect": v[1]})["token"] == "A4"
    desk.post(f"/api/visit/{v[2]}/arrive")                  # token 3 comes late: one more person goes first
    page = a.get("/api/doctor")
    assert [x["token"] for x in page["next"]] == ["A5", "A3"] and page["next"][1]["lane"] == "late"
    change(clinic, lambda c: setattr(c.queue, "late_after", 0))
    desk.post(f"/api/visit/{v[2]}/arrive/undo")
    desk.post(f"/api/visit/{v[2]}/arrive")                  # this clinic wants late people to go in at once
    page = a.get("/api/doctor")
    assert [x["token"] for x in page["next"]] == ["A3", "A5"]
    at("07:28")
    assert a.post("/api/doctor/next", {"expect": v[3]})["token"] == "A3"
    assert a.post("/api/doctor/bring-back")["token"] == "A4"                  # wrong tap
    assert a.get("/api/doctor")["current"]["token"] == "A4"
    assert [x["token"] for x in a.get("/api/doctor")["next"]] == ["A3", "A5"]
    assert a.post("/api/doctor/next", {"expect": v[3]})["token"] == "A3"
    rows = {x["token"]: x for x in desk.get("/api/desk")["visits"]}
    assert rows["A4"]["state"] == "counter" and rows["A4"]["fee_ask"] == 300
    desk.post(f"/api/visit/{v[3]}/finish", {"fee": 300, "paid_by": "upi", "next_days": 14, "tablets": "given"})
    a.post("/api/doctor/bring-back", code=409)              # already gone home
    desk.post(f"/api/visit/{v[3]}/finish/undo")
    assert a.post("/api/doctor/bring-back")["token"] == "A4"


def test_no_two_people_get_the_same_token_in_a_rush(clinic):
    out, errors = [], []

    def one(i):
        try:
            out.append(book(clinic, i, ("whatsapp", "call", "online")[i % 3]))
        except Exception as e:
            errors.append(e)
    t = [threading.Thread(target=one, args=(i,)) for i in range(55)]
    [x.start() for x in t]
    [x.join() for x in t]
    assert not errors, errors[:2]
    with db.work() as s:
        assert sorted(s.scalars(select(Visit.number))) == list(range(1, 56))


def test_same_person_twice_is_one_token_but_a_family_can_book(clinic):
    a = book(clinic, 1, phone="+91 98400 12345", name="Mala")
    assert book(clinic, 1, phone="098400-12345", name="mala ") == a
    assert book(clinic, 2, phone="9840012345", name="Son of Mala") != a


def test_booking_rules_come_from_settings(clinic):
    def tomorrow(c):
        c.booking.open_days_before, c.booking.open_time = 1, "18:15"
    change(clinic, tomorrow)
    day = DAY + timedelta(days=2)                           # Thursday, the morning session runs
    with pytest.raises(service.Problem, match="Booking opens on 6 Jan 2027 at 6:15 PM"):
        book(clinic, 1, day=day)
    at("18:15", day - timedelta(days=1))
    book(clinic, 1, day=day)
    with pytest.raises(service.Problem, match="not here"):
        book(clinic, 1, day=day + timedelta(days=1))        # Friday has no morning session

    def small(c):
        c.booking.most, c.booking.keep_walkin = 3, 1
    change(clinic, small)
    book(clinic, 2, day=day)
    with pytest.raises(service.Problem, match="All tokens"):
        book(clinic, 3, day=day)
    change(clinic, lambda c: setattr(c.booking, "calls", False))
    with pytest.raises(service.Problem, match="switched off"):
        book(clinic, 9, "call", day=day)
    change(clinic, lambda c: setattr(c.booking, "paused", True))
    with pytest.raises(service.Problem, match="paused"):
        book(clinic, 9, day=day)


def test_doctors_page_is_private(clinic, screens):
    desk, a, b = screens["desk"], screens["a"], screens["b"]
    v = book(clinic, 1)
    at("07:10")
    desk.post(f"/api/visit/{v}/arrive")
    a.post("/api/doctor/next", {"expect": None})
    a.post("/api/doctor/next", {"expect": v})
    f = {"file": ("x.jpg", photo_bytes(), "image/jpeg")}
    sid = desk.post(f"/api/visit/{v}/photo", files=f, data={"kind": "slip"})["id"]
    old = desk.post(f"/api/visit/{v}/photo", files=f, data={"kind": "old", "day": "2025-08-05"})["id"]
    a.get(f"/api/slip/{sid}.jpg")
    a.get(f"/api/slip/{old}.jpg")
    desk.get(f"/api/slip/{sid}.jpg")                        # today's slip, to give the tablets
    desk.get(f"/api/slip/{old}.jpg", code=403)              # never an old one
    b.get(f"/api/slip/{sid}.jpg", code=404)
    screens["owner"].get(f"/api/slip/{sid}.jpg", code=403)
    screens["other"].get(f"/api/slip/{sid}.jpg", code=404)
    screens["other_a"].get(f"/api/slip/{sid}.jpg", code=404)
    desk.post(f"/api/visit/{v}/finish", {"fee": 0, "paid_by": "free"})
    desk.get(f"/api/slip/{sid}.jpg", code=403)              # gone home, so closed for the counter
    for screen in ("desk", "owner"):
        screens[screen].get("/api/doctor", code=403)
        screens[screen].post("/api/doctor/next", {}, code=403)
    for screen in ("a", "owner"):
        screens[screen].get("/api/desk", code=403)
        screens[screen].get("/api/patients", code=403)
    screens["other"].post(f"/api/visit/{v}/arrive", code=404)
    assert screens["desk"].c.put("/api/settings", json={"settings": {}}).status_code == 403
    b.post(f"/api/doctor/star/{sid}", {"on": True}, code=404)
    text = str(desk.get("/api/desk")) + str(desk.get("/api/patients"))
    assert "reason" not in text


def doors():
    from app.admin import admin
    from app.api import api
    from app.camera import camera
    from app.owner import owner
    from app.records import records
    from app.branches import pages
    out = [(m, r.path) for part in (api, records, owner, camera, pages, admin) for r in part.routes for m in r.methods if m != "HEAD"]
    assert len(out) > 60                                    # the list is real, this test once checked nothing
    return out


ANY = {"person": 1, "pin": "1", "old": "1", "new": "1", "on": True, "minutes": 1, "day": "2027-01-05", "code": "x", "fee": 1, "paid_by": "upi",
       "settings": {}, "doctor": 1, "session": "m", "name": "xx", "username": "abcd", "phone": "9840012345", "design": None, "arrived": [], "ok": True, "yes": True, "visit": None, "steps": [], "ids": [1], "stars": 5}


def test_every_door_needs_a_login(clinic):
    c = TestClient(app, headers={"X-App": "1"})
    free = {"/api/clinic/login", "/api/admin/login"}
    for m, path in doors():
        if path in free:
            continue
        url = path.replace("{vid}", "1").replace("{sid}", "1").replace("{pid}", "1").replace("{did}", "1").replace("{jid}", "1").replace("{cid}", "1").replace("{doctor}", "0")
        if "photo" in url or "papers" in url or ("reference" in url or "logo" in url) and m == "POST":
            got = c.request(m, url, files={"file": b"x", "files": b"x"}, data={"phone": "9840012345", "visit": "1"})
        else:
            got = c.request(m, url, params={"phone": "1"}, json=None if m == "GET" else ANY)
        assert got.status_code == 401, (m, url, got.status_code, got.text)


def test_a_locked_screen_opens_nothing(clinic):
    s = Screen("one", None)
    open_ok = {"/api/me", "/api/pin", "/api/pin/first", "/api/lock", "/api/live", "/api/tv", "/api/door", "/api/cam", "/api/cam/photo", "/api/cam/scan", "/api/cam/print", "/api/cam/job/{jid}", "/api/cam/job/{jid}/stop", "/api/clinic/login", "/api/clinic/logout"}
    for m, path in doors():
        if path in open_ok or path.startswith("/api/admin"):
            continue
        url = path.replace("{vid}", "1").replace("{sid}", "1").replace("{pid}", "1").replace("{did}", "1").replace("{jid}", "1").replace("{cid}", "1").replace("{doctor}", "0")
        if "photo" in url or "papers" in url or ("reference" in url or "logo" in url) and m == "POST":
            got = s.c.request(m, url, files={"file": b"x", "files": b"x"}, data={"phone": "9840012345", "visit": "1"})
        else:
            got = s.c.request(m, url, params={"phone": "1"}, json=None if m == "GET" else ANY)
        assert got.status_code == 401, (m, url, got.status_code, got.text)


def test_other_websites_cannot_press_buttons(clinic, screens):
    c = screens["desk"].c
    assert c.post("/api/lock", headers={"X-App": ""}).status_code == 403


def test_pin_locks_and_screen_locks_by_itself(clinic, screens):
    s = Screen("one", None)
    p = clinic["one.Dr. A"]
    s.get("/api/doctor", code=401)
    for left in (4, 3, 2, 1, 0):
        assert s.post("/api/pin", {"person": p, "pin": "0000"})["left"] == left
    r = s.post("/api/pin", {"person": p, "pin": "2580"})
    assert not r["ok"] and r["wait"] >= 1                   # even the right PIN has to wait now
    opened = screens["a"].get("/api/doctor/prefs")["opened"]
    assert [x["ok"] for x in opened[:5]] == [False] * 5     # the doctor sees who tried
    at("07:03")
    assert s.post("/api/pin", {"person": p, "pin": "2580"})["ok"]
    s.get("/api/doctor")
    for t in ("07:10", "07:17", "07:19"):
        at(t)
        s.c.get("/api/doctor", headers={"X-Quiet": "1"})    # the screen refreshes, nobody is working
    s.get("/api/doctor", code=401)


def test_pin_of_another_clinic_does_not_work(clinic):
    s = Screen("one", None)
    s.post("/api/pin", {"person": clinic["two.Dr. A"], "pin": "2580"}, code=404)


def test_weak_pins(clinic, screens):
    for bad in ("1111", "1234", "9876", "12", "abcd"):
        screens["a"].post("/api/pin/change", {"old": "2580", "new": bad}, code=400)
    screens["a"].post("/api/pin/change", {"old": "2580", "new": "4096"})


def test_star_opens_and_only_one(clinic, screens):
    desk, a = screens["desk"], screens["a"]
    v = book(clinic, 1)
    at("07:10")
    desk.post(f"/api/visit/{v}/arrive")
    a.post("/api/doctor/next", {"expect": None})
    f = {"file": ("x.png", photo_bytes(fmt="PNG"), "image/png")}
    ids = [desk.post(f"/api/visit/{v}/photo", files=f, data={"kind": "old", "day": f"2026-0{m}-01"})["id"] for m in (3, 5, 7)]
    a.post(f"/api/doctor/star/{ids[0]}", {"on": True})
    a.post(f"/api/doctor/star/{ids[1]}", {"on": True})
    slips = a.get("/api/doctor")["current"]["slips"]
    assert [x["day"] for x in slips] == ["1 Jul 2026", "1 May 2026", "1 Mar 2026"] and [x["star"] for x in slips] == [False, True, False]


def test_photos_lose_their_location_and_bad_files_are_refused(clinic, screens):
    desk = screens["desk"]
    v = book(clinic, 1)
    at("07:10")
    desk.post(f"/api/visit/{v}/arrive")
    ex = Image.Exif()
    ex[0x010F] = "SecretPhone"
    ex[0x0112] = 6                                          # the phone was held sideways
    r = desk.post(f"/api/visit/{v}/photo", files={"file": ("x.jpg", photo_bytes(exif=ex), "image/jpeg")}, data={"kind": "old"})
    with db.work() as s:
        from app import config, photos
        path = config.FILES / s.get(Slip, r["id"]).file
    assert path.read_bytes().startswith(b"VAANI1") and b"SecretPhone" not in photos.read(path.relative_to(config.FILES).as_posix())
    assert Image.open(io.BytesIO(photos.read(path.relative_to(config.FILES).as_posix()))).size == (1600, 1200)
    for name, data in (("x.jpg", b"<script>"), ("x.svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>"), ("x.jpg", os.urandom(4000))):
        desk.post(f"/api/visit/{v}/photo", files={"file": (name, data, "image/jpeg")}, data={"kind": "old"}, code=400)


def test_messages_are_in_the_patients_language_and_never_name_the_illness(clinic, screens):
    with db.work() as s:
        c = s.get(Clinic, clinic["one"])
        for i, lang in enumerate(("en", "ta", "te")):
            v, _ = service.book(s, c, clinic["one.Dr. A"], DAY, "m", "whatsapp", name="Mala", phone=f"984001234{i}", lang=lang, reason="Itching")
        texts = [m.text for m in s.scalars(select(Message))]
        assert "Token A1" in texts[0] and "டோக்கன் A2" in texts[1] and "టోకెన్ A3" in texts[2]
        assert all("Itching" not in t and "{" not in t for t in texts)
        assert {m.state for m in s.scalars(select(Message))} == {"test"}


def test_leave_asks_first(clinic, screens):
    day = DAY + timedelta(days=2)
    change(clinic, lambda c: setattr(c.booking, "open_days_before", 7))
    for i in range(3):
        book(clinic, i, day=day)
    a = screens["a"]
    assert a.post("/api/doctor/leave", {"day": day.isoformat()}) == {"patients": 3, "done": False}
    with db.work() as s:
        assert len([v for v in s.scalars(select(Visit)) if v.state == "booked"]) == 3
    a.post("/api/doctor/leave", {"day": day.isoformat(), "confirm": True})
    with db.work() as s:
        assert {v.state for v in s.scalars(select(Visit))} == {"cancelled"}
        assert len([m for m in s.scalars(select(Message)) if m.kind == "leave"]) == 3
    with pytest.raises(service.Problem, match="on leave"):
        book(clinic, 9, day=day)
    book(clinic, 9, doctor="one.Dr. B", day=day)


def test_running_late_moves_times_once(clinic, screens):
    v = book(clinic, 1)
    at("07:05")
    a = screens["a"]
    assert a.post("/api/doctor/late", {"minutes": 15})["told"] == 1
    a.post("/api/doctor/late", {"minutes": 15})
    with db.work() as s:
        assert service.say_time(s.get(Visit, v).come_at) == "7:25 AM"
        assert len([m for m in s.scalars(select(Message)) if m.kind == "late"]) == 1


def test_settings_warn_before_moving_patients(clinic, screens):
    book(clinic, 1)
    o = screens["owner"]
    conf = o.get("/api/settings")
    conf["changes"] = [{"date": DAY.isoformat(), "closed": True}]
    assert o.c.put("/api/settings", json={"settings": conf}).json() == {"saved": False, "patients": 1}
    assert o.c.put("/api/settings", json={"settings": conf, "confirm": True}).json()["saved"]
    for bad in ({"sessions": [{"id": "x", "name": "X", "start": "10:00", "end": "09:00"}]},
                {"sessions": [{"id": "x", "name": "X", "start": "10:00", "end": "12:00"}, {"id": "y", "name": "Y", "start": "11:00", "end": "13:00"}]},
                {"texts": {"booked": {"en": "Hi {illness}"}}}, {"slip": {"paper": "A6", "fields": {"qr": {"x": 140, "y": 5}}}},
                {"timezone": "Mars/Base"}, {"anything": 1}):
        r = o.c.put("/api/settings", json={"settings": bad})
        assert r.status_code == 422, bad


def test_fees_follow_the_doctors_own_rule(clinic, screens):
    with db.work() as s:
        c = s.get(Clinic, clinic["one"])
        d = s.get(Person, clinic["one.Dr. A"])
        first = s.get(Visit, book_done(s, c, d, DAY))
        assert service.fee_for(s, first) == 300
        for days, fee in ((2, 0), (7, 0), (9, 200)):
            v = Visit(code=f"X{days}", clinic_id=c.id, doctor_id=d.id, patient=first.patient, day=DAY + timedelta(days=days), session="m",
                      number=1, source="walkin", state="counter", booked_at=first.booked_at, come_at=first.come_at, marks=[])
            s.add(v)
            s.flush()
            assert service.fee_for(s, v) == fee
            s.delete(v)
            s.flush()


def book_done(s, c, d, day: date) -> int:
    v, _ = service.book(s, c, d.id, day, "m", "walkin", name="Mala", phone="9840012345")
    v.state = "done"
    s.flush()
    return v.id


def test_test_patients_come_back_without_a_new_token(clinic, screens):
    desk, a = screens["desk"], screens["a"]
    v = [book(clinic, i) for i in range(1, 4)]
    at("07:10")
    [desk.post(f"/api/visit/{x}/arrive") for x in v]
    a.post("/api/doctor/next", {"expect": None})
    a.post(f"/api/doctor/test/{v[0]}")
    a.post("/api/doctor/next", {"expect": None})
    desk.post(f"/api/visit/{v[0]}/back")
    assert [x["token"] for x in a.get("/api/doctor")["next"]] == ["A1", "A3"]


def test_scan(clinic, screens):
    desk = screens["desk"]
    v = book(clinic, 1)
    with db.work() as s:
        code = s.get(Visit, v).code
    assert "P1" not in code
    assert desk.post("/api/scan", {"code": code})["id"] == v
    assert desk.post("/api/scan", {"code": f"http://old.example/t/{code}"})["id"] == v      # still works after a domain change
    screens["other"].post("/api/scan", {"code": code}, code=404)
    at("07:10")
    desk.post(f"/api/visit/{v}/arrive")
    assert desk.post(f"/api/visit/{v}/arrive", code=409)["kind"] == "already"
    at("08:00", DAY + timedelta(days=2))
    desk = Screen("one", clinic["one.Desk"])
    assert desk.post("/api/scan", {"code": code}, code=409)["kind"] == "old"


def test_come_now_goes_once_and_to_the_right_people(clinic, screens):
    desk, a = screens["desk"], screens["a"]
    v = [book(clinic, i) for i in range(1, 9)]
    at("07:10")
    for x in v[:3]:
        desk.post(f"/api/visit/{x}/arrive")
    a.post("/api/doctor/next", {"expect": None})            # 1 inside, 2 and 3 waiting
    with db.work() as s:
        told = [m.visit_id for m in s.scalars(select(Message).where(Message.kind == "come_now"))]
    assert told == [v[3]]                                   # two people before token 4
    a.post("/api/doctor/next", {"expect": v[0]})
    with db.work() as s:
        told = [m.visit_id for m in s.scalars(select(Message).where(Message.kind == "come_now"))]
    assert told == [v[3], v[4]]


@pytest.mark.parametrize("hour", ["00:00", "00:05", "00:40", "01:30", "06:50", "13:00", "18:50", "23:20", "23:59"])
def test_demo_clinic_builds_at_any_hour(clinic, hour, monkeypatch):
    from datetime import datetime

    from app import clock, demo
    clock.fixed = None
    now = clock.now()
    monkeypatch.setattr(clock, "shift", datetime.combine(now.date(), datetime.strptime(hour, "%H:%M").time()) - now)
    demo.seed(quiet=True)
    s = TestClient(app, headers={"X-App": "1"})
    s.post("/api/clinic/login", json={"username": "malar-clinic", "password": "malar-demo-1"})
    people = {p["name"]: p["id"] for p in s.get("/api/me").json()["people"]}
    s.post("/api/pin", json={"person": people["Selvi"], "pin": "2580"})
    d = s.get("/api/desk").json()
    assert len(d["visits"]) == 34 and {"waiting", "inside", "counter", "done", "booked"} <= {v["state"] for v in d["visits"]}
