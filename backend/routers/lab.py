from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.dependencies import get_db, require_main_lab_account, require_role
from backend.models import User
from backend.models.enums import Role
from backend.schemas.appointment import AppointmentLabView
from backend.schemas.laboratory import (LabRequestForLab, LabRequestStatusUpdate, LabResultCorrect, LabResultCreate,
                                        LabResultOut)
from backend.schemas.user import StatusUpdate, SubAccountCreate, UserOut
from backend.security.permissions import get_lab_for_user
from backend.security.password import hash_password
from backend.services import appointment_service, audit_service, laboratory_service
from backend.utils.exceptions import Conflict, NotFound

router = APIRouter(prefix="/api/lab", tags=["laboratory"])
LabStaff = Annotated[User, Depends(require_role(Role.lab))]          # main account OR technician
MainLab = Annotated[User, Depends(require_main_lab_account)]          # main account only
DB = Annotated[Session, Depends(get_db)]


@router.get("/requests", response_model=list[LabRequestForLab])
def requests_(user: LabStaff, db: DB, status: str | None = None):
    lab = get_lab_for_user(db, user)
    return [laboratory_service.lab_request_view(db, r, user.id) for r in laboratory_service.list_lab_requests(db, lab, status)]


@router.get("/requests/{request_id}", response_model=LabRequestForLab)
def request_detail(request_id: int, user: LabStaff, db: DB):
    lab = get_lab_for_user(db, user)
    return laboratory_service.lab_request_view(db, laboratory_service.get_lab_request(db, lab, request_id), user.id)


@router.put("/requests/{request_id}/status", response_model=LabRequestForLab)
def update_status(request_id: int, data: LabRequestStatusUpdate, request: Request, user: LabStaff, db: DB):
    lab = get_lab_for_user(db, user)
    lr = laboratory_service.change_status(db, user, lab, request_id, data.status, data.scheduled_at, request)
    return laboratory_service.lab_request_view(db, lr, user.id)


@router.post("/requests/{request_id}/results", response_model=LabResultOut, status_code=201)
def enter_results(request_id: int, data: LabResultCreate, request: Request, user: LabStaff, db: DB):
    return laboratory_service.enter_results(db, user, get_lab_for_user(db, user), request_id, data, request)


@router.put("/results/{result_id}/validate", response_model=LabResultOut)
def validate(result_id: int, request: Request, user: MainLab, db: DB):
    return laboratory_service.validate_result(db, user, get_lab_for_user(db, user), result_id, request)


@router.put("/results/{result_id}/transmit", response_model=LabResultOut)
def transmit(result_id: int, request: Request, user: MainLab, db: DB):
    return laboratory_service.transmit_result(db, user, get_lab_for_user(db, user), result_id, request)


@router.put("/results/{result_id}/correct", response_model=LabResultOut)
def correct(result_id: int, data: LabResultCorrect, request: Request, user: MainLab, db: DB):
    return laboratory_service.correct_result(db, user, get_lab_for_user(db, user), result_id, data, request)


@router.get("/appointments", response_model=list[AppointmentLabView])
def appointments(user: LabStaff, db: DB):
    return appointment_service.list_for(db, "lab", get_lab_for_user(db, user))


# ---- technician sub-accounts (main laboratory account only) ----
@router.post("/sub-accounts", response_model=UserOut, status_code=201)
def create_sub_account(data: SubAccountCreate, request: Request, user: MainLab, db: DB):
    username, email = data.username.lower(), str(data.email).lower()
    if db.scalar(select(User.id).where((User.username == username) | (User.email == email))):
        raise Conflict("account_exists", "Username or email already in use")
    sub = User(username=username, email=email, hashed_password=hash_password(data.password), role=Role.lab.value,
               is_active=True, is_approved=True, parent_id=user.id)  # approval inherited from the approved parent
    db.add(sub)
    db.flush()
    audit_service.log_event(db, "subaccount_created", user_id=user.id, resource_type="user", resource_id=sub.id,
                            request=request)
    db.commit()
    return sub


@router.get("/sub-accounts", response_model=list[UserOut])
def list_sub_accounts(user: MainLab, db: DB):
    return db.scalars(select(User).where(User.parent_id == user.id).order_by(User.id)).all()


@router.put("/sub-accounts/{sub_id}/status", response_model=UserOut)
def set_sub_account_status(sub_id: int, data: StatusUpdate, request: Request, user: MainLab, db: DB):
    sub = db.get(User, sub_id)
    if sub is None or sub.parent_id != user.id:  # other labs' technicians are invisible
        raise NotFound("user_not_found", "User not found")
    sub.is_active = data.is_active
    audit_service.log_event(db, "subaccount_status_changed", user_id=user.id, resource_type="user",
                            resource_id=sub.id, request=request, details={"is_active": data.is_active})
    db.commit()
    return sub
