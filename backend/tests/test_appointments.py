"""Doctor consultations and laboratory visits are SEPARATE appointments between the patient and ONE provider.
Final = the patient AND the provider confirmed the same date."""
import pytest
from sqlalchemy import select

from backend.models import AuditLog, DoctorPatient
from backend.tests.helpers import future, login, new_request, profile


def book_consultation(client, w, who="pat1", days=5, **extra):
    r = client.post("/api/patient/appointments", headers=login(client, who),
                    json={"kind": "consultation", "doctor_id": profile(w.doc).id, "requested_date": future(days), **extra})
    assert r.status_code == 201, r.text
    return r.json()


def book_lab_visit(client, w, who="pat1", days=5, **extra):
    r = client.post("/api/patient/appointments", headers=login(client, who),
                    json={"kind": "lab_visit", "lab_id": profile(w.lab).id, "requested_date": future(days), **extra})
    assert r.status_code == 201, r.text
    return r.json()


def put(client, user, appt_id, action, date=None):
    body = {} if action == "cancel" else {"proposed_date": date}
    return client.put(f"/api/appointments/{appt_id}/{action}", json=body, headers=login(client, user))


# ================================================================== consultation (patient <-> doctor)
def test_consultation_request_is_the_patients_first_proposal(client, world, session):
    a = book_consultation(client, world)
    assert a["kind"] == "consultation" and a["status"] == "pending"
    assert a["patient_confirmed"] is True and a["doctor_confirmed"] is False and a["lab_confirmed"] is False
    assert a["proposed_date"] == a["requested_date"] and a["doctor_name"] == "Dr doc1" and a["lab_id"] is None
    assert [x["id"] for x in client.get("/api/doctor/appointments", headers=login(client, "doc1")).json()] == [a["id"]]
    assert client.get("/api/doctor/appointments", headers=login(client, "doc2")).json() == []
    assert client.get("/api/lab/appointments", headers=login(client, "lab1")).json() == []        # a laboratory is not party to a consultation
    assert client.get("/api/patient/appointments", headers=login(client, "pat2")).json() == []


def test_doctor_confirms_the_patients_date_and_the_patient_becomes_assigned(client, world, session):
    a = book_consultation(client, world, who="pat2")
    link = session.scalar(select(DoctorPatient).where(DoctorPatient.patient_id == profile(world.pat2).id))
    assert link.status == "pending"
    assert len(client.get("/api/doctor/patients", headers=login(client, "doc1")).json()) == 1       # only pat1 so far
    done = put(client, "doc1", a["id"], "confirm", a["proposed_date"]).json()
    assert done["status"] == "finalized" and done["confirmed_date"] is not None
    assert len(client.get("/api/doctor/patients", headers=login(client, "doc1")).json()) == 2
    assert put(client, "doc1", a["id"], "confirm", a["proposed_date"]).status_code == 409           # finalized: locked


def test_provider_counter_proposal_needs_the_patients_answer(client, world, session):
    a = book_consultation(client, world)
    counter = future(9)
    r = put(client, "doc1", a["id"], "propose", counter).json()
    assert r["doctor_confirmed"] is True and r["patient_confirmed"] is False and r["status"] == "confirmed_by_doctor"
    assert r["confirmed_date"] is None
    assert put(client, "pat1", a["id"], "confirm", a["requested_date"]).json()["error"]["code"] == "proposed_date_changed"   # stale date
    assert put(client, "doc1", a["id"], "confirm", r["proposed_date"]).json()["error"]["code"] == "already_confirmed"
    final = put(client, "pat1", a["id"], "confirm", r["proposed_date"]).json()
    assert final["status"] == "finalized" and final["patient_confirmed"] and final["doctor_confirmed"]


def test_patient_counter_proposal_resets_the_provider_confirmation(client, world, session):
    a = book_consultation(client, world)
    r1 = put(client, "doc1", a["id"], "propose", future(9)).json()
    r2 = put(client, "pat1", a["id"], "propose", future(11)).json()
    assert r2["patient_confirmed"] is True and r2["doctor_confirmed"] is False and r2["status"] == "pending"
    assert r2["proposed_date"] != r1["proposed_date"]
    same = put(client, "pat1", a["id"], "propose", r2["proposed_date"]).json()                      # same date again: nothing resets
    assert same["patient_confirmed"] is True and same["proposed_date"] == r2["proposed_date"]
    assert put(client, "doc1", a["id"], "confirm", r2["proposed_date"]).json()["status"] == "finalized"


def test_doctor_cannot_confirm_after_revoking_the_patient(client, world, session):
    a = book_consultation(client, world)
    client.put(f"/api/doctor/patients/{profile(world.pat).id}/revoke", headers=login(client, "doc1"))
    assert put(client, "doc1", a["id"], "confirm", a["proposed_date"]).json()["error"]["code"] == "patient_revoked"


