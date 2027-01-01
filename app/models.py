"""Tables. Every row that belongs to a clinic carries clinic_id, and every query must use it."""
from __future__ import annotations

import json
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    event,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, validates
from sqlalchemy.types import TypeDecorator

from . import vault
from .security import code as new_code


class Base(DeclarativeBase):
    pass


class Locked(TypeDecorator):
    """A patient's name, phone or words. Locked in the database file, readable in the app.
    "=" works in a query. Searching for a part of it does not: read the rows and compare in Python."""
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else vault.lock_word(value)

    def process_result_value(self, value, dialect):
        return None if value is None else vault.open_word(value)


class LockedJson(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else vault.lock_word(json.dumps(value, ensure_ascii=False))

    def process_result_value(self, value, dialect):
        return None if value is None else json.loads(vault.open_word(value))


class Clinic(Base):
    __tablename__ = "clinics"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(40), unique=True)
    code: Mapped[str] = mapped_column(String(24), unique=True, default=new_code)   # in the poster's QR
    password: Mapped[str] = mapped_column(String(200))
    name: Mapped[str] = mapped_column(String(80))
    names: Mapped[dict] = mapped_column(JSON, default=dict)      # {"ta": .., "te": ..}
    area: Mapped[str] = mapped_column(String(80), default="")
    phone: Mapped[str] = mapped_column(String(20), default="")
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    plan: Mapped[dict] = mapped_column(JSON, default=dict)       # the price is read only by the All clinics page, the kind of plan by calls.py
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    fails: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime)
    created: Mapped[datetime] = mapped_column(DateTime)
    logo: Mapped[str] = mapped_column(String(16), default="")    # changes with every new logo, empty when there is none
    kind: Mapped[str] = mapped_column(String(8), default="")     # empty: a real clinic. demo, practice: invented patients only, no message ever leaves
    parent: Mapped[int | None] = mapped_column(Integer)          # practice: the real clinic it copies
    ends: Mapped[datetime | None] = mapped_column(DateTime)      # demo and practice are deleted after this
    main_id: Mapped[int | None] = mapped_column(Integer, index=True)      # a branch: its main clinic. See branches.py
    patients: Mapped[int] = mapped_column(Integer, default=1000)  # the last patient number that was given


class Person(Base):
    __tablename__ = "people"
    id: Mapped[int] = mapped_column(primary_key=True)
    clinic_id: Mapped[int] = mapped_column(ForeignKey("clinics.id"), index=True)
    role: Mapped[str] = mapped_column(String(10))                # doctor, desk, owner
    name: Mapped[str] = mapped_column(String(80))
    names: Mapped[dict] = mapped_column(JSON, default=dict)
    treats: Mapped[str] = mapped_column(String(60), default="")
    degree: Mapped[str] = mapped_column(String(80), default="")
    reg_no: Mapped[str] = mapped_column(String(40), default="")
    room: Mapped[str] = mapped_column(String(20), default="")
    letter: Mapped[str] = mapped_column(String(2), default="")
    phone: Mapped[str] = mapped_column(Locked, default="")
    pin: Mapped[str | None] = mapped_column(String(200))
    start: Mapped[str | None] = mapped_column(String(200))       # one time code, used to choose the first PIN
    same_id: Mapped[int | None] = mapped_column(Integer, index=True)      # the same doctor in two branches: both rows hold the first one's id
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    fails: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime)


class Device(Base):
    """A laptop, tablet or phone where the clinic is signed in. The cookie holds a random key, we keep its hash."""
    __tablename__ = "devices"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True)
    clinic_id: Mapped[int] = mapped_column(ForeignKey("clinics.id"), index=True)
    person_id: Mapped[int | None] = mapped_column(ForeignKey("people.id"))
    name: Mapped[str] = mapped_column(String(80), default="")
    seen: Mapped[datetime] = mapped_column(DateTime)
    keep: Mapped[bool] = mapped_column(Boolean, default=True)
    only: Mapped[str] = mapped_column(String(4), default="")     # "tv": joined with a code, may only show the waiting room
    at_id: Mapped[int | None] = mapped_column(Integer)           # the owner or a doctor looks at another branch. Locking brings it home


