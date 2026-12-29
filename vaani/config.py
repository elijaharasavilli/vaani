"""Server settings. Nothing about a clinic lives here: that is in each clinic's own Settings."""
from __future__ import annotations

import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("VAANI_DATA", ROOT / "data"))
DATA.mkdir(parents=True, exist_ok=True)
FILES = DATA / "files"
FILES.mkdir(exist_ok=True)

DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{DATA / 'vaani.db'}")
PUBLIC_URL = os.environ.get("VAANI_PUBLIC_URL", "http://localhost:8000").rstrip("/")
_second = os.environ.get("VAANI_BACKUP_DIR", "").strip()
BACKUP_DIR = Path(_second) if _second else None       # another drive or a synced folder
# "test" writes every message to the outbox and sends nothing.
MESSAGE_MODE = os.environ.get("VAANI_MESSAGE_MODE", "test")
# The demo shows codes on the screen, because no real message goes out. Never switch it on for a real clinic.
DEMO = os.environ.get("VAANI_DEMO", "") == "1"
WA_TOKEN = os.environ.get("VAANI_WA_TOKEN", "")             # WhatsApp Cloud API, only used when MESSAGE_MODE is "live"
WA_SECRET = os.environ.get("VAANI_WA_SECRET", "")
WA_VERIFY = os.environ.get("VAANI_WA_VERIFY", "")
WA_URL = os.environ.get("VAANI_WA_URL", "https://graph.facebook.com/v23.0")
SECURE_COOKIES = PUBLIC_URL.startswith("https://")
MAX_UPLOAD_MB = 12


def secret_key() -> bytes:
    """One random key per installation, kept next to the database."""
    if os.environ.get("VAANI_SECRET"):
        return os.environ["VAANI_SECRET"].encode()
    path = DATA / "secret.key"
    if not path.exists():
        path.write_text(secrets.token_hex(32))
        try:
            path.chmod(0o600)
        except OSError:
            pass
    return path.read_text().strip().encode()
