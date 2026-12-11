"""Professional space for doctors: news, studies, guidelines and discussions.
Readable and writable by approved doctors and administrators only; administrators moderate (hide/delete)."""
from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import DoctorPost, User
from backend.models.enums import Role
from backend.schemas.education import DoctorPostIn, DoctorPostOut
from backend.services import audit_service
from backend.utils.exceptions import NotFound


def _out(post: DoctorPost, viewer: User) -> DoctorPostOut:
    author = post.author
    name = author.doctor_profile.full_name if author.role == Role.doctor.value and author.doctor_profile else None
    return DoctorPostOut(id=post.id, title=post.title, content=post.content, category=post.category,
                         source_url=post.source_url, is_hidden=post.is_hidden, created_at=post.created_at,
                         updated_at=post.updated_at, author_name=name, author_role=author.role,
                         is_mine=post.author_id == viewer.id)


def _get(db: Session, post_id: int) -> DoctorPost:
    post = db.get(DoctorPost, post_id)
    if post is None:
        raise NotFound("post_not_found", "Post not found")
    return post


def list_posts(db: Session, viewer: User, category: str | None = None, limit: int = 50) -> list[DoctorPostOut]:
    stmt = select(DoctorPost)
    if viewer.role != Role.admin.value:
        stmt = stmt.where(DoctorPost.is_hidden.is_(False))      # hidden posts are visible to moderators only
    if category:
        stmt = stmt.where(DoctorPost.category == category)
    return [_out(p, viewer) for p in db.scalars(stmt.order_by(DoctorPost.id.desc()).limit(limit))]


def create_post(db: Session, user: User, data: DoctorPostIn, request: Request | None) -> DoctorPostOut:
    post = DoctorPost(author_id=user.id, title=data.title, content=data.content, category=data.category,
                      source_url=str(data.source_url) if data.source_url else None)
    db.add(post)
    db.flush()
    audit_service.log_event(db, "doctor_post_created", user_id=user.id, resource_type="doctor_post",
                            resource_id=post.id, request=request, details={"category": data.category})
    db.commit()
    return _out(post, user)


def update_post(db: Session, user: User, post_id: int, data: DoctorPostIn, request: Request | None) -> DoctorPostOut:
    post = _get(db, post_id)
    if post.author_id != user.id or post.is_hidden:       # only the author edits; nobody edits a moderated post
        raise NotFound("post_not_found", "Post not found")
    post.title, post.content, post.category = data.title, data.content, data.category
    post.source_url = str(data.source_url) if data.source_url else None
    audit_service.log_event(db, "doctor_post_updated", user_id=user.id, resource_type="doctor_post",
                            resource_id=post.id, request=request)
    db.commit()
    return _out(post, user)


def delete_post(db: Session, user: User, post_id: int, request: Request | None) -> None:
    post = _get(db, post_id)
    if post.author_id != user.id and user.role != Role.admin.value:
        raise NotFound("post_not_found", "Post not found")
    db.delete(post)
    audit_service.log_event(db, "doctor_post_deleted", user_id=user.id, resource_type="doctor_post",
                            resource_id=post_id, request=request, details={"by_admin": user.role == Role.admin.value})
    db.commit()


def set_hidden(db: Session, admin: User, post_id: int, hidden: bool, request: Request | None) -> DoctorPostOut:
    post = _get(db, post_id)
    post.is_hidden = hidden
    audit_service.log_event(db, "doctor_post_hidden" if hidden else "doctor_post_unhidden", user_id=admin.id,
                            resource_type="doctor_post", resource_id=post.id, request=request)
    db.commit()
    return _out(post, admin)
