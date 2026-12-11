import secrets
from datetime import datetime, timezone


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def generate_patient_code_candidate() -> str:
    """Random, non-sequential pseudonymous code, e.g. P-482913.
    Uniqueness is enforced by the DB constraint; callers retry on collision."""
    return f"P-{secrets.randbelow(900000) + 100000}"


def to_utc(dt: datetime) -> datetime:
    """Normalizes client-supplied datetimes (naive input is treated as UTC)."""
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