# ================================================================== laboratory visit (patient <-> laboratory)
def test_laboratory_visit_is_independent_from_the_consultation(client, world, session):
    consult = book_consultation(client, world)
    visit = book_lab_visit(client, world)
    assert visit["kind"] == "lab_visit" and visit["lab_name"] == "Lab lab1" and visit["doctor_id"] is None
    assert put(client, "lab1", visit["id"], "confirm", visit["proposed_date"]).json()["status"] == "finalized"
    mine = {a["id"]: a for a in client.get("/api/patient/appointments", headers=login(client, "pat1")).json()}
    assert mine[visit["id"]]["status"] == "finalized" and mine[consult["id"]]["status"] == "pending"     # the doctor part is untouched
    assert client.get("/api/doctor/appointments", headers=login(client, "doc1")).json()[0]["id"] == consult["id"]
    assert [a["id"] for a in client.get("/api/lab/appointments", headers=login(client, "lab1")).json()] == [visit["id"]]


def test_laboratory_staff_confirm_and_never_see_the_patients_identity(client, world, session):
    visit = book_lab_visit(client, world)
    listing = client.get("/api/lab/appointments", headers=login(client, "tech1")).json()[0]          # a technician acts for the laboratory
    assert listing["patient_code"] == profile(world.pat).patient_code
    assert "patient_name" not in listing and "patient_id" not in listing and "Name pat1" not in str(listing)
    assert put(client, "tech1", visit["id"], "confirm", visit["proposed_date"]).json()["status"] == "finalized"
    counter = book_lab_visit(client, world, days=6)
    r = put(client, "lab1", counter["id"], "propose", future(10)).json()
    assert r["lab_confirmed"] is True and r["patient_confirmed"] is False and r["status"] == "confirmed_by_lab"
    assert "patient_name" not in r and "patient_id" not in r                                          # the shared endpoint is role-aware too


def test_lab_visit_can_be_linked_to_the_patients_own_request_only(client, world, session):
    mine = new_request(session, world.doc, world.pat, world.lab, status="approved_by_lab")
    other_patient = new_request(session, world.doc, world.pat2, world.lab)
    other_lab = new_request(session, world.doc, world.pat, world.lab2)
    running = new_request(session, world.doc, world.pat, world.lab, status="in_progress")
    assert book_lab_visit(client, world, lab_request_id=mine.id)["request_test_type"] == "full_panel"
    for rid, code in ((other_patient.id, 404), (other_lab.id, 404), (running.id, 409), (99999, 404)):
        r = client.post("/api/patient/appointments", headers=login(client, "pat1"), json={
            "kind": "lab_visit", "lab_id": profile(world.lab).id, "requested_date": future(), "lab_request_id": rid})
        assert r.status_code == code, (rid, r.text)
    assert client.get("/api/lab/appointments", headers=login(client, "lab1")).json()[0]["request_test_type"] == "full_panel"


def test_patient_lists_the_tests_their_doctors_ordered(client, world, session):
    new_request(session, world.doc, world.pat, world.lab, status="scheduled")
    new_request(session, world.doc, world.pat2, world.lab)
    r = client.get("/api/patient/lab-requests", headers=login(client, "pat1")).json()
    assert len(r) == 1 and r[0]["lab_name"] == "Lab lab1" and r[0]["doctor_name"] == "Dr doc1" and r[0]["status"] == "scheduled"
    assert "clinical_notes" not in r[0] and "patient_id" not in r[0]
    assert client.get("/api/patient/lab-requests", headers=login(client, "doc1")).status_code == 403


# ================================================================== validation and access control
@pytest.mark.parametrize("payload", [
    {"kind": "consultation"},                                                   # no doctor
    {"kind": "consultation", "doctor_id": 1, "lab_id": 1},                      # two providers
    {"kind": "consultation", "doctor_id": 1, "lab_request_id": 1},              # a request belongs to a lab visit
    {"kind": "lab_visit"},                                                      # no laboratory
    {"kind": "lab_visit", "lab_id": 1, "doctor_id": 1},
    {"kind": "operation", "doctor_id": 1},
    {"doctor_id": 1}])                                                          # kind is required
def test_booking_needs_exactly_one_matching_provider(client, world, payload):
    r = client.post("/api/patient/appointments", headers=login(client, "pat1"), json={**payload, "requested_date": future()})
    assert r.status_code == 422


def test_booking_validation(client, world, session):
    from backend.tests.helpers import create_user
    h = login(client, "pat1")
    ok = {"kind": "consultation", "doctor_id": profile(world.doc).id, "requested_date": future()}
    assert client.post("/api/patient/appointments", headers=h, json={**ok, "requested_date": "2000-01-01T10:00:00Z"}).status_code == 400
    assert client.post("/api/patient/appointments", headers=h, json={**ok, "doctor_id": 999}).status_code == 404
    assert client.post("/api/patient/appointments", headers=h, json={**ok, "status": "finalized"}).status_code == 422
    assert client.post("/api/patient/appointments", headers=h, json={**ok, "patient_confirmed": False}).status_code == 422
    pending_doc = create_user(session, "docp", "doctor", approved=False)
    pending_lab = create_user(session, "labp", "lab", approved=False)
    assert client.post("/api/patient/appointments", headers=h, json={**ok, "doctor_id": profile(pending_doc).id}).status_code == 404
    assert client.post("/api/patient/appointments", headers=h, json={"kind": "lab_visit", "lab_id": profile(pending_lab).id, "requested_date": future()}).status_code == 404


