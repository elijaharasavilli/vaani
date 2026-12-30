"""A clinic is in English only until it switches another language on."""
import re

from conftest import DAY
from sqlalchemy import select
from test_more import change, hear, rows

from vaani import db, service
from vaani.models import Clinic, Message, Patient, Person
from vaani.settings import ClinicSettings

INDIAN = re.compile("[\u0B80-\u0C7F]")


def only_english(clinic):
    change(clinic, lambda c: setattr(c, "langs", ["en"]))
    with db.work() as s:                                # names in other letters stay in the file, but are not shown
        s.get(Clinic, clinic["one"]).names = {"ta": "மலர்", "te": "మలర్"}
        s.get(Person, clinic["one.Dr. A"]).names = {"ta": "டாக்டர்", "te": "డాక్టర్"}


def test_new_clinic_is_english():
    assert ClinicSettings().langs == ["en"]
    assert ClinicSettings(langs=["te"]).langs == ["en", "te"]          # English can never be switched off


def test_every_message_and_page_is_english(clinic, screens):
    only_english(clinic)
    with db.work() as s:
        c = s.get(Clinic, clinic["one"])
        codes = [service.book(s, c, clinic["one.Dr. A"], DAY, "m", "whatsapp", name="Mala", phone=f"984001234{i}", lang=x)[0].code
                 for i, x in enumerate(("en", "ta", "te"))]
        poster_code = c.code
        assert not any(INDIAN.search(m.text) for m in s.scalars(select(Message)))
    for url in (f"/api/open/clinic/{poster_code}", *(f"/api/open/visit/{x}" for x in codes)):
        r = screens["desk"].get(url)
        assert r["langs"] == ["en"] and r.get("lang", "en") == "en" and not INDIAN.search(str(r)), url
    for who, url in (("owner", "/api/poster"), ("desk", "/api/me"), ("desk", "/api/desk"), ("desk", "/api/tv"), ("desk", "/api/desk/pack"), ("a", "/api/doctor")):
        assert not INDIAN.search(str(screens[who].get(url))), url


def test_conversation_stays_english(clinic):
    only_english(clinic)
    r = hear(clinic, "9840012345", "", via="call")
    assert r[0].startswith("Which doctor?")             # no question about the language
    r = hear(clinic, "9840012346", "தமிழ்")
    r += hear(clinic, "9840012347", "కార్తీక్ 34", "1", "1")
    assert r and not any(INDIAN.search(x.replace("కార్తీక్", "")) for x in r + rows("booked"))


def test_switching_on_telugu_brings_everything_back(clinic, screens):
    only_english(clinic)
    change(clinic, lambda c: setattr(c, "langs", ["en", "te"]))
    r = hear(clinic, "9840012345", "", via="call")
    assert "తెలుగు" in r[1] and "3" in r[1] and "தமிழ" not in r[1]
    assert "press 3" in hear(clinic, "9840012345", "1", via="call")[0]          # 1 is Tamil, this clinic does not use it
    assert INDIAN.search(hear(clinic, "9840012345", "2", via="call")[0])
    assert screens["owner"].get("/api/poster")["names"] == {"te": "మలర్"}
    assert screens["owner"].get("/api/people")["clinic"]["names"].keys() == {"ta", "te"}        # nothing was lost


def test_walk_in_without_a_language_is_english(clinic, screens):
    d = next(x for x in screens["desk"].get("/api/desk")["doctors"] if x["session"])
    screens["desk"].post("/api/walkin", {"doctor": d["id"], "session": d["session"]["id"], "name": "Mala"})
    with db.work() as s:
        assert s.scalar(select(Patient)).lang == "en"