class Patient(Base):
    __tablename__ = "patients"
    id: Mapped[int] = mapped_column(primary_key=True)
    clinic_id: Mapped[int] = mapped_column(ForeignKey("clinics.id"))
    phone: Mapped[str] = mapped_column(Locked, default="")
    name: Mapped[str] = mapped_column(Locked)
    age: Mapped[int | None] = mapped_column(Integer)
    sex: Mapped[str] = mapped_column(String(1), default="")
    lang: Mapped[str] = mapped_column(String(2), default="ta")
    allergy: Mapped[str] = mapped_column(Locked, default="")
    old_done: Mapped[bool] = mapped_column(Boolean, default=False)
    consent: Mapped[str] = mapped_column(String(3), default="")  # yes, no, or empty when nobody asked yet
    consent_at: Mapped[datetime | None] = mapped_column(DateTime)
    created: Mapped[datetime] = mapped_column(DateTime)
    number: Mapped[int | None] = mapped_column(Integer)          # printed on the slip as P-1042, own numbers in every clinic
    area: Mapped[str] = mapped_column(Locked, default="")        # the area or the father's name, to tell two people with one name apart
    no_wa: Mapped[bool] = mapped_column(Boolean, default=False)  # this phone has no WhatsApp: nothing is sent, somebody calls
    aged: Mapped[date | None] = mapped_column(Date)              # the age was right on this day. It grows by itself every year
    joined_id: Mapped[int | None] = mapped_column(Integer)       # this record was joined into that one, and is not shown any more
    __table_args__ = (Index("patients_phone", "clinic_id", "phone"), Index("patients_number", "clinic_id", "number"))

    @validates("age")
    def _new_age(self, _, value):
        if value != self.age:
            self.aged = None            # the daily work writes the day
        return value


@event.listens_for(Patient, "before_insert")
def _give_number(_, con, p: Patient) -> None:
    """The next free number of this clinic. The one sentence in the database makes two laptops safe."""
    if p.number is None and p.consent != "del":
        t = Clinic.__table__
        p.number = con.execute(t.update().where(t.c.id == p.clinic_id).values(patients=t.c.patients + 1).returning(t.c.patients)).scalar_one()


class Join(Base):
    """Two records of one person were made one by a doctor. Holds what is needed to take it back."""
    __tablename__ = "joins"
    id: Mapped[int] = mapped_column(primary_key=True)
    clinic_id: Mapped[int] = mapped_column(ForeignKey("clinics.id"), index=True)
    keep_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    gone_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    person_id: Mapped[int] = mapped_column(ForeignKey("people.id"))
    moved: Mapped[dict] = mapped_column(LockedJson, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime)


