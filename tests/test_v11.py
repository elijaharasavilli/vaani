"""What version 1.1 added."""
import io
import subprocess
import sys
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from conftest import DAY, Screen, at
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, func, inspect, select, text
from test_app import book, change, photo_bytes
from test_more import hear, rows

from app import backup, config, db, jobs, photos, security, service, upgrade, vault
from app.main import app
from app.models import Chat, Clinic, Forget, Message, Patient, Person, Slip, Visit


def seen(clinic, screens, n=1, doctor="a", photo=True, finish=True, name="Mala", phone="9840012345"):
    """One patient goes through the whole visit."""
    who = {"a": "one.Dr. A", "b": "one.Dr. B"}[doctor]
    v = book(clinic, n, doctor=who, name=name, phone=phone)
    at("07:10")
    desk, d = screens["desk"], screens[doctor]
    desk.post(f"/api/visit/{v}/arrive")
    d.post("/api/doctor/next", {"expect": None})
    d.post("/api/doctor/next", {"expect": v})
    if photo:
        desk.post(f"/api/visit/{v}/photo", files={"file": ("x.jpg", photo_bytes(), "image/jpeg")}, data={"kind": "slip"})
    if finish:
        desk.post(f"/api/visit/{v}/finish", {"fee": 100, "paid_by": "upi"})
    return v


def pid_of(v):
    with db.work() as s:
        return s.get(Visit, v).patient_id


# ---------------------------------------------------------------- the doctor's search
def test_doctor_finds_only_own_patients(clinic, screens):
    p = pid_of(seen(clinic, screens))
    other = pid_of(seen(clinic, screens, 2, "b", name="Ravi", phone="9840099999"))
    a = screens["a"]
    assert [x["name"] for x in a.get("/api/doctor/patients")["rows"]] == ["Mala"]
    assert a.get("/api/doctor/patients", params={"q": "mal"})["rows"][0]["slips"] == 1
    assert a.get("/api/doctor/patients", params={"q": "12345"})["rows"][0]["last"] == "5 Jan 2027"
    assert a.get("/api/doctor/patients", params={"q": "ravi"})["rows"] == []
    assert a.get("/api/doctor/patients", params={"q": "%"})["rows"] == []
    f = a.get(f"/api/doctor/patients/{p}")
    a.get(f"/api/slip/{f['slips'][0]['id']}.jpg")
    for path in ("", "/copy.zip"):
        a.get(f"/api/doctor/patients/{other}{path}", code=404)
        screens["desk"].get(f"/api/doctor/patients/{p}{path}", code=403)
        screens["owner"].get(f"/api/doctor/patients/{p}{path}", code=403)
        screens["other_a"].get(f"/api/doctor/patients/{p}{path}", code=404)


def test_copy_for_the_patient_is_readable(clinic, screens):
    p = pid_of(seen(clinic, screens))
    z = zipfile.ZipFile(io.BytesIO(screens["a"].get(f"/api/doctor/patients/{p}/copy.zip").content))
    assert z.namelist() == ["details.txt", "001 2027-01-05.jpg"] and "Name: Mala" in z.read("details.txt").decode("utf-8-sig")
    assert Image.open(io.BytesIO(z.read("001 2027-01-05.jpg"))).size == (1200, 1600)


def test_missing_photo_is_shown_to_the_doctor(clinic, screens):
    p = pid_of(seen(clinic, screens, photo=False))
    at("08:00", DAY + timedelta(days=2))
    assert Screen("one", clinic["one.Dr. A"]).get(f"/api/doctor/patients/{p}")["missing"] == ["5 Jan 2027"]


