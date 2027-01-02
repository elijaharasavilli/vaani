"""Booking by talking. WhatsApp and phone calls use the same conversation, only the sentences are shorter on a call.

The token is given first. The question about today's problem comes after it, so nobody loses a place while typing.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as Db

from . import again, service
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
    "next_who": {"en": "For whom?", "ta": "யாருக்கு?", "te": "ఎవరి కోసం?"},
    "next_day": {"en": "Which day is good for you?", "ta": "எந்த நாள் உங்களுக்கு வசதி?", "te": "ఏ రోజు మీకు వీలు?"},
    "next_no": {"en": "Thank you for telling us. To come later, reply BOOK.", "ta": "சொன்னதற்கு நன்றி. பிறகு வர BOOK என்று அனுப்புங்கள்.", "te": "చెప్పినందుకు ధన్యవాదాలు. తర్వాత రావాలంటే BOOK అని పంపండి."},
    "next_call": {"en": "I could not book this by myself. The front desk will call you.", "ta": "என்னால் பதிவு செய்ய முடியவில்லை. வரவேற்பிலிருந்து உங்களை அழைப்பார்கள்.",
                  "te": "నేను బుక్ చేయలేకపోయాను. ఫ్రంట్ డెస్క్ మీకు కాల్ చేస్తారు."},
    "help": {"en": "Reply BOOK for a token, STATUS for the queue, CANCEL to cancel. In an emergency go to a hospital at once.",
             "ta": "டோக்கனுக்கு BOOK, வரிசைக்கு STATUS, ரத்து செய்ய CANCEL. அவசரம் என்றால் உடனே மருத்துவமனைக்குச் செல்லுங்கள்.",
             "te": "టోకెన్ కోసం BOOK, క్యూ కోసం STATUS, రద్దుకు CANCEL. అత్యవసరమైతే వెంటనే ఆసుపత్రికి వెళ్లండి."},
    # only on a phone call. A key that ends with _call is said instead of the same key without it
    "hello_call": {"en": "Welcome to {clinic}. I am the automatic booking assistant. To speak to a person, press 0.",
                   "ta": "{clinic} வரவேற்கிறது. நான் தானியங்கி முன்பதிவு உதவியாளர். ஊழியரிடம் பேச 0 அழுத்தவும்.",
                   "te": "{clinic} కు స్వాగతం. నేను ఆటోమేటిక్ బుకింగ్ అసిస్టెంట్‌ని. సిబ్బందితో మాట్లాడటానికి 0 నొక్కండి."},
    "ask_name": {"en": "What is the patient's name?", "ta": "நோயாளியின் பெயர் என்ன?", "te": "పేషెంట్ పేరు ఏమిటి?"},
    "again_name": {"en": "Sorry, I did not hear the name. Please say only the name.", "ta": "மன்னிக்கவும், பெயர் கேட்கவில்லை. பெயரை மட்டும் சொல்லுங்கள்.",
                   "te": "క్షమించండి, పేరు వినిపించలేదు. పేరు మాత్రమే చెప్పండి."},
    "ask_age": {"en": "What is the age? You can say it or press the numbers.", "ta": "வயது என்ன? சொல்லலாம் அல்லது எண்களை அழுத்தலாம்.", "te": "వయసు ఎంత? చెప్పవచ్చు లేదా నంబర్లు నొక్కవచ్చు."},
    "again_age": {"en": "Sorry, I did not hear the age. Please press the numbers.", "ta": "மன்னிக்கவும், வயது கேட்கவில்லை. எண்களை அழுத்துங்கள்.", "te": "క్షమించండి, వయసు వినిపించలేదు. నంబర్లు నొక్కండి."},
    "right": {"en": "{who}. Is that right? Say yes or press 1. To change it, press 2.", "ta": "{who}. சரியா? ஆம் என்றால் 1, மாற்ற 2 அழுத்தவும்.", "te": "{who}. ఇది సరైనదేనా? అవును అయితే 1, మార్చడానికి 2 నొక్కండి."},
    "mobile": {"en": "Which mobile number has WhatsApp? Please press the ten numbers.", "ta": "எந்த மொபைல் எண்ணில் WhatsApp உள்ளது? பத்து எண்களை அழுத்துங்கள்.",
               "te": "ఏ మొబైల్ నంబర్‌లో WhatsApp ఉంది? పది నంబర్లు నొక్కండి."},
    "sent": {"en": "I sent it to your WhatsApp. Show the QR at the counter.", "ta": "உங்கள் WhatsApp-க்கு அனுப்பினேன். QR-ஐ கவுண்டரில் காட்டவும்.", "te": "మీ WhatsApp కు పంపాను. QR ను కౌంటర్‌లో చూపండి."},
    "write_down": {"en": "Please write the token down.", "ta": "டோக்கனை எழுதிக்கொள்ளுங்கள்.", "te": "టోకెన్ రాసుకోండి."},
    "person": {"en": "The front desk will call you back. Thank you.", "ta": "வரவேற்பிலிருந்து உங்களை அழைப்பார்கள். நன்றி.", "te": "ఫ్రంట్ డెస్క్ మీకు తిరిగి కాల్ చేస్తుంది. ధన్యవాదాలు."},
    "urgent": {"en": "In an emergency do not wait for a token. Go to the nearest hospital now, or call 108. The front desk will also call you back.",
               "ta": "அவசரம் என்றால் டோக்கனுக்குக் காத்திருக்க வேண்டாம். உடனே அருகிலுள்ள மருத்துவமனைக்குச் செல்லுங்கள், அல்லது 108 அழையுங்கள். வரவேற்பிலிருந்தும் அழைப்பார்கள்.",
               "te": "అత్యవసరమైతే టోకెన్ కోసం ఆగకండి. వెంటనే దగ్గర్లోని ఆసుపత్రికి వెళ్లండి, లేదా 108 కు కాల్ చేయండి. ఫ్రంట్ డెస్క్ కూడా మీకు కాల్ చేస్తుంది."},
    "hidden": {"en": "Your number is hidden, so I cannot send a token. Please call from a number that is shown.", "ta": "உங்கள் எண் மறைக்கப்பட்டுள்ளது. எண் தெரியும்படி அழையுங்கள்.",
               "te": "మీ నంబర్ దాచబడింది. నంబర్ కనిపించేలా కాల్ చేయండి."},
    "press_call": {"en": "Say or press the number.", "ta": "எண்ணைச் சொல்லுங்கள் அல்லது அழுத்துங்கள்.", "te": "నంబర్ చెప్పండి లేదా నొక్కండి."},
    "full_call": {"en": "All tokens are booked. To join the waiting list, press 1.", "ta": "எல்லா டோக்கன்களும் முடிந்தன. காத்திருப்புப் பட்டியலில் சேர 1 அழுத்தவும்.",
                  "te": "టోకెన్లన్నీ అయిపోయాయి. వెయిటింగ్ లిస్టులో చేరడానికి 1 నొక్కండి."},
    "no_token_call": {"en": "This number has no token.", "ta": "இந்த எண்ணுக்கு டோக்கன் இல்லை.", "te": "ఈ నంబర్‌కు టోకెన్ లేదు."},
    "help_call": {"en": "Thank you. Please call again to book.", "ta": "நன்றி. முன்பதிவு செய்ய மீண்டும் அழையுங்கள்.", "te": "ధన్యవాదాలు. బుక్ చేయడానికి మళ్లీ కాల్ చేయండి."},
    "bye": {"en": "Thank you.", "ta": "நன்றி.", "te": "ధన్యవాదాలు."},
}

BOOK = {"book", "token", "hi", "hello", "hai", "appointment", "vanakkam", "more", "வணக்கம்", "டோக்கன்", "முன்பதிவு", "புக்", "నమస్కారం", "టోకెన్", "బుక్", "బుకింగ్"}
CANCEL = {"cancel", "ரத்து", "రద్దు"}
STATUS = {"status", "queue", "where", "வரிசை", "క్యూ"}
WAIT = {"wait", "காத்திரு", "వెయిట్"}
LANGS = {"tamil": "ta", "தமிழ்": "ta", "telugu": "te", "తెలుగు": "te", "english": "en"}


YES = {"yes", "yeah", "yep", "correct", "right", "ok", "okay", "ஆம்", "ஆமா", "சரி", "అవును", "సరే"}
NO = {"no", "nope", "wrong", "change", "இல்லை", "மாற்று", "కాదు", "మార్చండి"}
PERSON = re.compile(r"\b(front desk|reception(ist)?|human|real person|a person|staff|operator)\b", re.I)
URGENT = re.compile(r"\b(emergency|accident|unconscious|not breathing|(can'?t|cannot|can not) breathe|heart attack|chest pain|heavy bleeding|snake ?bite|seizure|ambulance)\b|அவசரம்|అత్యవసర", re.I)
UNITS = dict(zip("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), range(20)))
TENS = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10)))
SPOKEN = re.compile(rf"\b(?:({'|'.join(TENS)})(?:[ -]({'|'.join(k for k, v in UNITS.items() if 0 < v < 10)}))?|({'|'.join(UNITS)}))\b", re.I)
AROUND = re.compile(r"\b(it'?s|it|this|that|i|am|i'm|the|patients?|patient's|hello|hi|yes|sir|madam|his|her|our|son|daughter|wife|husband|mother|father|called|of|and|a|to|want|need|in)\b", re.I)


def in_numbers(text: str) -> str:
    """'thirty four' gives '34'. Speech is sometimes written in words."""
    return SPOKEN.sub(lambda m: str(TENS[m[1].lower()] + (UNITS[m[2].lower()] if m[2] else 0)) if m[1] else str(UNITS[m[3].lower()]), text)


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
        rows = s.scalars(select(Patient).where(Patient.clinic_id == clinic.id, Patient.phone == self.phone).order_by(Patient.id))
        self.known = list({p.id: p for p in (s.get_one(Patient, x.joined_id) if x.joined_id else x for x in rows)}.values())
        if via == "whatsapp":
            for p in self.known:
                p.no_wa = False         # they just wrote to us on WhatsApp
        if not c.lang and self.known:
            c.lang = self.known[-1].lang
        self.langs = conf(clinic).langs
        self.replies: list[str] = []
        self.outcome, self.check, self.visit = "", False, None        # for calls.py: token, wait, person or urgent

    @property
    def lang(self) -> str:
        return self.c.lang if self.c.lang in self.langs else "en"

    def add(self, key: str, **v) -> None:
        self.raw(say(key + "_call" if self.via == "call" and key + "_call" in SAY else key, self.lang, **v))

    def raw(self, text: str) -> None:
        self.replies.append(text)

    def step(self, to: str, /, **data) -> None:
        self.c.step, self.c.data = to, {**(self.c.data or {}), **data}

    def clear(self) -> None:
        self.c.step, self.c.data = "", {}

    def menu(self, key: str, rows: list[str]) -> None:
        lines = [say(key, self.lang)] + [f"{i}. {r}" for i, r in enumerate(rows, 1)]
        lines.append(say("press" if self.via == "whatsapp" else "press_call", self.lang))
        self.raw("\n".join(lines))

    def pick(self, text: str, n: int) -> int | None:
        m = re.search(r"\d+", text)
        return int(m[0]) - 1 if m and 1 <= int(m[0]) <= n else None

    # ------------------------------------------------------------ the conversation
    def hear(self, text: str) -> list[str]:
        text = " ".join((text or "").split())[:400]
        if self.via == "call":
            if not text:                        # a new call begins at the beginning
                self.clear()
            text = in_numbers(text)
            if self._needs_a_person(text):
                return self.replies
        words = set(re.findall(r"[^\W\d_]+(?:[\u0B80-\u0C7F]+)*", text.casefold())) | {text.casefold()}
        found = lang_of(text)
        if found in self.langs:
            self.c.lang = found
        if self.via == "call" and not conf(self.clinic).booking.calls:
            self.add("off")
        elif not self._about_language(text, words) and not self._about_next_visit(text):
            self._go_on(text, words)
        return self.replies

    def _needs_a_person(self, text: str) -> bool:
        """An emergency, or the caller wants a human. The assistant stops at once."""
        wants = "urgent" if URGENT.search(text) else "person" if PERSON.search(text) or (text == "0" and self.c.step != "age") else ""
        if wants:
            self.clear()
            self.outcome = wants
            self.add(wants)
        return bool(wants)

    def _about_language(self, text: str, words: set[str]) -> bool:
        """The patient names a language, or answers which one. True: this message is answered."""
        for w, code in LANGS.items():
            if w in words and len(words) <= 2 and code in self.langs and len(self.langs) > 1:
                self.c.lang = code
                for p in self.known:
                    p.lang = code
                if self.c.step in ("", "lang"):
                    self.start()
                    return True
        if self.c.step != "lang":
            return False
        i = self.pick(text, 3)
        code = ("ta", "te", "en")[i] if i is not None else ""
        if code not in self.langs:
            self.raw(self.which_lang())
        else:
            self.c.lang = code
            self.start()
        return True

    def _about_next_visit(self, text: str) -> bool:
        """1, 2 or 3 after the message about the next visit. True: this message is answered."""
        if self.via != "whatsapp" or text not in ("1", "2", "3") or self.c.step not in ("", "why"):
            return False
        rows = again.asked(self.s, self.clinic, [p.id for p in self.known], self.now)
        if rows:
            self.clear()
            self.answer(rows, text)
        return bool(rows)

    def _go_on(self, text: str, words: set[str]) -> None:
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
        elif self.c.step != "":
            getattr(self, "on_" + self.c.step)(text, words)
        elif first or words & BOOK or name_age(text)[1] is not None:
            self.start(text)
        else:
            self.raw(say("hello", self.lang, clinic=self.clinic_name()))
            self.add("help")

    # ------------------------------------------------------------ the answer to "your next visit is on ..."
    def answer(self, rows: list[Visit], text: str) -> None:
        if len(rows) == 1:
            self.answered(rows[0], text)
            return
        rows = rows[:6]                         # a family with one phone
        self.step("next_who", rows=[v.id for v in rows], said=text)
        self.menu("next_who", [f"{v.patient.name}, {say_day(v.next_visit)}" for v in rows])

    def on_next_who(self, text: str, words: set) -> None:
        d = self.c.data
        i = self.pick(text, len(d["rows"]))
        if i is None:
            self.add("press")
            return
        self.clear()
        self.answered(self.s.get_one(Visit, d["rows"][i]), d["said"])

    def answered(self, v: Visit, text: str) -> None:
        if text == ("2" if v.answer == "late" else "3") or (v.answer == "late" and text == "3"):
            v.answer = "no"
            self.add("next_no")
        elif text == "1" and v.answer != "late":
            self.next_token(v, None)
        else:
            self.next_days(v)

    def next_days(self, v: Visit) -> None:
        """The open days around the date the doctor wanted."""
        d, today = self.s.get_one(Person, v.doctor_id), self.now.date()
        days = [x for x in (today + timedelta(days=n) for n in range(1, 40)) if x != v.next_visit and again.open_on(self.s, self.clinic, d, x)]
        days = sorted(sorted(days, key=lambda x: abs((x - v.next_visit).days))[:6])
        if not days:
            v.answer = "call"
            self.add("next_call")
            return
        self.step("next_day", next=v.id, days=[x.isoformat() for x in days])
        self.menu("next_day", [again.said(x) for x in days])

    def on_next_day(self, text: str, words: set) -> None:
        d = self.c.data
        i = self.pick(text, len(d["days"]))
        if i is None:
            self.add("press")
            return
        self.clear()
        self.next_token(self.s.get_one(Visit, d["next"]), date.fromisoformat(d["days"][i]))

    def next_token(self, v: Visit, day: date | None) -> None:
        try:
            new, fresh = again.give(self.s, self.clinic, v, day, "whatsapp")
        except Problem as e:
            if e.kind == "full":                # that day is full: another one, chosen by the patient
                self.raw(e.text)
                self.next_days(v)
                return
            v.answer = "call"
            self.add("next_call")
            return
        if not fresh:
            self.add("same", token=token(self.s.get_one(Person, new.doctor_id), new.number), date=say_day(new.day), time=say_time(new.come_at))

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
            self.ask_name()

    def ask_name(self) -> None:
        self.step("name", tries=0)
        self.add("ask_name" if self.via == "call" else "name")

    def on_who(self, text: str, words: set) -> None:
        ids = self.c.data["who"]
        i = self.pick(text, len(ids) + 1)
        name, age, sex = name_age(text)
        if name and age is not None:
            self.book(name, age, sex)
        elif i is None:
            self.add("press")
        elif i == len(ids):
            self.ask_name()
        else:
            p = self.s.get_one(Patient, ids[i])
            self.book(p.name, p.age, p.sex)

    # On a call: one question at a time, each asked twice at most. Then the token is given anyway, and the counter looks at the name
    def call_name(self, text: str) -> None:
        name, age, sex = name_age(AROUND.sub(" ", text))
        if len(name) < 2:
            if not self.c.data.get("tries"):
                self.step("name", tries=1)
                self.add("again_name")
                return
            name = f"Caller {self.phone[-4:]}"
            self.step("name", check=True)
        name = name.title() if name.isascii() and name.islower() else name
        self.step("age", name=name, age=age, sex=sex, tries=0, check=bool(self.c.data.get("check")) or len(name.split()) > 4)
        self.add("ask_age") if age is None else self.call_right()

    def on_age(self, text: str, words: set) -> None:
        age = next((int(x) for x in re.findall(r"\d+", text) if int(x) <= 120), None)
        if age is None and not self.c.data.get("tries"):
            self.step("age", tries=1)
            self.add("again_age")
            return
        self.step("age", age=age, check=self.c.data["check"] or age is None)
        self.call_right()

    def call_right(self) -> None:
        if service.landline(self.phone) and "mobile" not in self.c.data:
            self.step("mobile", tries=0)
            self.add("mobile")
            return
        self.step("right", tries=0)
        self.add("right", who=", ".join(str(x) for x in (self.c.data["name"], self.c.data["age"]) if x is not None))

    def on_mobile(self, text: str, words: set) -> None:
        phone = service.clean_phone(text)
        good = len(phone) == 10 and not service.landline(phone)
        if not good and not self.c.data["tries"]:
            self.step("mobile", tries=1)
            self.add("mobile")
            return
        self.step("mobile", mobile=phone if good else "")
        self.call_right()

    def on_right(self, text: str, words: set) -> None:
        d = self.c.data
        if words & NO or text == "2":
            if d.get("rounds", 0) >= 1:             # changed once already: give the token, a person looks at the name
                self.step("right", check=True)
            else:
                self.step("name", rounds=1, check=False)
                self.ask_name()
                return
        elif not (words & YES or text == "1"):
            if not d["tries"]:
                self.call_right()
                self.step("right", tries=1)
                return
            self.step("right", check=True)
        self.book(self.c.data["name"], self.c.data["age"], self.c.data["sex"])

    def on_name(self, text: str, words: set) -> None:
        if self.via == "call":
            self.call_name(text)
            return
        name, age, sex = name_age(text)
        if len(name) < 2:
            self.add("name")
            return
        self.book(name, age, sex)

    def book(self, name: str, age: int | None, sex: str) -> None:
        d = self.c.data
        try:
            v, new = service.book(self.s, self.clinic, d["doctor"], date.fromisoformat(d["day"]), d["session"], self.via,
                                  name=name, phone=d.get("mobile") or self.phone, age=age, sex=sex, lang=self.lang)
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
            if self.via == "call":
                service.tell(self.s, self.clinic, v, "booked", self.now)
        elif self.via == "call":
            self.add("come", token=token(doctor, v.number), date=say_day(v.day), time=say_time(v.come_at))
        if self.via == "call":
            self.add("write_down" if service.landline(v.patient.phone) else "sent")
            self.add("bye")
            self.outcome, self.check, self.visit = "token", bool(d.get("check")), v
        self.c.data = {"visit": v.id}
        self.c.step = "why" if self.via == "whatsapp" and new else ""
        if self.c.step:
            self.add("ask_why")

    def on_full(self, text: str, words: set) -> None:
        if self.via == "call":
            self.wait() if text == "1" or words & YES else self.clear()
            return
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
                                 name=d["name"], phone=d.get("mobile") or self.phone, age=d["age"], sex=d["sex"], lang=self.lang)
        self.add("waiting", n=n)
        self.outcome = "wait"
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


def talk(s: Db, clinic: Clinic, phone: str, text: str, via: str = "whatsapp", file: str | None = None) -> Talk:
    """One message or one spoken sentence comes in. The replies are saved in the outbox and are in talk.replies."""
    t = Talk(s, clinic, phone, via)
    s.add(Message(clinic_id=clinic.id, phone=t.phone, kind="in" if via == "whatsapp" else "heard", text=(text or "")[:400], media="photo" if file else "", state="got", at=t.now))
    s.flush()
    for r in t.picture(file) if file else t.hear(text):
        s.add(Message(clinic_id=clinic.id, phone=t.phone, kind="reply" if via == "whatsapp" else "voice", text=r,
                      state="test" if service.testing(t.clinic) or via == "call" else "waiting", at=t.now))
    return t


def hear(s: Db, clinic: Clinic, phone: str, text: str, via: str = "whatsapp", file: str | None = None) -> list[str]:
    return talk(s, clinic, phone, text, via, file).replies
