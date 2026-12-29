"""Backups, locked with the key of this installation.

    python -m vaani.backup now                 makes one now
    python -m vaani.backup key                 shows the key. Keep it on paper or a USB stick, away from the computer
    python -m vaani.backup restore FOLDER      puts a backup back into an empty data folder
"""
from __future__ import annotations

import logging
import sys
from datetime import datetime
from pathlib import Path

from sqlalchemy import select

from . import config, db, upgrade, vault
from .models import Meta

log = logging.getLogger("vaani.backup")
KEEP = 14


def note(**values: str) -> None:
    with db.work() as s:
        for k, v in values.items():
            m = s.get(Meta, k)
            if m:
                m.value = v
            else:
                s.add(Meta(key=k, value=v))


def state(s) -> dict:
    got = {m.key: m.value for m in s.scalars(select(Meta).where(Meta.key.in_(("backup", "backup_second", "backup_problem"))))}
    return {"last": got.get("backup"), "second": got.get("backup_second"), "problem": got.get("backup_problem") or None,
            "second_set": config.BACKUP_DIR is not None, "sqlite": db.engine.dialect.name == "sqlite"}


def _write(path: Path, data: bytes) -> None:
    """Never leaves half a file behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def make(again: bool = False) -> bool:
    """The database once a day, and every new photo, to the second place too when one is set."""
    today = f"vaani-{datetime.now():%Y-%m-%d}.vbk"
    own = config.DATA / "backups" / today
    second = config.BACKUP_DIR
    did = False
    if db.engine.dialect.name == "sqlite" and (again or not own.exists()):
        _write(own, vault.seal(upgrade._whole(db.engine)))
        for old in sorted(own.parent.glob("vaani-*.vbk"))[:-KEEP]:
            old.unlink()
        note(backup=f"{datetime.now():%Y-%m-%d %H:%M}")
        did = True
    if second is None:
        return did
    try:
        if own.exists() and (did or not (second / today).exists()):
            _write(second / today, own.read_bytes())
            for old in sorted(second.glob("vaani-*.vbk"))[:-KEEP]:
                old.unlink()
            did = True
        if did or db.engine.dialect.name != "sqlite":
            for path in config.FILES.rglob("*.jpg"):
                to = second / "files" / path.relative_to(config.FILES)
                if not to.exists() or to.stat().st_mtime < path.stat().st_mtime:
                    _write(to, path.read_bytes())
            note(backup_second=f"{datetime.now():%Y-%m-%d %H:%M}", backup_problem="")
    except OSError as e:                # the USB drive is out, or the disk is full
        log.warning("the second backup did not work: %s", e)
        note(backup_problem="The second backup place cannot be used now")
    return did


def restore(folder: Path) -> str:
    files = sorted(folder.glob("vaani-*.vbk"))
    if not files:
        raise SystemExit("There is no backup in this folder.")
    target = config.DATA / "vaani.db"
    if target.exists():
        raise SystemExit(f"{config.DATA} already has data. Use an empty folder, so nothing is lost.")
    try:
        data = vault.unseal(files[-1].read_bytes())
    except vault.WrongKey:
        raise SystemExit("This key does not open the backup. Put the old key into VAANI_SECRET or data/secret.key first.") from None
    n = 0
    for path in (folder / "files").rglob("*.jpg"):
        _write(config.FILES / path.relative_to(folder / "files"), path.read_bytes())
        n += 1
    _write(target, data)
    return f"Restored {files[-1].name} with {n} photos."


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "now":
        db.setup()
        make(again=True)
        with db.work() as s:
            print("Done.", state(s))
    elif what == "key":
        print(config.secret_key().decode())
    elif what == "restore" and len(sys.argv) == 3:
        print(restore(Path(sys.argv[2])))
    else:
        print(__doc__)
