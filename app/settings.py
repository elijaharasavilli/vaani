"""Everything a clinic can change by itself. The code never assumes a time, a day or a price."""
from __future__ import annotations

import re
from datetime import date as Date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Lang = Literal["en", "ta", "te"]
Clock = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]


class Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


def minutes(clock: str) -> int:
    h, m = clock.split(":")
    return int(h) * 60 + int(m)


class Session(Base):
    """One sitting of the clinic, for example a morning or an evening. Days: 0 is Monday."""
    id: Annotated[str, Field(pattern=r"^[a-z0-9]{1,12}$")]
    name: Annotated[str, Field(min_length=1, max_length=30)]
    start: Clock
    end: Clock
    days: list[Annotated[int, Field(ge=0, le=6)]] = Field(default_factory=lambda: list(range(7)))

    @model_validator(mode="after")
    def order(self):
        if minutes(self.end) <= minutes(self.start):
            raise ValueError(f"{self.name}: the end time must be after the start time")
        self.days = sorted(set(self.days))
        return self


class DayChange(Base):
    """A change for one date only: closed, or different timings."""
    date: Date
    closed: bool = False
    sessions: list[Session] = []


class Booking(Base):
    open_days_before: Annotated[int, Field(ge=0, le=60)] = 0
    open_time: Clock = "00:00"
    close_before_end: Annotated[int, Field(ge=0, le=600)] = 0
    whatsapp: bool = True
    calls: bool = False
    online: bool = True
    paused: bool = False
    most: Annotated[int, Field(ge=1, le=500)] = 60
    keep_walkin: Annotated[int, Field(ge=0, le=200)] = 0
    online_most: Annotated[int, Field(ge=0, le=500)] | None = None
    show_count: bool = True
    confirm_online: bool = True          # an online booking needs the code we send to that phone
    wait_list: bool = True

    @model_validator(mode="after")
    def room(self):
        if self.keep_walkin >= self.most:
            raise ValueError("Tokens kept for walk ins must be fewer than the most tokens")
        return self


class Queue(Base):
    minutes_per_patient: Annotated[int, Field(ge=1, le=120)] = 8
    learn_speed: bool = True
    late_rule: Literal["alternate", "next", "end"] = "alternate"
    late_after: Annotated[int, Field(ge=0, le=2)] = 1            # with "alternate": so many people go in before the late one
    come_now_before: Annotated[int, Field(ge=0, le=20)] = 2
    late_choices: list[Annotated[int, Field(ge=1, le=240)]] = [10, 15, 30]
    senior_age: Annotated[int, Field(ge=50, le=100)] = 65        # from this age the counter sees "Senior"
    soon_after: Annotated[int, Field(ge=0, le=5)] = 2            # somebody who cannot wait long goes in after so many others
    senior_auto: bool = False                                    # False: the staff press the button each time
    senior_wait: Annotated[int, Field(ge=5, le=240)] = 30        # the counter is told when a senior waits longer than this
    senior_big: bool = True                                      # bigger name and token on the slip


class Visit(Base):
    next_visit_days: list[Annotated[int, Field(ge=1, le=365)]] = [7, 14, 30]      # before 1.7. Now `boxes` is used
    boxes: Annotated[list[Annotated[int, Field(ge=1, le=365)]], Field(min_length=4, max_length=4)] = [7, 15, 30, 60]      # printed on the slip, and the buttons at the counter
    remind_again: bool = True            # one more message on the day before, when nobody answered
    ask_missed: bool = True              # did not come: two days later we ask if they want a new date
    reminder_days: Annotated[int, Field(ge=0, le=30)] = 3
    reminder_time: Clock = "10:00"
    patient_gets_slip: bool = True

    @field_validator("boxes")
    @classmethod
    def upwards(cls, v):
        if len(set(v)) != 4:
            raise ValueError("The four next visit boxes must have different numbers")
        return sorted(v)


def luminance(colour: str) -> float:
    v = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in v)
    return .2126 * r + .7152 * g + .0722 * b


def readable(colour: str) -> bool:
    """White words on this colour can be read, and the colour can be read on white paper."""
    return 1.05 / (luminance(colour) + .05) >= 4.5


COLOUR = "#0F5A48"


class Look(Base):
    """The clinic's own colour. Its logo is a file, see photos.py."""
    colour: Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")] = COLOUR
    runs_on: bool = True                 # a small line with our name under the TV, the poster and the patient's page

    @field_validator("colour")
    @classmethod
    def dark_enough(cls, v):
        if not readable(v):
            raise ValueError("This colour is too light. White words on it could not be read. Please choose a darker one")
        return v.upper()


