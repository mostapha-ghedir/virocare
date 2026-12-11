from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from backend.dependencies import get_db, require_role
from backend.models import User
from backend.models.enums import Role
from backend.schemas.appointment import AppointmentDoctorView
from backend.schemas.laboratory import LabRequestCreate, LabRequestOut, ResultContextOut
from backend.schemas.medical import MedicalRecordCreate, MedicalRecordOut, MedicalRecordUpdate, PatientDetailOut
from backend.schemas.patient import PatientProfileOut
from backend.security.permissions import get_doctor_for_user
from backend.services import appointment_service, laboratory_service, medical_service

router = APIRouter(prefix="/api/doctor", tags=["doctor"])
DoctorUser = Annotated[User, Depends(require_role(Role.doctor))]
DB = Annotated[Session, Depends(get_db)]


@router.get("/patients", response_model=list[PatientProfileOut])
def patients(user: DoctorUser, db: DB, q: str | None = None):
    return medical_service.search_patients(db, get_doctor_for_user(db, user), q)


@router.get("/patients/{patient_id}", response_model=PatientDetailOut)
def patient_detail(patient_id: int, request: Request, user: DoctorUser, db: DB):
    patient, records = medical_service.patient_detail(db, get_doctor_for_user(db, user), patient_id, request)
    return PatientDetailOut(profile=PatientProfileOut.model_validate(patient),
                            records=[MedicalRecordOut.model_validate(r) for r in records])


@router.get("/patients/{patient_id}/results", response_model=list[ResultContextOut])
def patient_results(patient_id: int, user: DoctorUser, db: DB):
    return laboratory_service.doctor_results(db, get_doctor_for_user(db, user), patient_id)


@router.put("/patients/{patient_id}/revoke", status_code=204)
def revoke_patient(patient_id: int, request: Request, user: DoctorUser, db: DB):
    medical_service.revoke_patient(db, get_doctor_for_user(db, user), patient_id, request)


@router.post("/medical-records", response_model=MedicalRecordOut, status_code=201)
def create_record(data: MedicalRecordCreate, request: Request, user: DoctorUser, db: DB):
    return medical_service.create_record(db, get_doctor_for_user(db, user), data, request)


@router.put("/medical-records/{record_id}", response_model=MedicalRecordOut)
def update_record(record_id: int, data: MedicalRecordUpdate, request: Request, user: DoctorUser, db: DB):
    return medical_service.update_record(db, get_doctor_for_user(db, user), record_id, data, request)


@router.get("/requests", response_model=list[LabRequestOut])
def requests_(user: DoctorUser, db: DB):
    doctor = get_doctor_for_user(db, user)
    return [laboratory_service.doctor_request_view(db, r) for r in laboratory_service.list_doctor_requests(db, doctor)]


@router.post("/requests", response_model=LabRequestOut, status_code=201)
def create_request(data: LabRequestCreate, request: Request, user: DoctorUser, db: DB):
    lr = laboratory_service.create_request(db, get_doctor_for_user(db, user), data, request)
    return laboratory_service.doctor_request_view(db, lr)


@router.put("/requests/{request_id}/cancel", response_model=LabRequestOut)
def cancel_request(request_id: int, request: Request, user: DoctorUser, db: DB):
    lr = laboratory_service.doctor_cancel_request(db, get_doctor_for_user(db, user), request_id, request)
    return laboratory_service.doctor_request_view(db, lr)


@router.get("/results", response_model=list[ResultContextOut])
def results(user: DoctorUser, db: DB):
    return laboratory_service.doctor_results(db, get_doctor_for_user(db, user))


@router.put("/results/{result_id}/release", response_model=ResultContextOut)
def release_result(result_id: int, request: Request, user: DoctorUser, db: DB):
    """Release a laboratory-transmitted result to the patient (the doctor decides)."""
    result = laboratory_service.release_result(db, get_doctor_for_user(db, user), result_id, request)
    return laboratory_service.result_view(db, result)


@router.get("/appointments", response_model=list[AppointmentDoctorView])
def appointments(user: DoctorUser, db: DB):
    return appointment_service.list_for(db, "doctor", get_doctor_for_user(db, user))
