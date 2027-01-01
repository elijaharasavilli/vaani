"""1.7: seniors go in sooner, patients without a phone, next visit boxes and the booking three days before."""
import json
import shutil
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from conftest import DAY, Screen, at
from PIL import Image, ImageDraw
from sqlalchemy import select, text
from test_app import book, change, photo_bytes
from test_more import hear, rows
from test_v11 import phone as open_phone
from test_v16 import both, scan  # noqa: F401  (both is a fixture)

from app import branches, db, jobs, service, upgrade
from app.line import LATE, Waiting, order
from app.models import Clinic, Join, Patient, Visit
from app.settings import SlipDesign

A = "9840012345"


@pytest.fixture
def screens(clinic):
    return {"desk": Screen("one", clinic["one.Desk"]), "a": Screen("one", clinic["one.Dr. A"]), "b": Screen("one", clinic["one.Dr. B"]),
            "owner": Screen("one", clinic["one.Owner"]), "other": Screen("two", clinic["two.Desk"])}


def walk(desk, clinic, name="Murugan", code=200, **k):
    return desk.post("/api/walkin", {"doctor": clinic["one.Dr. A"], "session": "m", "name": name} | k, code)


def phone(clinic, which="one"):
    """The staff phone, connected to an open laptop."""
    return open_phone(Screen(which, clinic[f"{which}.Desk"]).post("/api/camera")["url"])


def later(clinic, clock, day, who="Desk"):
    """Another day: the laptop locked itself meanwhile, so it is opened again."""
    at(clock, day)
    return Screen("one", clinic[f"one.{who}"])


def names(desk):
    return [v["name"] for v in sorted((v for v in desk.get("/api/desk")["visits"] if v["state"] == "waiting"), key=lambda v: v["place"])]


# ---------------------------------------------------------------- 1. seniors
def test_the_rule_two_others_then_one():
    p = lambda n, **k: Waiting(n, n, n, **k)
    assert [w.id for w in order([p(1), p(2), p(3), p(4), p(9, soon=2)])] == [1, 2, 9, 3, 4]
    assert [w.id for w in order([p(1), p(2), p(3), p(4), p(5), p(8, soon=2), p(9, soon=5)])] == [1, 2, 8, 3, 4, 9, 5]
    assert [w.id for w in order([p(1, soon=2), p(2), p(3)])] == [1, 2, 3]                       # never later than the normal place
    assert [w.id for w in order([p(1), p(2), p(3, urgent=True), p(9, soon=0)])] == [3, 9, 1, 2]
    for rule in ("alternate", "next", "end"):
        a = [p(1), p(2, lane=LATE), p(3), p(4), p(5, soon=1), p(6, lane=LATE, soon=1)]
        assert sorted(w.id for w in order(a, rule=rule)) == [1, 2, 3, 4, 5, 6]


def test_the_counter_lets_a_senior_go_sooner(clinic, screens):
    desk, a = screens["desk"], screens["a"]
    at("07:05")
    for i, age in enumerate((30, 40, 50, 35, 70, 45, 80), 1):
        walk(desk, clinic, f"P{i}", age=age)
    row = {v["name"]: v for v in desk.get("/api/desk")["visits"]}
    assert row["P5"]["senior"] and row["P7"]["senior"] and not row["P1"]["senior"]
    assert desk.post(f"/api/visit/{row['P5']['id']}/soon", {"on": True}) == {"before": 2}
    assert desk.post(f"/api/visit/{row['P7']['id']}/soon", {"on": True}) == {"before": 5}
    want = ["P1", "P2", "P5", "P3", "P4", "P7", "P6"]
    assert names(desk) == want
    a.post("/api/doctor/next", {"expect": None})
    assert names(desk) == want[1:]                                      # the order stays while people go in
    a.post("/api/doctor/next", {"expect": row["P1"]["id"]})
    a.post("/api/doctor/next", {"expect": row["P2"]["id"]})
    assert names(desk) == want[3:]
    tv = desk.get("/api/tv")["rooms"][0]
    assert tv["current"]["name"] == "P5" and tv["current"]["slow"] and not tv["next"][0]["slow"]
    assert "enior" not in json.dumps(tv) and "70" not in json.dumps(tv["current"])       # the TV never says why
    desk.post(f"/api/visit/{row['P7']['id']}/soon", {"on": False})
    assert names(desk) == ["P3", "P4", "P6", "P7"]
    desk.post(f"/api/visit/{row['P5']['id']}/soon", {"on": True}, 409)                   # he is inside


