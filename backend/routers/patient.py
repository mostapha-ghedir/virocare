from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.dependencies import get_db, require_role
from backend.models import DoctorProfile, User
from backend.models.enums import Role
from backend.schemas.appointment import AppointmentCreate, AppointmentPatientView
from backend.schemas.laboratory import PatientLabRequestOut, ResultContextOut
from backend.schemas.medical import DoctorProfileOut
from backend.schemas.patient import PatientProfileOut
from backend.security.permissions import get_patient_for_user
from backend.services import appointment_service, laboratory_service

router = APIRouter(prefix="/api/patient", tags=["patient"])
PatientUser = Annotated[User, Depends(require_role(Role.patient))]
DB = Annotated[Session, Depends(get_db)]


@router.get("/profile", response_model=PatientProfileOut)
def profile(user: PatientUser, db: DB):
    return get_patient_for_user(db, user)


@router.get("/doctors", response_model=list[DoctorProfileOut])
def doctors(user: PatientUser, db: DB):
    """Approved, active doctors a patient may request an appointment with."""
    return db.scalars(select(DoctorProfile).join(User, DoctorProfile.user_id == User.id).where(
        User.is_active.is_(True), User.is_approved.is_(True)).order_by(DoctorProfile.full_name)).all()


@router.get("/appointments", response_model=list[AppointmentPatientView])
def appointments(user: PatientUser, db: DB):
    return appointment_service.list_for(db, "patient", get_patient_for_user(db, user))


@router.post("/appointments", response_model=AppointmentPatientView, status_code=201)
def request_appointment(data: AppointmentCreate, request: Request, user: PatientUser, db: DB):
    patient = get_patient_for_user(db, user)
    appt = appointment_service.create_appointment(db, patient, data, request)
    return appointment_service.view_for(db, "patient", appt)


@router.get("/lab-requests", response_model=list[PatientLabRequestOut])
def lab_requests(user: PatientUser, db: DB):
    """The tests the patient's doctors ordered, so a laboratory visit can be booked for them."""
    return laboratory_service.patient_requests(db, get_patient_for_user(db, user))


@router.get("/results", response_model=list[ResultContextOut])
def results(user: PatientUser, db: DB):
    return laboratory_service.patient_results(db, get_patient_for_user(db, user))


@router.get("/results/{result_id}", response_model=ResultContextOut)
def result_detail(result_id: int, user: PatientUser, db: DB):
    return laboratory_service.patient_result(db, get_patient_for_user(db, user), result_id)