class Counter(Base):
    """The last token given for one doctor, one day and one session."""
    __tablename__ = "counters"
    doctor_id: Mapped[int] = mapped_column(ForeignKey("people.id"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    session: Mapped[str] = mapped_column(String(12), primary_key=True)
    last: Mapped[int] = mapped_column(Integer, default=0)
    late_minutes: Mapped[int] = mapped_column(Integer, default=0)
    came_at: Mapped[datetime | None] = mapped_column(DateTime)   # the doctor is in the clinic since
    back_at: Mapped[datetime | None] = mapped_column(DateTime)   # on a break until
    again: Mapped[int] = mapped_column(Integer, default=0)       # goes up by one with each "Call again"


class Visit(Base):
    """One token of one patient, from booking until going home."""
    __tablename__ = "visits"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(24), unique=True)   # random, printed as the QR
    clinic_id: Mapped[int] = mapped_column(ForeignKey("clinics.id"))
    doctor_id: Mapped[int] = mapped_column(ForeignKey("people.id"))
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    day: Mapped[date] = mapped_column(Date)
    session: Mapped[str] = mapped_column(String(12))
    number: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(10))              # whatsapp, call, online, walkin
    state: Mapped[str] = mapped_column(String(10), default="booked")
    # booked, waiting, inside, test, counter, done, cancelled, missed
    lane: Mapped[str] = mapped_column(String(8), default="ontime")
    urgent: Mapped[bool] = mapped_column(Boolean, default=False)
    calls: Mapped[int] = mapped_column(Integer, default=0)       # how often this patient went in
    soon_at: Mapped[int | None] = mapped_column(Integer)         # may not wait long: goes in after so many calls of this session, or earlier if it is the turn
    due: Mapped[int] = mapped_column(Integer, default=0)         # a late patient goes in after so many calls of this session
    misses: Mapped[int] = mapped_column(Integer, default=0)      # called, but was not there
    reason: Mapped[str] = mapped_column(Locked, default="")
    marks: Mapped[list] = mapped_column(LockedJson, default=list)
    booked_at: Mapped[datetime] = mapped_column(DateTime)
    come_at: Mapped[datetime] = mapped_column(DateTime)
    arrived_at: Mapped[datetime | None] = mapped_column(DateTime)
    called_at: Mapped[datetime | None] = mapped_column(DateTime)
    out_at: Mapped[datetime | None] = mapped_column(DateTime)
    done_at: Mapped[datetime | None] = mapped_column(DateTime)
    filled: Mapped[bool] = mapped_column(Boolean, default=False)      # took a place that somebody cancelled
    form_done: Mapped[bool] = mapped_column(Boolean, default=False)
    told_come: Mapped[bool] = mapped_column(Boolean, default=False)
    fee: Mapped[int | None] = mapped_column(Integer)
    paid_by: Mapped[str] = mapped_column(String(6), default="")
    next_visit: Mapped[date | None] = mapped_column(Date)
    reminded: Mapped[bool] = mapped_column(Boolean, default=False)
    answer: Mapped[str] = mapped_column(String(8), default="")   # to the reminder: asked, asked2, call, called, booked, no, date
    read: Mapped[dict | None] = mapped_column(LockedJson)        # what the next visit boxes on the photo say, until the visit is finished
    tablets: Mapped[str] = mapped_column(String(8), default="")  # given, left, none
    patient: Mapped[Patient] = relationship(lazy="joined")
    __table_args__ = (UniqueConstraint("doctor_id", "day", "session", "number"),
                      Index("visits_day", "clinic_id", "day"))


class Slip(Base):
    """A photo: today's slip, an old paper or a report. Only the doctor it belongs to sees old ones."""
    __tablename__ = "slips"
    id: Mapped[int] = mapped_column(primary_key=True)
    clinic_id: Mapped[int] = mapped_column(ForeignKey("clinics.id"))
    doctor_id: Mapped[int] = mapped_column(ForeignKey("people.id"))
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    visit_id: Mapped[int | None] = mapped_column(ForeignKey("visits.id"))
    kind: Mapped[str] = mapped_column(String(8), default="slip")
    day: Mapped[date] = mapped_column(Date)
    page: Mapped[int] = mapped_column(Integer, default=1)
    file: Mapped[str] = mapped_column(String(80))
    from_patient: Mapped[bool] = mapped_column(Boolean, default=False)
    star: Mapped[bool] = mapped_column(Boolean, default=False)
    added: Mapped[datetime] = mapped_column(DateTime)
    __table_args__ = (Index("slips_patient", "patient_id", "doctor_id"),)


