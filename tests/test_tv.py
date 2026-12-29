"""The waiting room screen: its own settings, and names that an English voice can say."""
import pytest
from conftest import Screen, at
from pydantic import ValidationError
from test_app import book, change

from vaani.saying import in_english
from vaani.settings import ClinicSettings


@pytest.mark.parametrize("name, sound", [
    ("முருகன்", "Murugan"), ("செல்வி", "Selvi"), ("ரமேஷ்", "Ramesh"), ("அஞ்சலி", "Anjali"), ("வெற்றி", "Vetri"),
    ("செந்தில்", "Senthil"), ("பச்சையப்பன்", "Pachaiyappan"), ("தமிழ்ச்செல்வன்", "Thamilchelvan"),
    ("లక్ష్మి", "Lakshmi"), ("వెంకటేశ్", "Venkatesh"), ("అంబిక", "Ambika"), ("పద్మ", "Padma"),
    ("Ramesh Kumar", "Ramesh Kumar"), ("RAVI K", "Ravi K"), ("K.Ravi", "K Ravi"), ("2 Mala", "Mala"),
    ("Mary-Ann D'Souza", "Mary-Ann D'Souza"), ("செ. Murugan", "Se Murugan"), ("रवि", ""), ("", ""), ("...", ""),
])
def test_an_english_voice_can_say_the_name(name, sound):
    assert in_english(name) == sound


def called(clinic, screens, name):
    v = book(clinic, 1, name=name)
    at("07:10")
    screens["desk"].post(f"/api/visit/{v}/arrive")
    screens["a"].post("/api/doctor/next", {"expect": None})
    return Screen("one", None).get("/api/tv")


def test_tv_shows_the_typed_name_and_says_it_in_english(clinic, screens):
    d = called(clinic, screens, "முருகன்")
    now = d["rooms"][0]["current"]
    assert now["name"] == "முருகன்" and now["say"] == "Murugan"
    assert "lang" not in now                                # the clinic's language counts, not the patient's
    assert d["tv"] == {"lang": "en", "voice": True, "times": 2, "speed": "normal", "ready": True, "words": {}}


def test_no_name_leaves_the_server_when_names_are_off(clinic, screens):
    change(clinic, lambda c: setattr(c.features, "say_names", False))
    now = called(clinic, screens, "Mala")["rooms"][0]["current"]
    assert now["name"] is None and now["say"] is None


def test_the_owner_changes_the_tv_and_the_screen_follows(clinic, screens):
    c = screens["owner"].get("/api/settings")
    c["tv"].update(times=1, speed="slow")
    assert screens["owner"].c.put("/api/settings", json={"settings": c, "confirm": False}).json()["saved"]
    d = Screen("one", None).get("/api/tv")
    assert d["tv"]["times"] == 1 and d["tv"]["speed"] == "slow"


def test_settings_saved_by_an_older_version_still_open():
    old = ClinicSettings().model_dump(mode="json")
    old.pop("tv")
    assert ClinicSettings.model_validate(old).tv.lang == "en"
    with pytest.raises(ValidationError):
        ClinicSettings.model_validate({"tv": {"lang": "xx"}})
