"""Lab request state machine, result entry / validation / transmission / correction."""
import json

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import (DoctorPatient, DoctorProfile, LabProfile, LabRequest, LabResult, LabResultRevision,
                            PatientProfile, User)
from backend.models.enums import DoctorPatientStatus, LabRequestStatus as S
from backend.schemas.laboratory import (LabRequestCreate, LabRequestForLab, LabResultCorrect, LabResultCreate,
                                        LabResultOut, PatientLabRequestOut, ResultContextOut)
from backend.security.permissions import assert_doctor_assigned, assert_lab_owns_request
from backend.services import audit_service, thread_events
from backend.services.notification_service import notify
from backend.utils.exceptions import BadRequest, Conflict, Forbidden, NotFound
from backend.utils.helpers import to_utc, utcnow
from backend.utils.identity_guard import assert_no_identifiers

# Transitions a lab user may request explicitly via PUT /status.
MANUAL_TRANSITIONS: dict[S, set[S]] = {
    S.requested: {S.approved_by_lab, S.cancelled},
    S.approved_by_lab: {S.scheduled, S.cancelled},
    S.scheduled: {S.scheduled, S.sample_collected, S.cancelled},      # scheduled -> scheduled = new date (re-scheduling)
    S.sample_collected: {S.in_progress, S.cancelled},
    S.in_progress: {S.cancelled},
    S.validated: set(), S.transmitted: set(), S.cancelled: set(),
}
# Transitions only reachable through dedicated, audited operations (validate / transmit / correct).
SYSTEM_TRANSITIONS: dict[S, set[S]] = {
    S.sample_collected: {S.scheduled},       # only through a laboratory 'recollection_needed' issue report
    S.in_progress: {S.validated, S.scheduled},
    S.validated: {S.transmitted, S.in_progress},
    S.transmitted: {S.in_progress},
}
DEDICATED_ONLY = {S.requested, S.validated, S.transmitted}

# Which measurements each test type may contain.
FIELDS_BY_TEST = {
    "hiv_viral_load": {"viral_load_hiv", "hiv_below_detection"},
    "cd4": {"cd4_count"},
    "hbv_dna": {"hbv_dna", "hbv_below_detection"},
    "hcv_rna": {"hcv_rna", "hcv_below_detection"},
}
FIELDS_BY_TEST["full_panel"] = set().union(*FIELDS_BY_TEST.values())
MEASURE_FIELDS = ["viral_load_hiv", "hiv_below_detection", "cd4_count", "hbv_dna", "hbv_below_detection",
                  "hcv_rna", "hcv_below_detection"]
_DEFAULTS = {f: (False if f.endswith("_below_detection") else None) for f in MEASURE_FIELDS}


def can_transition(current: str, new: str, manual: bool) -> bool:
    table = MANUAL_TRANSITIONS if manual else {**MANUAL_TRANSITIONS, **{
        k: MANUAL_TRANSITIONS.get(k, set()) | v for k, v in SYSTEM_TRANSITIONS.items()}}
    return S(new) in table.get(S(current), set())


def _set_status(db: Session, lab_request: LabRequest, new: S, *, manual: bool, user: User, request: Request | None,
                action: str = "lab_request_status_changed") -> None:
    old = lab_request.status
    if not can_transition(old, new.value, manual):
        raise Conflict("invalid_status_transition", f"Cannot move from {old} to {new.value}")
    lab_request.status = new.value
    audit_service.log_event(db, action, user_id=user.id, resource_type="lab_request", resource_id=lab_request.id,
                            request=request, details={"from": old, "to": new.value})
    thread_events.add_system_event(db, lab_request, "status_changed", {"from": old, "to": new.value}, user.id)


# ---------------- doctor side ----------------
def create_request(db: Session, doctor: DoctorProfile, data: LabRequestCreate, request: Request | None) -> LabRequest:
    assert_doctor_assigned(db, doctor, data.patient_id)
    lab = db.get(LabProfile, data.lab_id)
    if lab is None or not (lab.user.is_active and lab.user.is_approved):
        raise NotFound("lab_not_found", "Laboratory not found")
    assert_no_identifiers(data.clinical_notes, db.get(PatientProfile, data.patient_id))      # the lab must stay blind to identity
    lr = LabRequest(doctor_id=doctor.id, patient_id=data.patient_id, lab_id=lab.id, test_type=data.test_type,
                    clinical_notes=data.clinical_notes, status=S.requested.value)
    db.add(lr)
    db.flush()
    thread_events.add_system_event(db, lr, "request_created", {"test_type": data.test_type}, doctor.user_id)
    audit_service.log_event(db, "lab_request_created", user_id=doctor.user_id, resource_type="lab_request",
                            resource_id=lr.id, request=request, details={"test_type": data.test_type})
    notify(db, lab.user_id, "notif_new_lab_request", {"request_id": lr.id})
    db.commit()
    return lr


