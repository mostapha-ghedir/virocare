from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from backend.dependencies import get_db, require_role
from backend.models import User
from backend.models.enums import Role
from backend.schemas.education import (AnswerIn, DoctorPostIn, DoctorPostOut, DoctorQuestionOut, PostCategory,
                                        QuestionCategory)
from backend.services import community_service, question_service

router = APIRouter(prefix="/api/doctor-space", tags=["doctor-space"])
Member = Annotated[User, Depends(require_role(Role.doctor, Role.admin))]     # doctors read/write; admins moderate and may post
Admin = Annotated[User, Depends(require_role(Role.admin))]
DoctorOnly = Annotated[User, Depends(require_role(Role.doctor))]
DB = Annotated[Session, Depends(get_db)]


@router.get("/posts", response_model=list[DoctorPostOut])
def list_posts(user: Member, db: DB, category: PostCategory | None = None, limit: int = Query(50, ge=1, le=200)):
    return community_service.list_posts(db, user, category, limit)


@router.post("/posts", response_model=DoctorPostOut, status_code=201)
def create_post(data: DoctorPostIn, request: Request, user: Member, db: DB):
    return community_service.create_post(db, user, data, request)


@router.put("/posts/{post_id}", response_model=DoctorPostOut)
def update_post(post_id: int, data: DoctorPostIn, request: Request, user: Member, db: DB):
    return community_service.update_post(db, user, post_id, data, request)


@router.delete("/posts/{post_id}", status_code=204)
def delete_post(post_id: int, request: Request, user: Member, db: DB):
    community_service.delete_post(db, user, post_id, request)


@router.put("/posts/{post_id}/hide", response_model=DoctorPostOut)
def hide_post(post_id: int, request: Request, admin: Admin, db: DB):
    return community_service.set_hidden(db, admin, post_id, True, request)


@router.put("/posts/{post_id}/unhide", response_model=DoctorPostOut)
def unhide_post(post_id: int, request: Request, admin: Admin, db: DB):
    return community_service.set_hidden(db, admin, post_id, False, request)


# ---- visitors' questions: doctors answer/reject, admins moderate ----
@router.get("/questions", response_model=list[DoctorQuestionOut])
def list_questions(user: Member, db: DB, status: Literal["pending", "answered", "rejected"] | None = None,
                   category: QuestionCategory | None = None):
    return question_service.list_for_staff(db, user, status, category)


@router.post("/questions/{question_id}/answer", response_model=DoctorQuestionOut)
def answer_question(question_id: int, data: AnswerIn, request: Request, doctor: DoctorOnly, db: DB):
    return question_service.answer(db, doctor, question_id, data.answer, request)


@router.put("/questions/{question_id}/reject", response_model=DoctorQuestionOut)
def reject_question(question_id: int, request: Request, doctor: DoctorOnly, db: DB):
    return question_service.reject(db, doctor, question_id, request)


@router.put("/questions/{question_id}/hide", response_model=DoctorQuestionOut)
def hide_question(question_id: int, request: Request, admin: Admin, db: DB):
    return question_service.set_hidden(db, admin, question_id, True, request)


@router.put("/questions/{question_id}/unhide", response_model=DoctorQuestionOut)
def unhide_question(question_id: int, request: Request, admin: Admin, db: DB):
    return question_service.set_hidden(db, admin, question_id, False, request)


@router.delete("/questions/{question_id}", status_code=204)
def delete_question(question_id: int, request: Request, admin: Admin, db: DB):
    question_service.delete(db, admin, question_id, request)
