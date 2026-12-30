"""Photos and backups are locked with AES-256-GCM. Without the key of this installation they are only noise."""
from __future__ import annotations

import hashlib
import os
from functools import lru_cache

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import config

MARK = b"VAANI1"                         # part of every locked file since 1.1. If this changes, old files cannot be opened


class WrongKey(Exception):
    pass


@lru_cache(maxsize=4)
def _box(secret: bytes) -> AESGCM:
    return AESGCM(hashlib.sha256(b"vaani files\0" + secret).digest())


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