def test_by_itself_and_other_settings(clinic, screens):
    change(clinic, lambda c: (setattr(c.queue, "senior_auto", True), setattr(c.queue, "soon_after", 1), setattr(c.queue, "senior_age", 60)))
    at("07:05")
    for i, age in enumerate((30, 40, 50, 61), 1):
        walk(screens["desk"], clinic, f"P{i}", age=age)
    assert names(screens["desk"]) == ["P1", "P4", "P2", "P3"]
    v = next(v for v in screens["desk"].get("/api/desk")["visits"] if v["name"] == "P4")
    screens["desk"].post(f"/api/visit/{v['id']}/arrive/undo")
    with db.work() as s:
        assert s.get(Visit, v["id"]).soon_at is None
    screens["other"].post(f"/api/visit/{v['id']}/soon", {"on": True}, 404)


def test_browser_and_server_agree_with_seniors():
    if not shutil.which("node"):
        pytest.skip("needs Node, only for this test")
    import random
    rnd, cases, right = random.Random(8), [], []
    for _ in range(800):
        w = [Waiting(i, rnd.randint(1, 60), rnd.randint(1, 9), rnd.choice(["late", "ontime", "ontime"]), rnd.random() < .05, rnd.randint(0, 2), rnd.choice([None, None, rnd.randint(0, 6)]))
             for i in range(rnd.randint(0, 12))]
        last, rule = rnd.choice(["late", "ontime"]), rnd.choice(["alternate", "alternate", "next", "end"])
        cases.append([[x.__dict__ for x in w], last, rule])
        right.append([[x.arrived, x.number, x.lane, x.soon] for x in order(w, last, rule)])
    js = Path(__file__).parent.parent / "app/static/js/line.js"
    code = (f"import {{ order }} from {json.dumps(js.as_uri())}; let t = ''; for await (const c of process.stdin) t += c;"
            "console.log(JSON.stringify(JSON.parse(t).map(([w, l, r]) => order(w, l, r).map((x) => [x.arrived, x.number, x.lane, x.soon]))));")
    out = subprocess.run(["node", "--input-type=module", "-e", code], input=json.dumps(cases), capture_output=True, text=True, check=True, timeout=60)
    assert json.loads(out.stdout) == right


# ---------------------------------------------------------------- 2. no phone
def test_two_people_with_one_name_are_never_mixed(clinic, screens):
    desk = screens["desk"]
    one = walk(desk, clinic, age=70, area="Anna Nagar")["id"]
    two = walk(desk, clinic, age=70, area="Perambur")["id"]
    assert one != two                                                                   # same name, same age: the app does not guess
    r = desk.get("/api/patients?q=muru")["rows"]
    assert [(x["area"], x["pno"]) for x in r] == [("Perambur", "P-1002"), ("Anna Nagar", "P-1001")]
    assert [x["area"] for x in desk.get("/api/patients?q=p-1001")["rows"]] == ["Anna Nagar"] == [x["area"] for x in desk.get("/api/patients?q=1001")["rows"]]
    desk = later(clinic, "07:00", date(2027, 1, 7))
    again_ = walk(desk, clinic, age=70, patient=r[1]["id"])["id"]
    with db.work() as s:
        assert s.get(Visit, again_).patient_id == s.get(Visit, one).patient_id != s.get(Visit, two).patient_id
        assert s.get(Visit, again_).patient.area == "Anna Nagar"
    slip = desk.get(f"/api/visit/{again_}/print")
    assert slip["pno"] == "P-1001" and slip["big"] and "phone" not in slip and "Anna" not in json.dumps(slip)
    Screen("two", clinic["two.Desk"]).post("/api/walkin", {"doctor": clinic["two.Dr. A"], "session": "m", "name": "x", "patient": r[0]["id"]}, 404)


