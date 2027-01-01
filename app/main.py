from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__, brand, config, db, guard, jobs
from .admin import admin
from .api import api
from .branches import pages as branch_pages
from .calls import calls, door
from .camera import camera
from .owner import owner, phone_api
from .practice import practice
from .public import open_api
from .merge import merge
from .nexts import nexts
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


app = FastAPI(title=brand.NAME, version=__version__, lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)
for part in (calls, door, api, room, tv, records, merge, nexts, owner, phone_api, open_api, camera, practice, branch_pages, admin, hook):
    app.include_router(part)


@app.exception_handler(Problem)
async def problem(_: Request, e: Problem):
    return JSONResponse({"error": e.text, "kind": e.kind} | e.more, e.code)


@app.exception_handler(RequestValidationError)
async def invalid(_: Request, e: RequestValidationError):
    first = e.errors()[0]
    return JSONResponse({"error": first["msg"], "kind": ".".join(str(x) for x in first["loc"][1:])}, 422)


@app.middleware("http")
async def headers(request: Request, call_next):
    size = request.headers.get("content-length", "0")
    upload = request.headers.get("content-type", "").startswith("multipart/")
    if not size.isdigit() or int(size) > (guard.UPLOAD if upload else guard.BODY):
        return JSONResponse({"error": "This is too big", "kind": "big"}, 413)
    r = await call_next(request)
    if config.SECURE_COOKIES:
        r.headers["Strict-Transport-Security"] = "max-age=31536000"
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


@app.get("/manifest.json")
def manifest():
    return Response(brand.read("manifest.json"), media_type="application/manifest+json")


@app.get("/")
def home():
    return HTMLResponse(brand.read("home.html"))


@app.get("/app")
@app.get("/tv")
@app.get("/door")
@app.get("/practice")
def app_page():
    return HTMLResponse(brand.read("app.html"))


@app.get("/cam")
def camera_page():
    return HTMLResponse(brand.read("cam.html"))


@app.get("/b/{code}")
@app.get("/t/{code}")
def patient_page(code: str):
    return HTMLResponse(brand.read("patient.html"))


@app.get("/admin")
def admin_page():
    return HTMLResponse(brand.read("admin.html"))
