"""Administrator router. Admins manage ACCOUNTS, content and audit logs; they have no access to
medical data (records, results, requests content)."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backend.dependencies import get_db, require_role
from backend.models import AuditLog, EducationalContent, LabRequest, User
from backend.models.enums import Role
from backend.schemas.education import EducationalContentIn, EducationalContentOut
from backend.schemas.user import AdminStats, AdminUserOut, AuditLogOut, UserOut
from backend.services import audit_service
from backend.utils.exceptions import BadRequest, Conflict, NotFound

router = APIRouter(prefix="/api/admin", tags=["admin"])
AdminUser = Annotated[User, Depends(require_role(Role.admin))]
DB = Annotated[Session, Depends(get_db)]


def _admin_view(u: User) -> AdminUserOut:
    out = AdminUserOut.model_validate(u)
    if u.doctor_profile:
        out.full_name, out.specialty = u.doctor_profile.full_name, u.doctor_profile.specialty
        out.license_number = u.doctor_profile.license_number
    if u.lab_profile:
        out.lab_name, out.address = u.lab_profile.lab_name, u.lab_profile.address
    return out


def _get_user_or_404(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("user_not_found", "User not found")
    return user


def _pending_filter():
    return (User.is_approved.is_(False), User.is_active.is_(True), User.parent_id.is_(None),
            User.role.in_([Role.doctor.value, Role.lab.value]))


@router.get("/users", response_model=list[AdminUserOut])
def list_users(admin: AdminUser, db: DB, role: Role | None = None, q: str | None = None,
               is_active: bool | None = None, is_approved: bool | None = None,
               limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    stmt = select(User)
    if role:
        stmt = stmt.where(User.role == role.value)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
    if is_approved is not None:
        stmt = stmt.where(User.is_approved.is_(is_approved))
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(User.username).like(like), func.lower(User.email).like(like)))
    return [_admin_view(u) for u in db.scalars(stmt.order_by(User.id).limit(limit).offset(offset))]


@router.get("/users/pending", response_model=list[AdminUserOut])
def pending_users(admin: AdminUser, db: DB):
    return [_admin_view(u) for u in db.scalars(select(User).where(*_pending_filter()).order_by(User.created_at))]


@router.put("/users/{user_id}/approve", response_model=UserOut)
def approve_user(user_id: int, request: Request, admin: AdminUser, db: DB):
    user = _get_user_or_404(db, user_id)
    if user.role not in (Role.doctor.value, Role.lab.value) or user.parent_id is not None:
        raise BadRequest("not_approvable", "Only doctor and laboratory accounts require approval")
    if user.is_approved:
        raise Conflict("already_approved", "Account already approved")
    user.is_approved = True
    audit_service.log_event(db, "account_approved", user_id=admin.id, resource_type="user",
                            resource_id=user.id, request=request, details={"role": user.role})
    db.commit()
    return user


@router.put("/users/{user_id}/deactivate", response_model=UserOut)
def deactivate_user(user_id: int, request: Request, admin: AdminUser, db: DB):
    user = _get_user_or_404(db, user_id)
    if user.id == admin.id:
        raise BadRequest("cannot_deactivate_self", "Administrators cannot deactivate themselves")
    if not user.is_active:
        raise Conflict("already_inactive", "Account already deactivated")
    user.is_active = False
    audit_service.log_event(db, "account_deactivated", user_id=admin.id, resource_type="user",
                            resource_id=user.id, request=request, details={"role": user.role})
    db.commit()
    return user


@router.put("/users/{user_id}/activate", response_model=UserOut)
def activate_user(user_id: int, request: Request, admin: AdminUser, db: DB):
    user = _get_user_or_404(db, user_id)
    if user.is_active:
        raise Conflict("already_active", "Account already active")
    user.is_active = True
    audit_service.log_event(db, "account_activated", user_id=admin.id, resource_type="user",
                            resource_id=user.id, request=request, details={"role": user.role})
    db.commit()
    return user


@router.get("/stats", response_model=AdminStats)
def stats(admin: AdminUser, db: DB):
    def count(*where):
        return db.scalar(select(func.count()).select_from(User).where(*where)) or 0
    return AdminStats(
        total_patients=count(User.role == Role.patient.value),
        total_doctors=count(User.role == Role.doctor.value),
        total_labs=count(User.role == Role.lab.value, User.parent_id.is_(None)),
        total_requests=db.scalar(select(func.count()).select_from(LabRequest)) or 0,
        pending_approvals=count(*_pending_filter()))


@router.get("/audit-logs", response_model=list[AuditLogOut])
def audit_logs(admin: AdminUser, db: DB, action: str | None = None, user_id: int | None = None,
               limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if user_id is not None:
        stmt = stmt.where(AuditLog.user_id == user_id)
    return db.scalars(stmt.order_by(AuditLog.id.desc()).limit(limit).offset(offset)).all()


# ---- educational content management ----
def _content_or_404(db: Session, content_id: int) -> EducationalContent:
    item = db.get(EducationalContent, content_id)
    if item is None:
        raise NotFound("content_not_found", "Content not found")
    return item


@router.get("/content", response_model=list[EducationalContentOut])
def list_content(admin: AdminUser, db: DB):
    return db.scalars(select(EducationalContent).order_by(EducationalContent.id.desc())).all()


@router.post("/content", response_model=EducationalContentOut, status_code=201)
def create_content(data: EducationalContentIn, request: Request, admin: AdminUser, db: DB):
    item = EducationalContent(**{**data.model_dump(), "video_url": str(data.video_url) if data.video_url else None})
    db.add(item)
    db.flush()
    audit_service.log_event(db, "content_created", user_id=admin.id, resource_type="content",
                            resource_id=item.id, request=request)
    db.commit()
    return item


@router.put("/content/{content_id}", response_model=EducationalContentOut)
def update_content(content_id: int, data: EducationalContentIn, request: Request, admin: AdminUser, db: DB):
    item = _content_or_404(db, content_id)
    for k, v in data.model_dump().items():
        setattr(item, k, v)
    item.video_url = str(data.video_url) if data.video_url else None
    audit_service.log_event(db, "content_updated", user_id=admin.id, resource_type="content",
                            resource_id=item.id, request=request)
    db.commit()
    return item


@router.delete("/content/{content_id}", status_code=204)
def delete_content(content_id: int, request: Request, admin: AdminUser, db: DB):
    item = _content_or_404(db, content_id)
    db.delete(item)
    audit_service.log_event(db, "content_deleted", user_id=admin.id, resource_type="content",
                            resource_id=content_id, request=request)
    db.commit()
