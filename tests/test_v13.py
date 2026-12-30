"""1.3: the clinic's own look, a demo with a doctor's clinic name, practice, and private feedback."""
import io
from datetime import timedelta

import pytest
from conftest import Screen, at
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import func, select

from app import admin as admin_page
from app import brand, clock, config, db, jobs, photos, sample, service
from app.main import app
from app.models import Base, Clinic, Device, Feedback, Message, Patient, Person, Slip, Visit
from app.settings import Look


def logo(colour="#7A1F6B", see_through=True) -> bytes:
    im = Image.new("RGBA", (400, 300), (0, 0, 0, 0) if see_through else "white")
    ImageDraw.Draw(im).ellipse((100, 80, 300, 220), fill=colour)
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


@pytest.fixture
def boss(clinic):
    admin_page.make("chief", "a-long-password")
    c = TestClient(app, headers={"X-App": "1"})
    assert c.post("/api/admin/login", json={"username": "chief", "password": "a-long-password"}).status_code == 200
    return c


def count(table, cid) -> int:
    with db.work() as s:
        return s.scalar(select(func.count()).select_from(table).where(table.clinic_id == cid))


def test_the_name_is_in_one_place():
    c = TestClient(app)
    for url in ("/", "/app", "/admin", "/b/X", "/cam", "/practice"):
        r = c.get(url)
        assert r.status_code == 200 and f'content="{brand.NAME}"' in r.text and "{{" not in r.text and "vaani" not in r.text.lower(), url
    assert c.get("/manifest.json").json()["name"] == brand.NAME


# ---------------------------------------------------------------- logo and colour
def test_logo_everywhere(clinic, screens):
    o = screens["owner"]
    r = o.post("/api/logo", files={"file": ("l.png", logo(), "image/png")})
    url = r["look"]["logo"]
    im = Image.open(io.BytesIO(TestClient(app).get(url).content))
    assert im.format == "PNG" and im.mode == "RGBA" and im.size == (201, 141)                # the empty border is gone
    assert b"PNG" not in (config.FILES / photos.logo_name(clinic["one"])).read_bytes()[:40]  # locked like every file
    code = o.get("/api/poster")["link"].rsplit("/", 1)[-1]
    for who, x in (("owner", "/api/poster"), ("desk", "/api/me"), ("desk", "/api/tv"), ("desk", "/api/print-test"), ("desk", f"/api/open/clinic/{code}")):
        assert screens[who].get(x)["look"]["logo"] == url, x
    assert screens["other"].get("/api/me")["look"]["logo"] is None                            # another clinic is not touched
    assert screens["desk"].post("/api/logo", files={"file": ("l.png", logo(), "image/png")}, code=403)
    assert o.c.delete("/api/logo").status_code == 200 and TestClient(app).get(url).status_code == 404


def test_logo_refuses_other_files(screens):
    for bad in (b"<svg onload=alert(1)>", b"%PDF-1.4", b""):
        screens["owner"].post("/api/logo", files={"file": ("x.png", bad, "image/png")}, code=400)
    empty = io.BytesIO()
    Image.new("RGB", (50, 50), "white").save(empty, "PNG")
    screens["owner"].post("/api/logo", files={"file": ("x.png", empty.getvalue(), "image/png")}, code=400)


@pytest.mark.parametrize("colour", ["#7A1F6B", "#FFD400", "#66CCFF", "#111111", "#E63946"])
def test_colour_from_a_logo_is_always_readable(colour):
    Look(colour=photos.colour_for(logo(colour)))
    Look(colour=photos.colour_for(logo(colour, see_through=False)))


def test_a_light_colour_is_refused(screens):
    s = screens["owner"].get("/api/settings")
    s["look"]["colour"] = "#FFEE88"
    assert "too light" in screens["owner"].c.put("/api/settings", json={"settings": s}).json()["error"]
    s["look"] = {"colour": "#1f3a8a", "runs_on": False}
    assert screens["owner"].c.put("/api/settings", json={"settings": s}).json()["saved"]
    assert screens["desk"].get("/api/me")["look"] == {"logo": None, "colour": "#1F3A8A", "runs_on": None}


