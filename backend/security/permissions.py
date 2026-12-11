"""Authentication/authorization dependencies and object-level (anti-IDOR) helpers.

Layering of dependencies:
  get_current_user  -> valid token, user exists
  require_active_user -> + account (and parent lab) active
  require_approved_user -> + account (and parent lab) approved
  require_role(...)  -> + role allowed
Object-level checks are separate functions: a valid role is never enough.
Out-of-scope objects raise NotFound (404) rather than Forbidden, so existence is not leaked.
"""
from typing import Annotated

from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import DoctorPatient, DoctorProfile, LabProfile, LabRequest, PatientProfile, User
from backend.models.enums import DoctorPatientStatus, Role
from backend.security.jwt import decode_access_token
from backend.utils.exceptions import Forbidden, NotFound, Unauthorized

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def account_problem(user: User) -> str | None:
    """Returns None if usable, else 'disabled' or 'pending'. Sub-accounts also depend on their parent lab."""
    chain = [user] + ([user.parent] if user.parent_id and user.parent else [])
    if any(not u.is_active for u in chain):
        return "disabled"
    if any(not u.is_approved for u in chain):
        return "pending"
    return None


def get_current_user(token: Annotated[str, Depends(oauth2_scheme)], db: Annotated[Session, Depends(get_db)]) -> User:
    user = db.get(User, decode_access_token(token))
    if user is None:
        raise Unauthorized("invalid_token", "Invalid token")
    return user


def require_active_user(user: Annotated[User, Depends(get_current_user)]) -> User:
    chain = [user] + ([user.parent] if user.parent_id and user.parent else [])
    if any(not u.is_active for u in chain):
        raise Forbidden("account_disabled", "Account is disabled")
    return user


def require_approved_user(user: Annotated[User, Depends(require_active_user)]) -> User:
    if account_problem(user) == "pending":
        raise Forbidden("account_pending_approval", "Account is pending approval")
    return user


def require_role(*roles: Role):
    allowed = {r.value for r in roles}

    def dependency(user: Annotated[User, Depends(require_approved_user)]) -> User:
        if user.role not in allowed:
            raise Forbidden("forbidden", "Insufficient permissions")
        return user

    return dependency


def require_main_lab_account(user: Annotated[User, Depends(require_role(Role.lab))]) -> User:
    """Only the main laboratory account (not technician sub-accounts)."""
    if user.is_sub_account:
        raise Forbidden("forbidden", "Only the main laboratory account can do this")
    return user


# ---- scope resolvers -------------------------------------------------------------------

def get_patient_for_user(db: Session, user: User) -> PatientProfile:
    profile = db.scalar(select(PatientProfile).where(PatientProfile.user_id == user.id))
    if profile is None:
        raise Forbidden("forbidden", "Insufficient permissions")
    return profile


def get_doctor_for_user(db: Session, user: User) -> DoctorProfile:
    profile = db.scalar(select(DoctorProfile).where(DoctorProfile.user_id == user.id))
    if profile is None:
        raise Forbidden("forbidden", "Insufficient permissions")
    return profile


def get_lab_for_user(db: Session, user: User) -> LabProfile:
    """Main lab -> own profile; technician sub-account -> its parent's profile (inherited scope)."""
    owner_id = user.parent_id if user.is_sub_account else user.id
    profile = db.scalar(select(LabProfile).where(LabProfile.user_id == owner_id))
    if profile is None:
        raise Forbidden("forbidden", "Insufficient permissions")
    return profile


# ---- object-level checks ---------------------------------------------------------------

def doctor_has_patient(db: Session, doctor: DoctorProfile, patient_id: int) -> bool:
    return db.scalar(select(DoctorPatient.id).where(
        DoctorPatient.doctor_id == doctor.id,
        DoctorPatient.patient_id == patient_id,
        DoctorPatient.status == DoctorPatientStatus.active.value)) is not None


def assert_doctor_assigned(db: Session, doctor: DoctorProfile, patient_id: int) -> None:
    if not doctor_has_patient(db, doctor, patient_id):
        raise NotFound("patient_not_found", "Patient not found")


def assert_lab_owns_request(lab: LabProfile, lab_request: LabRequest | None) -> LabRequest:
    if lab_request is None or lab_request.lab_id != lab.id:
        raise NotFound("request_not_found", "Request not found")
    return lab_request


def assert_patient_owns(patient: PatientProfile, owner_patient_id: int | None) -> None:
    if owner_patient_id != patient.id:
        raise NotFound("not_found", "Resource not found")
