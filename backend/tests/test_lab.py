import pytest
from sqlalchemy import select

from backend.models import AuditLog, LabResultRevision, Notification
from backend.tests.helpers import future, login, new_request, profile

FULL = {"viral_load_hiv": 1200.0, "cd4_count": 450, "hbv_dna": 300.5, "hcv_rna": 50.0}


def to_in_progress(client, h, rid):
    for st in ("approved_by_lab", "scheduled", "sample_collected", "in_progress"):
        body = {"status": st}
        if st == "scheduled":
            body["scheduled_at"] = future()
        r = client.put(f"/api/lab/requests/{rid}/status", json=body, headers=h)
        assert r.status_code == 200, r.text


def validated_result(client, w, session):
    h = login(client, "lab1")
    lr = new_request(session, w.doc, w.pat, w.lab)
    to_in_progress(client, h, lr.id)
    res = client.post(f"/api/lab/requests/{lr.id}/results", json=FULL, headers=h).json()
    assert client.put(f"/api/lab/results/{res['id']}/validate", headers=h).status_code == 200
    return lr, res, h


# ---------- doctor creates requests ----------
def test_doctor_creates_request_for_assigned_patient(client, world, session):
    h = login(client, "doc1")
    r = client.post("/api/doctor/requests", headers=h, json={
        "patient_id": profile(world.pat).id, "lab_id": profile(world.lab).id, "test_type": "hiv_viral_load"})
    assert r.status_code == 201 and r.json()["status"] == "requested"
    assert r.json()["patient_code"] == profile(world.pat).patient_code
    assert session.scalar(select(Notification).where(Notification.user_id == world.lab.id)) is not None


def test_doctor_cannot_request_for_unassigned_patient_or_bad_lab(client, world):
    h = login(client, "doc1")
    base = {"lab_id": profile(world.lab).id, "test_type": "cd4"}
    assert client.post("/api/doctor/requests", headers=h, json={**base, "patient_id": profile(world.pat2).id}).status_code == 404
    assert client.post("/api/doctor/requests", headers=h, json={"patient_id": profile(world.pat).id, "lab_id": 999, "test_type": "cd4"}).status_code == 404
    assert client.post("/api/doctor/requests", headers=h, json={**base, "patient_id": profile(world.pat).id, "test_type": "nope"}).status_code == 422


def test_doctor_cancel_rules(client, world, session):
    h = login(client, "doc1")
    a = new_request(session, world.doc, world.pat, world.lab)
    b = new_request(session, world.doc, world.pat, world.lab, status="scheduled")
    assert client.put(f"/api/doctor/requests/{a.id}/cancel", headers=h).json()["status"] == "cancelled"
    assert client.put(f"/api/doctor/requests/{b.id}/cancel", headers=h).status_code == 409
    other = login(client, "doc2")
    c = new_request(session, world.doc, world.pat, world.lab)
    assert client.put(f"/api/doctor/requests/{c.id}/cancel", headers=other).status_code == 404


# ---------- state machine ----------
def test_full_valid_workflow(client, world, session):
    h = login(client, "lab1")
    lr = new_request(session, world.doc, world.pat, world.lab)
    to_in_progress(client, h, lr.id)
    res = client.post(f"/api/lab/requests/{lr.id}/results", json=FULL, headers=h)
    assert res.status_code == 201
    rid = res.json()["id"]
    assert client.put(f"/api/lab/results/{rid}/validate", headers=h).status_code == 200
    r = client.put(f"/api/lab/results/{rid}/transmit", headers=h)
    assert r.status_code == 200 and r.json()["transmitted_at"]
    assert client.get(f"/api/lab/requests/{lr.id}", headers=h).json()["status"] == "transmitted"


@pytest.mark.parametrize("start,target", [
    ("requested", "scheduled"), ("requested", "in_progress"), ("requested", "sample_collected"),
    ("approved_by_lab", "in_progress"), ("scheduled", "approved_by_lab"), ("in_progress", "sample_collected"),
    ("cancelled", "approved_by_lab"), ("cancelled", "requested"),
])
def test_invalid_transitions_rejected(client, world, session, start, target):
    h = login(client, "lab1")
    lr = new_request(session, world.doc, world.pat, world.lab, status=start)
    body = {"status": target, "scheduled_at": future()}
    r = client.put(f"/api/lab/requests/{lr.id}/status", json=body, headers=h)
    assert r.status_code in (400, 409)
    session.expire_all()
    assert session.get(type(lr), lr.id).status == start


