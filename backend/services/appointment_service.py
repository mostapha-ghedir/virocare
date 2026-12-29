"""Appointments between the patient and ONE provider (a doctor or a laboratory).

A patient normally sees the doctor first and the laboratory afterwards, so these are two independent appointments:
  consultation = patient <-> doctor      lab_visit = patient <-> laboratory (optionally for one of their lab requests)
An appointment is final only when the patient AND the provider confirmed the SAME proposed date; changing the date
resets the confirmation of everybody else (the proposer agrees with their own date)."""
from datetime import datetime

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import Appointment, DoctorPatient, DoctorProfile, LabProfile, LabRequest, PatientProfile, User
from backend.models.enums import AppointmentStatus as A, DoctorPatientStatus
from backend.schemas.appointment import AppointmentCreate, AppointmentDoctorView, AppointmentLabView, AppointmentPatientView
from backend.security.permissions import get_doctor_for_user, get_lab_for_user, get_patient_for_user
from backend.services import audit_service
from backend.services.notification_service import notify
from backend.utils.exceptions import BadRequest, Conflict, NotFound
from backend.utils.helpers import to_utc, utcnow

BOOKABLE_REQUEST_STATUSES = ("requested", "approved_by_lab", "scheduled")


def provider_confirmed(a: Appointment) -> bool:
    return a.doctor_confirmed if a.kind == "consultation" else a.lab_confirmed


def derive_status(a: Appointment) -> str:
    if a.status == A.cancelled.value:
        return A.cancelled.value
    if a.patient_confirmed and provider_confirmed(a) and a.proposed_date:
        return A.finalized.value
    if provider_confirmed(a):                      # the provider agreed / proposed: the patient has to answer
        return A.confirmed_by_doctor.value if a.kind == "consultation" else A.confirmed_by_lab.value
    return A.pending.value                         # the patient asked: the provider has to answer


def _set_confirmation(a: Appointment, party: str) -> None:
    """Only `party` agrees with the current proposal; everybody else must confirm again."""
    a.patient_confirmed, a.doctor_confirmed, a.lab_confirmed = party == "patient", party == "doctor", party == "lab"


def _usable(profile) -> bool:
    return profile is not None and profile.user.is_active and profile.user.is_approved


def _provider_user_id(db: Session, a: Appointment) -> int:
    return db.get(DoctorProfile, a.doctor_id).user_id if a.kind == "consultation" else db.get(LabProfile, a.lab_id).user_id


def _others(db: Session, a: Appointment, party: str) -> list[int]:
    """User ids to notify: the patient and the provider's main account, except the acting side."""
    ids = []
    if party != "patient":
        ids.append(db.get(PatientProfile, a.patient_id).user_id)
    if party == "patient":
        ids.append(_provider_user_id(db, a))
    return ids


