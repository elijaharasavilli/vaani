"""Small things for the server.

    python -m app.tool password NAME    a new password for the All clinics page
    python -m app.tool empty            says yes when no real clinic is in the database
"""
from __future__ import annotations

import secrets
import sys

from sqlalchemy import func, select

from . import admin, db
from .models import Clinic

WORDS = "amber river stone maple cloud tiger lemon coral cedar eagle honey ocean pearl robin tulip violet willow falcon garden harbor island jasmine lantern meadow orchid pepper rocket saffron silver sunrise".split()

if __name__ == "__main__":
    if sys.argv[1:] == ["empty"]:
        db.setup()
        with db.work() as s:
            print("no" if s.scalar(select(func.count()).where(Clinic.kind == "")) else "yes")
        raise SystemExit
    if len(sys.argv) != 3 or sys.argv[1] != "password":
        raise SystemExit(__doc__)
    db.setup()
    new = "-".join(secrets.choice(WORDS) for _ in range(4)) + f"-{secrets.randbelow(9000) + 1000}"
    admin.make(sys.argv[2], new)
    print(new)