class Leave(Base):
    __tablename__ = "leaves"
    doctor_id: Mapped[int] = mapped_column(ForeignKey("people.id"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    clinic_id: Mapped[int] = mapped_column(ForeignKey("clinics.id"), index=True)
    patient_id: Mapped[int | None] = mapped_column(ForeignKey("patients.id"))
    visit_id: Mapped[int | None] = mapped_column(ForeignKey("visits.id"))
    phone: Mapped[str] = mapped_column(Locked)
    kind: Mapped[str] = mapped_column(String(12))
    text: Mapped[str] = mapped_column(Locked)
    media: Mapped[str] = mapped_column(String(120), default="")
    state: Mapped[str] = mapped_column(String(8), default="waiting")   # test, waiting, sent, failed
    at: Mapped[datetime] = mapped_column(DateTime)


class Call(Base):
    """One phone call from a patient. What was said is not here, and the voice is never stored."""
    __tablename__ = "calls"
    id: Mapped[int] = mapped_column(primary_key=True)
    clinic_id: Mapped[int] = mapped_column(ForeignKey("clinics.id"), index=True)
    ref: Mapped[str] = mapped_column(String(80))                 # the phone company's number of this call
    phone: Mapped[str] = mapped_column(Locked, default="")
    way: Mapped[str] = mapped_column(String(8))                  # missed, or talk: the assistant answered
    state: Mapped[str] = mapped_column(String(10), default="open")     # open, token, wait, link, has, again, person, urgent, landline, hidden, none
    visit_id: Mapped[int | None] = mapped_column(ForeignKey("visits.id"))
    name: Mapped[str] = mapped_column(Locked, default="")
    check: Mapped[bool] = mapped_column(Boolean, default=False)  # the name or age was not understood well
    sent: Mapped[bool] = mapped_column(Boolean, default=False)   # a WhatsApp message went out for it
    done: Mapped[bool] = mapped_column(Boolean, default=False)   # the counter called back or looked at the name
    seconds: Mapped[int] = mapped_column(Integer, default=0)
    at: Mapped[datetime] = mapped_column(DateTime)
    __table_args__ = (UniqueConstraint("clinic_id", "ref"),)


class Bill(Base):
    """What a clinic pays for the service. Only the All clinics page sees it."""
    __tablename__ = "bills"
    id: Mapped[int] = mapped_column(primary_key=True)
    clinic_id: Mapped[int] = mapped_column(ForeignKey("clinics.id"), index=True)
    number: Mapped[int] = mapped_column(Integer, unique=True)
    month: Mapped[str] = mapped_column(String(7))                # the first month it covers, 2027-01
    months: Mapped[int] = mapped_column(Integer, default=1)
    lines: Mapped[list] = mapped_column(JSON, default=list)      # [words, amount]
    total: Mapped[int] = mapped_column(Integer)
    made: Mapped[date] = mapped_column(Date)
    paid_on: Mapped[date | None] = mapped_column(Date)


class Feedback(Base):
    """What a patient says after the visit. Only the clinic owner reads it."""
    __tablename__ = "feedback"
    id: Mapped[int] = mapped_column(primary_key=True)
    clinic_id: Mapped[int] = mapped_column(ForeignKey("clinics.id"), index=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("people.id"))
    visit_id: Mapped[int] = mapped_column(ForeignKey("visits.id"), unique=True)
    stars: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Locked, default="")
    call: Mapped[bool] = mapped_column(Boolean, default=False)   # the patient allows a call, only then the owner sees the name
    seen: Mapped[bool] = mapped_column(Boolean, default=False)
    at: Mapped[datetime] = mapped_column(DateTime)


class Log(Base):
    """Who did or opened what. Never the patient's illness."""
    __tablename__ = "logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    clinic_id: Mapped[int] = mapped_column(ForeignKey("clinics.id"), index=True)
    person_id: Mapped[int | None] = mapped_column(Integer)
    about_id: Mapped[int | None] = mapped_column(Integer)        # the person whose PIN or page it was
    device: Mapped[str] = mapped_column(String(80), default="")
    what: Mapped[str] = mapped_column(String(30))
    note: Mapped[str] = mapped_column(String(160), default="")
    at: Mapped[datetime] = mapped_column(DateTime)


class Waiting(Base):
    """People who want a token when every token is booked. When somebody cancels, the first one gets the place."""
    __tablename__ = "waiting"
    id: Mapped[int] = mapped_column(primary_key=True)
    clinic_id: Mapped[int] = mapped_column(ForeignKey("clinics.id"))
    doctor_id: Mapped[int] = mapped_column(ForeignKey("people.id"))
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    day: Mapped[date] = mapped_column(Date)
    session: Mapped[str] = mapped_column(String(12))
    source: Mapped[str] = mapped_column(String(10))
    at: Mapped[datetime] = mapped_column(DateTime)
    given: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (Index("waiting_line", "doctor_id", "day", "session"),)


class Chat(Base):
    """Where one phone number is in its conversation."""
    __tablename__ = "chats"
    clinic_id: Mapped[int] = mapped_column(ForeignKey("clinics.id"), primary_key=True)
    phone: Mapped[str] = mapped_column(Locked, primary_key=True)
    via: Mapped[str] = mapped_column(String(10), primary_key=True)      # whatsapp or call
    lang: Mapped[str] = mapped_column(String(2), default="")
    step: Mapped[str] = mapped_column(String(12), default="")
    data: Mapped[dict] = mapped_column(LockedJson, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime)


class Code(Base):
    """A short code sent to a phone, to be sure the phone belongs to the person."""
    __tablename__ = "codes"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    kind: Mapped[str] = mapped_column(String(8))                 # book, doctor
    phone: Mapped[str] = mapped_column(Locked, index=True)
    hidden: Mapped[str] = mapped_column(String(200))
    data: Mapped[dict] = mapped_column(LockedJson, default=dict)
    tries: Mapped[int] = mapped_column(Integer, default=0)
    ends: Mapped[datetime] = mapped_column(DateTime)


class Admin(Base):
    """The login of the All clinics page, for the person who runs the service. Made from the command line only."""
    __tablename__ = "admins"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(40), unique=True)
    password: Mapped[str] = mapped_column(String(200))
    fails: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime)
    key: Mapped[str | None] = mapped_column(String(64))          # the browser that is signed in now
    key_ends: Mapped[datetime | None] = mapped_column(DateTime)
    second: Mapped[str] = mapped_column(Locked, default="")      # the secret of the authenticator app. Empty: no second code
    second_new: Mapped[str] = mapped_column(Locked, default="")  # shown as a QR, not confirmed yet
    second_step: Mapped[int] = mapped_column(Integer, default=0)     # the last code that was used, so it works only once