class Features(Base):
    say_names: bool = True
    tablets_scan: bool = True
    body_map: bool = True
    door_checkin: bool = False
    first_form: bool = False
    feedback: bool = True                # after the visit, one question on the patient's own page
    ask_consent: bool = True             # ask once if the clinic may keep photos of the slips


TV_BLANKS = ("token", "name", "room", "doctor")
TV_WORDS = {"call": "Token {token}, {name}. Please go to room {room}.", "noroom": "Token {token}, {name}. Please go in.",
            "again": "Calling again.", "ready": "Next is token {token}, {name}. Please be ready."}


class Tv(Base):
    """The waiting room screen. One language for the whole clinic. Names are switched in Features.say_names."""
    lang: Literal["en"] = "en"           # "ta" and "te" are written in tv.js and say.js, add them here when a clinic needs them
    voice: bool = True
    times: Annotated[int, Field(ge=1, le=3)] = 2
    speed: Literal["slow", "normal"] = "normal"
    ready: bool = True                   # after a call, also say who is next
    words: dict[Literal["call", "noroom", "again", "ready"], Annotated[str, Field(max_length=200)]] = {}      # own sentences, else TV_WORDS

    @field_validator("words")
    @classmethod
    def can_be_said(cls, v):
        out = {}
        for k, text in v.items():
            text = " ".join(text.split())
            if not text or text == TV_WORDS[k]:
                continue
            wrong = [x for x in re.findall(r"\{([^}]*)\}?", text) if x not in TV_BLANKS]
            if wrong or text.count("{") != text.count("}"):
                raise ValueError(f"The TV does not know {{{wrong[0] if wrong else ''}}}. Use the buttons to add name, token, room or doctor")
            if re.search(r"[^\u0000-\u024F\u2000-\u206F]", text):
                raise ValueError("Please write the sentence of the TV in English letters. Its voice is English")
            if k != "again" and not re.search(r"\{(token|name)\}", text):
                raise ValueError("The sentence of the TV needs the token or the name, or nobody knows who is called")
            out[k] = text
        return out


class Screen(Base):
    lock_minutes: Annotated[int, Field(ge=1, le=120)] = 15
    check_time: Clock | None = None
    report_time: Clock | None = None
    phone_print: Literal["phone", "direct", "laptop"] = "phone"      # after a staff phone scans a QR: ask there, print at once, or ask on the laptop


SLIP_FIELDS = ("clinic", "doctor", "token", "name", "age", "date", "pno", "qr", "table", "next", "warning")
NEWER = ("pno", "next")                  # came with 1.7: off in a design that was saved before, so nothing lands on printed words
PAPERS = {"A5": (148, 210), "A6": (105, 148), "HALF_A4": (210, 148), "ROLL80": (80, 150)}
START = {"clinic": (8, 8), "doctor": (8, 19), "token": (8, 32), "name": (36, 34), "age": (36, 42),
         "date": (36, 48), "pno": (80, 48), "next": (8, 176), "qr": (116, 8), "table": (8, 60), "warning": (8, 197)}


class SlipField(Base):
    """x and y are millimetres from the top left corner of the paper."""
    mode: Literal["print", "paper", "out"] = "print"
    x: Annotated[float, Field(ge=0, le=300)] = 6
    y: Annotated[float, Field(ge=0, le=420)] = 6


def start_fields() -> dict[str, SlipField]:
    return {k: SlipField(x=v[0], y=v[1]) for k, v in START.items()}


class SlipDesign(Base):
    paper: Literal["A5", "A6", "HALF_A4", "ROLL80", "OWN"] = "A5"
    own_w: Annotated[int, Field(ge=50, le=300)] = 150    # "OWN": the clinic measured its paper, in millimetres
    own_h: Annotated[int, Field(ge=60, le=420)] = 200
    scale: Annotated[int, Field(ge=60, le=150)] = 100    # the size of name, age, token and date, in percent
    qr_mm: Annotated[int, Field(ge=14, le=40)] = 24
    edge: Annotated[int, Field(ge=0, le=30)] = 5
    fields: dict[str, SlipField] = Field(default_factory=start_fields)
    warning: Annotated[str, Field(max_length=300)] = ""
    reference: bool = False              # a photo of the clinic's own slip is kept, to design against

    @property
    def size(self) -> tuple[int, int]:
        return (self.own_w, self.own_h) if self.paper == "OWN" else PAPERS[self.paper]

    @field_validator("fields")
    @classmethod
    def known(cls, v):
        extra = set(v) - set(SLIP_FIELDS)
        if extra:
            raise ValueError(f"Unknown slip item: {', '.join(sorted(extra))}")
        start = start_fields()
        if v:
            for k in NEWER:
                start[k].mode = "out"
        return {**start, **v}

    @model_validator(mode="after")
    def on_paper(self):
        w, h = self.size
        for name, f in self.fields.items():
            if f.mode == "out":
                f.x, f.y = min(f.x, w - 5), min(f.y, h - 3)
            if f.mode == "print" and (f.x > w - 5 or f.y > h - 3):
                raise ValueError(f"'{name}' is outside the {self.paper} paper")
        return self


