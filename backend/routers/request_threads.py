from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from backend.dependencies import get_db, require_role
from backend.models import User
from backend.models.enums import Role
from backend.schemas.communication import MessageCreate, MessageOut, ReadMark, ThreadOut
from backend.security.rate_limit import limiter
from backend.services import thread_service

router = APIRouter(prefix="/api/requests/{request_id}/thread", tags=["request-conversation"])
Party = Annotated[User, Depends(require_role(Role.doctor, Role.lab))]     # the two sides of a request; everyone else gets 404
DB = Annotated[Session, Depends(get_db)]


@router.get("", response_model=ThreadOut)
def get_thread(request_id: int, user: Party, db: DB, after_id: int = Query(0, ge=0)):
    """Messages and timeline events of a request. `after_id` makes polling cheap (only new entries)."""
    return thread_service.get_thread(db, user, request_id, after_id)


@router.post("/messages", response_model=MessageOut, status_code=201)
@limiter.limit("30/minute")
def send_message(request: Request, request_id: int, data: MessageCreate, user: Party, db: DB):
    return thread_service.post_message(db, user, request_id, data, request)


@router.put("/read", status_code=204)
def mark_read(request_id: int, data: ReadMark, user: Party, db: DB):
    thread_service.mark_read(db, user, request_id, data.last_message_id)


@router.put("/resolve", response_model=ThreadOut)
def resolve(request: Request, request_id: int, user: Party, db: DB):
    return thread_service.resolve(db, user, request_id, request)
