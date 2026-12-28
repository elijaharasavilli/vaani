"""Makes the login for the All clinics page: python -m vaani.make_admin yourname"""
import getpass
import sys

from . import admin, db

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Write it like this: python -m vaani.make_admin yourname")
    db.setup()
    admin.make(sys.argv[1], getpass.getpass("Choose a password, 10 characters or more: "))
    print("Done. Open /admin and sign in.")
