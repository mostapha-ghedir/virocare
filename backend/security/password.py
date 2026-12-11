from functools import lru_cache

from passlib.context import CryptContext

from backend.config import get_settings

_ctx = CryptContext(schemes=["bcrypt"], deprecated="auto", bcrypt__rounds=get_settings().bcrypt_rounds)


def hash_password(password: str) -> str:
    return _ctx.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return _ctx.verify(password, hashed)
    except ValueError:
        return False


@lru_cache
def dummy_hash() -> str:
    """Used to spend equal time when the user does not exist (limits user enumeration by timing)."""
    return _ctx.hash("dummy-password-for-timing-Aa1")