def test_a_phone_number_is_never_on_the_slip(clinic, screens):
    v = walk(screens["desk"], clinic, phone=A)["id"]
    assert A not in json.dumps(screens["desk"].get(f"/api/visit/{v}/print")) and A not in json.dumps(screens["desk"].get("/api/desk/pack"))
    walk(screens["desk"], clinic, phone="98400", code=400)


def test_old_slip_gives_a_token_without_typing(clinic, screens):
    desk = screens["desk"]
    v = walk(desk, clinic, age=70)["id"]
    with db.work() as s:
        s.get(Visit, v).state = "done"
        qr = s.get(Visit, v).code
    desk = later(clinic, "07:00", date(2027, 1, 7))
    r = desk.c.post("/api/scan", json={"code": qr}).json()
    assert r["kind"] == "old" and r["old"]["name"] == "Murugan" and r["old"]["pno"] == "P-1001" and r["old"]["session"] == "m"
    c = phone(clinic)
    assert scan(c, clinic, v).json()["old"]["patient"] == r["old"]["patient"]
    assert c.post("/api/cam/give", json={"code": qr}).json()["token"] == "A1"
    assert c.post("/api/cam/give", json={"code": qr}).json()["token"] == "A1"                # pressed twice: one token
    assert scan(c, clinic, v).json()["new"] is True
    stranger = phone(clinic, "two")
    assert stranger.post("/api/cam/give", json={"code": qr}).status_code == 404
    with db.work() as s:
        assert len(list(s.scalars(select(Visit)))) == 2 and len(list(s.scalars(select(Patient)))) == 1


def test_old_slip_when_the_doctor_is_not_here(clinic, screens):
    v = walk(screens["desk"], clinic)["id"]
    later(clinic, "16:00", date(2027, 1, 6))
    c = phone(clinic)
    r = scan(c, clinic, v).json()
    assert r["old"]["session"] is None
    with db.work() as s:
        qr = s.get(Visit, v).code
    assert c.post("/api/cam/give", json={"code": qr}).json()["kind"] == "closed"


def test_no_whatsapp_gets_no_message_until_they_write(clinic, screens):
    walk(screens["desk"], clinic, phone=A, no_wa=True)
    assert rows() == []
    hear(clinic, A, "hi")
    with db.work() as s:
        assert s.scalar(select(Patient)).no_wa is False


def test_the_area_is_kept_without_internet(clinic, screens):
    desk = screens["desk"]
    spare = next(x for x in desk.get("/api/desk/pack")["spare"] if x["doctor"] == clinic["one.Dr. A"])
    x = {"doctor": spare["doctor"], "session": spare["session"], "number": spare["tokens"][0]["number"], "code": spare["tokens"][0]["code"], "name": "Murugan", "at": "2027-01-05T06:59:00", "area": "Perambur"}
    desk.post("/api/desk/sync", {"arrived": [], "walkins": [x], "steps": []})
    with db.work() as s:
        assert s.scalar(select(Patient)).area == "Perambur"


def test_the_age_grows(clinic, screens):
    walk(screens["desk"], clinic, age=69)
    jobs.once()
    at("07:00", date(2028, 1, 4))
    jobs.once()
    with db.work() as s:
        assert s.scalar(select(Patient)).age == 69
    at("07:00", date(2029, 1, 10))
    jobs.once()
    jobs.once()
    with db.work() as s:
        p = s.scalar(select(Patient))
        assert p.age == 71
        p.age = 60                                      # the counter puts it right
    jobs.once()
    with db.work() as s:
        assert s.scalar(select(Patient)).age == 60