def doctor_cancel_request(db: Session, doctor: DoctorProfile, request_id: int, request: Request | None) -> LabRequest:
    lr = db.get(LabRequest, request_id)
    if lr is None or lr.doctor_id != doctor.id:
        raise NotFound("request_not_found", "Request not found")
    if lr.status not in (S.requested.value, S.approved_by_lab.value):
        raise Conflict("cannot_cancel", "Request can no longer be cancelled by the doctor")
    _set_status(db, lr, S.cancelled, manual=True, user=doctor.user, request=request, action="lab_request_cancelled")
    db.commit()
    return lr


def list_doctor_requests(db: Session, doctor: DoctorProfile) -> list[LabRequest]:
    return list(db.scalars(select(LabRequest).where(LabRequest.doctor_id == doctor.id).order_by(LabRequest.id.desc())))


def doctor_request_view(db: Session, lr: LabRequest, viewer_user_id: int | None = None):
    from backend.schemas.laboratory import LabRequestOut
    patient, lab = db.get(PatientProfile, lr.patient_id), db.get(LabProfile, lr.lab_id)
    out = LabRequestOut.model_validate(lr)
    out.patient_name, out.patient_code, out.lab_name = patient.full_name, patient.patient_code, lab.lab_name
    out.result_id = lr.result.id if lr.result else None
    out.awaiting = lr.awaiting
    out.unread_messages = thread_events.unread_count(db, viewer_user_id, lr.id, "doctor") if viewer_user_id else 0
    return out


# ---------------- lab side ----------------
def list_lab_requests(db: Session, lab: LabProfile, status: str | None = None) -> list[LabRequest]:
    stmt = select(LabRequest).where(LabRequest.lab_id == lab.id)
    if status:
        stmt = stmt.where(LabRequest.status == status)
    return list(db.scalars(stmt.order_by(LabRequest.id.desc())))


def lab_request_view(db: Session, lr: LabRequest, viewer_user_id: int | None = None) -> LabRequestForLab:
    patient = db.get(PatientProfile, lr.patient_id)
    return LabRequestForLab(
        id=lr.id, patient_code=patient.patient_code, test_type=lr.test_type, status=lr.status,
        clinical_notes=lr.clinical_notes, requested_at=lr.requested_at, scheduled_at=lr.scheduled_at,
        updated_at=lr.updated_at,
        result=LabResultOut.model_validate(lr.result) if lr.result else None,
        revision_count=len(lr.result.revisions) if lr.result else 0, awaiting=lr.awaiting,
        unread_messages=thread_events.unread_count(db, viewer_user_id, lr.id, "lab") if viewer_user_id else 0)


def get_lab_request(db: Session, lab: LabProfile, request_id: int) -> LabRequest:
    return assert_lab_owns_request(lab, db.get(LabRequest, request_id))


def change_status(db: Session, user: User, lab: LabProfile, request_id: int, new_status: str, scheduled_at,
                  request: Request | None) -> LabRequest:
    lr = get_lab_request(db, lab, request_id)
    new = S(new_status)
    if new in DEDICATED_ONLY:
        raise BadRequest("status_requires_dedicated_endpoint", "Use the dedicated endpoint for this status")
    if new == S.cancelled and user.is_sub_account:
        raise Forbidden("forbidden", "Technicians cannot cancel requests")
    if new == S.scheduled:
        if scheduled_at is None:
            raise BadRequest("scheduled_at_required", "A date is required to schedule")
        if to_utc(scheduled_at) <= utcnow():
            raise BadRequest("date_in_past", "Scheduled date must be in the future")
    _set_status(db, lr, new, manual=True, user=user, request=request)
    if new == S.scheduled:
        lr.scheduled_at = to_utc(scheduled_at)
    doctor = db.get(DoctorProfile, lr.doctor_id)
    notify(db, doctor.user_id, "notif_request_status", {"request_id": lr.id, "status": new.value})
    db.commit()
    return lr


