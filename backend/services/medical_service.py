from fastapi import Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backend.models import DoctorPatient, DoctorProfile, MedicalRecord, PatientProfile
from backend.models.enums import DoctorPatientStatus
from backend.schemas.medical import MedicalRecordCreate, MedicalRecordUpdate
from backend.security.permissions import assert_doctor_assigned
from backend.services import audit_service
from backend.utils.exceptions import Conflict, NotFound


def search_patients(db: Session, doctor: DoctorProfile, q: str | None = None) -> list[PatientProfile]:
    stmt = (select(PatientProfile)
            .join(DoctorPatient, DoctorPatient.patient_id == PatientProfile.id)
            .where(DoctorPatient.doctor_id == doctor.id, DoctorPatient.status == DoctorPatientStatus.active.value))
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(PatientProfile.full_name).like(like),
                              func.lower(PatientProfile.patient_code).like(like)))
    return list(db.scalars(stmt.order_by(PatientProfile.full_name)))


def get_assigned_patient(db: Session, doctor: DoctorProfile, patient_id: int) -> PatientProfile:
    assert_doctor_assigned(db, doctor, patient_id)
    return db.get(PatientProfile, patient_id)


def list_records(db: Session, doctor: DoctorProfile, patient_id: int) -> list[MedicalRecord]:
    """A doctor sees only the records THEY authored, for patients currently assigned to them."""
    assert_doctor_assigned(db, doctor, patient_id)
    return list(db.scalars(select(MedicalRecord).where(
        MedicalRecord.patient_id == patient_id, MedicalRecord.doctor_id == doctor.id
    ).order_by(MedicalRecord.id.desc())))


def patient_detail(db: Session, doctor: DoctorProfile, patient_id: int, request: Request | None):
    patient = get_assigned_patient(db, doctor, patient_id)
    records = list_records(db, doctor, patient_id)
    audit_service.log_event(db, "medical_record_accessed", user_id=doctor.user_id, resource_type="patient",
                            resource_id=patient.id, request=request, commit=True)
    return patient, records


def create_record(db: Session, doctor: DoctorProfile, data: MedicalRecordCreate, request: Request | None) -> MedicalRecord:
    assert_doctor_assigned(db, doctor, data.patient_id)
    rec = MedicalRecord(patient_id=data.patient_id, doctor_id=doctor.id, diagnosis=data.diagnosis, notes=data.notes)
    db.add(rec)
    db.flush()
    audit_service.log_event(db, "medical_record_created", user_id=doctor.user_id, resource_type="medical_record",
                            resource_id=rec.id, request=request)
    db.commit()
    return rec


def update_record(db: Session, doctor: DoctorProfile, record_id: int, data: MedicalRecordUpdate,
                  request: Request | None) -> MedicalRecord:
    rec = db.get(MedicalRecord, record_id)
    if rec is None or rec.doctor_id != doctor.id:
        raise NotFound("record_not_found", "Medical record not found")
    assert_doctor_assigned(db, doctor, rec.patient_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        if value is None and field == "diagnosis":
            continue
        setattr(rec, field, value)
    audit_service.log_event(db, "medical_record_updated", user_id=doctor.user_id, resource_type="medical_record",
                            resource_id=rec.id, request=request)
    db.commit()
    return rec


def revoke_patient(db: Session, doctor: DoctorProfile, patient_id: int, request: Request | None) -> None:
    link = db.scalar(select(DoctorPatient).where(DoctorPatient.doctor_id == doctor.id,
                                                  DoctorPatient.patient_id == patient_id))
    if link is None:
        raise NotFound("patient_not_found", "Patient not found")
    if link.status == DoctorPatientStatus.revoked.value:
        raise Conflict("already_revoked", "Assignment already revoked")
    link.status = DoctorPatientStatus.revoked.value
    audit_service.log_event(db, "patient_unassigned", user_id=doctor.user_id, resource_type="patient",
                            resource_id=patient_id, request=request)
    db.commit()