@pytest.mark.parametrize("target", ["validated", "transmitted"])
def test_validated_and_transmitted_cannot_be_set_manually(client, world, session, target):
    h = login(client, "lab1")
    lr = new_request(session, world.doc, world.pat, world.lab, status="in_progress")
    r = client.put(f"/api/lab/requests/{lr.id}/status", json={"status": target}, headers=h)
    assert r.status_code == 400 and r.json()["error"]["code"] == "status_requires_dedicated_endpoint"


def test_scheduling_needs_future_date(client, world, session):
    h = login(client, "lab1")
    lr = new_request(session, world.doc, world.pat, world.lab, status="approved_by_lab")
    assert client.put(f"/api/lab/requests/{lr.id}/status", json={"status": "scheduled"}, headers=h).status_code == 400
    assert client.put(f"/api/lab/requests/{lr.id}/status", json={"status": "scheduled", "scheduled_at": "2000-01-01T10:00:00Z"}, headers=h).status_code == 400


# ---------- lab scoping & pseudonymization ----------
def test_lab_cannot_access_other_labs_request(client, world, session):
    lr = new_request(session, world.doc, world.pat, world.lab)
    h2 = login(client, "lab2")
    assert client.get(f"/api/lab/requests/{lr.id}", headers=h2).status_code == 404
    assert client.put(f"/api/lab/requests/{lr.id}/status", json={"status": "approved_by_lab"}, headers=h2).status_code == 404
    assert client.post(f"/api/lab/requests/{lr.id}/results", json=FULL, headers=h2).status_code == 404
    assert client.get("/api/lab/requests", headers=h2).json() == []


def test_lab_never_receives_patient_identity(client, world, session):
    lr, res, h = validated_result(client, world, session)
    p = world.pat.patient_profile
    for url in ("/api/lab/requests", f"/api/lab/requests/{lr.id}", "/api/lab/appointments"):
        text = client.get(url, headers=h).text
        for secret in (p.full_name, world.pat.email, world.pat.username):
            assert secret not in text
        assert "patient_id" not in text and "hashed_password" not in text
    assert p.patient_code in client.get("/api/lab/requests", headers=h).text


def test_other_labs_result_actions_404(client, world, session):
    lr, res, _ = validated_result(client, world, session)
    h2 = login(client, "lab2")
    assert client.put(f"/api/lab/results/{res['id']}/transmit", headers=h2).status_code == 404
    assert client.put(f"/api/lab/results/{res['id']}/validate", headers=h2).status_code == 404


