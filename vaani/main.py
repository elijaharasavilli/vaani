from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, config, db, jobs
from .admin import admin
from .api import api
from .camera import camera
from .owner import owner, phone_api
from .public import open_api
from .records import records
from .room import room
from .service import Problem
from .tv import tv
from .whatsapp import hook

STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def life(_: FastAPI):
    config.secret_key()
    if db.engine is None:
        db.setup()
    work = asyncio.create_task(jobs.forever())
    yield
    work.cancel()


app = FastAPI(title="Vaani", version=__version__, lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)
for part in (api, room, tv, records, owner, phone_api, open_api, camera, admin, hook):
    app.include_router(part)


@app.exception_handler(Problem)
async def problem(_: Request, e: Problem):
    return JSONResponse({"error": e.text, "kind": e.kind}, e.code)


@app.exception_handler(RequestValidationError)
async def invalid(_: Request, e: RequestValidationError):
    first = e.errors()[0]
    return JSONResponse({"error": first["msg"], "kind": ".".join(str(x) for x in first["loc"][1:])}, 422)


@app.middleware("http")
async def headers(request: Request, call_next):
    r = await call_next(request)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "SAMEORIGIN"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
                                            "script-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'self'")
    if request.url.path.startswith("/api"):
        r.headers.setdefault("Cache-Control", "no-store")
    elif request.url.path.endswith((".js", ".css")) or "." not in request.url.path:
        r.headers["Cache-Control"] = "no-cache"
    return r


@app.get("/healthz")
def health():
    return {"ok": True, "version": __version__}


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/sw.js")
def worker():
    """Served from the top, so the counter still opens when the internet stops."""
    return FileResponse(STATIC / "sw.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/")
def home():
    return FileResponse(STATIC / "home.html")


@app.get("/app")
@app.get("/tv")
@app.get("/door")
def app_page():
    return FileResponse(STATIC / "app.html")


@app.get("/cam")
def camera_page():
    return FileResponse(STATIC / "cam.html")


@app.get("/b/{code}")
@app.get("/t/{code}")
def patient_page(code: str):
    return FileResponse(STATIC / "patient.html")


@app.get("/admin")
def admin_page():
    return FileResponse(STATIC / "admin.html")
