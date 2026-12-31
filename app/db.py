from __future__ import annotations

from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from . import config

engine = None
Maker: sessionmaker[Session] | None = None


def setup(url: str | None = None) -> None:
    global engine, Maker
    url = url or config.DATABASE_URL
    lite = url.startswith("sqlite")
    engine = create_engine(url, connect_args={"timeout": 30, "check_same_thread": False} if lite else {},
                           pool_pre_ping=not lite)
    if lite:
        @event.listens_for(engine, "connect")
        def on_connect(con, _):
            con.isolation_level = None          # we start transactions ourselves, see below
            for p in ("journal_mode=WAL", "foreign_keys=ON", "synchronous=NORMAL"):
                con.execute(f"PRAGMA {p}")

        @event.listens_for(engine, "begin")
        def on_begin(con):
            # Take the write lock first, so two bookings can never read the same last token.
            con.exec_driver_sql("BEGIN IMMEDIATE")
    from . import upgrade
    upgrade.check_key(engine)            # first: nothing may be locked with a wrong key
    upgrade.run(engine)
    upgrade.check_key(engine)
    Maker = sessionmaker(engine, expire_on_commit=False)


@contextmanager
def work():
    """One piece of work: everything is saved, or nothing is."""
    assert Maker is not None, "call db.setup() first"
    with Maker() as s, s.begin():
        yield s