def test_join_two_records_and_take_it_back(clinic, screens):
    desk, a = screens["desk"], screens["a"]
    one, two = walk(desk, clinic, age=70, area="Anna Nagar")["id"], walk(desk, clinic, "Murugan K", phone=A)["id"]
    with db.work() as s:
        k, g = s.get(Visit, one), s.get(Visit, two)
        k.patient.allergy, g.patient.allergy, keep, gone = "Penicillin", "Dust", k.patient_id, g.patient_id
    a.post(f"/api/doctor/patients/{keep}/join/{gone}", code=409)                        # both wait now
    with db.work() as s:
        for v in (one, two):
            s.get(Visit, v).state = "done"
    screens["b"].post(f"/api/doctor/patients/{keep}/join/{gone}", code=404)              # not that doctor's patients
    j = a.post(f"/api/doctor/patients/{keep}/join/{gone}")["id"]
    f = a.get(f"/api/doctor/patients/{keep}")
    assert (f["phone"], f["allergy"], f["age"], f["joined"][0]["pno"]) == (A, "Penicillin, Dust", 70, "P-1002")
    a.get(f"/api/doctor/patients/{gone}", 404)
    assert [x["pno"] for x in desk.get("/api/patients?q=")["rows"]] == ["P-1001"]
    assert walk(desk, clinic, "Murugan K", phone=A)["new"]                              # the old name with this phone finds the file that stayed
    with db.work() as s:
        assert {v.patient_id for v in s.scalars(select(Visit))} == {keep}
    a.post(f"/api/doctor/joins/{j}/undo")
    with db.work() as s:
        assert s.get(Visit, two).patient_id == gone and s.get(Visit, one).patient_id == keep
        assert s.get(Patient, keep).allergy == "Penicillin" and s.get(Patient, keep).phone == "" and s.scalar(select(Join)) is None


def test_delete_also_deletes_what_was_joined(clinic, screens):
    desk, a = screens["desk"], screens["a"]
    one, two = walk(desk, clinic)["id"], walk(desk, clinic, "Muruga", phone=A)["id"]
    with db.work() as s:
        for v in (one, two):
            s.get(Visit, v).state = "done"
        keep, gone = s.get(Visit, one).patient_id, s.get(Visit, two).patient_id
    a.post(f"/api/doctor/patients/{keep}/join/{gone}")
    a.post(f"/api/doctor/patients/{keep}/forget", {"pin": "2580"})
    at("07:00", DAY + timedelta(days=8))
    jobs.once()
    with db.work() as s:
        assert [p.name for p in s.scalars(select(Patient))] == ["Deleted"] and s.scalar(select(Join)) is None
    assert Screen("one", clinic["one.Desk"]).get("/api/next-calls")["rows"] == []


# ---------------------------------------------------------------- 3. next visit
def seen(clinic, screens, i=1, day="2027-01-14", **k):
    v = book(clinic, i, **k)
    screens["desk"].post(f"/api/visit/{v}/arrive")
    with db.work() as s:
        x = s.get(Visit, v)
        x.state, x.called_at, x.out_at, x.calls = "counter", x.arrived_at, x.arrived_at, 1
    if day:
        screens["desk"].post(f"/api/visit/{v}/finish", {"fee": 0, "paid_by": "free", "next_visit": day})
    return v


def test_photo_boxes_are_a_guess_until_somebody_says_yes(clinic, screens):
    desk, v = screens["desk"], seen(clinic, screens, day=None)
    crop = "data:image/jpeg;base64,AAAA"
    c = phone(clinic)
    r = c.post("/api/cam/photo", data={"visit": v, "boxes": json.dumps({"kind": "tick", "days": 7, "crop": crop})}, files={"file": ("a.jpg", photo_bytes(), "image/jpeg")}).json()
    assert r["next"]["said"] == "Tue 12 Jan" and r["next"]["days"] == 7 and not r["next"]["moved"]
    row = desk.get("/api/desk")["visits"][0]
    assert row["read"]["days"] == 7 and row["next_visit"] is None and "ok" not in row["read"]
    assert c.post("/api/cam/next", json={"visit": v, "day": "2027-01-01"}).status_code == 400
    assert c.post("/api/cam/next", json={"visit": v, "day": "2027-01-12"}).status_code == 200
    assert desk.get("/api/desk")["visits"][0]["read"]["ok"] == "2027-01-12"
    for bad in ("nonsense", json.dumps({"kind": "tick", "days": 7, "crop": "javascript:1"}), json.dumps({"kind": "empty", "crop": ""})):       # the photo is saved, the first answer stays
        assert desk.c.post(f"/api/visit/{v}/photo", data={"boxes": bad}, files={"file": ("a.jpg", photo_bytes(), "image/jpeg")}).status_code == 200
    assert desk.get("/api/desk")["visits"][0]["read"]["days"] == 7
    desk.post(f"/api/visit/{v}/finish", {"fee": 0, "paid_by": "free", "next_visit": "2027-01-12"})
    assert c.post("/api/cam/next", json={"visit": v, "day": "2027-01-13"}).status_code == 409
    with db.work() as s:
        assert s.get(Visit, v).read is None


