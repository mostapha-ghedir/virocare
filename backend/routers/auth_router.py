from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.dependencies import get_db, require_approved_user
from backend.models import User
from backend.schemas.auth import PasswordChange, RegisterRequest, Token
from backend.schemas.user import UserOut
from backend.security.rate_limit import limiter
from backend.services import auth_service

router = APIRouter(prefix="/api/auth", tags=["auth"])


class RegisterResponse(BaseModel):
    user: UserOut
    message_key: str


@router.post("/register", status_code=201, response_model=RegisterResponse)
@limiter.limit("5/minute")
def register(request: Request, data: Annotated[RegisterRequest, Field(discriminator="role")],
             db: Annotated[Session, Depends(get_db)]):
    """Public registration. Patients are activated immediately; doctors and laboratories
    stay pending until an administrator approves them. Role 'admin' is rejected (422)."""
    user = auth_service.register_user(db, data, request)
    key = "register_success" if user.is_approved else "register_pending_approval"
    return RegisterResponse(user=UserOut.model_validate(user), message_key=key)


@router.post("/login", response_model=Token)
@limiter.limit("10/minute")
def login(request: Request, form: Annotated[OAuth2PasswordRequestForm, Depends()],
          db: Annotated[Session, Depends(get_db)]):
    """OAuth2 password flow (form-encoded). `username` may be the username or the e-mail."""
    return Token(access_token=auth_service.authenticate(db, form.username, form.password, request))


@router.get("/me", response_model=UserOut)
def me(user: Annotated[User, Depends(require_approved_user)]):
    return user


@router.put("/password", status_code=204)
@limiter.limit("5/minute")
def change_password(request: Request, data: PasswordChange, user: Annotated[User, Depends(require_approved_user)],
                    db: Annotated[Session, Depends(get_db)]):
    """Change own password. Existing tokens stay valid until they expire (documented limitation)."""
    auth_service.change_password(db, user, data.current_password, data.new_password, request)