# ---------------- creation (patient) ----------------
def create_appointment(db: Session, patient: PatientProfile, data: AppointmentCreate, request: Request | None) -> Appointment:
    requested = to_utc(data.requested_date)
    if requested <= utcnow():
        raise BadRequest("date_in_past", "Requested date must be in the future")
    doctor_id = lab_id = None
    if data.kind == "consultation":
        doctor = db.get(DoctorProfile, data.doctor_id)
        if not _usable(doctor):
            raise NotFound("doctor_not_found", "Doctor not found")
        doctor_id = doctor.id
    else:
        lab = db.get(LabProfile, data.lab_id)
        if not _usable(lab):
            raise NotFound("lab_not_found", "Laboratory not found")
        lab_id = lab.id
        if data.lab_request_id is not None:
            lr = db.get(LabRequest, data.lab_request_id)
            if lr is None or lr.patient_id != patient.id or lr.lab_id != lab.id:
                raise NotFound("request_not_found", "Request not found")
            if lr.status not in BOOKABLE_REQUEST_STATUSES:
                raise Conflict("request_not_bookable", "A visit can only be booked before the sample is collected")

    # The patient proposes the date and agrees with it; the provider answers (confirm, or propose another date).
    appt = Appointment(kind=data.kind, patient_id=patient.id, doctor_id=doctor_id, lab_id=lab_id, lab_request_id=data.lab_request_id,
                       requested_date=requested, proposed_date=requested, proposed_by=patient.user_id, patient_confirmed=True,
                       notes=data.notes, status=A.pending.value)
    db.add(appt)
    if data.kind == "consultation":
        # asking for a consultation opens an assignment request; the doctor accepts by confirming a date
        link = db.scalar(select(DoctorPatient).where(DoctorPatient.doctor_id == doctor_id, DoctorPatient.patient_id == patient.id))
        if link is None:
            db.add(DoctorPatient(doctor_id=doctor_id, patient_id=patient.id, status=DoctorPatientStatus.pending.value))
        elif link.status == DoctorPatientStatus.revoked.value:
            link.status = DoctorPatientStatus.pending.value
    db.flush()
    audit_service.log_event(db, "appointment_created", user_id=patient.user_id, resource_type="appointment", resource_id=appt.id,
                            request=request, details={"kind": data.kind})
    notify(db, _provider_user_id(db, appt), "notif_new_appointment", {"appointment_id": appt.id})
    db.commit()
    return appt


# ---------------- party resolution (object-level authorization) ----------------
def get_for_user(db: Session, user: User, appointment_id: int) -> tuple[Appointment, str]:
    """Returns (appointment, party) where party is 'patient', 'doctor' or 'lab'. Anyone else gets 404.
    A doctor is only party to consultations, a laboratory only to lab visits."""
    appt = db.get(Appointment, appointment_id)
    if appt is not None:
        if user.role == "patient" and appt.patient_id == get_patient_for_user(db, user).id:
            return appt, "patient"
        if user.role == "doctor" and appt.kind == "consultation" and appt.doctor_id == get_doctor_for_user(db, user).id:
            return appt, "doctor"
        if user.role == "lab" and appt.kind == "lab_visit" and appt.lab_id == get_lab_for_user(db, user).id:
            return appt, "lab"
    raise NotFound("appointment_not_found", "Appointment not found")


def _require_open(appt: Appointment) -> None:
    if appt.status == A.cancelled.value:
        raise Conflict("appointment_cancelled", "Appointment is cancelled")
    if appt.status == A.finalized.value:
        raise Conflict("appointment_finalized", "Appointment is already finalized")


def _doctor_link(db: Session, appt: Appointment) -> DoctorPatient | None:
    return db.scalar(select(DoctorPatient).where(DoctorPatient.doctor_id == appt.doctor_id, DoctorPatient.patient_id == appt.patient_id))


def _check_assignment(db: Session, appt: Appointment, party: str) -> DoctorPatient | None:
    if party == "doctor":
        link = _doctor_link(db, appt)
        if link is None or link.status == DoctorPatientStatus.revoked.value:
            raise Conflict("patient_revoked", "Patient assignment is revoked")
        return link
    return None


def propose(db: Session, user: User, appt: Appointment, party: str, proposed: datetime, request: Request | None) -> Appointment:
    _require_open(appt)
    new_date = to_utc(proposed)
    if new_date <= utcnow():
        raise BadRequest("date_in_past", "Proposed date must be in the future")
    _check_assignment(db, appt, party)
    if appt.proposed_date != new_date:
        appt.proposed_date, appt.proposed_by, appt.confirmed_date = new_date, user.id, None
        _set_confirmation(appt, party)                       # the proposer agrees; the other side must answer
        appt.status = derive_status(appt)
        audit_service.log_event(db, "appointment_proposed", user_id=user.id, resource_type="appointment", resource_id=appt.id,
                                request=request, details={"party": party, "kind": appt.kind})
        for uid in _others(db, appt, party):
            notify(db, uid, "notif_appointment_proposed", {"appointment_id": appt.id})
    db.commit()
    return appt