def test_a_closed_day_gives_the_next_open_one(clinic, screens):
    desk, v = screens["desk"], seen(clinic, screens, day=None)
    change(clinic, lambda c: c.changes.append(__import__("app.settings", fromlist=["x"]).DayChange(date=date(2027, 1, 12), closed=True)))
    screens["a"].post("/api/doctor/leave", {"day": "2027-01-13", "confirm": True})
    r = desk.get(f"/api/visit/{v}/next?days=7")
    assert (r["want"], r["said"], r["moved"], r["count"]) == ("Tue 12 Jan", "Thu 14 Jan", True, 0)
    desk.post(f"/api/visit/{v}/finish", {"fee": 0, "paid_by": "free", "next_visit": "2027-01-14"})
    w = seen(clinic, screens, 2, day=None)
    assert desk.get(f"/api/visit/{w}/next?on=2027-01-14")["count"] == 1
    desk.get(f"/api/visit/{w}/next?on=2027-01-05", 400)


def test_book_for_me_three_days_before(clinic, screens):
    seen(clinic, screens, name="Kamala", phone=A)
    at("10:00", date(2027, 1, 11))
    jobs.once()
    assert rows("reminder")[0].endswith("1. Book for me\n2. Another day\n3. Not coming") and "14 Jan 2027" in rows("reminder")[0]
    before = len(rows("booked"))
    assert hear(clinic, A, "1") == []                                   # the token message itself is the answer
    assert len(rows("booked")) == before + 1 and "Token A1, Kamala" in rows("booked")[-1] and "14 Jan 2027" in rows("booked")[-1]
    with db.work() as s:
        new = s.scalar(select(Visit).order_by(Visit.id.desc()))
        assert (new.day, new.session, new.source) == (date(2027, 1, 14), "m", "whatsapp")       # the same kind of session as last time
    at("10:00", date(2027, 1, 13))
    jobs.once()
    assert len(rows("reminder")) == 1                                   # answered: no second one


def test_another_day_and_not_coming(clinic, screens):
    seen(clinic, screens, 1, name="Kamala", phone=A)
    seen(clinic, screens, 2, name="Son", phone=A)
    at("10:00", date(2027, 1, 11))
    jobs.once()
    r = hear(clinic, A, "2")[0]
    assert "For whom?" in r and "1. Kamala, 14 Jan 2027\n2. Son" in r
    r = hear(clinic, A, "1")[0]
    assert "Which day" in r and "Thu 14 Jan" not in r and "Fri 15 Jan" in r
    n = [x for x in r.split("\n") if "Fri 15 Jan" in x][0][0]
    hear(clinic, A, n)
    with db.work() as s:
        new = s.scalar(select(Visit).order_by(Visit.id.desc()))
        assert (new.day, new.patient.name, new.session) == (date(2027, 1, 15), "Kamala", "n")     # no morning on a Friday
    hear(clinic, A, "why not")                                          # the question about today's problem is not in the way
    assert "Thank you" in hear(clinic, A, "3")[0]
    at("10:00", date(2027, 1, 16))
    jobs.once()
    assert rows("new_date") == [] and {m["name"]: m["said_no"] for m in later(clinic, "10:00", date(2027, 1, 16), "Dr. A").get("/api/doctor/missed")["rows"]} == {"Kamala": False, "Son": True}


