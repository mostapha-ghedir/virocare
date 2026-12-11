"""Public Q&A: visitors ask, doctors answer. A question becomes public ONLY after a doctor answered it."""
import secrets

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import PublicQuestion, User
from backend.models.enums import Role
from backend.schemas.education import (DoctorQuestionOut, PublicQuestionOut, QuestionCreate, QuestionSubmitted,
                                       QuestionTrackOut)
from backend.services import audit_service
from backend.utils.exceptions import Conflict, NotFound
from backend.utils.helpers import utcnow


def _name(q: PublicQuestion) -> str | None:
    a = q.answerer
    return a.doctor_profile.full_name if a is not None and a.doctor_profile else None


def _specialty(q: PublicQuestion) -> str | None:
    a = q.answerer
    return a.doctor_profile.specialty if a is not None and a.doctor_profile else None


def submit(db: Session, data: QuestionCreate, request: Request | None) -> QuestionSubmitted:
    if data.website:                                    # honeypot hit: pretend success, store nothing
        return QuestionSubmitted(token=secrets.token_urlsafe(24), status="pending")
    q = PublicQuestion(token=secrets.token_urlsafe(24), text=data.text, category=data.category,
                       language=data.language, status="pending")
    db.add(q)
    db.flush()
    audit_service.log_event(db, "public_question_submitted", resource_type="public_question", resource_id=q.id,
                            request=request, details={"category": data.category})   # IP goes to the audit log only
    db.commit()
    return QuestionSubmitted(token=q.token, status=q.status)


def list_public(db: Session, category: str | None = None, limit: int = 50) -> list[PublicQuestionOut]:
    stmt = select(PublicQuestion).where(PublicQuestion.status == "answered", PublicQuestion.is_hidden.is_(False))
    if category:
        stmt = stmt.where(PublicQuestion.category == category)
    return [PublicQuestionOut(id=q.id, text=q.text, category=q.category, language=q.language, answer=q.answer,
                              answered_at=q.answered_at, answered_by_name=_name(q), answered_by_specialty=_specialty(q))
            for q in db.scalars(stmt.order_by(PublicQuestion.answered_at.desc()).limit(limit))]


def track(db: Session, token: str) -> QuestionTrackOut:
    q = db.scalar(select(PublicQuestion).where(PublicQuestion.token == token))
    if q is None or q.is_hidden:
        raise NotFound("question_not_found", "Question not found")
    out = QuestionTrackOut(status=q.status, text=q.text)
    if q.status == "answered":
        out.answer, out.answered_at, out.answered_by_name = q.answer, q.answered_at, _name(q)
    return out


def _staff_out(q: PublicQuestion) -> DoctorQuestionOut:
    return DoctorQuestionOut(id=q.id, text=q.text, category=q.category, language=q.language, status=q.status,
                             answer=q.answer, answered_at=q.answered_at, answered_by_name=_name(q),
                             is_hidden=q.is_hidden, created_at=q.created_at)


def list_for_staff(db: Session, viewer: User, status: str | None = None, category: str | None = None,
                   limit: int = 100) -> list[DoctorQuestionOut]:
    stmt = select(PublicQuestion)
    if viewer.role != Role.admin.value:
        stmt = stmt.where(PublicQuestion.is_hidden.is_(False))
    if status:
        stmt = stmt.where(PublicQuestion.status == status)
    if category:
        stmt = stmt.where(PublicQuestion.category == category)
    return [_staff_out(q) for q in db.scalars(stmt.order_by(PublicQuestion.id.desc()).limit(limit))]


def _get(db: Session, question_id: int) -> PublicQuestion:
    q = db.get(PublicQuestion, question_id)
    if q is None:
        raise NotFound("question_not_found", "Question not found")
    return q


def answer(db: Session, doctor: User, question_id: int, text: str, request: Request | None) -> DoctorQuestionOut:
    q = _get(db, question_id)
    if q.is_hidden or q.status != "pending":           # first doctor wins; nobody overwrites an answer
        raise Conflict("question_already_handled", "This question was already handled")
    q.status, q.answer, q.answered_by, q.answered_at = "answered", text, doctor.id, utcnow()
    audit_service.log_event(db, "public_question_answered", user_id=doctor.id, resource_type="public_question",
                            resource_id=q.id, request=request)
    db.commit()
    return _staff_out(q)


def reject(db: Session, doctor: User, question_id: int, request: Request | None) -> DoctorQuestionOut:
    q = _get(db, question_id)
    if q.is_hidden or q.status != "pending":
        raise Conflict("question_already_handled", "This question was already handled")
    q.status = "rejected"
    audit_service.log_event(db, "public_question_rejected", user_id=doctor.id, resource_type="public_question",
                            resource_id=q.id, request=request)
    db.commit()
    return _staff_out(q)


def set_hidden(db: Session, admin: User, question_id: int, hidden: bool, request: Request | None) -> DoctorQuestionOut:
    q = _get(db, question_id)
    q.is_hidden = hidden
    audit_service.log_event(db, "public_question_hidden" if hidden else "public_question_unhidden", user_id=admin.id,
                            resource_type="public_question", resource_id=q.id, request=request)
    db.commit()
    return _staff_out(q)


def delete(db: Session, admin: User, question_id: int, request: Request | None) -> None:
    q = _get(db, question_id)
    db.delete(q)
    audit_service.log_event(db, "public_question_deleted", user_id=admin.id, resource_type="public_question",
                            resource_id=question_id, request=request)
    db.commit()
