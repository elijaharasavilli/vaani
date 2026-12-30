"""Server settings. Nothing about a clinic lives here: that is in each clinic's own Settings."""
from __future__ import annotations

import os
import secrets
from pathlib import Path


def env(name: str, default: str = "") -> str:
    """APP_... is the name of a server setting. VAANI_... is the old one, it still works."""
    return os.environ.get(f"APP_{name}", os.environ.get(f"VAANI_{name}", default))


ROOT = Path(__file__).resolve().parent.parent
DATA = Path(env("DATA") or ROOT / "data")
DATA.mkdir(parents=True, exist_ok=True)
FILES = DATA / "files"
FILES.mkdir(exist_ok=True)

DB_FILE = next((DATA / x for x in ("clinic.db", "vaani.db") if (DATA / x).exists()), DATA / "clinic.db")      # vaani.db: from before 1.3
DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{DB_FILE}")
PUBLIC_URL = env("PUBLIC_URL", "http://localhost:8000").rstrip("/")
_second = env("BACKUP_DIR").strip()
BACKUP_DIR = Path(_second) if _second else None       # another drive or a synced folder
# "test" writes every message to the outbox and sends nothing.
MESSAGE_MODE = env("MESSAGE_MODE", "test")
# The demo shows codes on the screen, because no real message goes out. Never switch it on for a real clinic.
DEMO = env("DEMO") == "1"
CALL_SECRET = env("CALL_SECRET")       # signs what the bridge of the phone company sends to /hook/call. Empty: the door is shut
WA_TOKEN = env("WA_TOKEN")             # WhatsApp Cloud API, only used when MESSAGE_MODE is "live"
WA_SECRET = env("WA_SECRET")
WA_VERIFY = env("WA_VERIFY")
WA_URL = env("WA_URL", "https://graph.facebook.com/v23.0")
SECURE_COOKIES = PUBLIC_URL.startswith("https://")
MAX_UPLOAD_MB = 12


def secret_key() -> bytes:
    """One random key per installation, kept next to the database."""
    if env("SECRET"):
        return env("SECRET").encode()
    path = DATA / "secret.key"
    if not path.exists():
        path.write_text(secrets.token_hex(32))
        try:
            path.chmod(0o600)
        except OSError:
            pass
    return path.read_text().strip().encode()