def test_no_answer_then_did_not_come(clinic, screens):
    seen(clinic, screens, name="Kamala", phone=A)
    at("10:00", date(2027, 1, 11))
    jobs.once()
    at("10:00", date(2027, 1, 12))
    jobs.once()
    assert len(rows("reminder")) == 1
    at("10:00", date(2027, 1, 13))
    jobs.once()
    jobs.once()
    assert len(rows("reminder")) == 2                                   # once more on the day before, then never again
    a = later(clinic, "10:00", date(2027, 1, 15), "Dr. A")
    jobs.once()
    assert rows("new_date") == [] and [m["name"] for m in a.get("/api/doctor/missed")["rows"]] == ["Kamala"]
    at("10:00", date(2027, 1, 16))
    jobs.once()
    jobs.once()
    assert len(rows("new_date")) == 1 and "1. Give me a new date" in rows("new_date")[0]
    assert "Which day" in hear(clinic, A, "1")[0]
    hear(clinic, A, "1")
    with db.work() as s:
        assert s.scalar(select(Visit).order_by(Visit.id.desc())).day > date(2027, 1, 16)
    for m in rows():
        assert not any(w in m.casefold() for w in ("tablet", "illness", "disease", "sugar"))


def test_a_full_day_and_booking_rules(clinic, screens):
    seen(clinic, screens, name="Kamala", phone=A)
    change(clinic, lambda c: setattr(c.booking, "most", 1))
    at("10:00", date(2027, 1, 11))
    jobs.once()
    with db.work() as s:
        c = s.get(Clinic, clinic["one"])
        for x in ("m", "n"):
            service.book(s, c, clinic["one.Dr. A"], date(2027, 1, 14), x, "walkin", name="Q", phone="9000000001")
    r = hear(clinic, A, "1")
    assert "All tokens are booked" in r[0] and "Which day" in r[1]
    hear(clinic, A, "1")
    assert "Kamala" in rows("booked")[-1]


def test_the_counter_calls_those_without_whatsapp(clinic, screens):
    desk = screens["desk"]
    v = seen(clinic, screens, name="Pushpa", phone=A)
    w = seen(clinic, screens, 2, name="Mani", phone="9840012346")
    x = walk(desk, clinic, "Nobody", age=60)["id"]
    with db.work() as s:
        s.get(Visit, v).patient.no_wa = s.get(Visit, w).patient.no_wa = True
        s.get(Visit, x).state, s.get(Visit, x).out_at = "counter", datetime(2027, 1, 5, 7, 5)
    desk.post(f"/api/visit/{x}/finish", {"fee": 0, "paid_by": "free", "next_visit": "2027-01-14"})
    n, desk = len(rows()), later(clinic, "10:00", date(2027, 1, 11))
    jobs.once()
    assert len(rows()) == n and desk.get("/api/desk")["to_call"] == 2                  # nobody without a phone is in a list of calls
    assert [r["name"] for r in desk.get("/api/next-calls")["rows"]] == ["Pushpa", "Mani"]
    assert desk.post(f"/api/next-calls/{v}", {"do": "book"})["token"] == "A1"
    desk.post(f"/api/next-calls/{w}", {"do": "no"})
    assert desk.get("/api/next-calls")["rows"] == []
    desk.post(f"/api/next-calls/{w}", {"do": "undo", "was": "call"})
    assert len(desk.get("/api/next-calls")["rows"]) == 1
    Screen("two", clinic["two.Desk"]).post(f"/api/next-calls/{w}", {"do": "no"}, 404)


def test_an_answer_reaches_the_branch_that_asked(both, screens):  # noqa: F811
    with db.work() as s:
        main = s.get(Clinic, both["one"])
        rows_ = branches.sharing(s, main)
        assert len(rows_) > 1
        there = rows_[1]
        d = service.doctors_of(s, there)[0]
        p = Patient(clinic_id=there.id, name="Kamala", phone=A, created=datetime(2026, 12, 1))
        s.add(p)
        s.flush()
        s.add(Visit(code="VXAAAAAAAAAAA", clinic_id=there.id, doctor_id=d.id, patient=p, day=date(2027, 1, 1), session="m", number=1, source="walkin", state="done",
                    booked_at=datetime(2027, 1, 1), come_at=datetime(2027, 1, 1), marks=[], next_visit=date(2027, 1, 7), answer="asked"))
        s.flush()
        hit, said, ask = branches.choose(s, main, A, "1", datetime(2027, 1, 5, 7, 0))
        assert hit and hit.id == there.id and said == "1" and not ask


