"""Appointment workflow. doctor_confirmed / lab_confirmed are the source of truth;
status is derived from them. An appointment is finalized only when BOTH parties confirmed the SAME
proposed date; changing the proposed date invalidates the other party's confirmation."""
from datetime import datetime

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import Appointment, DoctorPatient, DoctorProfile, LabProfile, LabRequest, PatientProfile, User
from backend.models.enums import AppointmentStatus as A, DoctorPatientStatus
from backend.schemas.appointment import (AppointmentCreate, AppointmentDoctorView, AppointmentLabView,
                                         AppointmentPatientView)
from backend.security.permissions import get_doctor_for_user, get_lab_for_user, get_patient_for_user
from backend.services import audit_service
from backend.services.notification_service import notify
from backend.utils.exceptions import BadRequest, Conflict, Forbidden, NotFound
from backend.utils.helpers import to_utc, utcnow


def derive_status(a: Appointment) -> str:
    if a.status == A.cancelled.value:
        return A.cancelled.value
    if a.doctor_confirmed and a.lab_confirmed and a.proposed_date:
        return A.finalized.value
    if a.lab_confirmed:
        return A.confirmed_by_lab.value
    if a.doctor_confirmed:
        return A.confirmed_by_doctor.value
    return A.pending.value


def _usable(profile) -> bool:
    return profile is not None and profile.user.is_active and profile.user.is_approved


# ---------------- creation (patient) ----------------
def create_appointment(db: Session, patient: PatientProfile, data: AppointmentCreate, request: Request | None) -> Appointment:
    doctor, lab = db.get(DoctorProfile, data.doctor_id), db.get(LabProfile, data.lab_id)
    if not _usable(doctor):
        raise NotFound("doctor_not_found", "Doctor not found")
    if not _usable(lab):
        raise NotFound("lab_not_found", "Laboratory not found")
    requested = to_utc(data.requested_date)
    if requested <= utcnow():
        raise BadRequest("date_in_past", "Requested date must be in the future")
    if data.lab_request_id is not None:
        lr = db.get(LabRequest, data.lab_request_id)
        if lr is None or lr.patient_id != patient.id or lr.doctor_id != doctor.id or lr.lab_id != lab.id:
            raise NotFound("request_not_found", "Request not found")

    appt = Appointment(patient_id=patient.id, doctor_id=doctor.id, lab_id=lab.id, lab_request_id=data.lab_request_id,
                       requested_date=requested, notes=data.notes, status=A.pending.value)
    db.add(appt)
    # The patient asking for an appointment opens an assignment request; the doctor accepts by confirming.
    link = db.scalar(select(DoctorPatient).where(DoctorPatient.doctor_id == doctor.id,
                                                  DoctorPatient.patient_id == patient.id))
    if link is None:
        db.add(DoctorPatient(doctor_id=doctor.id, patient_id=patient.id, status=DoctorPatientStatus.pending.value))
    elif link.status == DoctorPatientStatus.revoked.value:
        link.status = DoctorPatientStatus.pending.value
    db.flush()
    audit_service.log_event(db, "appointment_created", user_id=patient.user_id, resource_type="appointment",
                            resource_id=appt.id, request=request)
    notify(db, doctor.user_id, "notif_new_appointment", {"appointment_id": appt.id})
    notify(db, lab.user_id, "notif_new_appointment", {"appointment_id": appt.id})
    db.commit()
    return appt


# ---------------- party resolution (object-level authorization) ----------------
def get_for_user(db: Session, user: User, appointment_id: int) -> tuple[Appointment, str]:
    appt = db.get(Appointment, appointment_id)
    if appt is not None:
        if user.role == "doctor" and appt.doctor_id == get_doctor_for_user(db, user).id:
            return appt, "doctor"
        if user.role == "lab" and appt.lab_id == get_lab_for_user(db, user).id:
            return appt, "lab"
        if user.role == "patient" and appt.patient_id == get_patient_for_user(db, user).id:
            return appt, "patient"
    raise NotFound("appointment_not_found", "Appointment not found")


def _require_open(appt: Appointment) -> None:
    if appt.status == A.cancelled.value:
        raise Conflict("appointment_cancelled", "Appointment is cancelled")
    if appt.status == A.finalized.value:
        raise Conflict("appointment_finalized", "Appointment is already finalized")


def _doctor_link(db: Session, appt: Appointment) -> DoctorPatient | None:
    return db.scalar(select(DoctorPatient).where(DoctorPatient.doctor_id == appt.doctor_id,
                                                  DoctorPatient.patient_id == appt.patient_id))


