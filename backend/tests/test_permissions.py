import pytest

from backend.models import DoctorPatient, DoctorProfile, LabProfile, LabRequest, PatientProfile
from backend.security import permissions as perm
from backend.tests.helpers import create_user, login, token_headers_for
from backend.utils.exceptions import Forbidden, NotFound


# ---- role enforcement over HTTP ----
@pytest.mark.parametrize("role", ["patient", "doctor", "lab"])
def test_non_admin_cannot_access_admin_endpoints(client, session, role):
    create_user(session, "u1", role)
    h = login(client, "u1")
    assert client.get("/api/admin/users/pending", headers=h).status_code == 403
    assert client.put("/api/admin/users/1/approve", headers=h).status_code == 403
    assert client.put("/api/admin/users/1/deactivate", headers=h).status_code == 403


def test_anonymous_cannot_access_admin(client):
    assert client.get("/api/admin/users/pending").status_code == 401


def test_unapproved_admin_account_denied(client, session):
    a = create_user(session, "adm", "admin", approved=False, with_profile=False)
    r = client.get("/api/admin/users/pending", headers=token_headers_for(a.id))
    assert r.status_code == 403


def test_subaccount_cannot_approve_users(client, session):
    lab = create_user(session, "lab1", "lab")
    create_user(session, "tech1", "lab", parent_id=lab.id)
    doc = create_user(session, "doc1", "doctor", approved=False)
    h = login(client, "tech1")
    assert client.put(f"/api/admin/users/{doc.id}/approve", headers=h).status_code == 403


def test_require_main_lab_account(session):
    lab = create_user(session, "lab1", "lab")
    tech = create_user(session, "tech1", "lab", parent_id=lab.id)
    assert perm.require_main_lab_account(lab) is lab
    with pytest.raises(Forbidden):
        perm.require_main_lab_account(tech)


# ---- scope resolvers ----
def test_subaccount_inherits_parent_lab_scope(session):
    lab = create_user(session, "lab1", "lab")
    tech = create_user(session, "tech1", "lab", parent_id=lab.id)
    assert perm.get_lab_for_user(session, tech).id == perm.get_lab_for_user(session, lab).id


def test_scope_resolver_rejects_wrong_role(session):
    pat = create_user(session, "pat1", "patient")
    with pytest.raises(Forbidden):
        perm.get_lab_for_user(session, pat)
    with pytest.raises(Forbidden):
        perm.get_doctor_for_user(session, pat)


# ---- object-level (IDOR) checks ----
def test_doctor_only_accesses_assigned_patients(session):
    d1 = create_user(session, "doc1", "doctor")
    d2 = create_user(session, "doc2", "doctor")
    p1 = create_user(session, "pat1", "patient")
    doc1 = perm.get_doctor_for_user(session, d1)
    doc2 = perm.get_doctor_for_user(session, d2)
    pat1 = perm.get_patient_for_user(session, p1)
    session.add(DoctorPatient(doctor_id=doc1.id, patient_id=pat1.id, status="active"))
    session.commit()
    perm.assert_doctor_assigned(session, doc1, pat1.id)
    with pytest.raises(NotFound):
        perm.assert_doctor_assigned(session, doc2, pat1.id)


def test_pending_or_revoked_assignment_gives_no_access(session):
    d = create_user(session, "doc1", "doctor")
    p = create_user(session, "pat1", "patient")
    doc, pat = perm.get_doctor_for_user(session, d), perm.get_patient_for_user(session, p)
    link = DoctorPatient(doctor_id=doc.id, patient_id=pat.id, status="pending")
    session.add(link)
    session.commit()
    with pytest.raises(NotFound):
        perm.assert_doctor_assigned(session, doc, pat.id)
    link.status = "revoked"
    session.commit()
    with pytest.raises(NotFound):
        perm.assert_doctor_assigned(session, doc, pat.id)


def test_lab_cannot_access_other_labs_request(session):
    l1, l2 = create_user(session, "lab1", "lab"), create_user(session, "lab2", "lab")
    d, p = create_user(session, "doc1", "doctor"), create_user(session, "pat1", "patient")
    lab1, lab2 = perm.get_lab_for_user(session, l1), perm.get_lab_for_user(session, l2)
    req = LabRequest(doctor_id=perm.get_doctor_for_user(session, d).id,
                     patient_id=perm.get_patient_for_user(session, p).id, lab_id=lab1.id, test_type="full_panel")
    session.add(req)
    session.commit()
    assert perm.assert_lab_owns_request(lab1, req) is req
    with pytest.raises(NotFound):
        perm.assert_lab_owns_request(lab2, req)
    with pytest.raises(NotFound):
        perm.assert_lab_owns_request(lab1, None)


def test_patient_cannot_access_other_patients_object(session):
    a, b = create_user(session, "a1", "patient"), create_user(session, "b1", "patient")
    pa, pb = perm.get_patient_for_user(session, a), perm.get_patient_for_user(session, b)
    perm.assert_patient_owns(pa, pa.id)
    with pytest.raises(NotFound):
        perm.assert_patient_owns(pa, pb.id)
