"""Low-level helpers shared by laboratory_service and thread_service (no service imports: avoids import cycles)."""
import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.models import LabRequest, RequestMessage, RequestReadState


def add_system_event(db: Session, lab_request: LabRequest, event: str, params: dict | None = None,
                     actor_user_id: int | None = None) -> None:
    """Adds an entry to the request timeline (status changes, corrections, ...). Params are ids/keys only."""
    db.add(RequestMessage(lab_request_id=lab_request.id, sender_user_id=actor_user_id, sender_role="system", kind="system",
                          event=event, body=json.dumps(params) if params else None))


def last_read_id(db: Session, user_id: int, request_id: int) -> int:
    return db.scalar(select(RequestReadState.last_read_message_id).where(
        RequestReadState.user_id == user_id, RequestReadState.lab_request_id == request_id)) or 0


def unread_count(db: Session, user_id: int, request_id: int, side: str) -> int:
    """Human messages (not system events) written by the OTHER side that this user has not read yet.
    A colleague of the same laboratory writing is not 'unread news' for the rest of that laboratory."""
    return db.scalar(select(func.count()).select_from(RequestMessage).where(
        RequestMessage.lab_request_id == request_id, RequestMessage.kind.in_(("message", "issue")),
        RequestMessage.sender_role != side, RequestMessage.id > last_read_id(db, user_id, request_id))) or 0