# ---------------------------------------------------------------- adding a clinic
def test_add_a_clinic_in_one_go(boss):
    body = {"name": "Lotus Skin Clinic", "area": "Adyar", "username": "lotus", "look": {"colour": "#7A1F6B"}, "trial_days": 3, "calls": True,
            "doctors": [{"name": "Dr. One", "treats": "Skin", "fee": 400}, {"name": "Dr. Two"}],
            "sessions": [{"id": "s1", "name": "Evening", "start": "18:00", "end": "21:00"}],
            "slip": {"paper": "A6", "edge": 4, "fields": {"warning": {"mode": "print", "x": 6, "y": 139}, "qr": {"mode": "print", "x": 80, "y": 6}}}}
    r = boss.post("/api/admin/clinics", json=body).json()
    assert set(r) == {"id", "username", "password", "start_code"}                             # never a doctor's code
    c = TestClient(app, headers={"X-App": "1"})
    assert c.post("/api/clinic/login", json={"username": "lotus", "password": r["password"]}).status_code == 200
    people = c.get("/api/me").json()["people"]
    owner = next(p for p in people if p["role"] == "owner")
    assert [p["letter"] for p in people if p["role"] == "doctor"] == ["A", "B"] and not any(p["has_pin"] for p in people)
    assert c.post("/api/pin/first", json={"person": owner["id"], "code": r["start_code"], "new": "7392"}).json()["ok"]
    doc = next(p for p in c.get("/api/people").json()["people"] if p["name"] == "Dr. One")
    assert doc["needs_code"] and doc["settings"]["fee"] == 400
    code = c.post(f"/api/people/{doc['id']}/reset").json()["start_code"]
    assert c.post("/api/pin/first", json={"person": doc["id"], "code": code, "new": "8264"}).json()["ok"]
    x = next(x for x in boss.get("/api/admin/clinics").json()["clinics"] if x["username"] == "lotus")
    assert x["plan"]["stage"] == "trial" and x["plan"]["trial_ends"] == "2027-01-08"
    assert boss.post(f"/api/admin/clinics/{r['id']}/logo", files={"file": ("l.png", logo(), "image/png")}).status_code == 200
    assert boss.post(f"/api/admin/clinics/{r['id']}/reference", files={"file": ("l.png", logo(see_through=False), "image/png")}).status_code == 200


def test_add_a_clinic_with_only_a_name(boss):
    assert boss.post("/api/admin/clinics", json={"name": "Small", "username": "small"}).status_code == 200
    bad = {"name": "Small", "username": "small2", "sessions": [{"id": "a", "name": "A", "start": "10:00", "end": "12:00"}, {"id": "b", "name": "B", "start": "11:00", "end": "13:00"}]}
    r = boss.post("/api/admin/clinics", json=bad)
    assert r.status_code == 422 and "overlap" in r.json()["error"]


# ---------------------------------------------------------------- a demo with a doctor's clinic name
DEMO = {"name": "Dr. Rao's Heart Care", "area": "Guntur", "colour": "#8A1C1C", "doctors": [{"name": "Dr. K. Rao", "treats": "Heart"}]}


