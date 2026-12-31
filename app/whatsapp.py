"""WhatsApp Cloud API. Used only when APP_MESSAGE_MODE is "live" and the keys are set.

Not tried against the real service yet: the tests use a stand in server. Inside 24 hours after a patient's
message free text is allowed. Outside it WhatsApp only accepts templates that Meta approved, so each kind of
message needs a template with the name clinic_<kind>, whose variables are in the order of messages.WORDS.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
from datetime import timedelta

import httpx
from fastapi import APIRouter, BackgroundTasks, Request, Response
from sqlalchemy import func, select

from . import branches, chat, config, db, live, photos, service
from .models import Clinic, Message

log = logging.getLogger("app.whatsapp")
hook = APIRouter()


def e164(phone: str) -> str:
    return "91" + phone if len(phone) == 10 else phone


def clinic_for(s, number_id: str) -> Clinic | None:
    return next((c for c in s.scalars(select(Clinic).where(Clinic.active)) if number_id and (c.plan or {}).get("wa_number_id") == number_id), None)


def headers() -> dict:
    return {"Authorization": f"Bearer {config.WA_TOKEN}"}


def send_waiting(client: httpx.Client, most: int = 40) -> int:
    """Sends the messages that wait in the outbox. A failed one is tried three times, then marked."""
    with db.work() as s:
        rows = [(m.id, m.clinic_id, m.phone, m.kind, m.text, m.media) for m in
                s.scalars(select(Message).where(Message.state.in_(("waiting", "retry1", "retry2"))).order_by(Message.id).limit(most))]
    sent = 0
    for mid, cid, phone, kind, text, media in rows:
        with db.work() as s:
            clinic = s.get_one(Clinic, cid)
            number = branches.wa_number(s, clinic)
            now = service.now_at(clinic)
            last = s.scalar(select(func.max(Message.at)).where(Message.clinic_id == cid, Message.phone == phone, Message.kind == "in"))
        ok = False
        try:
            if number:
                body: dict = {"messaging_product": "whatsapp", "to": e164(phone)}
                if last and now - last < timedelta(hours=24):
                    if media and media != "photo":
                        up = client.post(f"{config.WA_URL}/{number}/media", headers=headers(), data={"messaging_product": "whatsapp"},
                                         files={"file": ("slip.jpg", photos.read(media) or b"", "image/jpeg")})
                        up.raise_for_status()
                        body |= {"type": "image", "image": {"id": up.json()["id"], "caption": text}}
                    else:
                        body |= {"type": "text", "text": {"body": text, "preview_url": False}}
                else:                   # the whole sentence is the one variable of the approved template
                    body |= {"type": "template", "template": {"name": f"clinic_{kind}", "language": {"code": "en"}, "components": [
                        {"type": "body", "parameters": [{"type": "text", "text": " ".join(text.split())}]}]}}
                r = client.post(f"{config.WA_URL}/{number}/messages", headers=headers(), json=body)
                r.raise_for_status()
                ok = True
        except (httpx.HTTPError, OSError, KeyError) as e:
            log.warning("message %s was not sent: %s", mid, type(e).__name__)
        with db.work() as s:
            m = s.get_one(Message, mid)
            m.state = "sent" if ok else {"waiting": "retry1", "retry1": "retry2"}.get(m.state, "failed")
        sent += ok
    return sent


@hook.get("/hook/whatsapp")
def verify(request: Request):
    q = request.query_params
    if config.WA_VERIFY and q.get("hub.mode") == "subscribe" and hmac.compare_digest(q.get("hub.verify_token", ""), config.WA_VERIFY):
        return Response(q.get("hub.challenge", ""), media_type="text/plain")
    return Response(status_code=403)


@hook.post("/hook/whatsapp")
async def incoming(request: Request, later: BackgroundTasks):
    raw = await request.body()
    good = "sha256=" + hmac.new(config.WA_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    if not config.WA_SECRET or not hmac.compare_digest(good, request.headers.get("x-hub-signature-256", "")):
        return Response(status_code=403)
    later.add_task(handle, await request.json())
    return {"ok": True}


def fetch_photo(media_id: str, clinic_id: int) -> str | None:
    with httpx.Client(timeout=20) as c:
        url = c.get(f"{config.WA_URL}/{media_id}", headers=headers()).raise_for_status().json()["url"]
        return photos.save(c.get(url, headers=headers()).raise_for_status().content, clinic_id)[0]


def handle(data: dict) -> None:
    for entry in data.get("entry", []):
        for change in entry.get("changes", []):
            v = change.get("value", {})
            for m in v.get("messages", []):
                try:
                    one(v.get("metadata", {}).get("phone_number_id", ""), m)
                except Exception:
                    log.exception("an incoming message could not be handled")


def one(number_id: str, m: dict) -> None:
    with db.work() as s:
        clinic = clinic_for(s, number_id)
        if clinic is None or not m.get("from"):
            return
        # WhatsApp can deliver the same message twice
        ref = f"wa:{m.get('id', '')}"[:120]
        if s.scalar(select(Message.id).where(Message.clinic_id == clinic.id, Message.media == ref)):
            return
        s.add(Message(clinic_id=clinic.id, phone=service.clean_phone(m["from"]), kind="ref", text="", media=ref, state="got", at=service.now_at(clinic)))
        text = (m.get("text") or {}).get("body", "") or (m.get("button") or {}).get("text", "")
        now = service.now_at(clinic)
        there, text, question = branches.choose(s, clinic, m["from"], text, now)      # one number for several branches
        if there is None:
            branches.ask_back(s, clinic, m["from"], text, question, now)
            return
        cid = there.id
    file = fetch_photo(m["image"]["id"], cid) if m.get("type") == "image" else None
    with db.work() as s:
        chat.hear(s, s.get_one(Clinic, cid), m["from"], text, "whatsapp", file)
    live.ring(cid)