class Meta(Base):
    """Small facts about this installation, for example the version of the data."""
    __tablename__ = "meta"
    key: Mapped[str] = mapped_column(String(20), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


class Camera(Base):
    """A staff phone that a laptop allowed to add today's photos."""
    __tablename__ = "cameras"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True)
    clinic_id: Mapped[int] = mapped_column(ForeignKey("clinics.id"))
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"))
    person_id: Mapped[int] = mapped_column(ForeignKey("people.id"))
    target: Mapped[int | None] = mapped_column(Integer)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    ends: Mapped[datetime] = mapped_column(DateTime)


class PrintJob(Base):
    """A slip that a staff phone wants from the printer of its laptop."""
    __tablename__ = "print_jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    clinic_id: Mapped[int] = mapped_column(ForeignKey("clinics.id"), index=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"))
    visit_id: Mapped[int] = mapped_column(ForeignKey("visits.id"))
    state: Mapped[str] = mapped_column(String(8), default="wait")     # ask: the laptop asks first. wait, printing, done, no
    at: Mapped[datetime] = mapped_column(DateTime)
    done_at: Mapped[datetime | None] = mapped_column(DateTime)


class Forget(Base):
    """A doctor asked to delete one patient. It happens on this day."""
    __tablename__ = "forgets"
    doctor_id: Mapped[int] = mapped_column(ForeignKey("people.id"), primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), primary_key=True)
    on: Mapped[date] = mapped_column(Date)