def confirm(db: Session, user: User, appt: Appointment, party: str, proposed: datetime, request: Request | None) -> Appointment:
    _require_open(appt)
    if appt.proposed_date is None:
        raise Conflict("no_proposed_date", "No date has been proposed yet")
    if to_utc(proposed) != appt.proposed_date:
        raise Conflict("proposed_date_changed", "The proposed date has changed; review it before confirming")
    already = {"patient": appt.patient_confirmed, "doctor": appt.doctor_confirmed, "lab": appt.lab_confirmed}[party]
    if already:
        raise Conflict("already_confirmed", "You already confirmed this date")
    link = _check_assignment(db, appt, party)
    if link is not None and link.status == DoctorPatientStatus.pending.value:
        link.status = DoctorPatientStatus.active.value      # the doctor accepts the patient by confirming a date
        audit_service.log_event(db, "patient_assigned", user_id=user.id, resource_type="patient", resource_id=appt.patient_id, request=request)
    if party == "patient":
        appt.patient_confirmed = True
    elif party == "doctor":
        appt.doctor_confirmed = True
    else:
        appt.lab_confirmed = True
    appt.status = derive_status(appt)
    if appt.status == A.finalized.value:
        appt.confirmed_date = appt.proposed_date
    audit_service.log_event(db, "appointment_confirmed", user_id=user.id, resource_type="appointment", resource_id=appt.id, request=request,
                            details={"party": party, "status": appt.status, "kind": appt.kind})
    key = "notif_appointment_finalized" if appt.status == A.finalized.value else "notif_appointment_confirmed"
    for uid in _others(db, appt, party):
        notify(db, uid, key, {"appointment_id": appt.id})
    db.commit()
    return appt


def cancel(db: Session, user: User, appt: Appointment, request: Request | None) -> Appointment:
    if appt.status == A.cancelled.value:
        raise Conflict("appointment_cancelled", "Appointment is already cancelled")
    appt.status = A.cancelled.value
    audit_service.log_event(db, "appointment_cancelled", user_id=user.id, resource_type="appointment", resource_id=appt.id, request=request)
    db.commit()
    return appt


# ---------------- role-specific views ----------------
def view_for(db: Session, party: str, a: Appointment):
    patient = db.get(PatientProfile, a.patient_id)
    lr = db.get(LabRequest, a.lab_request_id) if a.lab_request_id else None
    test = lr.test_type if lr else None
    if party == "patient":
        doctor = db.get(DoctorProfile, a.doctor_id) if a.kind == "consultation" and a.doctor_id else None
        lab = db.get(LabProfile, a.lab_id) if a.kind == "lab_visit" and a.lab_id else None
        return AppointmentPatientView.model_validate(a).model_copy(update={
            "doctor_id": doctor.id if doctor else None, "doctor_name": doctor.full_name if doctor else None,
            "lab_id": lab.id if lab else None, "lab_name": lab.lab_name if lab else None, "request_test_type": test})
    if party == "doctor":
        return AppointmentDoctorView.model_validate(a).model_copy(update={"patient_name": patient.full_name, "patient_code": patient.patient_code})
    return AppointmentLabView.model_validate(a).model_copy(update={"patient_code": patient.patient_code, "request_test_type": test})


def list_for(db: Session, party: str, profile) -> list:
    if party == "patient":
        stmt = select(Appointment).where(Appointment.patient_id == profile.id)
    elif party == "doctor":
        stmt = select(Appointment).where(Appointment.doctor_id == profile.id, Appointment.kind == "consultation")
    else:
        stmt = select(Appointment).where(Appointment.lab_id == profile.id, Appointment.kind == "lab_visit")
    return [view_for(db, party, a) for a in db.scalars(stmt.order_by(Appointment.id.desc()))]
