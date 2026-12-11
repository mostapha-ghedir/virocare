from sqlalchemy import select

from backend.models import AuditLog, DoctorPatient
from backend.tests.helpers import future, login, profile


def book(client, w, session, days=5, **extra):
    r = client.post("/api/patient/appointments", headers=login(client, "pat1"), json={
        "doctor_id": profile(w.doc).id, "lab_id": profile(w.lab).id, "requested_date": future(days), **extra})
    assert r.status_code == 201, r.text
    return r.json()


def put(client, user, appt_id, action, date=None):
    body = {} if action == "cancel" else {"proposed_date": date}
    return client.put(f"/api/appointments/{appt_id}/{action}", json=body, headers=login(client, user))


def test_patient_requests_appointment(client, world, session):
    a = book(client, world, session)
    assert a["status"] == "pending" and not a["doctor_confirmed"] and not a["lab_confirmed"]
    assert a["doctor_name"] and a["lab_name"]
    assert client.get("/api/patient/appointments", headers=login(client, "pat1")).json()[0]["id"] == a["id"]
    assert client.get("/api/patient/appointments", headers=login(client, "pat2")).json() == []
    assert len(client.get("/api/doctor/appointments", headers=login(client, "doc1")).json()) == 1
    assert client.get("/api/doctor/appointments", headers=login(client, "doc2")).json() == []


def test_new_doctor_link_is_pending_until_doctor_confirms(client, world, session):
    r = client.post("/api/patient/appointments", headers=login(client, "pat2"), json={
        "doctor_id": profile(world.doc).id, "lab_id": profile(world.lab).id, "requested_date": future()})
    appt = r.json()
    assert client.get("/api/doctor/patients", headers=login(client, "doc1")).json().__len__() == 1  # only pat1
    d = future(7)
    put(client, "doc1", appt["id"], "propose", d)
    assert put(client, "doc1", appt["id"], "confirm", d).status_code == 200
    assert len(client.get("/api/doctor/patients", headers=login(client, "doc1")).json()) == 2


def test_booking_validation(client, world, session):
    h = login(client, "pat1")
    ok = {"doctor_id": profile(world.doc).id, "lab_id": profile(world.lab).id, "requested_date": future()}
    assert client.post("/api/patient/appointments", headers=h, json={**ok, "requested_date": "2000-01-01T10:00:00Z"}).status_code == 400
    assert client.post("/api/patient/appointments", headers=h, json={**ok, "doctor_id": 999}).status_code == 404
    assert client.post("/api/patient/appointments", headers=h, json={**ok, "status": "finalized"}).status_code == 422
    assert client.post("/api/patient/appointments", headers=h, json={**ok, "lab_request_id": 999}).status_code == 404


def test_cannot_book_with_unapproved_doctor_or_lab(client, world, session):
    from backend.tests.helpers import create_user
    pending = create_user(session, "docp", "doctor", approved=False)
    h = login(client, "pat1")
    r = client.post("/api/patient/appointments", headers=h, json={
        "doctor_id": profile(pending).id, "lab_id": profile(world.lab).id, "requested_date": future()})
    assert r.status_code == 404


def test_finalized_only_after_both_confirm_same_date(client, world, session):
    a = book(client, world, session)
    d = future(7)
    r = put(client, "doc1", a["id"], "propose", d).json()
    assert r["doctor_confirmed"] and not r["lab_confirmed"] and r["status"] == "confirmed_by_doctor"
    assert r["confirmed_date"] is None
    r = put(client, "lab1", a["id"], "confirm", d).json()
    assert r["status"] == "finalized" and r["confirmed_date"] is not None
    assert {"appointment_proposed", "appointment_confirmed"} <= {x.action for x in session.scalars(select(AuditLog))}


