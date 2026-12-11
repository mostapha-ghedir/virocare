from datetime import timedelta

import jwt as pyjwt

from backend.config import get_settings
from backend.utils.exceptions import Unauthorized
from backend.utils.helpers import utcnow


def create_access_token(user_id: int) -> str:
    s = get_settings()
    if not s.jwt_secret_key:
        raise RuntimeError("JWT_SECRET_KEY is not configured")
    now = utcnow()
    payload = {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=s.access_token_expire_minutes)}
    return pyjwt.encode(payload, s.jwt_secret_key, algorithm=s.jwt_algorithm)


def decode_access_token(token: str) -> int:
    """Returns the user id. Authorization data (role, approval) is NEVER read from the token;
    it is always re-read from the database."""
    s = get_settings()
    try:
        payload = pyjwt.decode(token, s.jwt_secret_key, algorithms=[s.jwt_algorithm],
                               options={"require": ["exp", "sub"]})
        return int(payload["sub"])
    except pyjwt.ExpiredSignatureError:
        raise Unauthorized("token_expired", "Token expired")
    except (pyjwt.PyJWTError, ValueError):
        raise Unauthorized("invalid_token", "Invalid token")
