"""Doctor <-> laboratory conversation attached to a laboratory request.

Access is limited to the two sides of THAT request (the prescribing doctor, the staff of the target laboratory):
everyone else gets 404. Messages are immutable. Doctors' texts are checked against the patient's identifiers so the
pseudonymization promise cannot be broken by a slip of the pen. Audit rows never contain the message text."""
import json

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.models import DoctorProfile, LabProfile, LabRequest, PatientProfile, RequestMessage, RequestReadState, User
from backend.schemas.communication import MessageCreate, MessageOut, ThreadOut
from backend.security.permissions import get_doctor_for_user, get_lab_for_user
from backend.services import audit_service, laboratory_service, thread_events
from backend.services.notification_service import notify
from backend.utils.exceptions import Conflict, Forbidden, NotFound
from backend.utils.identity_guard import assert_no_identifiers


def get_thread_access(db: Session, user: User, request_id: int) -> tuple[LabRequest, str]:
    """Returns (request, side) where side is 'doctor' or 'lab'; 404 for anyone who is not a participant."""
    lr = db.get(LabRequest, request_id)
    if lr is not None:
        if user.role == "doctor" and lr.doctor_id == get_doctor_for_user(db, user).id:
            return lr, "doctor"
        if user.role == "lab" and lr.lab_id == get_lab_for_user(db, user).id:
            return lr, "lab"
    raise NotFound("request_not_found", "Request not found")


def _out(db: Session, m: RequestMessage, user: User, side: str, doctor: DoctorProfile, lab: LabProfile) -> MessageOut:
    label = doctor.full_name if m.sender_role == "doctor" else lab.lab_name if m.sender_role == "lab" else None
    return MessageOut(id=m.id, sender_role=m.sender_role, sender_label=label, kind=m.kind, issue_type=m.issue_type, event=m.event,
                      params=json.loads(m.body) if m.kind == "system" and m.body else None,
                      body=None if m.kind == "system" else m.body, created_at=m.created_at, from_my_side=m.sender_role == side)


def get_thread(db: Session, user: User, request_id: int, after_id: int = 0) -> ThreadOut:
    lr, side = get_thread_access(db, user, request_id)
    doctor, lab = db.get(DoctorProfile, lr.doctor_id), db.get(LabProfile, lr.lab_id)
    rows = db.scalars(select(RequestMessage).where(RequestMessage.lab_request_id == lr.id, RequestMessage.id > after_id)
                      .order_by(RequestMessage.id))
    return ThreadOut(request_id=lr.id, request_status=lr.status, test_type=lr.test_type, awaiting=lr.awaiting, my_side=side,
                     patient_code=db.get(PatientProfile, lr.patient_id).patient_code,
                     messages=[_out(db, m, user, side, doctor, lab) for m in rows])


def _mark_read(db: Session, user_id: int, request_id: int, up_to: int) -> None:
    newest = db.scalar(select(func.max(RequestMessage.id)).where(RequestMessage.lab_request_id == request_id)) or 0
    target = min(up_to, newest)
    state = db.scalar(select(RequestReadState).where(RequestReadState.user_id == user_id, RequestReadState.lab_request_id == request_id))
    if state is None:
        db.add(RequestReadState(user_id=user_id, lab_request_id=request_id, last_read_message_id=target))
    elif target > state.last_read_message_id:
        state.last_read_message_id = target


def mark_read(db: Session, user: User, request_id: int, last_message_id: int) -> None:
    lr, _ = get_thread_access(db, user, request_id)
    _mark_read(db, user.id, lr.id, last_message_id)
    db.commit()


def _other_side_user_id(db: Session, lr: LabRequest, side: str) -> int:
    return db.get(LabProfile, lr.lab_id).user_id if side == "doctor" else db.get(DoctorProfile, lr.doctor_id).user_id


def post_message(db: Session, user: User, request_id: int, data: MessageCreate, request: Request | None) -> MessageOut:
    lr, side = get_thread_access(db, user, request_id)
    if lr.status == "cancelled":
        raise Conflict("thread_closed", "This request is cancelled; the conversation is closed")
    if data.kind == "issue" and side != "lab":
        raise Forbidden("forbidden", "Only the laboratory reports issues")
    if side == "doctor":                       # the doctor knows who the patient is; the laboratory must not find out
        assert_no_identifiers(data.body, db.get(PatientProfile, lr.patient_id))

    if data.issue_type == "recollection_needed":
        laboratory_service.request_recollection(db, user, lr, request)

    message = RequestMessage(lab_request_id=lr.id, sender_user_id=user.id, sender_role=side, kind=data.kind,
                             issue_type=data.issue_type, body=data.body)
    db.add(message)
    db.flush()
    if data.kind == "issue":
        lr.awaiting = "doctor"
    elif side == "doctor" and lr.awaiting == "doctor":
        lr.awaiting = "lab"                    # the doctor answered: the ball is back in the laboratory's court
    _mark_read(db, user.id, lr.id, message.id)
    audit_service.log_event(db, "request_message_sent", user_id=user.id, resource_type="lab_request", resource_id=lr.id,
                            request=request, details={"kind": data.kind, "issue_type": data.issue_type})     # never the text
    notify(db, _other_side_user_id(db, lr, side), "notif_thread_issue" if data.kind == "issue" else "notif_thread_message",
           {"request_id": lr.id})
    db.commit()
    doctor, lab = db.get(DoctorProfile, lr.doctor_id), db.get(LabProfile, lr.lab_id)
    return _out(db, message, user, side, doctor, lab)


def resolve(db: Session, user: User, request_id: int, request: Request | None) -> ThreadOut:
    lr, side = get_thread_access(db, user, request_id)
    if lr.awaiting is None:
        raise Conflict("thread_not_waiting", "Nothing is waiting for an answer")
    lr.awaiting = None
    thread_events.add_system_event(db, lr, "thread_resolved", {"by": side}, user.id)
    audit_service.log_event(db, "request_thread_resolved", user_id=user.id, resource_type="lab_request", resource_id=lr.id, request=request)
    notify(db, _other_side_user_id(db, lr, side), "notif_thread_resolved", {"request_id": lr.id})
    db.commit()
    return get_thread(db, user, request_id)
