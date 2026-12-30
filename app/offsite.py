"""Every night: the locked backup leaves the server, and goes to a private Telegram chat. Also the alarm when something is wrong.

    python -m app.offsite            backup and send
    python -m app.offsite say TEXT   one line to the chat
    python -m app.offsite chat       shows the number of the chat that wrote to the bot last

The files are locked with the key of this installation before they leave. Without the key nobody can open them, Telegram neither.
"""
from __future__ import annotations

import io
import sys
import zipfile
from datetime import datetime

import httpx

from . import backup, brand, config, db
from .models import Meta

URL = config.env("TELEGRAM_URL", "https://api.telegram.org")
TOKEN, CHAT = config.env("TELEGRAM_TOKEN"), config.env("TELEGRAM_CHAT")
PART = 45 * 1024 * 1024                 # a bot can send 50 MB in one file


def call(what: str, **k) -> dict:
    r = httpx.post(f"{URL}/bot{TOKEN}/{what}", timeout=120, **k)
    if r.status_code != 200:            # the address holds the token, so it must not be in the message
        raise RuntimeError(f"Telegram answered {r.status_code}")
    return r.json()


def say(text: str) -> bool:
    if not (TOKEN and CHAT):
        return False
    call("sendMessage", data={"chat_id": CHAT, "text": f"{brand.NAME}: {text}"})
    return True


def send(name: str, data: bytes) -> None:
    parts = [data[i:i + PART] for i in range(0, len(data), PART)]
    for i, p in enumerate(parts, 1):
        call("sendDocument", data={"chat_id": CHAT, "disable_notification": "true"},
             files={"document": (name if len(parts) == 1 else f"{name}.{i:03d}", p, "application/octet-stream")})


def photo_packs(since: float) -> tuple[list[bytes], float, int]:
    """The photos that are new since the last night, in zips that fit. They are locked files already."""
    new = sorted((p for p in backup.pictures(config.FILES) if p.stat().st_mtime > since), key=lambda p: p.stat().st_mtime)
    packs, box, size, last = [], [], 0, since
    for p in [*new, None]:
        n = p.stat().st_size if p else 0
        if box and (p is None or size + n > PART - 1024 * 1024):
            out = io.BytesIO()
            with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
                for x in box:
                    z.write(x, "files/" + x.relative_to(config.FILES).as_posix())
            packs.append(out.getvalue())
            box, size = [], 0
        if p:
            box.append(p)
            size += n
            last = max(last, p.stat().st_mtime)
    return packs, last, len(new)


def night() -> str:
    db.setup()
    if db.engine.dialect.name != "sqlite":
        raise RuntimeError("PostgreSQL has its own backup, this one is for SQLite")
    backup.make(again=True)
    file = backup.ours(config.DATA / "backups")[-1]
    if not (TOKEN and CHAT):
        return f"{file.name} is on this server only. Set up Telegram, so a copy leaves the server."
    with db.work() as s:
        m = s.get(Meta, "offsite_photos")
        since = float(m.value) if m else 0.0
    send(file.name, file.read_bytes())
    packs, last, n = photo_packs(since)
    for i, x in enumerate(packs, 1):
        send(f"clinic-photos-{datetime.now():%Y-%m-%d}-{i}.zip", x)
    if last > since:
        backup.note(offsite_photos=repr(last))
    return f"Backup is safe. {file.stat().st_size / 1e6:.1f} MB, {n} new photos."


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "night"
    if what == "say":
        print("sent" if say(" ".join(sys.argv[2:])) else "Telegram is not set up")
    elif what == "chat":
        got = call("getUpdates").get("result", [])
        ids = [(u.get("message") or u.get("my_chat_member") or {}).get("chat", {}).get("id") for u in got]
        print(next((x for x in reversed(ids) if x), ""))
    else:
        try:
            line = night()
        except Exception as e:
            try:
                say(f"The backup did not work tonight. {type(e).__name__}: {e}"[:300])
            finally:
                raise
        print(line)
        say(line)