def test_demo_in_the_doctors_name(boss, clinic, monkeypatch):
    at("11:20")
    monkeypatch.setattr(config, "MESSAGE_MODE", "live")                                       # even then a demo sends nothing
    before = count(Patient, clinic["one"])
    r = boss.post("/api/admin/demos", json=DEMO).json()
    assert r["username"].startswith("demo-dr-rao-s-heart-care-") and clock.now().hour == 11
    assert not [c for c in boss.get("/api/admin/clinics").json()["clinics"] if c["id"] == r["id"]]     # not counted as a real clinic
    c = TestClient(app, headers={"X-App": "1"})
    assert c.post("/api/clinic/login", json={"username": r["username"], "password": r["password"]}).status_code == 200
    me = c.get("/api/me").json()
    assert me["clinic"]["name"] == DEMO["name"] and me["look"]["colour"] == "#8A1C1C" and me["testing"] and me["demo"]
    for role in ("desk", "doctor", "owner"):
        p = next(p for p in me["people"] if p["role"] == role)
        assert c.post("/api/pin", json={"person": p["id"], "pin": "2580"}).json()["ok"]
        page = c.get({"desk": "/api/desk", "doctor": "/api/doctor", "owner": "/api/report"}[role])
        assert page.status_code == 200
        if role == "doctor":
            assert page.json()["current"] and page.json()["next"]
            assert c.post("/api/doctor/next", json={}).status_code == 200
    with db.work() as s:
        assert {m.state for m in s.scalars(select(Message).where(Message.clinic_id == r["id"]))} == {"test"}
    code = r["poster"].rsplit("/", 1)[-1]
    ask = c.post(f"/api/open/clinic/{code}/ask", json={"doctor": next(p["id"] for p in me["people"] if p["role"] == "doctor"), "day": "2027-01-06", "session": "s1",
                                                       "name": "Visitor", "phone": "9000000001", "age": 40})
    assert ask.status_code in (200, 409)
    assert count(Patient, clinic["one"]) == before
    # opened with one tap, started again, and deleted
    b = TestClient(app, headers={"X-App": "1"}, cookies=boss.cookies)
    assert b.post(f"/api/admin/demos/{r['id']}/open").json() == {"ok": True} and b.get("/api/me").json()["clinic"]["name"] == DEMO["name"]
    boss.post(f"/api/admin/clinics/{r['id']}/logo", files={"file": ("l.png", logo(), "image/png")})
    again = boss.post(f"/api/admin/demos/{r['id']}/again").json()
    assert again["id"] != r["id"] and again["username"] == r["username"] and again["password"] == r["password"] and again["look"]["logo"]
    assert not (config.FILES / str(r["id"])).exists()
    assert boss.request("DELETE", f"/api/admin/demos/{again['id']}").json() == {"ok": True}
    nothing_left(again["id"])


def nothing_left(cid):
    with db.work() as s:
        assert s.get(Clinic, cid) is None
    for t in Base.metadata.sorted_tables:
        if "clinic_id" in t.c:
            with db.work() as s:
                assert s.scalar(select(func.count()).select_from(t).where(t.c.clinic_id == cid)) == 0, t.name
    assert not (config.FILES / str(cid)).exists()


def test_a_real_clinic_can_never_be_deleted(boss, clinic):
    for url in (f"/api/admin/demos/{clinic['one']}", ):
        assert boss.request("DELETE", url).status_code == 404
    assert boss.post(f"/api/admin/demos/{clinic['one']}/open").status_code == 404
    assert boss.post(f"/api/admin/demos/{clinic['one']}/again").status_code == 404
    with pytest.raises(RuntimeError), db.work() as s:
        sample.remove(s, s.get_one(Clinic, clinic["one"]))
    assert count(Person, clinic["one"]) == 4


def test_old_demos_disappear_by_themselves(boss, clinic):
    at("11:20")
    r = boss.post("/api/admin/demos", json=DEMO).json()
    jobs.once()
    assert count(Patient, r["id"]) > 30
    clock.fixed += timedelta(days=2, minutes=1)
    jobs.once()
    nothing_left(r["id"])
    assert count(Person, clinic["one"]) == 4


def test_demos_need_the_admin(clinic, screens):
    assert screens["owner"].c.post("/api/admin/demos", json=DEMO).status_code == 401