# ---------- results ----------
def test_results_only_while_in_progress(client, world, session):
    h = login(client, "lab1")
    lr = new_request(session, world.doc, world.pat, world.lab, status="approved_by_lab")
    r = client.post(f"/api/lab/requests/{lr.id}/results", json=FULL, headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "request_not_in_progress"


def test_result_must_match_requested_test(client, world, session):
    h = login(client, "lab1")
    lr = new_request(session, world.doc, world.pat, world.lab, status="in_progress", test_type="hiv_viral_load")
    assert client.post(f"/api/lab/requests/{lr.id}/results", json={"cd4_count": 400}, headers=h).status_code == 400
    assert client.post(f"/api/lab/requests/{lr.id}/results", json={"viral_load_hiv": 80}, headers=h).status_code == 201


def test_result_validation_errors(client, world, session):
    h = login(client, "lab1")
    lr = new_request(session, world.doc, world.pat, world.lab, status="in_progress")
    url = f"/api/lab/requests/{lr.id}/results"
    assert client.post(url, json={}, headers=h).status_code == 422
    assert client.post(url, json={"cd4_count": -5}, headers=h).status_code == 422
    assert client.post(url, json={"hbv_dna": 10, "hbv_below_detection": True}, headers=h).status_code == 422
    assert client.post(url, json={"hbv_below_detection": True}, headers=h).status_code == 201


def test_cannot_transmit_before_validation(client, world, session):
    h = login(client, "lab1")
    lr = new_request(session, world.doc, world.pat, world.lab, status="in_progress")
    rid = client.post(f"/api/lab/requests/{lr.id}/results", json=FULL, headers=h).json()["id"]
    r = client.put(f"/api/lab/results/{rid}/transmit", headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "result_not_validated"
    assert client.put("/api/lab/results/9999/validate", headers=h).status_code == 404


def test_draft_result_can_be_edited_but_validated_cannot_be_overwritten(client, world, session):
    h = login(client, "lab1")
    lr = new_request(session, world.doc, world.pat, world.lab, status="in_progress")
    url = f"/api/lab/requests/{lr.id}/results"
    first = client.post(url, json={"cd4_count": 100, "viral_load_hiv": 10}, headers=h).json()
    again = client.post(url, json={"cd4_count": 200, "viral_load_hiv": 10}, headers=h)
    assert again.status_code == 201 and again.json()["id"] == first["id"] and again.json()["cd4_count"] == 200
    client.put(f"/api/lab/results/{first['id']}/validate", headers=h)
    r = client.post(url, json={"cd4_count": 999}, headers=h)
    assert r.status_code == 409


def test_correction_creates_revision_and_requires_revalidation(client, world, session):
    lr, res, h = validated_result(client, world, session)
    client.put(f"/api/lab/results/{res['id']}/transmit", headers=h)
    assert client.put(f"/api/lab/results/{res['id']}/correct", json=FULL, headers=h).status_code == 422  # no reason
    r = client.put(f"/api/lab/results/{res['id']}/correct", headers=h, json={**FULL, "cd4_count": 480, "reason": "Typing error"})
    assert r.status_code == 200 and r.json()["cd4_count"] == 480
    assert r.json()["validated_at"] is None and r.json()["transmitted_at"] is None
    session.expire_all()
    rev = session.scalars(select(LabResultRevision)).all()
    assert len(rev) == 1 and '"cd4_count": 450' in rev[0].previous_values and rev[0].reason == "Typing error"
    detail = client.get(f"/api/lab/requests/{lr.id}", headers=h).json()
    assert detail["status"] == "in_progress" and detail["revision_count"] == 1
    assert client.put(f"/api/lab/results/{res['id']}/transmit", headers=h).status_code == 409
    assert "lab_result_corrected" in [a.action for a in session.scalars(select(AuditLog))]


def test_correction_only_for_validated_results(client, world, session):
    h = login(client, "lab1")
    lr = new_request(session, world.doc, world.pat, world.lab, status="in_progress")
    rid = client.post(f"/api/lab/requests/{lr.id}/results", json=FULL, headers=h).json()["id"]
    assert client.put(f"/api/lab/results/{rid}/correct", headers=h, json={**FULL, "reason": "because"}).status_code == 409


def test_sensitive_lab_actions_are_audited(client, world, session):
    lr, res, h = validated_result(client, world, session)
    client.put(f"/api/lab/results/{res['id']}/transmit", headers=h)
    actions = {a.action for a in session.scalars(select(AuditLog))}
    assert {"lab_result_created", "lab_result_validated", "lab_result_transmitted",
            "lab_request_status_changed"} <= actions
    details = " ".join(a.details or "" for a in session.scalars(select(AuditLog)))
    assert "1200" not in details and "450" not in details  # no medical values in audit logs


# ---------- visibility of results ----------
def test_transmission_shows_the_result_to_the_doctor_and_the_patient_at_once(client, world, session):
    lr, res, h = validated_result(client, world, session)
    ph, dh = login(client, "pat1"), login(client, "doc1")
    # validated only -> nobody outside the lab sees it
    assert client.get("/api/patient/results", headers=ph).json() == []
    assert client.get("/api/doctor/results", headers=dh).json() == []
    assert client.get(f"/api/patient/results/{res['id']}", headers=ph).status_code == 404
    # transmitted by the lab -> the doctor AND the patient see it immediately (the patient has a right to their results)
    assert client.put(f"/api/lab/results/{res['id']}/transmit", headers=h).status_code == 200
    seen_by_doctor = client.get("/api/doctor/results", headers=dh).json()
    assert len(seen_by_doctor) == 1 and seen_by_doctor[0]["released_at"] is not None
    got = client.get("/api/patient/results", headers=ph).json()
    assert len(got) == 1 and got[0]["cd4_count"] == 450 and got[0]["test_type"] == "full_panel" and got[0]["released_at"]
    assert "validated_by" not in got[0] and "entered_by" not in got[0]
    assert client.get(f"/api/patient/results/{res['id']}", headers=ph).status_code == 200
    assert len(client.get(f"/api/doctor/patients/{profile(world.pat).id}/results", headers=dh).json()) == 1
    assert client.put(f"/api/doctor/results/{res['id']}/release", headers=dh).status_code in (404, 405)    # the old step no longer exists


def test_patient_cannot_see_another_patients_result(client, world, session):
    lr, res, h = validated_result(client, world, session)
    client.put(f"/api/lab/results/{res['id']}/transmit", headers=h)
    p2 = login(client, "pat2")
    assert client.get("/api/patient/results", headers=p2).json() == []
    assert client.get(f"/api/patient/results/{res['id']}", headers=p2).status_code == 404


def test_unassigned_doctor_cannot_see_results(client, world, session):
    lr, res, h = validated_result(client, world, session)
    client.put(f"/api/lab/results/{res['id']}/transmit", headers=h)
    d2 = login(client, "doc2")
    assert client.get("/api/doctor/results", headers=d2).json() == []
    assert client.get(f"/api/doctor/patients/{profile(world.pat).id}/results", headers=d2).status_code == 404


def test_revoked_assignment_hides_results_from_doctor(client, world, session):
    lr, res, h = validated_result(client, world, session)
    client.put(f"/api/lab/results/{res['id']}/transmit", headers=h)
    dh = login(client, "doc1")
    assert client.put(f"/api/doctor/patients/{profile(world.pat).id}/revoke", headers=dh).status_code == 204
    assert client.get("/api/doctor/results", headers=dh).json() == []


def test_transmission_notifies_both_the_doctor_and_the_patient(client, world, session):
    lr, res, h = validated_result(client, world, session)
    keys = lambda name: [n["message_key"] for n in client.get("/api/notifications", headers=login(client, name)).json()]  # noqa: E731
    assert "notif_result_available" not in keys("doc1") and "notif_result_ready" not in keys("pat1")          # nothing before transmission
    client.put(f"/api/lab/results/{res['id']}/transmit", headers=h)
    assert "notif_result_available" in keys("doc1") and "notif_result_ready" in keys("pat1")
    assert "450" not in str(client.get("/api/notifications", headers=login(client, "pat1")).json())          # no medical value in notifications
    from backend.models import AuditLog
    entry = session.scalar(select(AuditLog).where(AuditLog.action == "lab_result_transmitted"))
    assert '"doctor"' in entry.details and '"patient"' in entry.details


# ---------- technicians ----------
def test_technician_permissions(client, world, session):
    th = login(client, "tech1")
    lr = new_request(session, world.doc, world.pat, world.lab, status="sample_collected")
    assert client.put(f"/api/lab/requests/{lr.id}/status", json={"status": "in_progress"}, headers=th).status_code == 200
    rid = client.post(f"/api/lab/requests/{lr.id}/results", json=FULL, headers=th).json()["id"]
    for path in ("validate", "transmit"):
        assert client.put(f"/api/lab/results/{rid}/{path}", headers=th).status_code == 403
    assert client.put(f"/api/lab/results/{rid}/correct", json={**FULL, "reason": "whatever"}, headers=th).status_code == 403
    other = new_request(session, world.doc, world.pat, world.lab)
    assert client.put(f"/api/lab/requests/{other.id}/status", json={"status": "cancelled"}, headers=th).status_code == 403
    assert client.post("/api/lab/sub-accounts", headers=th, json={"username": "t2", "email": "t2@example.com", "password": "Str0ngPassword1"}).status_code == 403
    assert client.get("/api/lab/sub-accounts", headers=th).status_code == 403


def test_technician_sees_parent_labs_requests_only(client, world, session):
    new_request(session, world.doc, world.pat, world.lab)
    new_request(session, world.doc, world.pat, world.lab2)
    assert len(client.get("/api/lab/requests", headers=login(client, "tech1")).json()) == 1


def test_sub_account_management(client, world, session):
    h = login(client, "lab1")
    r = client.post("/api/lab/sub-accounts", headers=h, json={"username": "Tech2", "email": "t2@example.com", "password": "Str0ngPassword1"})
    assert r.status_code == 201 and r.json()["parent_id"] == world.lab.id and r.json()["is_approved"]
    assert client.post("/api/lab/sub-accounts", headers=h, json={"username": "tech2", "email": "x@example.com", "password": "Str0ngPassword1"}).status_code == 409
    assert {u["username"] for u in client.get("/api/lab/sub-accounts", headers=h).json()} == {"tech1", "tech2"}
    sid = r.json()["id"]
    assert login(client, "tech2")
    assert client.put(f"/api/lab/sub-accounts/{sid}/status", json={"is_active": False}, headers=h).status_code == 200
    assert client.post("/api/auth/login", data={"username": "tech2", "password": "Str0ngPassword1"}).status_code == 403
    actions = {a.action for a in session.scalars(select(AuditLog))}
    assert {"subaccount_created", "subaccount_status_changed"} <= actions


def test_lab_cannot_manage_other_labs_technician(client, world):
    h2 = login(client, "lab2")
    assert client.put(f"/api/lab/sub-accounts/{world.tech.id}/status", json={"is_active": False}, headers=h2).status_code == 404
    assert client.get("/api/lab/sub-accounts", headers=h2).json() == []


def test_roles_cannot_use_lab_endpoints(client, world):
    for name in ("pat1", "doc1"):
        assert client.get("/api/lab/requests", headers=login(client, name)).status_code == 403
