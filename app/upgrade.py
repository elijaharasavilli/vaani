"""Brings the database of an older version up to date, by itself, when the app starts.

New tables and new columns are added by comparing the database with models.py. Everything else is a step
in STEPS. A copy of the database is kept before anything changes. Nothing is ever removed here.
"""
from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import Engine, inspect, select, text
from sqlalchemy.schema import CreateColumn

from . import config, vault
from .models import Base, Clinic, Locked, LockedJson, Patient

log = logging.getLogger("app.upgrade")


def lock_old_files(_) -> None:
    """1.1: the photos and database copies of version 1.0 were not locked yet."""
    for path in [*config.FILES.rglob("*.jpg")]:
        raw = path.read_bytes()
        if not vault.sealed(raw):
            new = path.with_suffix(".new")
            new.write_bytes(vault.seal(raw))
            new.replace(path)
    for path in (config.DATA / "backups").glob("vaani-*.db"):
        path.with_suffix(".vbk").write_bytes(vault.seal(path.read_bytes()))
        path.unlink()


def lock_words(con) -> None:
    """1.6: names, phones and words of patients are locked in the database."""
    for t in Base.metadata.sorted_tables:
        cols = [c.name for c in t.columns if isinstance(c.type, (Locked, LockedJson))]
        if not cols or not inspect(con).has_table(t.name):
            continue
        if con.dialect.name == "postgresql":
            for c in cols:
                con.execute(text(f"ALTER TABLE {t.name} ALTER COLUMN {c} TYPE TEXT USING {c}::text"))
        keys = [k.name for k in t.primary_key]
        for row in con.execute(text(f"SELECT {', '.join(dict.fromkeys([*keys, *cols]))} FROM {t.name}")).mappings().all():
            new = {c: vault.lock_word(row[c]) for c in cols if row[c] and not row[c].startswith(vault.WORD)}
            if new:
                con.execute(text(f"UPDATE {t.name} SET {', '.join(f'{c} = :new_{c}' for c in new)} WHERE {' AND '.join(f'{k} = :key_{k}' for k in keys)}"),
                            {f"new_{c}": v for c, v in new.items()} | {f"key_{k}": row[k] for k in keys})


def patient_numbers(con) -> None:
    """1.7: every patient gets a number, and the reminder goes three days before the next visit."""
    c, p = Clinic.__table__, Patient.__table__
    for cid, settings in con.execute(select(c.c.id, c.c.settings)).all():
        last = 1000
        for pid, consent in con.execute(select(p.c.id, p.c.consent).where(p.c.clinic_id == cid).order_by(p.c.id)).all():
            if consent != "del":
                last += 1
                con.execute(p.update().where(p.c.id == pid).values(number=last))
        visit = (settings or {}).get("visit") or {}
        if visit.get("reminder_days") == 2 and "boxes" not in visit:        # was only our own start value
            settings = settings | {"visit": visit | {"reminder_days": 3}}
        con.execute(c.update().where(c.c.id == cid).values(patients=last, settings=settings))
    con.execute(text("CREATE INDEX IF NOT EXISTS patients_number ON patients (clinic_id, number)"))


STEPS = {2: lock_old_files, 3: lock_words, 4: patient_numbers}             # the number is the version of the data after the step
LATEST = max(STEPS)


def _default(column) -> str:
    """Old rows need a value in a new column that may not be empty."""
    if column.nullable:
        return ""
    value = column.default.arg if column.default is not None and not callable(column.default.arg) else None
    if value is None:
        raise RuntimeError(f"The new column {column.table.name}.{column.name} needs a simple default, or must allow empty")
    return f" DEFAULT {str(value).lower() if isinstance(value, bool) else repr(value) if isinstance(value, str) else value}"


def run(engine: Engine) -> None:
    there = inspect(engine)
    old = there.has_table("clinics")
    missing = [(t, c) for t in Base.metadata.sorted_tables if there.has_table(t.name)
               for c in t.columns if c.name not in {x["name"] for x in there.get_columns(t.name)}]
    with engine.connect() as con:
        now = int(con.execute(text("SELECT value FROM meta WHERE key = 'data'")).scalar() or 1) if there.has_table("meta") else 1
    if old and now > LATEST:
        raise SystemExit("This data was used by a newer version. Please install the newest version.")
    if old and (missing or now < LATEST) and engine.dialect.name == "sqlite" and engine.url.database:
        copy = config.DATA / f"before-upgrade-{datetime.now():%Y-%m-%d-%H%M%S}.vbk"
        with engine.begin() as con:     # holds the write lock, so the copy is whole
            con.execute(text("SELECT 1"))
            copy.write_bytes(vault.seal(_whole(engine)))
        log.warning("updating the database, a copy is in %s", copy.name)
    Base.metadata.create_all(engine)
    with engine.begin() as con:
        for t, c in missing:
            sql = str(CreateColumn(c).compile(engine)).replace(" NOT NULL", "")
            con.execute(text(f"ALTER TABLE {t.name} ADD COLUMN {sql}{_default(c)}"))
        for number in sorted(n for n in STEPS if n > now) if old else ():
            STEPS[number](con)
        con.execute(text("DELETE FROM meta WHERE key = 'data'"))
        con.execute(text("INSERT INTO meta (key, value) VALUES ('data', :v)"), {"v": str(LATEST)})
    if old and now < 3 and engine.dialect.name == "sqlite" and engine.url.database:
        import sqlite3
        lite = sqlite3.connect(engine.url.database, isolation_level=None)      # the old readable words also leave the empty space of the file
        lite.execute("VACUUM")
        lite.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        lite.close()


def _whole(engine: Engine) -> bytes:
    """The database as one file, including what is still in SQLite's side file."""
    import sqlite3
    tmp = config.DATA / "copy.tmp"
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(engine.url.database)
    try:
        con.execute("VACUUM INTO ?", (str(tmp),))
    finally:
        con.close()
    try:
        return tmp.read_bytes()
    finally:
        tmp.unlink(missing_ok=True)


def check_key(engine: Engine) -> None:
    """Stops at once when the key does not belong to this data, before anything is locked with a wrong one."""
    if not inspect(engine).has_table("meta"):
        return
    with engine.begin() as con:
        kept = con.execute(text("SELECT value FROM meta WHERE key = 'key_check'")).scalar()
        if kept is None:
            con.execute(text("INSERT INTO meta (key, value) VALUES ('key_check', :v)"), {"v": vault.seal(b"vaani").hex()})
            return
    try:
        vault.unseal(bytes.fromhex(kept))
    except vault.WrongKey:
        raise SystemExit("The key (data/secret.key or APP_SECRET) does not belong to this data. Put the right key back, "
                         "otherwise the photos cannot be opened.") from None


__all__ = ["run", "check_key", "LATEST"]
