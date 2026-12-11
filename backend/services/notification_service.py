import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import Notification, User
from backend.utils.exceptions import NotFound


def notify(db: Session, user_id: int, message_key: str, params: dict | None = None) -> None:
    """Adds an in-app notification to the current transaction. Params must be ids/keys only,
    never medical values or personal data."""
    db.add(Notification(user_id=user_id, message_key=message_key, params=json.dumps(params) if params else None))


def list_for_user(db: Session, user: User, unread_only: bool = False, limit: int = 50) -> list[Notification]:
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    return list(db.scalars(stmt.order_by(Notification.id.desc()).limit(limit)))


def mark_read(db: Session, user: User, notification_id: int) -> Notification:
    n = db.get(Notification, notification_id)
    if n is None or n.user_id != user.id:
        raise NotFound("notification_not_found", "Notification not found")
    n.is_read = True
    db.commit()
    return n
