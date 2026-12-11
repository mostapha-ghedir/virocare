from sqlalchemy import select

from backend.models import AuditLog
from backend.tests.helpers import create_user, login


def admin_headers(client, session):
    create_user(session, "root", "admin", with_profile=False)
    return login(client, "root")


def test_pending_list_and_approve_flow(client, session):
    h = admin_headers(client, session)
    doc = create_user(session, "doc1", "doctor", approved=False)
    create_user(session, "pat1", "patient")
    r = client.get("/api/admin/users/pending", headers=h)
    assert [u["username"] for u in r.json()] == ["doc1"]

    assert client.put(f"/api/admin/users/{doc.id}/approve", headers=h).status_code == 200
    assert client.get("/api/admin/users/pending", headers=h).json() == []
    assert login(client, "doc1")  # can now log in
    assert client.put(f"/api/admin/users/{doc.id}/approve", headers=h).status_code == 409


def test_approve_rejects_patient_subaccount_and_unknown(client, session):
    h = admin_headers(client, session)
    pat = create_user(session, "pat1", "patient")
    lab = create_user(session, "lab1", "lab")
    tech = create_user(session, "tech1", "lab", approved=False, parent_id=lab.id)
    assert client.put(f"/api/admin/users/{pat.id}/approve", headers=h).status_code == 400
    assert client.put(f"/api/admin/users/{tech.id}/approve", headers=h).status_code == 400
    assert client.put("/api/admin/users/9999/approve", headers=h).status_code == 404


def test_deactivate_blocks_login_and_audited(client, session):
    h = admin_headers(client, session)
    pat = create_user(session, "pat1", "patient")
    assert client.put(f"/api/admin/users/{pat.id}/deactivate", headers=h).status_code == 200
    r = client.post("/api/auth/login", data={"username": "pat1", "password": "Str0ngPassword1"})
    assert r.status_code == 403
    assert client.put(f"/api/admin/users/{pat.id}/deactivate", headers=h).status_code == 409
    actions = [a.action for a in session.scalars(select(AuditLog)).all()]
    assert "account_deactivated" in actions


def test_admin_cannot_deactivate_self(client, session):
    h = admin_headers(client, session)
    me = client.get("/api/auth/me", headers=h).json()
    assert client.put(f"/api/admin/users/{me['id']}/deactivate", headers=h).status_code == 400


def test_approval_is_audited_with_admin_id(client, session):
    h = admin_headers(client, session)
    doc = create_user(session, "doc1", "doctor", approved=False)
    client.put(f"/api/admin/users/{doc.id}/approve", headers=h)
    entry = session.scalar(select(AuditLog).where(AuditLog.action == "account_approved"))
    assert entry.resource_id == doc.id and entry.user_id is not None and entry.user_id != doc.id


def test_stats_are_accurate(client, session):
    h = admin_headers(client, session)
    create_user(session, "p1", "patient"); create_user(session, "p2", "patient")
    create_user(session, "d1", "doctor"); create_user(session, "d2", "doctor", approved=False)
    lab = create_user(session, "l1", "lab")
    create_user(session, "t1", "lab", parent_id=lab.id)          # technicians are not counted as labs
    create_user(session, "l2", "lab", approved=False)
    d3 = create_user(session, "d3", "doctor", approved=False, active=False)   # inactive: not "pending"
    from backend.tests.helpers import new_request
    doc, pat = create_user(session, "d9", "doctor"), create_user(session, "p9", "patient")
    new_request(session, doc, pat, lab); new_request(session, doc, pat, lab)
    s = client.get("/api/admin/stats", headers=h).json()
    assert s == {"total_patients": 3, "total_doctors": 4, "total_labs": 2, "total_requests": 2, "pending_approvals": 2}


def test_user_listing_filters_and_pending_details(client, session):
    h = admin_headers(client, session)
    create_user(session, "d1", "doctor", approved=False)
    create_user(session, "l1", "lab", approved=False)
    create_user(session, "p1", "patient")
    assert {u["username"] for u in client.get("/api/admin/users?role=doctor", headers=h).json()} == {"d1"}
    assert {u["username"] for u in client.get("/api/admin/users?q=P1", headers=h).json()} == {"p1"}
    assert len(client.get("/api/admin/users?is_approved=false", headers=h).json()) == 2
    assert client.get("/api/admin/users?role=superuser", headers=h).status_code == 422
    assert client.get("/api/admin/users?limit=1", headers=h).json().__len__() == 1
    pend = {u["username"]: u for u in client.get("/api/admin/users/pending", headers=h).json()}
    assert pend["d1"]["license_number"] == "L-d1" and pend["l1"]["lab_name"] == "Lab l1"
    assert "hashed_password" not in str(pend)
    patient = next(u for u in client.get("/api/admin/users", headers=h).json() if u["username"] == "p1")
    assert patient["full_name"] is None        # admins do not see patient identity


def test_reactivate_account(client, session):
    h = admin_headers(client, session)
    u = create_user(session, "p1", "patient", active=False)
    assert client.put(f"/api/admin/users/{u.id}/activate", headers=h).json()["is_active"] is True
    assert client.put(f"/api/admin/users/{u.id}/activate", headers=h).status_code == 409
    assert login(client, "p1")


def test_audit_log_access_and_filter(client, session):
    h = admin_headers(client, session)
    create_user(session, "p1", "patient")
    login(client, "p1")
    logs = client.get("/api/admin/audit-logs", headers=h).json()
    assert any(l["action"] == "login_success" for l in logs)
    assert all(l["action"] == "login_success" for l in client.get("/api/admin/audit-logs?action=login_success", headers=h).json())
    assert client.get("/api/admin/audit-logs", headers=login(client, "p1")).status_code == 403


def test_content_crud_and_publication(client, session):
    h = admin_headers(client, session)
    body = dict(title_fr="a", title_ar="أ", title_en="a", content_fr="c", content_ar="م", content_en="c",
                category="hiv", video_url="https://www.youtube.com/watch?v=abc", is_published=False)
    cid = client.post("/api/admin/content", json=body, headers=h).json()["id"]
    assert client.get("/api/public/content").json() == []
    assert client.put(f"/api/admin/content/{cid}", json={**body, "is_published": True}, headers=h).status_code == 200
    assert len(client.get("/api/public/content").json()) == 1 and len(client.get("/api/public/videos").json()) == 1
    assert client.post("/api/admin/content", json={**body, "video_url": "javascript:alert(1)"}, headers=h).status_code == 422
    assert client.delete(f"/api/admin/content/{cid}", headers=h).status_code == 204
    assert client.get("/api/public/content").json() == []
    assert client.delete(f"/api/admin/content/{cid}", headers=h).status_code == 404
    assert client.post("/api/admin/content", json=body, headers={}).status_code == 401


def test_admin_has_no_access_to_clinical_endpoints(client, session):
    h = admin_headers(client, session)
    for url in ("/api/doctor/patients", "/api/lab/requests", "/api/patient/results"):
        assert client.get(url, headers=h).status_code == 403