# ---------------------------------------------------------------- practice
def test_practice_never_touches_the_real_clinic(clinic, screens):
    at("12:30")
    desk, screens["a"] = Screen("one", clinic["one.Desk"]), Screen("one", clinic["one.Dr. A"])
    d = desk.get("/api/desk")["doctors"][0]
    desk.post("/api/walkin", {"doctor": d["id"], "session": d["session"]["id"], "name": "Real Person", "phone": "9840011111"})
    real = desk.get("/api/desk")["visits"]
    key = desk.post("/api/practice")["key"]
    tab = TestClient(app, headers={"X-App": "1", "X-Practice": key}, cookies=desk.c.cookies)      # the same computer, another tab
    me = tab.get("/api/me").json()
    assert me["kind"] == "practice" and me["clinic"]["name"] == "Clinic one" and me["person"]["role"] == "desk" and me["testing"]
    mine = tab.get("/api/desk").json()
    assert len(mine["visits"]) > 20 and "Real Person" not in str(mine)
    who = tab.get("/api/practice").json()["people"]
    assert {p["name"] for p in who} == {"Dr. A", "Dr. B", "Desk"}
    doc = next(p for p in who if p["name"] == "Dr. A")
    assert tab.post("/api/practice/as", json={"person": doc["id"]}).json()["ok"] and tab.post("/api/doctor/next", json={}).status_code == 200
    assert tab.post("/api/practice/as", json={"person": clinic["one.Owner"]}).status_code == 404   # never a real login
    assert "Real Person" not in str(tab.get("/api/tv").json()) and [x["id"] for x in tab.get("/api/tv").json()["rooms"]] != [clinic["one.Dr. A"]]
    # the real page in the other tab goes on as before, and the real TV too
    assert desk.get("/api/desk")["visits"] == real and desk.get("/api/me")["kind"] == ""
    assert screens["a"].get("/api/doctor")["seen"] == 0
    plain = TestClient(app, cookies=desk.c.cookies)                                          # a picture cannot send a header, its address has the key
    with db.work() as s:
        photo = s.scalar(select(Slip.id).join(Visit, Visit.id == Slip.visit_id).where(Visit.clinic_id == _practice_id()).order_by(Slip.id))
    assert plain.get(f"/api/slip/{photo}.jpg?practice={key}").status_code == 200 and plain.get(f"/api/slip/{photo}.jpg").status_code == 404
    cid = _practice_id()
    assert tab.post("/api/practice/end").json() == {"ok": True}
    nothing_left(cid)
    r = tab.get("/api/me")
    assert r.status_code == 410 and r.json()["kind"] == "practice"                            # and never falls back to the real clinic
    assert desk.get("/api/desk")["visits"] == real


def _practice_id():
    with db.work() as s:
        return s.scalar(select(Clinic.id).where(Clinic.kind == "practice"))


def test_a_real_key_is_no_practice_key(clinic, screens):
    key = screens["desk"].c.cookies["clinic_key"]
    assert TestClient(app, headers={"X-App": "1", "X-Practice": key}).get("/api/me").status_code == 410
    screens["desk"].post("/api/practice/end", code=409)
    screens["desk"].post("/api/practice/as", {"person": clinic["one.Dr. A"]}, code=409)       # no way around the PIN
    assert Screen("one", None).c.post("/api/practice").status_code == 401                     # locked: PIN first


def test_a_doctor_practises_with_the_own_name(clinic, screens):
    at("12:30")
    screens["b"] = Screen("one", clinic["one.Dr. B"])
    key = screens["b"].post("/api/practice")["key"]
    tab = TestClient(app, headers={"X-App": "1", "X-Practice": key})
    assert tab.get("/api/me").json()["person"]["name"] == "Dr. B" and tab.get("/api/doctor").json()["current"]
    clock.fixed += timedelta(hours=3)
    assert tab.get("/api/me").json()["person"]                                                # no PIN after a break, there is none
    screens["b"] = Screen("one", clinic["one.Dr. B"])
    for _ in range(6):
        screens["b"].post("/api/practice")
    with db.work() as s:
        assert s.scalar(select(func.count()).where(Clinic.kind == "practice")) == 4
    clock.fixed += timedelta(hours=7)
    jobs.once()
    with db.work() as s:
        assert s.scalar(select(func.count()).where(Clinic.kind != "")) == 0 and s.scalar(select(func.count()).select_from(Slip)) == 0
        assert s.scalar(select(func.count()).select_from(Device).where(Device.name == "Practice")) == 0


