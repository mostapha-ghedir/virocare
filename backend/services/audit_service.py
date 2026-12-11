import json

from fastapi import Request
from sqlalchemy.orm import Session

from backend.models import AuditLog

# Keys that must never be written to audit details.
_FORBIDDEN_KEYS = {"password", "hashed_password", "token", "access_token", "authorization",
                   "diagnosis", "notes", "clinical_notes"}


def client_ip(request: Request | None) -> str | None:
    return request.client.host if request and request.client else None


def log_event(db: Session, action: str, *, user_id: int | None = None, resource_type: str | None = None,
              resource_id: int | None = None, request: Request | None = None,
              details: dict | None = None, commit: bool = False) -> AuditLog:
    """Adds an audit row to the current transaction (commit=True to persist immediately,
    e.g. before raising an error that triggers a rollback)."""
    safe = {k: v for k, v in (details or {}).items() if k.lower() not in _FORBIDDEN_KEYS}
    entry = AuditLog(user_id=user_id, action=action, resource_type=resource_type, resource_id=resource_id,
                     ip_address=client_ip(request), details=json.dumps(safe) if safe else None)
    db.add(entry)
    if commit:
        db.commit()
    return entry