def _check_fields(test_type: str, data: LabResultCreate) -> None:
    allowed = FIELDS_BY_TEST[test_type]
    for field in MEASURE_FIELDS:
        if getattr(data, field) != _DEFAULTS[field] and field not in allowed:
            raise BadRequest("result_not_requested", f"{field} was not requested for test {test_type}")


def enter_results(db: Session, user: User, lab: LabProfile, request_id: int, data: LabResultCreate,
                  request: Request | None) -> LabResult:
    lr = get_lab_request(db, lab, request_id)
    if lr.status != S.in_progress.value:
        raise Conflict("request_not_in_progress", "Results can only be entered while the request is in progress")
    _check_fields(lr.test_type, data)
    values = {f: getattr(data, f) for f in MEASURE_FIELDS}
    result = lr.result
    if result is None:
        result = LabResult(lab_request_id=lr.id, entered_by=user.id, **values)
        db.add(result)
        action = "lab_result_created"
    else:
        if result.validated_at is not None:
            raise Conflict("result_already_validated", "Validated results can only be changed through a correction")
        for f, v in values.items():
            setattr(result, f, v)
        action = "lab_result_updated"
    db.flush()
    audit_service.log_event(db, action, user_id=user.id, resource_type="lab_result", resource_id=result.id,
                            request=request)
    db.commit()
    return result


def _get_result_for_lab(db: Session, lab: LabProfile, result_id: int) -> tuple[LabResult, LabRequest]:
    result = db.get(LabResult, result_id)
    if result is None:
        raise NotFound("result_not_found", "Result not found")
    lr = result.lab_request
    if lr.lab_id != lab.id:
        raise NotFound("result_not_found", "Result not found")
    return result, lr


def validate_result(db: Session, user: User, lab: LabProfile, result_id: int, request: Request | None) -> LabResult:
    result, lr = _get_result_for_lab(db, lab, result_id)
    if lr.status != S.in_progress.value or result.validated_at is not None:
        raise Conflict("result_not_validatable", "Result is not awaiting validation")
    _set_status(db, lr, S.validated, manual=False, user=user, request=request, action="lab_request_status_changed")
    result.validated_by, result.validated_at = user.id, utcnow()
    audit_service.log_event(db, "lab_result_validated", user_id=user.id, resource_type="lab_result",
                            resource_id=result.id, request=request)
    db.commit()
    return result


def transmit_result(db: Session, user: User, lab: LabProfile, result_id: int, request: Request | None) -> LabResult:
    result, lr = _get_result_for_lab(db, lab, result_id)
    if lr.status != S.validated.value or result.validated_at is None:
        raise Conflict("result_not_validated", "Only validated results can be transmitted")
    _set_status(db, lr, S.transmitted, manual=False, user=user, request=request)
    result.transmitted_at = utcnow()
    # The result goes to the prescribing doctor AND to the patient at the same moment (the patient has a right to their own
    # results). The laboratory never learns who the patient is: the platform resolves request -> patient internally.
    result.released_at, result.released_by = result.transmitted_at, user.id
    audit_service.log_event(db, "lab_result_transmitted", user_id=user.id, resource_type="lab_result",
                            resource_id=result.id, request=request, details={"to": ["doctor", "patient"]})
    doctor = db.get(DoctorProfile, lr.doctor_id)
    patient = db.get(PatientProfile, lr.patient_id)
    notify(db, doctor.user_id, "notif_result_available", {"result_id": result.id})
    notify(db, patient.user_id, "notif_result_ready", {"result_id": result.id})
    db.commit()
    return result


