"""Starts the clinic app on this computer. Try it with: python start.py demo"""
from __future__ import annotations

import os
import shutil
import socket
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo


def my_address() -> str:
    """This computer's address on the home Wi-Fi, so a phone can open the patient pages."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def fresh_demo() -> None:
    """The sample patients belong to today, so an old demo is replaced by a new one."""
    folder = os.environ["APP_DATA"]
    mark = os.path.join(folder, "demo.txt")
    old = os.path.exists(mark) and time.time() - os.path.getmtime(mark) > 2 * 3600
    if old:
        shutil.rmtree(folder)
    os.makedirs(folder, exist_ok=True)
    if not os.path.exists(mark):
        with open(mark, "w") as f:
            f.write("This folder is only the demo. It is made new when it is older than 2 hours.")


if __name__ == "__main__":
    demo = "demo" in sys.argv[1:]
    port = int(os.environ.get("PORT", "8000"))
    here = f"http://{my_address()}:{port}"
    if demo:
        os.environ.setdefault("APP_DEMO", "1")
        os.environ.setdefault("APP_DATA", os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo-data"))
        os.environ.setdefault("APP_PUBLIC_URL", here)
        fresh_demo()
        clock = next((x for x in sys.argv[1:] if ":" in x), None)
        if clock:                       # "demo 18:30" shows the clinic as if it were 6:30 PM now
            now, (h, m) = datetime.now(ZoneInfo("Asia/Kolkata")), map(int, clock.split(":"))
            os.environ["APP_CLOCK_SHIFT"] = str(h * 60 + m - now.hour * 60 - now.minute)
    import uvicorn

    from app import admin, brand, db
    db.setup()
    if demo:
        from app import demo as sample
        sample.seed()
        admin.make("elijah", "all-clinics-1")
        print(f"\n  {brand.NAME}\n  On this laptop:   http://localhost:{port}/app\n  All clinics:      http://localhost:{port}/admin   (elijah, all-clinics-1)"
              f"\n  Home page:        http://localhost:{port}\n  On a phone, same Wi-Fi:  {here}/app\n\n  Keep this window open. To stop, press Ctrl and C.\n")
    uvicorn.run("app.main:app", host="0.0.0.0", port=port,  # noqa: S104 - the phones and the TV of the clinic open it over the Wi-Fi
                log_level="warning", proxy_headers=True,
                timeout_graceful_shutdown=2)     # open screens keep a line to the app, do not wait for them
