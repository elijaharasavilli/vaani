"""Photos and backups are locked with AES-256-GCM. Without the key of this installation they are only noise."""
from __future__ import annotations

import base64
import hashlib
import os
from functools import lru_cache

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM, AESSIV

from . import config

MARK = b"VAANI1"                         # part of every locked file since 1.1. If this changes, old files cannot be opened


class WrongKey(Exception):
    pass


@lru_cache(maxsize=4)
def _box(secret: bytes) -> AESGCM:
    return AESGCM(hashlib.sha256(b"vaani files\0" + secret).digest())


@lru_cache(maxsize=4)
def _words(secret: bytes) -> AESSIV:
    return AESSIV(hashlib.sha512(b"clinturn words\0" + secret).digest())


WORD = "~1"                              # in front of every locked word in the database


def lock_word(text: str) -> str:
    """The same word always gives the same locked word, so a phone number can still be looked up."""
    return WORD + base64.urlsafe_b64encode(_words(config.secret_key()).encrypt(text.encode(), None)).decode() if text else text


def open_word(text: str) -> str:
    if not text.startswith(WORD):
        return text                     # from before 1.6
    try:
        return _words(config.secret_key()).decrypt(base64.urlsafe_b64decode(text[len(WORD):]), None).decode()
    except (InvalidTag, ValueError):
        return text                     # somebody really typed ~1


def seal(data: bytes, secret: bytes | None = None) -> bytes:
    nonce = os.urandom(12)
    return MARK + nonce + _box(secret or config.secret_key()).encrypt(nonce, data, MARK)


def sealed(data: bytes) -> bool:
    return data.startswith(MARK)


def unseal(data: bytes, secret: bytes | None = None) -> bytes:
    if not sealed(data):
        return data                     # a photo of version 1.0, before it is locked by the upgrade
    n = len(MARK)
    try:
        return _box(secret or config.secret_key()).decrypt(data[n:n + 12], data[n + 12:], MARK)
    except InvalidTag as e:
        raise WrongKey("This key does not open these files") from e