def test_only_the_right_provider_and_the_patient_can_act(client, world, session):
    consult, visit = book_consultation(client, world), book_lab_visit(client, world)
    d = consult["proposed_date"], visit["proposed_date"]
    assert put(client, "doc1", visit["id"], "confirm", d[1]).status_code == 404         # a doctor is not party to a lab visit
    assert put(client, "lab1", consult["id"], "confirm", d[0]).status_code == 404       # a laboratory is not party to a consultation
    for who in ("doc2",):
        assert put(client, who, consult["id"], "confirm", d[0]).status_code == 404
    assert put(client, "lab2", visit["id"], "confirm", d[1]).status_code == 404
    assert put(client, "pat2", consult["id"], "confirm", d[0]).status_code == 404
    assert put(client, "pat2", visit["id"], "cancel").status_code == 404
    assert client.put(f"/api/appointments/{consult['id']}/cancel", headers=login(client, "root")).status_code == 403


def test_cancel_and_locked_states(client, world, session):
    a = book_consultation(client, world)
    assert put(client, "pat1", a["id"], "cancel").json()["status"] == "cancelled"
    assert put(client, "pat1", a["id"], "cancel").status_code == 409
    assert put(client, "doc1", a["id"], "propose", future(8)).status_code == 409
    b = book_lab_visit(client, world)
    put(client, "lab1", b["id"], "confirm", b["proposed_date"])
    assert put(client, "lab1", b["id"], "propose", future(8)).json()["error"]["code"] == "appointment_finalized"
    assert put(client, "lab1", b["id"], "cancel").json()["status"] == "cancelled"        # a finalized appointment can still be cancelled


def test_confirmation_without_a_matching_date_is_refused(client, world, session):
    a = book_consultation(client, world)
    assert put(client, "doc1", a["id"], "confirm", future(30)).json()["error"]["code"] == "proposed_date_changed"
    assert put(client, "pat1", a["id"], "confirm", a["proposed_date"]).json()["error"]["code"] == "already_confirmed"   # the patient proposed it


def test_audit_and_notifications_for_each_side(client, world, session):
    a = book_lab_visit(client, world)
    lab_notes = [n["message_key"] for n in client.get("/api/notifications", headers=login(client, "lab1")).json()]
    assert "notif_new_appointment" in lab_notes
    put(client, "lab1", a["id"], "propose", future(9))
    pat_notes = [n["message_key"] for n in client.get("/api/notifications", headers=login(client, "pat1")).json()]
    assert "notif_appointment_proposed" in pat_notes
    put(client, "pat1", a["id"], "confirm", client.get("/api/patient/appointments", headers=login(client, "pat1")).json()[0]["proposed_date"])
    assert "notif_appointment_finalized" in [n["message_key"] for n in client.get("/api/notifications", headers=login(client, "lab1")).json()]
    rows = session.scalars(select(AuditLog).where(AuditLog.resource_type == "appointment")).all()
    assert {"appointment_created", "appointment_proposed", "appointment_confirmed"} <= {r.action for r in rows}
    assert '"kind": "lab_visit"' in rows[0].details


def test_rows_carrying_both_providers_are_visible_only_to_the_side_matching_their_kind(client, world, session):
    """Legacy appointments (before the split) have a doctor AND a laboratory id; the kind decides who is a party."""
    from backend.models import Appointment
    from backend.utils.helpers import utcnow
    from datetime import timedelta
    when = utcnow() + timedelta(days=5)
    common = dict(patient_id=profile(world.pat).id, doctor_id=profile(world.doc).id, lab_id=profile(world.lab).id,
                  requested_date=when, proposed_date=when, patient_confirmed=True, status="pending")
    legacy_consult = Appointment(kind="consultation", **common)
    odd_visit = Appointment(kind="lab_visit", **common)
    session.add_all([legacy_consult, odd_visit])
    session.commit()
    iso = when.isoformat()
    assert put(client, "lab1", legacy_consult.id, "confirm", iso).status_code == 404        # a laboratory is not party to a consultation
    assert put(client, "doc1", odd_visit.id, "confirm", iso).status_code == 404             # a doctor is not party to a lab visit
    assert [a["id"] for a in client.get("/api/lab/appointments", headers=login(client, "lab1")).json()] == [odd_visit.id]
    assert [a["id"] for a in client.get("/api/doctor/appointments", headers=login(client, "doc1")).json()] == [legacy_consult.id]
    assert put(client, "doc1", legacy_consult.id, "confirm", iso).json()["status"] == "finalized"
    assert put(client, "lab1", odd_visit.id, "confirm", iso).json()["status"] == "finalized"