def test_old_designs_do_not_change(clinic):
    old = SlipDesign(paper="OWN", own_w=120, own_h=150, fields={"name": {"x": 20, "y": 30}, "qr": {"x": 80, "y": 5}, "warning": {"x": 8, "y": 140}})
    assert old.fields["next"].mode == old.fields["pno"].mode == "out"
    assert SlipDesign().fields["next"].mode == "print"
    with pytest.raises(ValueError):
        change(clinic, lambda c: c.visit.__class__(boxes=[7, 7, 30, 60]))


def test_upgrade_gives_numbers(clinic, screens):
    for n in ("A1", "B1", "C1"):
        walk(screens["desk"], clinic, n)
    with db.engine.begin() as con:
        con.execute(text("UPDATE patients SET number = NULL"))
        con.execute(text("UPDATE clinics SET patients = 1000"))
        con.execute(text("DELETE FROM meta WHERE key = 'data'"))
        con.execute(text("INSERT INTO meta (key, value) VALUES ('data', '3')"))
    with db.work() as s:
        c = s.get(Clinic, clinic["one"])
        x = json.loads(json.dumps(c.settings))
        x["visit"].pop("boxes")
        x["visit"]["reminder_days"] = 2
        c.settings = x
    upgrade.run(db.engine)
    walk(screens["desk"], clinic, "D1")
    with db.work() as s:
        assert [p.number for p in s.scalars(select(Patient).order_by(Patient.id))] == [1001, 1002, 1003, 1004]
        assert service.conf(s.get(Clinic, clinic["one"])).visit.reminder_days == 3


# ---------------------------------------------------------------- reading the boxes, with drawn pictures (needs Node)
def drawn(ticks=(), turn=0, digits=False):
    js = (Path(__file__).parent.parent / "app/static/js/boxes.js").as_uri()
    g = json.loads(subprocess.run(["node", "--input-type=module", "-e", f"import {{ BLOCK }} from '{js}'; console.log(JSON.stringify(BLOCK))"], capture_output=True, text=True, check=True).stdout)
    k, im = 11, Image.new("RGB", (1200, 900), "#e9e6da")
    d, X, Y = ImageDraw.Draw(im), 130, 520
    box = lambda x, y, w, h: [X + x * k, Y + y * k, X + (x + w) * k, Y + (y + h) * k]
    for x, y in g["marks"]:
        d.rectangle(box(x, y, g["mark"], g["mark"]), fill="#111")
    for x, y in g["ticks"]:
        d.rectangle(box(x, y, 5.5, 5.5), outline="#111", width=4)
    for x, y in g["digits"]:
        d.rectangle(box(x, y, *g["digit"]), outline="#111", width=4)
    for i in ticks:
        x, y = g["ticks"][i]
        d.line([(X + (x + a) * k, Y + (y + b) * k) for a, b in ((1, 2.6), (2.4, 4.4), (6, -.6))], fill="#24439a", width=6)
    if digits:
        x, y = g["digits"][0]
        d.line([(X + (x + 2.8) * k, Y + (y + 1.4) * k), (X + (x + 2.8) * k, Y + (y + 5.6) * k)], fill="#24439a", width=6)
    im = im.rotate(turn, expand=True, fillcolor="#8a8f8c", resample=Image.BICUBIC).convert("RGBA")
    code = (f"import {{ look }} from '{js}'; const b = []; for await (const c of process.stdin) b.push(c); const r = look(new Uint8ClampedArray(Buffer.concat(b)), {im.width}, {im.height}, [7, 15, 30, 60]);"
            "console.log(JSON.stringify(r && { kind: r.kind, days: r.days }));")
    return json.loads(subprocess.run(["node", "--input-type=module", "-e", code], input=im.tobytes(), capture_output=True, check=True, timeout=60).stdout)


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node, only for this test")
def test_the_photo_is_read_in_every_direction():
    for turn in (0, 9, -12, 90, 180, 267):
        assert drawn([1], turn) == {"kind": "tick", "days": 15}, turn
    assert drawn([3]) == {"kind": "tick", "days": 60} and drawn([]) == {"kind": "empty", "days": None}
    assert drawn([0, 2]) == {"kind": "unclear", "days": None} and drawn([1], digits=True)["kind"] == "unclear"
    assert drawn([], digits=True)["kind"] in ("number", "unclear")
