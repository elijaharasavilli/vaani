"""Version 1.2: doctor arrived, the new late rule, not here, call again, break, a TV with a code, and the counter without internet."""
from conftest import Screen, at
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_app import book, change

from vaani import db
from vaani.main import app
from vaani.models import Device, Visit


def tv(room=0):
    return Screen("one", None).get("/api/tv")["rooms"][room]


def line(screens):
    return [x["token"] for x in screens["a"].get("/api/doctor")["next"]]


def come(screens, *ids):
    for v in ids:
        screens["desk"].post(f"/api/visit/{v}/arrive")


def room(clinic, what, who="one.Dr. A"):
    return f"/api/room/{clinic[who]}/{what}"


def test_elijahs_whole_example(clinic, screens):
    v = {n: book(clinic, n) for n in range(1, 11)}
    at("07:12")
    come(screens, v[3], v[2], v[5], v[4])                   # token 1 is not here
    assert line(screens) == ["A2", "A3", "A4"]              # by number, not by who came first
    assert screens["desk"].post(room(clinic, "here"))["token"] == "A2"
    assert tv()["current"]["token"] == "A2"
    come(screens, v[1])
    order, cur = ["A2"], v[2]
    back = {f"A{n}": i for n, i in v.items()}
    for _ in range(4):
        t = screens["a"].post("/api/doctor/next", {"expect": cur})["token"]
        order.append(t)
        cur = back[t]
    assert order == ["A2", "A3", "A1", "A4", "A5"]


def test_a_late_person_can_wait_for_two(clinic, screens):
    change(clinic, lambda c: setattr(c.queue, "late_after", 2))
    v = {n: book(clinic, n) for n in range(1, 6)}
    at("07:12")
    come(screens, v[2], v[3], v[4], v[5])
    screens["desk"].post(room(clinic, "here"))
    come(screens, v[1])
    assert line(screens) == ["A3", "A4", "A1"]
    screens["a"].post("/api/doctor/next", {"expect": v[2]})
    assert line(screens) == ["A4", "A1", "A5"]
    screens["a"].post("/api/doctor/bring-back")             # a wrong Next does not shorten the wait
    assert line(screens) == ["A3", "A4", "A1"]


def test_doctor_arrived(clinic, screens):
    desk = screens["desk"]
    v = book(clinic, 1)
    at("07:12")
    assert desk.get("/api/desk")["doctors"][0]["here"] is None
    assert desk.post(room(clinic, "here"))["token"] is None         # nobody is here yet
    assert desk.get("/api/desk")["doctors"][0]["here"] == "7:12 AM"
    desk.post(room(clinic, "here/undo"))
    assert desk.get("/api/desk")["doctors"][0]["here"] is None
    come(screens, v)
    assert desk.post(room(clinic, "here"))["token"] == "A1"
    assert desk.post(room(clinic, "here"))["token"] == "A1"         # pressed twice
    desk.post(room(clinic, "here/undo"))
    assert line(screens) == ["A1"] and tv()["current"] is None
    desk.post(room(clinic, "here"))
    screens["a"].post("/api/doctor/next", {"expect": v})
    desk.post(room(clinic, "here/undo"), code=409)


def test_not_here_is_called_again_and_then_leaves_the_line(clinic, screens):
    v = {n: book(clinic, n) for n in range(1, 5)}
    at("07:12")
    come(screens, *v.values())
    desk, a = screens["desk"], screens["a"]
    desk.post(room(clinic, "here"))
    r = a.post(room(clinic, "not-here"), {"expect": v[1]})
    assert r["token"] == "A2" and r["waits"]
    a.post(room(clinic, "not-here"), {"expect": v[1]}, code=409)    # pressed twice: A2 is not sent away
    assert line(screens) == ["A3", "A1", "A4"]
    a.post(room(clinic, "not-here/undo"), {"visit": v[1]})
    assert a.get("/api/doctor")["current"]["token"] == "A1" and line(screens) == ["A2", "A3", "A4"]
    assert next(x for x in desk.get("/api/desk")["visits"] if x["token"] == "A1")["lane"] == "ontime"
    a.post(room(clinic, "not-here"), {"expect": v[1]})
    a.post("/api/doctor/next", {"expect": v[2]})
    a.post("/api/doctor/next", {"expect": v[3]})
    assert a.get("/api/doctor")["current"]["token"] == "A1"
    assert desk.post(room(clinic, "not-here"), {"expect": v[1]})["waits"] is False
    row = next(x for x in desk.get("/api/desk")["visits"] if x["token"] == "A1")
    assert row["state"] == "booked" and row["misses"] == 2
    come(screens, v[1])                                     # comes back at last
    assert next(x for x in desk.get("/api/desk")["visits"] if x["token"] == "A1")["lane"] == "late"


