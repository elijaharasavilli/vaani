"""Every sentence on the daily screens must exist in Tamil and Telugu."""
import json
import re
from pathlib import Path

JS = Path(__file__).parent.parent / "app/static/js"
WORDS = json.loads(re.search(r"= (\{.*\});", (JS / "words.js").read_text(encoding="utf-8"), re.S)[1])
DAILY = ("app", "core", "desk", "doctor", "signin", "report", "scan", "cam", "rooms", "join", "practice", "calls", "next")
CALL = re.compile(r"\bT\((?:'((?:[^'\\\n]|\\.)*)'|[^')\n]{0,60}\? ?'((?:[^'\\\n]|\\.)*)' : '((?:[^'\\\n]|\\.)*)')")


def used():
    out = set()
    for f in DAILY:
        for m in CALL.finditer((JS / f"{f}.js").read_text(encoding="utf-8")):
            out |= {x for x in m.groups() if x}
    return out


def test_daily_screens_are_translated():
    keys = used()
    assert len(keys) > 250
    missing = sorted(k for k in keys if k not in WORDS and k != "UPI")
    assert not missing, missing


def test_translations_are_clean():
    for en, (ta, te) in WORDS.items():
        gaps = sorted(re.findall(r"\{\w+\}", en))
        assert sorted(re.findall(r"\{\w+\}", ta)) == gaps and sorted(re.findall(r"\{\w+\}", te)) == gaps, en
        assert not re.search("[\u0C00-\u0C7F]", ta) and not re.search("[\u0B80-\u0BFF]", te), en


def test_no_word_mixes_tamil_and_telugu():
    root = Path(__file__).parent.parent / "app"
    for f in (JS / "patient.js", JS / "tv.js", JS / "owner.js", root / "chat.py", root / "messages.py"):
        for w in re.findall("[\u0B80-\u0C7F\u200c]+", f.read_text(encoding="utf-8")):
            assert not (re.search("[\u0B80-\u0BFF]", w) and re.search("[\u0C00-\u0C7F]", w)), (f.name, w)