# ---------------------------------------------------------------- private feedback
def finished(clinic, screens):
    at("12:30")
    screens |= {"desk": Screen("one", clinic["one.Desk"]), "a": Screen("one", clinic["one.Dr. A"]), "owner": Screen("one", clinic["one.Owner"])}
    d = next(x for x in screens["desk"].get("/api/desk")["doctors"] if x["id"] == clinic["one.Dr. A"])
    v = screens["desk"].post("/api/walkin", {"doctor": d["id"], "session": d["session"]["id"], "name": "Mala Devi", "phone": "9840011111"})["id"]
    with db.work() as s:
        code = s.get_one(Visit, v).code
    assert screens["desk"].get(f"/api/open/visit/{code}")["feedback"] is None                 # not before the visit
    assert TestClient(app, headers={"X-App": "1"}).post(f"/api/open/visit/{code}/feedback", json={"stars": 5}).status_code == 409
    screens["a"].post("/api/doctor/next")
    screens["a"].post("/api/doctor/next", {"expect": v})
    screens["desk"].post(f"/api/visit/{v}/finish", {"fee": 300, "paid_by": "cash"})
    return v, code


def test_feedback_only_for_the_owner(clinic, screens):
    v, code = finished(clinic, screens)
    phone = TestClient(app, headers={"X-App": "1"})
    assert phone.get(f"/api/open/visit/{code}").json()["feedback"] == {"stars": 0}
    assert phone.post(f"/api/open/visit/{code}/feedback", json={"stars": 2, "text": "Waited  long"}).json() == {"ok": True}
    r = screens["owner"].get("/api/feedback")
    assert r["count"] == 1 and r["mean"] == 2 and r["new"] == 1 and r["rows"][0]["text"] == "Waited long"
    assert r["rows"][0]["name"] is None and "Mala" not in str(r) and "98400" not in str(r)
    for who in ("desk", "a"):
        screens[who].get("/api/feedback", code=403)
    phone.post(f"/api/open/visit/{code}/feedback", json={"stars": 4, "text": "Fine", "call": True})     # changed, still one row
    r = screens["owner"].get("/api/feedback")
    assert r["count"] == 1 and r["rows"][0]["name"] == "Mala Devi" and r["rows"][0]["phone"] == "9840011111"
    screens["owner"].post("/api/feedback/seen", {"ids": [r["rows"][0]["id"]]})
    assert screens["owner"].get("/api/feedback")["new"] == 0
    clock.fixed += timedelta(days=15)
    assert phone.post(f"/api/open/visit/{code}/feedback", json={"stars": 1}).status_code == 409


def test_feedback_line_and_switch(clinic, screens):
    v, code = finished(clinic, screens)
    jpg = io.BytesIO()
    Image.effect_noise((600, 800), 90).convert("RGB").save(jpg, "JPEG")
    screens["desk"].post(f"/api/visit/{v}/photo", files={"file": ("a.jpg", jpg.getvalue(), "image/jpeg")})
    with db.work() as s:
        assert s.scalar(select(Message.text).where(Message.kind == "slip")).endswith(f"/t/{code}")
        c = s.get_one(Clinic, clinic["one"])
        x = service.conf(c)
        x.features.feedback = False
        c.settings = x.model_dump(mode="json")
    assert screens["desk"].get(f"/api/open/visit/{code}")["feedback"] is None


def test_feedback_goes_with_the_patient(clinic, screens):
    from app.models import Forget
    v, code = finished(clinic, screens)
    TestClient(app, headers={"X-App": "1"}).post(f"/api/open/visit/{code}/feedback", json={"stars": 1, "text": "x", "call": True})
    with db.work() as s:
        s.add(Forget(doctor_id=clinic["one.Dr. A"], patient_id=s.get_one(Visit, v).patient_id, on=clock.now().date()))
    jobs.once()
    assert count(Feedback, clinic["one"]) == 0


def test_contact_on_the_home_page(tmp_path, monkeypatch):
    monkeypatch.setattr(brand, "PHONE_FILE", tmp_path / "phone.txt")
    assert "tel:" not in brand.contact() and brand.EMAIL in brand.contact()              # no file: only the email
    (tmp_path / "phone.txt").write_bytes("\ufeff+91 98400 00000\r\n".encode())            # saved by Notepad
    assert 'href="tel:+919840000000">+91 98400 00000<' in brand.contact() and "wa.me/919840000000" in brand.contact()
    monkeypatch.setenv("APP_PHONE", "+91 1")
    assert "+91 98400" not in brand.contact()