def _other_party_user_ids(db: Session, appt: Appointment, party: str) -> list[int]:
    ids = []
    if party != "doctor":
        ids.append(db.get(DoctorProfile, appt.doctor_id).user_id)
    if party != "lab":
        ids.append(db.get(LabProfile, appt.lab_id).user_id)
    return ids


def propose(db: Session, user: User, appt: Appointment, party: str, proposed: datetime, request: Request | None) -> Appointment:
    if party == "patient":
        raise Forbidden("forbidden", "Patients cannot propose dates")
    _require_open(appt)
    new_date = to_utc(proposed)
    if new_date <= utcnow():
        raise BadRequest("date_in_past", "Proposed date must be in the future")
    if party == "doctor":
        link = _doctor_link(db, appt)
        if link is None or link.status == DoctorPatientStatus.revoked.value:
            raise Conflict("patient_revoked", "Patient assignment is revoked")
    if appt.proposed_date != new_date:
        appt.proposed_date = new_date
        appt.proposed_by = user.id
        # The proposer agrees with their own date; the OTHER party's earlier confirmation is invalidated.
        appt.doctor_confirmed = party == "doctor"
        appt.lab_confirmed = party == "lab"
        appt.confirmed_date = None
        appt.status = derive_status(appt)
        audit_service.log_event(db, "appointment_proposed", user_id=user.id, resource_type="appointment",
                                resource_id=appt.id, request=request, details={"party": party})
        for uid in _other_party_user_ids(db, appt, party) + [db.get(PatientProfile, appt.patient_id).user_id]:
            notify(db, uid, "notif_appointment_proposed", {"appointment_id": appt.id})
    db.commit()
    return appt


def confirm(db: Session, user: User, appt: Appointment, party: str, proposed: datetime, request: Request | None) -> Appointment:
    if party == "patient":
        raise Forbidden("forbidden", "Only the doctor and the laboratory confirm appointments")
    _require_open(appt)
    if appt.proposed_date is None:
        raise Conflict("no_proposed_date", "No date has been proposed yet")
    if to_utc(proposed) != appt.proposed_date:
        raise Conflict("proposed_date_changed", "The proposed date has changed; review it before confirming")
    if party == "doctor":
        link = _doctor_link(db, appt)
        if link is None or link.status == DoctorPatientStatus.revoked.value:
            raise Conflict("patient_revoked", "Patient assignment is revoked")
        if link.status == DoctorPatientStatus.pending.value:
            link.status = DoctorPatientStatus.active.value  # the doctor accepts the patient by confirming
            audit_service.log_event(db, "patient_assigned", user_id=user.id, resource_type="patient",
                                    resource_id=appt.patient_id, request=request)
        appt.doctor_confirmed = True
    else:
        appt.lab_confirmed = True
    appt.status = derive_status(appt)
    if appt.status == A.finalized.value:
        appt.confirmed_date = appt.proposed_date
    audit_service.log_event(db, "appointment_confirmed", user_id=user.id, resource_type="appointment",
                            resource_id=appt.id, request=request, details={"party": party, "status": appt.status})
    for uid in _other_party_user_ids(db, appt, party) + [db.get(PatientProfile, appt.patient_id).user_id]:
        notify(db, uid, "notif_appointment_" + ("finalized" if appt.status == A.finalized.value else "confirmed"),
               {"appointment_id": appt.id})
    db.commit()
    return appt


def cancel(db: Session, user: User, appt: Appointment, request: Request | None) -> Appointment:
    if appt.status == A.cancelled.value:
        raise Conflict("appointment_cancelled", "Appointment is already cancelled")
    appt.status = A.cancelled.value
    audit_service.log_event(db, "appointment_cancelled", user_id=user.id, resource_type="appointment",
                            resource_id=appt.id, request=request)
    db.commit()
    return appt


# ---------------- role-specific views ----------------
def view_for(db: Session, party: str, a: Appointment):
    lab, patient, doctor = db.get(LabProfile, a.lab_id), db.get(PatientProfile, a.patient_id), db.get(DoctorProfile, a.doctor_id)
    if party == "patient":
        return AppointmentPatientView.model_validate(a).model_copy(update={"doctor_name": doctor.full_name, "lab_name": lab.lab_name})
    if party == "doctor":
        return AppointmentDoctorView.model_validate(a).model_copy(
            update={"patient_name": patient.full_name, "patient_code": patient.patient_code, "lab_name": lab.lab_name})
    return AppointmentLabView.model_validate(a).model_copy(update={"patient_code": patient.patient_code})


def list_for(db: Session, party: str, profile) -> list:
    column = {"patient": Appointment.patient_id, "doctor": Appointment.doctor_id, "lab": Appointment.lab_id}[party]
    rows = db.scalars(select(Appointment).where(column == profile.id).order_by(Appointment.id.desc()))
    return [view_for(db, party, a) for a in rows]
