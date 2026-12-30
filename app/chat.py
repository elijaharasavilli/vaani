"""Booking by talking. WhatsApp and phone calls use the same conversation, only the sentences are shorter on a call.

The token is given first. The question about today's problem comes after it, so nobody loses a place while typing.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as Db

from . import service
from .models import Chat, Clinic, Message, Patient, Person, Slip, Visit
from .service import Problem, conf, doc_conf, now_at, say_day, say_time, token
from .settings import sessions_on

SAY: dict[str, dict[str, str]] = {
    "hello": {"en": "Welcome to {clinic}.", "ta": "{clinic} வரவேற்கிறது.", "te": "{clinic} కు స్వాగతం."},
    "lang": {"en": "For English press 3.", "ta": "தமிழுக்கு 1 அழுத்தவும்.", "te": "తెలుగు కోసం 2 నొక్కండి."},     # each language asks in its own words
    "doctor": {"en": "Which doctor?", "ta": "எந்த மருத்துவர்?", "te": "ఏ డాక్టర్?"},
    "when": {"en": "Which time?", "ta": "எந்த நேரம்?", "te": "ఏ సమయం?"},
    "who": {"en": "Who is it for?", "ta": "யாருக்கு?", "te": "ఎవరి కోసం?"},
    "new": {"en": "Somebody new", "ta": "புதியவர்", "te": "కొత్త వ్యక్తి"},
    "name": {"en": "Patient's name and age? For example: Karthik 34", "ta": "நோயாளியின் பெயர், வயது? உதாரணம்: கார்த்திக் 34",
             "te": "పేషెంట్ పేరు, వయసు? ఉదాహరణ: కార్తీక్ 34"},
    "press": {"en": "Reply with the number.", "ta": "எண்ணை அனுப்பவும்.", "te": "నంబర్ పంపండి."},
    "booked_n": {"en": "{n} booked", "ta": "{n} பேர்", "te": "{n} మంది"},
    "none": {"en": "No session is open for booking now.", "ta": "இப்போது முன்பதிவு இல்லை.", "te": "ఇప్పుడు బుకింగ్ లేదు."},
    "opens": {"en": "Booking opens on {date} at {time}.", "ta": "முன்பதிவு {date}, {time} மணிக்குத் தொடங்கும்.", "te": "బుకింగ్ {date}, {time} కు మొదలవుతుంది."},
    "off": {"en": "This way of booking is switched off. Please ask the clinic.", "ta": "இந்த வழியில் முன்பதிவு இல்லை. கிளினிக்கில் கேளுங்கள்.",
            "te": "ఈ విధంగా బుకింగ్ లేదు. క్లినిక్‌ను అడగండి."},
    "full": {"en": "All tokens are booked. Reply WAIT and we give you a token if somebody cancels.",
             "ta": "எல்லா டோக்கன்களும் முடிந்தன. WAIT என்று அனுப்பினால், யாராவது ரத்து செய்தால் உங்களுக்குத் தருவோம்.",
             "te": "టోకెన్లన్నీ అయిపోయాయి. WAIT అని పంపితే, ఎవరైనా రద్దు చేస్తే మీకు ఇస్తాం."},
    "waiting": {"en": "You are on the waiting list, number {n}.", "ta": "காத்திருப்பு பட்டியலில் நீங்கள் {n}வது.", "te": "వెయిటింగ్ లిస్టులో మీరు {n}వ వారు."},
    "ask_why": {"en": "If you like, write today's problem for the doctor. Or reply MORE to book for one more person.",
                "ta": "விருப்பமிருந்தால், மருத்துவருக்காக இன்றைய பிரச்சினையை எழுதுங்கள். இன்னொருவருக்கு MORE என்று அனுப்புங்கள்.",
                "te": "కావాలంటే, డాక్టర్ కోసం ఈరోజు సమస్య రాయండి. మరొకరి కోసం MORE అని పంపండి."},
    "why_ok": {"en": "Thank you. The doctor will see this.", "ta": "நன்றி. மருத்துவர் இதைப் பார்ப்பார்.", "te": "ధన్యవాదాలు. డాక్టర్ ఇది చూస్తారు."},
    "same": {"en": "You already have token {token}, {date}, {time}.", "ta": "உங்களுக்கு ஏற்கனவே டோக்கன் {token} உள்ளது, {date}, {time}.",
             "te": "మీకు ఇప్పటికే టోకెన్ {token} ఉంది, {date}, {time}."},
    "place": {"en": "Token {token}: {before} people are before you. Inside now: {inside}. Your turn is about {time}.",
              "ta": "டோக்கன் {token}: உங்களுக்கு முன் {before} பேர். இப்போது உள்ளே: {inside}. உங்கள் நேரம் சுமார் {time}.",
              "te": "టోకెన్ {token}: మీ ముందు {before} మంది. ఇప్పుడు లోపల: {inside}. మీ సమయం సుమారు {time}."},
    "come": {"en": "Token {token}, {date}, come at {time}.", "ta": "டோக்கன் {token}, {date}, {time} மணிக்கு வாருங்கள்.", "te": "టోకెన్ {token}, {date}, {time} కు రండి."},
    "no_token": {"en": "You have no token. Reply BOOK for one.", "ta": "உங்களுக்கு டோக்கன் இல்லை. BOOK என்று அனுப்புங்கள்.", "te": "మీకు టోకెన్ లేదు. BOOK అని పంపండి."},
    "cancel_which": {"en": "Which token should we cancel?", "ta": "எந்த டோக்கனை ரத்து செய்ய?", "te": "ఏ టోకెన్ రద్దు చేయాలి?"},
    "whose": {"en": "Whose paper is this?", "ta": "இது யாருடைய சீட்டு?", "te": "ఇది ఎవరి చీటీ?"},
    "saved": {"en": "Saved in the file of {name}. The doctor will see it.", "ta": "{name} கோப்பில் சேர்க்கப்பட்டது. மருத்துவர் பார்ப்பார்.",
              "te": "{name} ఫైల్‌లో చేరింది. డాక్టర్ చూస్తారు."},
    "no_file": {"en": "Please book a token first, then send the photo.", "ta": "முதலில் டோக்கன் எடுத்து, பிறகு போட்டோ அனுப்புங்கள்.", "te": "ముందు టోకెన్ తీసుకుని, తర్వాత ఫోటో పంపండి."},
    "help": {"en": "Reply BOOK for a token, STATUS for the queue, CANCEL to cancel. In an emergency go to a hospital at once.",
             "ta": "டோக்கனுக்கு BOOK, வரிசைக்கு STATUS, ரத்து செய்ய CANCEL. அவசரம் என்றால் உடனே மருத்துவமனைக்குச் செல்லுங்கள்.",
             "te": "టోకెన్ కోసం BOOK, క్యూ కోసం STATUS, రద్దుకు CANCEL. అత్యవసరమైతే వెంటనే ఆసుపత్రికి వెళ్లండి."},
    "bye": {"en": "Thank you.", "ta": "நன்றி.", "te": "ధన్యవాదాలు."},
}

BOOK = {"book", "token", "hi", "hello", "hai", "appointment", "vanakkam", "more", "வணக்கம்", "டோக்கன்", "முன்பதிவு", "புக்", "నమస్కారం", "టోకెన్", "బుక్", "బుకింగ్"}
CANCEL = {"cancel", "ரத்து", "రద్దు"}
STATUS = {"status", "queue", "where", "வரிசை", "క్యూ"}
WAIT = {"wait", "காத்திரு", "వెయిట్"}
LANGS = {"tamil": "ta", "தமிழ்": "ta", "telugu": "te", "తెలుగు": "te", "english": "en"}


def say(key: str, lang: str, **v) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: str(v.get(m[1], "")), SAY[key][lang])


def lang_of(text: str) -> str | None:
    if re.search(r"[\u0B80-\u0BFF]", text):
        return "ta"
    if re.search(r"[\u0C00-\u0C7F]", text):
        return "te"
    return None


FILLER = re.compile(r"\b(book|token|please|pls|for|my|name|is|age|years?|yrs?|old|appointment|today|male|female)\b", re.I)


def name_age(text: str) -> tuple[str, int | None, str]:
    """'Karthik 34 male' gives ('Karthik', 34, 'M'). Works for names in any script."""
    sex = "F" if re.search(r"\b(female|woman|girl|f)\b|பெண்|స్త్రీ|మహిళ", text, re.I) else \
          "M" if re.search(r"\b(male|man|boy|m)\b|ஆண்|పురుషు", text, re.I) else ""
    ages = [int(x) for x in re.findall(r"(?<!\d)\d{1,3}(?!\d)", text) if int(x) <= 120]
    clean = re.sub(r"ஆண்|பெண்|வயது|స్త్రీ|మహిళ|పురుషుడు|వయసు", " ", FILLER.sub(" ", text))
    clean = re.sub(r"\b[mf]\b", " ", clean, flags=re.I) if ages else clean
    name = " ".join(re.sub(r"[\d_,.:;!?()/\\+*=<>\"'|\[\]{}#@-]+", " ", clean).split())
    return name[:80], ages[0] if ages else None, sex


def openings(s: Db, clinic: Clinic, doctor: Person) -> tuple[list[tuple[date, object, dict]], datetime | None]:
    """Sessions that can be booked now, and when the next one opens."""
    c, now = conf(clinic), now_at(clinic)
    out, soon = [], None
    for n in range(c.booking.open_days_before + 8):
        day = now.date() + timedelta(days=n)
        if service.on_leave(s, doctor, day):
            continue
        for x in sessions_on(day, c, doc_conf(doctor)):
            p = service.places(s, clinic, doctor, day, x)
            if now >= p["closes"]:
                continue
            if now < p["opens"]:
                soon = min(soon, p["opens"]) if soon else p["opens"]
                continue
            out.append((day, x, p))
    return out, soon


class Talk:
    def __init__(self, s: Db, clinic: Clinic, phone: str, via: str):
        self.s, self.clinic, self.via = s, clinic, via
        self.phone, self.now = service.clean_phone(phone), now_at(clinic)
        if not 7 <= len(self.phone) <= 15:
            raise Problem("This phone number is not complete")
        c = s.get(Chat, (clinic.id, self.phone, via))
        if c is None:
            c = Chat(clinic_id=clinic.id, phone=self.phone, via=via, lang="", step="", data={}, at=self.now)
            s.add(c)
        if self.now - c.at > timedelta(minutes=30 if via == "whatsapp" else 5):
            c.step, c.data = "", {}
        c.at, self.c = self.now, c
        self.known = list(s.scalars(select(Patient).where(Patient.clinic_id == clinic.id, Patient.phone == self.phone).order_by(Patient.id)))
        if not c.lang and self.known:
            c.lang = self.known[-1].lang
        self.langs = conf(clinic).langs
        self.replies: list[str] = []

    @property
    def lang(self) -> str:
        return self.c.lang if self.c.lang in self.langs else "en"

    def add(self, key: str, **v) -> None:
        self.raw(say(key, self.lang, **v))

    def raw(self, text: str) -> None:
        self.replies.append(text)

    def step(self, to: str, /, **data) -> None:
        self.c.step, self.c.data = to, {**(self.c.data or {}), **data}

    def clear(self) -> None:
        self.c.step, self.c.data = "", {}

    def menu(self, key: str, rows: list[str]) -> None:
        lines = [say(key, self.lang)] + [f"{i}. {r}" for i, r in enumerate(rows, 1)]
        if self.via == "whatsapp":
            lines.append(say("press", self.lang))
        self.raw("\n".join(lines))

    def pick(self, text: str, n: int) -> int | None:
        m = re.search(r"\d+", text)
        return int(m[0]) - 1 if m and 1 <= int(m[0]) <= n else None

    # ------------------------------------------------------------ the conversation
    def hear(self, text: str) -> list[str]:
        text = " ".join((text or "").split())[:400]
        words = set(re.findall(r"[^\W\d_]+(?:[\u0B80-\u0C7F]+)*", text.casefold())) | {text.casefold()}
        found = lang_of(text)
        if found in self.langs:
            self.c.lang = found
        b = conf(self.clinic).booking
        if self.via == "call" and not b.calls:
            self.add("off")
            return self.replies
        for w, code in LANGS.items():
            if w in words and len(words) <= 2 and code in self.langs and len(self.langs) > 1:
                self.c.lang = code
                for p in self.known:
                    p.lang = code
                if self.c.step in ("", "lang"):
                    self.start()
                    return self.replies
        if self.c.step == "lang":
            i = self.pick(text, 3)
            code = ("ta", "te", "en")[i] if i is not None else ""
            if code not in self.langs:
                self.raw(self.which_lang())
            else:
                self.c.lang = code
                self.start()
            return self.replies
        first = self.via == "call" and not text
        if first and not self.c.lang and len(self.langs) > 1:
            self.raw(say("hello", "en", clinic=self.clinic.name))
            self.raw(self.which_lang())
            self.step("lang")
        elif words & CANCEL:
            self.cancel()
        elif words & STATUS:
            self.status()
        elif words & WAIT and (self.c.data or {}).get("full"):
            self.wait()
        elif self.c.step == "":
            if first or words & BOOK or name_age(text)[1] is not None:
                self.start(text)
            else:
                self.raw(say("hello", self.lang, clinic=self.clinic_name()))
                self.add("help")
        else:
            getattr(self, "on_" + self.c.step)(text, words)
        return self.replies

    def which_lang(self) -> str:
        return " ".join(say("lang", x) for x in ("ta", "te", "en") if x in self.langs)

    def clinic_name(self) -> str:
        return (self.clinic.names or {}).get(self.lang) or self.clinic.name

    def doctor_name(self, d: Person) -> str:
        return (d.names or {}).get(self.lang) or d.name

    def start(self, text: str = "") -> None:
        self.clear()
        b = conf(self.clinic).booking
        if b.paused or not (b.whatsapp if self.via == "whatsapp" else b.calls):
            self.add("off")
            return
        name, age, sex = name_age(text)
        if name and age is not None:
            self.step("", name=name, age=age, sex=sex)
        docs, soonest = [], None
        for d in service.doctors_of(self.s, self.clinic):
            rows, soon = openings(self.s, self.clinic, d)
            if rows:
                docs.append(d)
            elif soon:
                soonest = min(soonest, soon) if soonest else soon
        if not docs:
            self.add("opens", date=say_day(soonest.date()), time=say_time(soonest)) if soonest else self.add("none")
            self.clear()
            return
        if len(docs) == 1:
            self.choose_doctor(docs[0])
            return
        self.step("doctor", docs=[d.id for d in docs])
        self.menu("doctor", [f"{self.doctor_name(d)}{', ' + d.treats if d.treats and self.lang == 'en' else ''}" for d in docs])

    def on_doctor(self, text: str, words: set) -> None:
        ids = self.c.data["docs"]
        i = self.pick(text, len(ids))
        if i is None:                                   # they may have written the doctor's name
            hits = [k for k, x in enumerate(ids) if any(len(w) > 3 and w in self.s.get_one(Person, x).name.casefold() for w in words)]
            i = hits[0] if len(hits) == 1 else None
        if i is None:
            self.add("press")
            return
        self.choose_doctor(service.doctor_of(self.s, self.clinic, ids[i]))

    def choose_doctor(self, d: Person) -> None:
        rows, _ = openings(self.s, self.clinic, d)
        rows = rows[:4]
        if not rows:
            self.add("none")
            self.clear()
            return
        self.step("when", doctor=d.id, when=[[r[0].isoformat(), r[1].id] for r in rows])
        if len(rows) == 1:
            self.choose_when(0)
            return
        show = conf(self.clinic).booking.show_count
        self.menu("when", [f"{say_day(day)}, {say_time(datetime.combine(day, datetime.strptime(x.start, '%H:%M').time()))}"
                           + (f" ({say('booked_n', self.lang, n=p['booked'])})" if show else "") for day, x, p in rows])

    def on_when(self, text: str, words: set) -> None:
        i = self.pick(text, len(self.c.data["when"]))
        self.add("press") if i is None else self.choose_when(i)

    def choose_when(self, i: int) -> None:
        day, x = self.c.data["when"][i]
        self.step("who", day=day, session=x)
        if self.c.data.get("name"):
            self.book(self.c.data["name"], self.c.data["age"], self.c.data["sex"])
        elif self.known:
            self.step("who", who=[p.id for p in self.known[-6:]])
            self.menu("who", [p.name for p in self.known[-6:]] + [say("new", self.lang)])
        else:
            self.step("name")
            self.add("name")

    def on_who(self, text: str, words: set) -> None:
        ids = self.c.data["who"]
        i = self.pick(text, len(ids) + 1)
        name, age, sex = name_age(text)
        if name and age is not None:
            self.book(name, age, sex)
        elif i is None:
            self.add("press")
        elif i == len(ids):
            self.step("name")
            self.add("name")
        else:
            p = self.s.get_one(Patient, ids[i])
            self.book(p.name, p.age, p.sex)

    def on_name(self, text: str, words: set) -> None:
        name, age, sex = name_age(text)
        if len(name) < 2:
            self.add("name")
            return
        self.book(name, age, sex)

    def book(self, name: str, age: int | None, sex: str) -> None:
        d = self.c.data
        try:
            v, new = service.book(self.s, self.clinic, d["doctor"], date.fromisoformat(d["day"]), d["session"], self.via,
                                  name=name, phone=self.phone, age=age, sex=sex, lang=self.lang)
        except Problem as e:
            if e.kind == "full" and conf(self.clinic).booking.wait_list:
                self.step("full", full=True, name=name, age=age, sex=sex)
                self.add("full")
            else:
                self.raw(e.text)
                self.clear()
            return
        v.patient.lang = self.lang
        doctor = self.s.get_one(Person, v.doctor_id)
        if not new:
            self.add("same", token=token(doctor, v.number), date=say_day(v.day), time=say_time(v.come_at))
        elif self.via == "call":
            self.add("come", token=token(doctor, v.number), date=say_day(v.day), time=say_time(v.come_at))
            self.add("bye")
        self.c.data = {"visit": v.id}
        self.c.step = "why" if self.via == "whatsapp" and new else ""
        if self.c.step:
            self.add("ask_why")

    def on_full(self, text: str, words: set) -> None:
        self.start(text) if words & BOOK else self.add("full")

    def on_why(self, text: str, words: set) -> None:
        if words & BOOK:
            self.start("")
            return
        v = self.s.get(Visit, self.c.data.get("visit") or 0)
        if v and v.state in service.OPEN and len(text) > 2:
            v.reason = text[:300]
            self.add("why_ok")
        self.clear()

    def wait(self) -> None:
        d = self.c.data
        n = service.join_waiting(self.s, self.clinic, d["doctor"], date.fromisoformat(d["day"]), d["session"], self.via,
                                 name=d["name"], phone=self.phone, age=d["age"], sex=d["sex"], lang=self.lang)
        self.add("waiting", n=n)
        self.clear()

    def mine(self) -> list[Visit]:
        ids = [p.id for p in self.known]
        return list(self.s.scalars(select(Visit).where(Visit.patient_id.in_(ids), Visit.day >= self.now.date(),
                                                       Visit.state.in_(("booked", "waiting"))).order_by(Visit.day, Visit.number)))

    def status(self) -> None:
        rows = self.mine()
        if not rows:
            self.add("no_token")
        for v in rows:
            x = service.where(self.s, self.clinic, v)
            if x["running"]:
                self.add("place", token=x["token"], before=x["before"], inside=x["inside"] or "-", time=x["time"])
            else:
                self.add("come", token=x["token"], date=say_day(v.day), time=say_time(v.come_at))

    def cancel(self) -> None:
        rows = [v for v in self.mine() if v.state == "booked"]
        if not rows:
            self.add("no_token")
            return
        self.clear()
        self.step("cancel", cancel=[v.id for v in rows])
        self.menu("cancel_which", [f"{token(self.s.get_one(Person, v.doctor_id), v.number)}, {v.patient.name}, {say_day(v.day)}" for v in rows])

    def on_cancel(self, text: str, words: set) -> None:
        ids = self.c.data["cancel"]
        i = self.pick(text, len(ids))
        if i is None:
            self.clear()
            self.start(text) if words & BOOK else self.add("help")
            return
        v = self.s.get_one(Visit, ids[i])
        if v.state == "booked":
            service.cancel(self.s, self.clinic, v)
        self.clear()

    # ------------------------------------------------------------ photos of old slips and reports
    def picture(self, file: str) -> list[str]:
        if not self.known:
            self.add("no_file")
            return self.replies
        if len(self.known) > 1:
            waiting = [*(self.c.data or {}).get("files", []), file] if self.c.step == "whose" else [file]
            self.clear()
            self.step("whose", files=waiting, whose=[p.id for p in self.known[-6:]])
            if len(waiting) == 1:
                self.menu("whose", [p.name for p in self.known[-6:]])
            return self.replies
        self.keep_file(self.known[0], [file])
        return self.replies

    def on_whose(self, text: str, words: set) -> None:
        i = self.pick(text, len(self.c.data["whose"]))
        if i is None:
            self.add("press")
            return
        files = self.c.data["files"]
        p = self.s.get_one(Patient, self.c.data["whose"][i])
        self.clear()
        self.keep_file(p, files)

    def keep_file(self, p: Patient, files: list[str]) -> None:
        last = self.s.scalar(select(Visit).where(Visit.patient_id == p.id).order_by(Visit.day.desc(), Visit.id.desc()))
        if last is None:
            self.add("no_file")
            return
        for n, f in enumerate(files, 1):
            self.s.add(Slip(clinic_id=self.clinic.id, doctor_id=last.doctor_id, patient_id=p.id, visit_id=last.id, kind="old", day=self.now.date(),
                            page=n, file=f, added=self.now, from_patient=True, star=False))
        self.add("saved", name=p.name)


def hear(s: Db, clinic: Clinic, phone: str, text: str, via: str = "whatsapp", file: str | None = None) -> list[str]:
    """One message comes in. The replies are saved in the outbox and also returned."""
    t = Talk(s, clinic, phone, via)
    s.add(Message(clinic_id=clinic.id, phone=t.phone, kind="in" if via == "whatsapp" else "heard", text=(text or "")[:400], media="photo" if file else "", state="got", at=t.now))
    s.flush()
    replies = t.picture(file) if file else t.hear(text)
    for r in replies:
        s.add(Message(clinic_id=clinic.id, phone=t.phone, kind="reply" if via == "whatsapp" else "voice", text=r,
                      state="test" if service.testing(t.clinic) or via == "call" else "waiting", at=t.now))
    return replies