def test_the_only_patient_is_not_here(clinic, screens):
    v = book(clinic, 1)
    at("07:12")
    come(screens, v)
    screens["desk"].post(room(clinic, "here"))
    assert screens["desk"].post(room(clinic, "not-here"), {"expect": v})["token"] is None      # not the same person again at once
    assert line(screens) == ["A1"] and tv()["current"] is None


def test_call_again_and_break(clinic, screens):
    v = [book(clinic, n) for n in (1, 2, 3)]
    at("07:12")
    come(screens, v[0], v[1])
    desk, a = screens["desk"], screens["a"]
    a.post(room(clinic, "again"), code=409)
    desk.post(room(clinic, "here"))
    before = tv()
    a.post(room(clinic, "again"))
    assert tv()["again"] == before["again"] + 1 and tv()["called"] == before["called"]
    a.post(room(clinic, "break"), {"minutes": 10})          # until 7:22
    assert tv()["current"] is None and tv()["back"] == "7:25 AM"
    with db.work() as s:
        code = s.get(Visit, v[1]).code
    page = TestClient(app).get(f"/api/open/visit/{code}").json()
    assert page["back"] == "7:25 AM" and page["time"] == "7:22 AM"
    at("07:22")
    assert tv()["back"] == "soon"
    a.post("/api/doctor/next", {"expect": None})
    assert tv()["back"] is None and a.get("/api/doctor")["back"] is None
    a.post(room(clinic, "break"), {"minutes": 10})
    a.post(room(clinic, "break"), {"minutes": 0})
    assert tv()["back"] is None


def test_a_doctor_has_only_the_own_room(clinic, screens):
    for what in ("here", "next", "again", "not-here", "break", "bring-back"):
        screens["b"].post(room(clinic, what), {"minutes": 5}, code=403)
        screens["other"].post(room(clinic, what), {"minutes": 5}, code=404)
        screens["owner"].post(room(clinic, what), {"minutes": 5}, code=403)


# ---------------------------------------------------------------- a TV with a code
def test_a_tv_joins_with_a_code_and_can_only_show_the_waiting_room(clinic, screens):
    t = TestClient(app, headers={"X-Vaani": "1"})
    x = t.post("/api/tv/code").json()
    assert t.post("/api/tv/wait", json={"key": x["key"]}).json() == {"ok": False}
    screens["desk"].post("/api/tv/join", {"code": "000 00"}, code=404)
    screens["a"].post("/api/tv/join", {"code": x["code"]}, code=403)
    screens["desk"].post("/api/tv/join", {"code": f"{x['code'][:3]} {x['code'][3:]}"})
    assert t.post("/api/tv/wait", json={"key": x["key"]}).json() == {"ok": True}
    me = t.get("/api/me").json()
    assert me["tv"] and me["clinic"]["name"] == "Clinic one" and me["people"] == []
    assert t.get("/api/tv").status_code == 200
    for url in ("/api/desk", "/api/doctor", "/api/settings", "/api/patients?q=a", "/api/people"):
        assert t.get(url).status_code == 403, url
    assert t.post("/api/pin", json={"person": clinic["one.Desk"], "pin": "2580"}).status_code == 403
    assert t.post("/api/clinic/login", json={"username": "one", "password": "x"}).status_code == 401
    assert TestClient(app, headers={"X-Vaani": "1"}).post("/api/tv/wait", json={"key": x["key"]}).status_code == 410     # used once
    screens["desk"].post("/api/tv/join", {"code": x["code"]}, code=404)
    with db.work() as s:
        d = s.scalar(select(Device).where(Device.only == "tv"))
        assert d.name == "Waiting room TV" and d.clinic_id == clinic["one"]
        i = d.id
    screens["owner"].post(f"/api/devices/{i}/out")
    assert t.get("/api/tv").status_code == 401