# ---------------------------------------------------------------- delete
def test_delete_after_a_week(clinic, screens, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_DIR", tmp_path)
    v = seen(clinic, screens)
    hear(clinic, "9840012345", "status")
    p, a = pid_of(v), screens["a"]
    with db.work() as s:
        name = s.scalar(select(Slip.file))
    backup.make(again=True)
    assert photos.path_of(name) and (tmp_path / "files" / name).exists()
    assert not a.post(f"/api/doctor/patients/{p}/forget", {"pin": "0000"})["ok"]
    assert a.post(f"/api/doctor/patients/{p}/forget", {"pin": "2580"})["on"] == "12 Jan 2027"
    a.post(f"/api/doctor/patients/{p}/keep")
    a.post(f"/api/doctor/patients/{p}/forget", {"pin": "2580"})
    at("10:00", date(2027, 1, 11))
    jobs.once()
    assert photos.path_of(name)
    at("10:00", date(2027, 1, 12))
    jobs.once()
    assert photos.path_of(name) is None and not (tmp_path / "files" / name).exists()
    with db.work() as s:
        assert s.get(Patient, p) is None and s.get(Visit, v).patient.name == "Deleted"
        assert s.scalar(select(func.count()).select_from(Slip)) == 0 and s.scalar(select(func.count()).select_from(Message)) == 0
        assert s.scalar(select(func.count()).select_from(Chat)) == 0 and s.scalar(select(Forget)) is None
        assert s.get(Visit, v).fee == 100                   # the day's numbers stay right


def test_delete_leaves_the_other_doctor_and_the_family(clinic, screens):
    p = pid_of(seen(clinic, screens))
    seen(clinic, screens, 1, "b")
    book(clinic, 3, name="Son", phone="9840012345", session="n")
    screens["a"].post(f"/api/doctor/patients/{p}/forget", {"pin": "2580"})
    at("10:00", date(2027, 1, 12))
    jobs.once()
    with db.work() as s:
        assert s.get(Patient, p).name == "Mala"
        assert [x.doctor_id for x in s.scalars(select(Slip))] == [clinic["one.Dr. B"]]
    Screen("one", clinic["one.Dr. B"]).post(f"/api/doctor/patients/{p}/forget", {"pin": "2580"})
    at("10:00", date(2027, 1, 19))
    jobs.once()
    with db.work() as s:
        assert sorted(x.name for x in s.scalars(select(Patient))) == ["Deleted", "Son"]
        assert s.scalar(select(func.count()).select_from(Visit)) == 3
        assert s.scalar(select(func.count()).where(Message.phone == "9840012345")) > 0


def test_nobody_is_deleted_with_an_open_token(clinic, screens):
    p = pid_of(seen(clinic, screens, finish=False))
    screens["a"].post(f"/api/doctor/patients/{p}/forget", {"pin": "2580"}, code=409)


# ---------------------------------------------------------------- permission
def test_permission_for_photos(clinic, screens):
    v = seen(clinic, screens, photo=False, finish=False)
    desk, f = screens["desk"], {"file": ("x.jpg", photo_bytes(), "image/jpeg")}
    desk.post(f"/api/visit/{v}/consent", {"yes": False})
    assert desk.post(f"/api/visit/{v}/photo", files=f, data={"kind": "slip"}, code=409)["kind"] == "consent"
    desk.post(f"/api/visit/{v}/papers", files=[("files", ("x.jpg", photo_bytes(), "image/jpeg"))], code=409)
    desk.post(f"/api/visit/{v}/consent", {"yes": True})
    desk.post(f"/api/visit/{v}/photo", files=f, data={"kind": "slip"})
    assert next(x for x in desk.get("/api/desk")["visits"] if x["id"] == v)["consent"] == "yes"


# ---------------------------------------------------------------- the phone as camera
def phone(url):
    return TestClient(app, headers={"X-App": "1", "X-Cam": url.split("#")[1]})


def test_phone_camera(clinic, screens):
    desk = screens["desk"]
    first = seen(clinic, screens, 1, photo=False, finish=False)
    second = seen(clinic, screens, 1, "b", photo=False, name="Ravi", phone="9840099999")    # gone home without a photo
    r = desk.post("/api/camera")
    c = phone(r["url"])
    desk.post("/api/camera/target", {"visit": second})
    got = c.get("/api/cam").json()
    assert [x["id"] for x in got["rows"]] == [second, first] and "9840" not in str(got)
    assert desk.get("/api/camera") == {"on": True, "used": True}
    f = {"file": ("x.jpg", photo_bytes(), "image/jpeg")}
    assert c.post("/api/cam/photo", files=f, data={"visit": second}).json()["page"] == 1
    assert [x["id"] for x in c.get("/api/cam").json()["rows"]] == [first]
    assert rows("slip")                                     # the patient still gets the photo
    # it can do nothing else
    for url in ("/api/desk", "/api/doctor", "/api/patients", "/api/slip/1.jpg", "/api/me"):
        assert c.get(url).status_code == 401
    assert c.post("/api/cam/photo", files=f, data={"visit": 99999}).status_code == 404
    assert phone("x#wrong").get("/api/cam").status_code == 401
    screens["other"].post("/api/camera/target", {"visit": first}, code=404)
    at("21:30")
    assert c.get("/api/cam").status_code == 401             # over after one working day


def test_phone_camera_stops_with_the_laptop(clinic, screens):
    desk = screens["desk"]
    old, new = phone(desk.post("/api/camera")["url"]), phone(desk.post("/api/camera")["url"])
    assert old.get("/api/cam").status_code == 401 and new.get("/api/cam").status_code == 200
    desk.post("/api/clinic/logout")
    assert new.get("/api/cam").status_code == 401


# ---------------------------------------------------------------- without internet
def test_doctor_goes_on_without_internet(clinic, screens):
    desk, a = screens["desk"], screens["a"]
    v = [book(clinic, i) for i in range(1, 5)]
    at("07:10")
    [desk.post(f"/api/visit/{x}/arrive") for x in v]
    a.post("/api/doctor/next", {"expect": None})
    line = a.get("/api/doctor/pack")["line"]
    assert [x["id"] for x in line] == v[1:] and "slips" in line[0]
    at("07:24")
    steps = [{"out": v[0], "into": v[1], "at": "2027-01-05T07:15:00"}, {"out": v[1], "into": v[2], "at": "2027-01-05T07:21:00"}]
    assert a.post("/api/doctor/sync", {"steps": steps})["done"] == 2
    a.post("/api/doctor/sync", {"steps": steps})            # sent twice, nothing happens
    with db.work() as s:
        got = [s.get(Visit, x) for x in v]
        assert [x.state for x in got] == ["counter", "counter", "inside", "waiting"]
        assert got[1].called_at == datetime(2027, 1, 5, 7, 15) and got[1].out_at == datetime(2027, 1, 5, 7, 21)


def test_offline_steps_that_no_longer_fit_are_left_out(clinic, screens):
    desk, a = screens["desk"], screens["a"]
    v = [book(clinic, i) for i in range(1, 4)]
    at("07:10")
    [desk.post(f"/api/visit/{x}/arrive") for x in v]
    a.post("/api/doctor/next", {"expect": None})
    desk.post(f"/api/visit/{v[1]}/cancel")                  # cancelled while the doctor had no internet
    a.post("/api/doctor/sync", {"steps": [{"out": v[0], "into": v[1], "at": "2027-01-05T07:15:00"}, {"out": v[1], "into": v[2], "at": "2027-01-05T07:20:00"}]})
    with db.work() as s:
        assert [s.get(Visit, x).state for x in v] == ["counter", "cancelled", "inside"]


def test_walk_ins_without_internet(clinic, screens):
    desk = screens["desk"]
    normal = [book(clinic, i) for i in range(1, 3)]
    at("07:10")
    spare = next(x for x in desk.get("/api/desk/pack")["spare"] if x["doctor"] == clinic["one.Dr. A"])
    t = spare["tokens"]
    assert t[0]["token"] == "A901" and t[0]["qr"].startswith("<svg") and len(t) == 15
    one = {"doctor": spare["doctor"], "session": spare["session"], "number": 901, "code": t[0]["code"], "name": "Mala", "phone": "12", "age": 40, "at": "2027-01-05T07:12:00"}
    at("07:20")
    desk, a = Screen("one", clinic["one.Desk"]), Screen("one", clinic["one.Dr. A"])
    assert desk.post("/api/desk/sync", {"walkins": [one]}) == {"done": 1, "changes": []}
    assert desk.post("/api/desk/sync", {"walkins": [one]})["done"] == 0
    r = desk.post("/api/desk/sync", {"walkins": [one | {"code": security.code(), "name": "Ravi"}]})     # a second laptop
    assert r["changes"] == [{"name": "Ravi", "old": "A901", "new": "A902"}]
    assert desk.post("/api/scan", {"code": t[0]["code"]})["token"] == "A901"
    assert a.post("/api/doctor/next", {"expect": None})["token"] == "A901"
    desk.post(f"/api/visit/{normal[0]}/arrive")             # A1 is not late just because A901 went in
    with db.work() as s:
        assert s.get(Visit, normal[0]).lane == "ontime"
    assert book(clinic, 3) and rows("booked")[-1].count("Token A3")
    assert desk.get("/api/desk/pack")["spare"][0]["tokens"][0]["number"] == 903


# ---------------------------------------------------------------- locked files, backup, upgrade
def test_files_are_locked(clinic, screens):
    seen(clinic, screens)
    with db.work() as s:
        raw = (config.FILES / s.scalar(select(Slip.file))).read_bytes()
    assert vault.sealed(raw) and b"JFIF" not in raw
    assert vault.unseal(raw)[:2] == b"\xff\xd8"
    with pytest.raises(vault.WrongKey):
        vault.unseal(raw, b"another key")
    with pytest.raises(vault.WrongKey):
        vault.unseal(raw[:-1] + bytes([raw[-1] ^ 1]))
    assert photos.read("../secret.key") is None


lite = pytest.mark.skipif("postgresql" in str(__import__("os").environ.get("TEST_DATABASE_URL")), reason="only for SQLite")


@lite
def test_backup_and_restore(clinic, screens, tmp_path, monkeypatch):
    seen(clinic, screens)
    second, empty = tmp_path / "usb", tmp_path / "new"
    monkeypatch.setattr(config, "BACKUP_DIR", second)
    assert backup.make(again=True)
    assert b"Mala" not in next(second.glob("clinic-*.vbk")).read_bytes()
    with db.work() as s:
        name = s.scalar(select(Slip.file))
        assert backup.state(s)["second"]
    monkeypatch.setattr(config, "DATA", empty)
    monkeypatch.setattr(config, "FILES", empty / "files")
    monkeypatch.setenv("APP_SECRET", "wrong")
    with pytest.raises(SystemExit, match="does not open"):
        backup.restore(second)
    monkeypatch.setenv("APP_SECRET", (Path(db.engine.url.database).parent / "secret.key").read_text())
    assert "photos" in backup.restore(second)
    con = create_engine(f"sqlite:///{empty / 'clinic.db'}").connect()
    kept = con.execute(text("select name from patients")).scalar()
    assert "Mala" not in kept and vault.open_word(kept) == "Mala" and photos.read(name)[:2] == b"\xff\xd8"
    con.close()
    with pytest.raises(SystemExit, match="already has data"):
        backup.restore(second)


@lite
def test_backup_place_missing_is_reported(clinic, tmp_path, monkeypatch):
    (tmp_path / "file").write_text("x")
    monkeypatch.setattr(config, "BACKUP_DIR", tmp_path / "file" / "usb")
    backup.make(again=True)
    with db.work() as s:
        assert "cannot be used" in backup.state(s)["problem"]


OLD = Path(__file__).parent / "old"


@lite
def test_data_of_version_1_0_is_brought_up_to_date(tmp_path):
    """A real database and photo made by version 1.0.1, opened by this version in a process of its own."""
    with zipfile.ZipFile(OLD / "data-1.0.1.zip") as z:
        z.extractall(tmp_path)
    code = """
from sqlalchemy import select, text
from app import config, db, photos, upgrade, vault
from app.models import Patient, Slip, Clinic
from app import service
db.setup(); db.setup()
with db.work() as s:
    n = len(list(s.scalars(select(Patient)))); x = s.scalar(select(Slip))
    assert n == 3 and s.scalar(select(Patient)).consent == ''
    assert vault.sealed((config.FILES / x.file).read_bytes()) and photos.read(x.file)[:2] == b'\\xff\\xd8'
    assert service.conf(s.scalar(select(Clinic))).features.ask_consent
    s.scalar(select(Patient)).consent = 'yes'
assert len(list(config.DATA.glob('before-upgrade-*.vbk'))) == 1
assert not list((config.DATA / 'backups').glob('*.db')) and len(list((config.DATA / 'backups').glob('*.vbk'))) == 1
print('fine')
"""
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=Path(__file__).parent.parent,
                       env={**__import__("os").environ, "APP_DATA": str(tmp_path)})
    assert "fine" in r.stdout, r.stderr
    (tmp_path / "secret.key").write_text("0" * 64)          # somebody lost the key
    r = subprocess.run([sys.executable, "-c", "from app import db; db.setup()"], capture_output=True, text=True, cwd=Path(__file__).parent.parent,
                       env={**__import__("os").environ, "APP_DATA": str(tmp_path)})
    assert r.returncode and "does not belong to this data" in r.stderr


def test_every_new_column_can_be_added_later():
    from app.models import Base
    for name in ("consent", "consent_at"):
        c = Base.metadata.tables["patients"].c[name]
        assert upgrade._default(c) in ("", " DEFAULT ''")
    assert inspect(db.engine).has_table("meta")
    assert change and Clinic and Person and service
