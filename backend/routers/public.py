"""Public endpoints. They NEVER return patient data or user identifiers."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import EducationalContent, LabProfile, User
from backend.schemas.education import (EducationalContentOut, PublicQuestionOut, QuestionCategory, QuestionCreate,
                                        QuestionSubmitted, QuestionTrackOut, VideoOut)
from backend.schemas.laboratory import LabPublicOut
from backend.security.rate_limit import limiter
from backend.services import question_service

router = APIRouter(prefix="/api/public", tags=["public"])
DB = Annotated[Session, Depends(get_db)]


@router.get("/labs", response_model=list[LabPublicOut])
def labs(db: DB):
    return db.scalars(select(LabProfile).join(User, LabProfile.user_id == User.id).where(
        User.is_active.is_(True), User.is_approved.is_(True)).order_by(LabProfile.lab_name)).all()


@router.get("/content", response_model=list[EducationalContentOut])
def content(db: DB, category: str | None = None):
    stmt = select(EducationalContent).where(EducationalContent.is_published.is_(True))
    if category:
        stmt = stmt.where(EducationalContent.category == category)
    return db.scalars(stmt.order_by(EducationalContent.id.desc())).all()


@router.get("/videos", response_model=list[VideoOut])
def videos(db: DB):
    return db.scalars(select(EducationalContent).where(
        EducationalContent.is_published.is_(True), EducationalContent.video_url.is_not(None)
    ).order_by(EducationalContent.id.desc())).all()


# ---- public questions (visitors ask, doctors answer) ----
@router.post("/questions", response_model=QuestionSubmitted, status_code=201)
@limiter.limit("3/minute;20/day")
def ask_question(request: Request, data: QuestionCreate, db: DB):
    """Anonymous. The question stays private until a doctor answers it. Keep the returned token to follow it."""
    return question_service.submit(db, data, request)


@router.get("/questions", response_model=list[PublicQuestionOut])
def answered_questions(db: DB, category: QuestionCategory | None = None, limit: int = Query(50, ge=1, le=100)):
    return question_service.list_public(db, category, limit)


@router.get("/questions/track/{token}", response_model=QuestionTrackOut)
@limiter.limit("20/minute")
def track_question(request: Request, token: str, db: DB):
    return question_service.track(db, token[:64])