def test_own_sentences_of_the_tv(clinic, screens):
    def save(words):
        c = screens["owner"].get("/api/settings")
        c["tv"]["words"] = words
        return screens["owner"].c.put("/api/settings", json={"settings": c})
    good = "{name}, token {token}, doctor is ready for you in room {room}"
    assert save({"call": good, "again": "Once more."}).json()["saved"]
    assert Screen("one", None).get("/api/tv")["tv"]["words"] == {"call": good, "again": "Once more."}
    for bad in ("Token {number}", "Token {token", "வாருங்கள் {token}", "Please go in"):
        assert save({"call": bad}).status_code == 422, bad
    assert save({"call": " ", "ready": "Next is token {token}, {name}. Please be ready."}).json()["saved"]
    assert Screen("one", None).get("/api/tv")["tv"]["words"] == {}


# ---------------------------------------------------------------- the counter without internet
def codes(*ids):
    with db.work() as s:
        return [s.get(Visit, i).code for i in ids]


def test_the_counter_goes_on_without_internet(clinic, screens):
    v = {n: book(clinic, n) for n in range(1, 6)}
    at("07:12")
    come(screens, v[2], v[3], v[4])
    a = clinic["one.Dr. A"]
    c = dict(zip(v, codes(*v.values()), strict=True))
    day = "2027-01-05T"
    body = {"arrived": [{"id": v[1], "at": day + "07:21:00"}],
            "steps": [{"doctor": a, "out": None, "into": c[2], "at": day + "07:15:00"},
                      {"doctor": a, "out": c[2], "into": c[3], "at": day + "07:20:00"},
                      {"doctor": a, "out": c[3], "into": c[4], "missing": True, "at": day + "07:25:00"}]}
    at("07:26")
    screens["desk"].post("/api/desk/sync", body)
    rows = {x["token"]: x for x in screens["desk"].get("/api/desk")["visits"]}
    assert [rows[f"A{n}"]["state"] for n in (1, 2, 3, 4)] == ["waiting", "counter", "waiting", "inside"]
    assert rows["A1"]["lane"] == "late" and rows["A3"]["misses"] == 1           # 1 came after 3 was called
    again = screens["desk"].post("/api/desk/sync", body)                        # the answer was lost, so it is sent once more
    assert again["done"] == 0
    assert {x["token"]: x["state"] for x in screens["desk"].get("/api/desk")["visits"]} == {k: x["state"] for k, x in rows.items()}
    # the doctor's own device had the same Next presses
    a = Screen("one", clinic["one.Dr. A"])
    a.post("/api/doctor/sync", {"steps": [{"out": None, "into": v[2], "at": day + "07:15:02"}, {"out": v[2], "into": v[3], "at": day + "07:20:01"}]})
    assert a.get("/api/doctor")["current"]["token"] == "A4"


def test_a_walk_in_without_internet_goes_in(clinic, screens):
    at("07:12")
    p = next(x for x in screens["desk"].get("/api/desk/pack")["spare"] if x["doctor"] == clinic["one.Dr. A"])
    t, day = p["tokens"][0], "2027-01-05T"
    at("07:26")
    screens["desk"].post("/api/desk/sync", {
        "walkins": [{"doctor": p["doctor"], "session": p["session"], "number": t["number"], "code": t["code"], "name": "Ravi", "at": day + "07:20:00"}],
        "steps": [{"doctor": p["doctor"], "out": None, "into": t["code"], "at": day + "07:22:00"}]})
    assert Screen("one", clinic["one.Dr. A"]).get("/api/doctor")["current"]["name"] == "Ravi"


def test_steps_of_another_clinic_do_nothing(clinic, screens):
    v = book(clinic, 1)
    at("07:12")
    come(screens, v)
    screens["other"].post("/api/desk/sync", {"steps": [{"doctor": clinic["one.Dr. A"], "out": None, "into": codes(v)[0], "at": "2027-01-05T07:12:00"},
                                                       {"doctor": clinic["two.Dr. A"], "out": None, "into": codes(v)[0], "at": "2027-01-05T07:12:00"}]})
    assert line(screens) == ["A1"]


def test_the_browser_has_the_same_sentences():
    import json
    import re
    from pathlib import Path

    from vaani.settings import TV_WORDS
    js = (Path(__file__).parent.parent / "vaani/static/js/say.js").read_text(encoding="utf-8")
    en = re.search(r"en: \{(.*?) \},\n", js)[1]
    assert dict(re.findall(r"(\w+): '([^']*)'", en)) == TV_WORDS, json.dumps(TV_WORDS)
