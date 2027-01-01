"""Two records of one person become one. Only a doctor who sees both can do it, and it can be taken back."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import or_, select, update

from . import service
from .api import Me, Who, changed, same_site
from .models import Forget, Join, Message, Patient, Slip, Visit, Waiting
from .service import Problem

merge = APIRouter(prefix="/api/doctor", dependencies=[Depends(same_site)])
MOVES = {"visits": Visit, "slips": Slip, "messages": Message, "waiting": Waiting}
FILL = ("phone", "age", "sex", "area", "allergy", "consent", "consent_at")      # taken over when the record that stays has nothing there


def joined(w: Who, p: Patient) -> list[dict]:
    rows = w.s.scalars(select(Join).where(Join.keep_id == p.id).order_by(Join.id.desc()))
    return [{"id": j.id, "pno": service.pno(w.s.get_one(Patient, j.gone_id)), "name": w.s.get_one(Patient, j.gone_id).name, "day": service.say_day(j.at.date())} for j in rows]


@merge.post("/patients/{pid}/join/{other}")
def join(pid: int, other: int, w: Me):
    """`other` goes into `pid`: all its visits and slips. Nothing is deleted."""
    from .records import own
    d = w.need("doctor")
    keep, gone = own(w, d, pid), own(w, d, other)
    if keep.id == gone.id:
        raise Problem("This is the same record")
    if w.s.scalar(select(Forget.patient_id).where(Forget.patient_id.in_((keep.id, gone.id))).limit(1)):
        raise Problem("One of them is going to be deleted. Press Keep them first", 409)
    opened = [{tuple(r) for r in w.s.execute(select(Visit.doctor_id, Visit.day, Visit.session).where(Visit.patient_id == x.id, Visit.state.in_(service.OPEN)))} for x in (keep, gone)]
    if opened[0] & opened[1]:
        raise Problem("Both have a token for the same session. Cancel one of them first", 409)
    moved: dict = {k: list(w.s.scalars(select(t.id).where(t.patient_id == gone.id))) for k, t in MOVES.items()}
    moved["filled"] = [k for k in FILL if k != "consent_at" and getattr(keep, k) in (None, "") and getattr(gone, k) not in (None, "")]
    for k in moved["filled"]:
        setattr(keep, k, getattr(gone, k))
    if "consent" in moved["filled"]:
        keep.consent_at = gone.consent_at
    if "phone" in moved["filled"]:
        keep.no_wa = gone.no_wa
    if keep.allergy and gone.allergy and gone.allergy.casefold() not in keep.allergy.casefold():
        moved["allergy"] = keep.allergy                 # both are kept: an allergy must never disappear
        keep.allergy = f"{keep.allergy}, {gone.allergy}"[:200]
    if "no" in (keep.consent, gone.consent) and keep.consent != "no":
        moved["consent"], keep.consent = keep.consent, "no"
    keep.old_done = keep.old_done or gone.old_done
    for k, t in MOVES.items():
        w.s.execute(update(t).where(t.id.in_(moved[k])).values(patient_id=keep.id))
    w.s.execute(update(Patient).where(Patient.joined_id == gone.id).values(joined_id=keep.id))
    gone.joined_id = keep.id
    j = Join(clinic_id=w.clinic.id, keep_id=keep.id, gone_id=gone.id, person_id=d.id, moved=moved, at=w.now)
    w.s.add(j)
    w.s.flush()
    w.log("join", note=f"patient {gone.id} into {keep.id}")
    changed(w)
    return {"id": j.id}


@merge.post("/joins/{jid}/undo")
def undo(jid: int, w: Me):
    """Everything that came from the other record goes back to it. What happened since then stays."""
    from .records import own
    d = w.need("doctor")
    j = w.s.get(Join, jid)
    if j is None or j.clinic_id != w.clinic.id:
        raise Problem("Not found", 404)
    keep, gone = own(w, d, j.keep_id), w.s.get_one(Patient, j.gone_id)
    if w.s.scalar(select(Join.id).where(or_(Join.keep_id == keep.id, Join.gone_id == keep.id), Join.id > j.id).limit(1)):
        raise Problem("Take back the newer joining first", 409)
    for k, t in MOVES.items():
        w.s.execute(update(t).where(t.id.in_(j.moved[k]), t.patient_id == keep.id).values(patient_id=gone.id))
    for k in j.moved["filled"]:
        if getattr(keep, k) == getattr(gone, k):        # nobody changed it since then
            setattr(keep, k, None if k == "age" else "")
    if "consent" in j.moved["filled"]:
        keep.consent_at = None
    if "allergy" in j.moved and keep.allergy == f"{j.moved['allergy']}, {gone.allergy}"[:200]:
        keep.allergy = j.moved["allergy"]
    if "consent" in j.moved and keep.consent == "no":
        keep.consent = j.moved["consent"]
    gone.joined_id = None
    w.s.execute(update(Patient).where(Patient.id.in_(select(Join.gone_id).where(Join.keep_id == gone.id))).values(joined_id=gone.id))
    w.s.delete(j)
    w.log("join_undo", note=f"patient {gone.id} out of {keep.id}")
    changed(w)
    return {"id": gone.id}