def test_changing_date_invalidates_other_partys_confirmation(client, world, session):
    a = book(client, world, session)
    d1, d2 = future(7), future(9)
    put(client, "doc1", a["id"], "propose", d1)
    put(client, "lab1", a["id"], "confirm", d1)  # finalized on d1 -> cannot change
    assert put(client, "lab1", a["id"], "propose", d2).status_code == 409

    b = book(client, world, session)
    put(client, "doc1", b["id"], "propose", d1)                       # doctor agrees d1
    r = put(client, "lab1", b["id"], "propose", d2).json()            # lab changes the date to d2
    assert r["lab_confirmed"] is True and r["status"] == "confirmed_by_lab"
    row = client.get("/api/doctor/appointments", headers=login(client, "doc1")).json()
    doc_view = next(x for x in row if x["id"] == b["id"])
    assert doc_view["doctor_confirmed"] is False                       # doctor's earlier confirmation invalidated
    assert put(client, "doc1", b["id"], "confirm", d1).status_code == 409   # stale date
    assert put(client, "doc1", b["id"], "confirm", d2).json()["status"] == "finalized"


def test_same_date_reproposal_does_not_reset(client, world, session):
    a = book(client, world, session)
    d = future(7)
    put(client, "doc1", a["id"], "propose", d)
    put(client, "lab1", a["id"], "confirm", d)
    # finalized now; use a fresh one for the idempotency check
    b = book(client, world, session)
    put(client, "doc1", b["id"], "propose", d)
    r = put(client, "doc1", b["id"], "propose", d).json()
    assert r["doctor_confirmed"] is True


def test_confirm_requires_proposal_and_right_party(client, world, session):
    a = book(client, world, session)
    assert put(client, "lab1", a["id"], "confirm", future()).json()["error"]["code"] == "no_proposed_date"
    d = future(7)
    put(client, "doc1", a["id"], "propose", d)
    assert put(client, "pat1", a["id"], "confirm", d).status_code == 403
    assert put(client, "pat1", a["id"], "propose", d).status_code == 403
    assert put(client, "doc2", a["id"], "confirm", d).status_code == 404
    assert put(client, "lab2", a["id"], "confirm", d).status_code == 404
    assert put(client, "pat2", a["id"], "confirm", d).status_code == 404
    assert put(client, "tech1", a["id"], "confirm", d).status_code == 200   # technician acts for the same lab


def test_lab_view_has_no_patient_identity(client, world, session):
    a = book(client, world, session)
    data = client.get("/api/lab/appointments", headers=login(client, "lab1")).json()[0]
    assert "patient_name" not in data and "patient_id" not in data and data["patient_code"] == profile(world.pat).patient_code
    d = future(7)
    resp = put(client, "lab1", a["id"], "propose", d).json()
    assert "patient_name" not in resp and "patient_id" not in resp   # shared endpoints are role-aware too
    assert "patient_name" in put(client, "doc1", a["id"], "propose", future(8)).json()


def test_cancel_rules(client, world, session):
    a = book(client, world, session)
    assert put(client, "pat2", a["id"], "cancel").status_code == 404
    assert put(client, "pat1", a["id"], "cancel").json()["status"] == "cancelled"
    assert put(client, "pat1", a["id"], "cancel").status_code == 409
    assert put(client, "doc1", a["id"], "propose", future()).status_code == 409


def test_doctor_cannot_confirm_after_revoking_patient(client, world, session):
    a = book(client, world, session)
    d = future(7)
    put(client, "lab1", a["id"], "propose", d)
    client.put(f"/api/doctor/patients/{profile(world.pat).id}/revoke", headers=login(client, "doc1"))
    assert put(client, "doc1", a["id"], "confirm", d).json()["error"]["code"] == "patient_revoked"


def test_appointment_may_reference_patients_own_request(client, world, session):
    from backend.tests.helpers import new_request
    lr = new_request(session, world.doc, world.pat, world.lab)
    other = new_request(session, world.doc, world.pat2, world.lab)
    assert book(client, world, session, lab_request_id=lr.id)["lab_request_id"] == lr.id
    r = client.post("/api/patient/appointments", headers=login(client, "pat1"), json={
        "doctor_id": profile(world.doc).id, "lab_id": profile(world.lab).id, "requested_date": future(),
        "lab_request_id": other.id})
    assert r.status_code == 404   # another patient's request