class ClinicSettings(Base):
    timezone: str = "Asia/Kolkata"
    langs: list[Lang] = ["en"]           # what patients may read. English always, Tamil and Telugu when the clinic switches them on
    sessions: list[Session] = []
    changes: list[DayChange] = []
    booking: Booking = Field(default_factory=Booking)
    queue: Queue = Field(default_factory=Queue)
    visit: Visit = Field(default_factory=Visit)
    features: Features = Field(default_factory=Features)
    tv: Tv = Field(default_factory=Tv)
    screen: Screen = Field(default_factory=Screen)
    slip: SlipDesign = Field(default_factory=SlipDesign)
    look: Look = Field(default_factory=Look)
    texts: dict[str, dict[Lang, Annotated[str, Field(max_length=700)]]] = {}

    @field_validator("timezone")
    @classmethod
    def zone(cls, v):
        from zoneinfo import ZoneInfo
        try:
            ZoneInfo(v)
        except Exception as e:
            raise ValueError("Unknown time zone") from e
        return v

    @field_validator("langs")
    @classmethod
    def english_first(cls, v):
        return ["en", *(x for x in ("ta", "te") if x in v)]

    def lang(self, want: str | None) -> str:
        """The language somebody asked for, if this clinic uses it. Else English."""
        return want if want in self.langs else "en"

    def names(self, names: dict | None) -> dict:
        """Names in other letters, only for the languages this clinic uses."""
        return {k: v for k, v in (names or {}).items() if v and k in self.langs}

    @field_validator("sessions")
    @classmethod
    def no_overlap(cls, v):
        check_sessions(v)
        return v

    @field_validator("texts")
    @classmethod
    def placeholders(cls, v):
        from .messages import allowed
        for key, langs in v.items():
            for lang, text in langs.items():
                bad = set(re.findall(r"\{(\w*)\}", text)) - allowed(key)
                if bad:
                    raise ValueError(f"{key} ({lang}): unknown word in brackets: {', '.join(sorted(bad))}")
        return v


def check_sessions(sessions: list[Session]) -> None:
    ids = [s.id for s in sessions]
    if len(ids) != len(set(ids)):
        raise ValueError("Two sessions have the same id")
    for day in range(7):
        today = sorted((s for s in sessions if day in s.days), key=lambda s: minutes(s.start))
        for a, b in zip(today, today[1:]):
            if minutes(b.start) < minutes(a.end):
                raise ValueError(f"{a.name} and {b.name} overlap on the same day")


class DoctorSettings(Base):
    """What one doctor has different from the clinic. Empty means: same as the clinic."""
    sessions: list[Session] | None = None
    minutes_per_patient: Annotated[int, Field(ge=1, le=120)] | None = None
    most: Annotated[int, Field(ge=1, le=500)] | None = None
    fee: Annotated[int, Field(ge=0, le=100000)] = 0
    follow_up_fee: Annotated[int, Field(ge=0, le=100000)] | None = None
    free_days: Annotated[int, Field(ge=0, le=365)] = 0
    slip: SlipDesign | None = None
    lock_minutes: Annotated[int, Field(ge=1, le=120)] | None = None
    text_size: Annotated[int, Field(ge=0, le=2)] = 0
    lang: Lang = "en"
    clicker: bool = True

    @field_validator("sessions")
    @classmethod
    def no_overlap(cls, v):
        if v is not None:
            check_sessions(v)
        return v


class StaffSettings(Base):
    text_size: Annotated[int, Field(ge=0, le=2)] = 0
    lang: Lang = "en"


def sessions_on(day: Date, clinic: ClinicSettings, doctor: DoctorSettings | None = None) -> list[Session]:
    """The sittings on one date, after holidays, one day changes and the doctor's own timings."""
    for c in clinic.changes:
        if c.date == day:
            if c.closed:
                return []
            if c.sessions:
                return sorted(c.sessions, key=lambda s: minutes(s.start))
    base = doctor.sessions if doctor and doctor.sessions is not None else clinic.sessions
    return sorted((s for s in base if day.weekday() in s.days), key=lambda s: minutes(s.start))
