from fastapi import Request
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.models import DoctorProfile, LabProfile, PatientProfile, User
from backend.models.enums import Role
from backend.schemas.auth import RegisterDoctor, RegisterLab, RegisterPatient
from backend.security.jwt import create_access_token
from backend.security.password import dummy_hash, hash_password, verify_password
from backend.security.permissions import account_problem
from backend.services.audit_service import log_event
from backend.utils.exceptions import BadRequest, Conflict, Forbidden, Unauthorized
from backend.utils.helpers import generate_patient_code_candidate


def _unique_patient_code(db: Session) -> str:
    for _ in range(25):
        code = generate_patient_code_candidate()
        if db.scalar(select(PatientProfile.id).where(PatientProfile.patient_code == code)) is None:
            return code
    raise RuntimeError("Could not generate a unique patient code")


def register_user(db: Session, data: RegisterPatient | RegisterDoctor | RegisterLab,
                  request: Request | None = None) -> User:
    username, email = data.username.lower(), str(data.email).lower()
    if db.scalar(select(User.id).where(or_(User.username == username, User.email == email))):
        raise Conflict("account_exists", "Username or email already in use")

    # Role comes from the validated schema (patient/doctor/lab only). Approval is decided here,
    # never by the client.
    user = User(username=username, email=email, hashed_password=hash_password(data.password),
                role=data.role, is_active=True, is_approved=(data.role == Role.patient.value))
    try:
        db.add(user)
        db.flush()
        if isinstance(data, RegisterPatient):
            db.add(PatientProfile(user_id=user.id, patient_code=_unique_patient_code(db),
                                  full_name=data.full_name, birth_year=data.birth_year,
                                  gender=data.gender, phone=data.phone))
        elif isinstance(data, RegisterDoctor):
            db.add(DoctorProfile(user_id=user.id, full_name=data.full_name, specialty=data.specialty,
                                 license_number=data.license_number))
        else:
            db.add(LabProfile(user_id=user.id, lab_name=data.lab_name, address=data.address, phone=data.phone,
                              latitude=data.latitude, longitude=data.longitude, services=data.services))
        log_event(db, "user_registered", user_id=user.id, resource_type="user", resource_id=user.id,
                  request=request, details={"role": data.role})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise Conflict("account_exists", "Username, email or license number already in use")
    return user


def authenticate(db: Session, identifier: str, password: str, request: Request | None = None) -> str:
    """Returns an access token. Unknown user and wrong password give the same error."""
    ident = identifier.strip().lower()
    user = db.scalar(select(User).where(or_(User.username == ident, User.email == ident)))

    if user is None:
        verify_password(password, dummy_hash())
        log_event(db, "login_failed", request=request, details={"reason": "unknown_user"}, commit=True)
        raise Unauthorized("invalid_credentials", "Invalid credentials")
    if not verify_password(password, user.hashed_password):
        log_event(db, "login_failed", user_id=user.id, request=request,
                  details={"reason": "bad_password"}, commit=True)
        raise Unauthorized("invalid_credentials", "Invalid credentials")

    problem = account_problem(user)
    if problem == "disabled":
        log_event(db, "login_denied", user_id=user.id, request=request, details={"reason": "disabled"}, commit=True)
        raise Forbidden("account_disabled", "Account is disabled")
    if problem == "pending":
        log_event(db, "login_denied", user_id=user.id, request=request, details={"reason": "pending"}, commit=True)
        raise Forbidden("account_pending_approval", "Account is pending approval")

    log_event(db, "login_success", user_id=user.id, request=request, commit=True)
    return create_access_token(user.id)


def change_password(db: Session, user: User, current_password: str, new_password: str,
                    request: Request | None = None) -> None:
    if not verify_password(current_password, user.hashed_password):
        log_event(db, "password_change_failed", user_id=user.id, request=request, commit=True)
        # 400, NOT 401: a wrong current password is a form error and must not look like an expired session
        raise BadRequest("invalid_current_password", "Current password is incorrect")
    if verify_password(new_password, user.hashed_password):
        raise Conflict("password_unchanged", "New password must differ from the current one")
    user.hashed_password = hash_password(new_password)
    log_event(db, "password_changed", user_id=user.id, resource_type="user", resource_id=user.id, request=request)
    db.commit()
