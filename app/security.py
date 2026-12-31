"""Passwords, PINs and devices. Raw secrets are never stored."""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import struct
import threading
import time
from datetime import datetime, timedelta

N, R, P = 2 ** 14, 8, 1
BUSY = threading.BoundedSemaphore(4)     # checking a password is slow on purpose, so only a few at the same time


def hide(secret: str) -> str:
    salt = secrets.token_bytes(16)
    raw = hashlib.scrypt(secret.encode(), salt=salt, n=N, r=R, p=P, dklen=32)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(raw).decode()


NOBODY = hide(secrets.token_hex(16))


def matches(secret: str, stored: str | None) -> bool:
    """Takes the same time for a wrong name and a wrong password."""
    _, salt, raw = (stored or NOBODY).split("$")
    with BUSY:
        test = hashlib.scrypt(secret.encode(), salt=base64.b64decode(salt), n=N, r=R, p=P, dklen=32)
    return hmac.compare_digest(test, base64.b64decode(raw)) and stored is not None


# ---------------------------------------------------------------- the second code, from an authenticator app (RFC 6238)
def second_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def second_code(secret: str, step: int) -> str:
    mac = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    at = mac[-1] & 15
    return f"{(struct.unpack('>I', mac[at:at + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def second_ok(secret: str, given: str, last: int = 0) -> int | None:
    """The step of a right code, so the same code cannot be used twice. The phone's clock may be half a minute wrong."""
    given, now = re.sub(r"\D", "", given), int(time.time()) // 30
    for step in (now, now - 1, now + 1):
        if step > last and hmac.compare_digest(second_code(secret, step), given):
            return step
    return None


def new_key() -> tuple[str, str]:
    key = secrets.token_urlsafe(32)
    return key, key_hash(key)


def key_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def code() -> str:
    """The QR holds only this. No name, no age, no web address."""
    return "V" + "".join(secrets.choice("23456789ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(12))


def pin_problem(pin: str) -> str | None:
    if not re.fullmatch(r"\d{4,6}", pin):
        return "The PIN must be 4 to 6 numbers"
    if len(set(pin)) == 1 or pin in "0123456789" or pin in "9876543210":
        return "This PIN is too easy to guess. Choose another one"
    return None


def after_wrong(fails: int, now: datetime, free: int) -> datetime | None:
    """After `free` wrong tries, wait. The wait doubles each time, up to one hour."""
    if fails < free:
        return None
    return now + timedelta(minutes=min(60, 2 ** (fails - free)))
