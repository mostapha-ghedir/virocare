from sqlalchemy import select

from backend.models import AuditLog, EducationalContent
from backend.tests.helpers import create_user, login, profile


# ---------- public ----------
def test_public_labs_only_approved_without_identifiers(client, world, session):
    create_user(session, "labp", "lab", approved=False)
    create_user(session, "labx", "lab", active=False)
    r = client.get("/api/public/labs")
    assert r.status_code == 200
    names = {x["lab_name"] for x in r.json()}
    assert names == {"Lab lab1", "Lab lab2"}
    assert "email" not in r.text and "user_id" not in r.text and "username" not in r.text


def test_public_content_and_videos(client, session):
    base = dict(title_fr="t", title_ar="ت", title_en="t", content_fr="c", content_ar="م", content_en="c", category="hiv")
    session.add_all([EducationalContent(**base, is_published=True, video_url="https://www.youtube.com/watch?v=abc"),
                     EducationalContent(**base, is_published=True),
                     EducationalContent(**base, is_published=False, video_url="https://example.com/v")])
    session.commit()
    assert len(client.get("/api/public/content").json()) == 2
    assert len(client.get("/api/public/content?category=hbv").json()) == 0
    vids = client.get("/api/public/videos").json()
    assert len(vids) == 1 and "content_fr" not in vids[0]


# ---------- patient ----------
def test_patient_profile_and_role_walls(client, world):
    h = login(client, "pat1")
    p = client.get("/api/patient/profile", headers=h).json()
    assert p["patient_code"] == profile(world.pat).patient_code
    for url in ("/api/doctor/patients", "/api/lab/requests", "/api/admin/stats", "/api/admin/audit-logs"):
        assert client.get(url, headers=h).status_code == 403
    assert client.get("/api/patient/profile", headers=login(client, "doc1")).status_code == 403
    assert client.get("/api/patient/profile").status_code == 401


def test_patient_lists_doctors(client, world):
    docs = client.get("/api/patient/doctors", headers=login(client, "pat1")).json()
    assert {d["full_name"] for d in docs} == {"Dr doc1", "Dr doc2"}
    assert "license_number" not in docs[0] and "email" not in str(docs)


# ---------- doctor: patients & records ----------
def test_doctor_sees_only_assigned_patients(client, world):
    h = login(client, "doc1")
    pts = client.get("/api/doctor/patients", headers=h).json()
    assert [p["patient_code"] for p in pts] == [profile(world.pat).patient_code]
    assert client.get("/api/doctor/patients?q=pat1", headers=h).json().__len__() == 1
    assert client.get("/api/doctor/patients?q=zzz", headers=h).json() == []
    assert client.get("/api/doctor/patients", headers=login(client, "doc2")).json() == []


def test_doctor_cannot_open_unassigned_patient(client, world):
    h = login(client, "doc1")
    assert client.get(f"/api/doctor/patients/{profile(world.pat2).id}", headers=h).status_code == 404
    assert client.get(f"/api/doctor/patients/{profile(world.pat).id}", headers=login(client, "doc2")).status_code == 404
    assert client.get("/api/doctor/patients/99999", headers=h).status_code == 404   # same answer as unassigned


def test_medical_record_lifecycle_and_audit(client, world, session):
    h = login(client, "doc1")
    pid = profile(world.pat).id
    r = client.post("/api/doctor/medical-records", headers=h, json={"patient_id": pid, "diagnosis": "Synthetic dx", "notes": "n"})
    assert r.status_code == 201
    rid = r.json()["id"]
    assert client.put(f"/api/doctor/medical-records/{rid}", headers=h, json={"notes": "updated"}).json()["notes"] == "updated"
    detail = client.get(f"/api/doctor/patients/{pid}", headers=h).json()
    assert detail["profile"]["full_name"] == "Name pat1" and len(detail["records"]) == 1
    actions = [a.action for a in session.scalars(select(AuditLog))]
    assert {"medical_record_created", "medical_record_updated", "medical_record_accessed"} <= set(actions)
    dump = " ".join(a.details or "" for a in session.scalars(select(AuditLog)))
    assert "Synthetic dx" not in dump


def test_records_idor_protection(client, world, session):
    h1, h2 = login(client, "doc1"), login(client, "doc2")
    pid = profile(world.pat).id
    rid = client.post("/api/doctor/medical-records", headers=h1, json={"patient_id": pid, "diagnosis": "dx"}).json()["id"]
    assert client.post("/api/doctor/medical-records", headers=h2, json={"patient_id": pid, "diagnosis": "x"}).status_code == 404
    assert client.put(f"/api/doctor/medical-records/{rid}", headers=h2, json={"notes": "hack"}).status_code == 404
    assert client.post("/api/doctor/medical-records", headers=h1, json={"patient_id": profile(world.pat2).id, "diagnosis": "x"}).status_code == 404
    # another doctor who is ALSO assigned does not see doc1's records (least privilege)
    from backend.tests.helpers import link
    link(session, world.doc2, world.pat)
    assert client.get(f"/api/doctor/patients/{pid}", headers=h2).json()["records"] == []


def test_revoke_removes_access(client, world):
    h = login(client, "doc1")
    pid = profile(world.pat).id
    assert client.put(f"/api/doctor/patients/{pid}/revoke", headers=h).status_code == 204
    assert client.get(f"/api/doctor/patients/{pid}", headers=h).status_code == 404
    assert client.put(f"/api/doctor/patients/{pid}/revoke", headers=h).status_code == 409
    assert client.post("/api/doctor/medical-records", headers=h, json={"patient_id": pid, "diagnosis": "x"}).status_code == 404


def test_doctor_cannot_use_admin_or_lab_endpoints(client, world):
    h = login(client, "doc1")
    assert client.put(f"/api/admin/users/{world.doc2.id}/approve", headers=h).status_code == 403
    assert client.put("/api/lab/results/1/validate", headers=h).status_code == 403


# ---------- notifications ----------
def test_notifications_are_private(client, world, session):
    from backend.services.notification_service import notify
    notify(session, world.pat.id, "notif_test")
    session.commit()
    n = client.get("/api/notifications", headers=login(client, "pat1")).json()
    assert len(n) == 1 and n[0]["is_read"] is False
    assert client.put(f"/api/notifications/{n[0]['id']}/read", headers=login(client, "pat2")).status_code == 404
    assert client.put(f"/api/notifications/{n[0]['id']}/read", headers=login(client, "pat1")).json()["is_read"] is True
    assert client.get("/api/notifications?unread_only=true", headers=login(client, "pat1")).json() == []