def correct_result(db: Session, user: User, lab: LabProfile, result_id: int, data: LabResultCorrect,
                   request: Request | None) -> LabResult:
    """Correcting a validated/transmitted result never overwrites silently: the previous values are
    stored as a revision, validation/transmission are cleared, and the request returns to
    'in_progress' so the corrected result must be re-validated and re-transmitted."""
    result, lr = _get_result_for_lab(db, lab, result_id)
    if result.validated_at is None or lr.status not in (S.validated.value, S.transmitted.value):
        raise Conflict("result_not_correctable", "Only validated results need a correction")
    _check_fields(lr.test_type, data)
    previous = {f: getattr(result, f) for f in MEASURE_FIELDS}
    previous.update(validated_by=result.validated_by,
                    validated_at=result.validated_at.isoformat(),
                    transmitted_at=result.transmitted_at.isoformat() if result.transmitted_at else None)
    number = len(result.revisions) + 1
    db.add(LabResultRevision(result_id=result.id, revision_number=number, previous_values=json.dumps(previous),
                             reason=data.reason, revised_by=user.id))
    for f in MEASURE_FIELDS:
        setattr(result, f, getattr(data, f))
    result.validated_by = result.validated_at = result.transmitted_at = None
    result.released_at = result.released_by = None   # withdrawn from the patient too until it is validated and transmitted again
    _set_status(db, lr, S.in_progress, manual=False, user=user, request=request)
    thread_events.add_system_event(db, lr, "result_corrected", {"revision": number}, user.id)
    audit_service.log_event(db, "lab_result_corrected", user_id=user.id, resource_type="lab_result",
                            resource_id=result.id, request=request, details={"revision": number})
    db.commit()
    return result


# ---------------- result visibility ----------------
def _context(db: Session, result: LabResult) -> ResultContextOut:
    lr = result.lab_request
    lab, patient = db.get(LabProfile, lr.lab_id), db.get(PatientProfile, lr.patient_id)
    out = ResultContextOut.model_validate(result)
    out.test_type, out.lab_name = lr.test_type, lab.lab_name
    out.patient_id, out.patient_code = patient.id, patient.patient_code
    return out


def patient_results(db: Session, patient: PatientProfile) -> list[ResultContextOut]:
    """Only results the lab TRANSMITTED and the prescribing doctor RELEASED to the patient."""
    rows = db.scalars(select(LabResult).join(LabRequest, LabResult.lab_request_id == LabRequest.id).where(
        LabRequest.patient_id == patient.id, LabRequest.status == S.transmitted.value,
        LabResult.transmitted_at.is_not(None), LabResult.released_at.is_not(None)).order_by(LabResult.transmitted_at))
    return [_context(db, r) for r in rows]


def patient_result(db: Session, patient: PatientProfile, result_id: int) -> ResultContextOut:
    for r in patient_results(db, patient):
        if r.id == result_id:
            return r
    raise NotFound("result_not_found", "Result not found")


def doctor_results(db: Session, doctor: DoctorProfile, patient_id: int | None = None) -> list[ResultContextOut]:
    """Transmitted results of requests made by this doctor for patients CURRENTLY assigned to them."""
    if patient_id is not None:
        assert_doctor_assigned(db, doctor, patient_id)
    assigned = select(DoctorPatient.patient_id).where(
        DoctorPatient.doctor_id == doctor.id, DoctorPatient.status == DoctorPatientStatus.active.value)
    stmt = select(LabResult).join(LabRequest, LabResult.lab_request_id == LabRequest.id).where(
        LabRequest.doctor_id == doctor.id, LabRequest.patient_id.in_(assigned),
        LabRequest.status == S.transmitted.value, LabResult.transmitted_at.is_not(None))
    if patient_id is not None:
        stmt = stmt.where(LabRequest.patient_id == patient_id)
    return [_context(db, r) for r in db.scalars(stmt.order_by(LabResult.transmitted_at))]


def request_recollection(db: Session, user: User, lr: LabRequest, request: Request | None) -> None:
    """The laboratory asks for a new sample: the request goes back to 'scheduled' (to be re-planned)."""
    if lr.status not in (S.sample_collected.value, S.in_progress.value) or (lr.result and lr.result.validated_at):
        raise Conflict("recollection_not_possible", "A new sample can only be requested before the results are validated")
    _set_status(db, lr, S.scheduled, manual=False, user=user, request=request)
    lr.scheduled_at = None


def patient_requests(db: Session, patient: PatientProfile) -> list[PatientLabRequestOut]:
    """The patient's own lab requests (no clinical notes), newest first."""
    rows = db.scalars(select(LabRequest).where(LabRequest.patient_id == patient.id).order_by(LabRequest.id.desc()))
    out = []
    for lr in rows:
        out.append(PatientLabRequestOut(id=lr.id, test_type=lr.test_type, status=lr.status, lab_id=lr.lab_id,
                                        lab_name=db.get(LabProfile, lr.lab_id).lab_name, doctor_name=db.get(DoctorProfile, lr.doctor_id).full_name,
                                        requested_at=lr.requested_at, scheduled_at=lr.scheduled_at))
    return out
