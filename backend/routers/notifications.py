from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.dependencies import get_db, require_approved_user
from backend.models import User
from backend.schemas.notification import NotificationOut
from backend.services import notification_service

router = APIRouter(prefix="/api/notifications", tags=["notifications"])
CurrentUser = Annotated[User, Depends(require_approved_user)]
DB = Annotated[Session, Depends(get_db)]


@router.get("", response_model=list[NotificationOut])
def list_notifications(user: CurrentUser, db: DB, unread_only: bool = False):
    return notification_service.list_for_user(db, user, unread_only)


@router.put("/{notification_id}/read", response_model=NotificationOut)
def read(notification_id: int, user: CurrentUser, db: DB):
    return notification_service.mark_read(db, user, notification_id)
