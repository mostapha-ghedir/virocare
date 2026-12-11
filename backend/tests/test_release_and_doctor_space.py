from sqlalchemy import select

from backend.models import AuditLog, DoctorPost
from backend.tests.helpers import create_user, login, new_request, profile
from backend.tests.test_lab import validated_result


# ======================= doctor releases a result to the patient =======================
def transmitted(client, world, session):
    lr, res, h = validated_result(client, world, session)
    client.put(f"/api/lab/results/{res['id']}/transmit", headers=h)
    return lr, res, h


def test_release_requires_transmission_by_the_lab(client, world, session):
    lr, res, h = validated_result(client, world, session)          # validated, NOT transmitted
    r = client.put(f"/api/doctor/results/{res['id']}/release", headers=login(client, "doc1"))
    assert r.status_code == 409 and r.json()["error"]["code"] == "result_not_transmitted"


def test_release_only_by_the_prescribing_assigned_doctor(client, world, session):
    lr, res, _ = transmitted(client, world, session)
    assert client.put(f"/api/doctor/results/{res['id']}/release", headers=login(client, "doc2")).status_code == 404
    assert client.put("/api/doctor/results/9999/release", headers=login(client, "doc1")).status_code == 404
    for role_user in ("pat1", "lab1", "tech1"):
        assert client.put(f"/api/doctor/results/{res['id']}/release", headers=login(client, role_user)).status_code == 403
    assert client.get("/api/patient/results", headers=login(client, "pat1")).json() == []


def test_release_is_one_shot_audited_and_blocked_after_revocation(client, world, session):
    lr, res, _ = transmitted(client, world, session)
    dh = login(client, "doc1")
    assert client.put(f"/api/doctor/results/{res['id']}/release", headers=dh).status_code == 200
    again = client.put(f"/api/doctor/results/{res['id']}/release", headers=dh)
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_released"
    assert "lab_result_released" in [a.action for a in session.scalars(select(AuditLog))]

    lr2, res2, h = validated_result(client, world, session)
    client.put(f"/api/lab/results/{res2['id']}/transmit", headers=h)
    client.put(f"/api/doctor/patients/{profile(world.pat).id}/revoke", headers=dh)
    assert client.put(f"/api/doctor/results/{res2['id']}/release", headers=dh).status_code == 404   # no longer assigned


def test_correction_withdraws_release_until_doctor_releases_again(client, world, session):
    lr, res, h = transmitted(client, world, session)
    dh, ph = login(client, "doc1"), login(client, "pat1")
    client.put(f"/api/doctor/results/{res['id']}/release", headers=dh)
    assert len(client.get("/api/patient/results", headers=ph).json()) == 1
    client.put(f"/api/lab/results/{res['id']}/correct", headers=h,
               json={"viral_load_hiv": 1200.0, "cd4_count": 480, "hbv_dna": 300.5, "hcv_rna": 50.0, "reason": "Typing error"})
    assert client.get("/api/patient/results", headers=ph).json() == []        # wrong value no longer visible to the patient
    assert client.get("/api/doctor/results", headers=dh).json() == []
    client.put(f"/api/lab/results/{res['id']}/validate", headers=h)
    client.put(f"/api/lab/results/{res['id']}/transmit", headers=h)
    assert client.get("/api/patient/results", headers=ph).json() == []        # still needs the doctor's release
    client.put(f"/api/doctor/results/{res['id']}/release", headers=dh)
    assert client.get("/api/patient/results", headers=ph).json()[0]["cd4_count"] == 480


# ======================= doctors' professional space =======================
POST = {"title": "Nouvelle étude", "content": "Résumé d'une étude partagée entre confrères.", "category": "study",
        "source_url": "https://example.com/study"}


def test_only_doctors_and_admins_enter_the_space(client, world, session):
    create_user(session, "docp", "doctor", approved=False)
    assert client.get("/api/doctor-space/posts").status_code == 401
    for name in ("pat1", "lab1", "tech1"):
        h = login(client, name)
        assert client.get("/api/doctor-space/posts", headers=h).status_code == 403
        assert client.post("/api/doctor-space/posts", json=POST, headers=h).status_code == 403
    from backend.tests.helpers import token_headers_for
    assert client.get("/api/doctor-space/posts", headers=token_headers_for(session.scalar(select(type(world.doc)).where(type(world.doc).username == "docp")).id)).status_code == 403


def test_doctor_post_lifecycle_and_ownership(client, world, session):
    h1, h2 = login(client, "doc1"), login(client, "doc2")
    r = client.post("/api/doctor-space/posts", json=POST, headers=h1)
    assert r.status_code == 201
    post = r.json()
    assert post["author_name"] == "Dr doc1" and post["is_mine"] is True and post["author_role"] == "doctor"
    other_view = client.get("/api/doctor-space/posts", headers=h2).json()
    assert len(other_view) == 1 and other_view[0]["is_mine"] is False          # colleagues see it
    assert client.put(f"/api/doctor-space/posts/{post['id']}", json={**POST, "title": "Hacked"}, headers=h2).status_code == 404
    assert client.delete(f"/api/doctor-space/posts/{post['id']}", headers=h2).status_code == 404
    assert client.put(f"/api/doctor-space/posts/{post['id']}", json={**POST, "title": "Édité"}, headers=h1).json()["title"] == "Édité"
    assert client.delete(f"/api/doctor-space/posts/{post['id']}", headers=h1).status_code == 204
    assert client.get("/api/doctor-space/posts", headers=h1).json() == []
    actions = {a.action for a in session.scalars(select(AuditLog))}
    assert {"doctor_post_created", "doctor_post_updated", "doctor_post_deleted"} <= actions


def test_post_validation_and_category_filter(client, world):
    h = login(client, "doc1")
    assert client.post("/api/doctor-space/posts", json={**POST, "source_url": "javascript:alert(1)"}, headers=h).status_code == 422
    assert client.post("/api/doctor-space/posts", json={**POST, "category": "gossip"}, headers=h).status_code == 422
    assert client.post("/api/doctor-space/posts", json={**POST, "title": "ab"}, headers=h).status_code == 422
    assert client.post("/api/doctor-space/posts", json={**POST, "author_id": 1}, headers=h).status_code == 422   # mass assignment
    client.post("/api/doctor-space/posts", json=POST, headers=h)
    client.post("/api/doctor-space/posts", json={**POST, "category": "news", "source_url": None}, headers=h)
    assert len(client.get("/api/doctor-space/posts?category=news", headers=h).json()) == 1
    assert client.get("/api/doctor-space/posts?category=nope", headers=h).status_code == 422


def test_admin_moderation(client, world, session):
    dh = login(client, "doc1")
    ah = login(client, "root")
    pid = client.post("/api/doctor-space/posts", json=POST, headers=dh).json()["id"]
    hidden = client.put(f"/api/doctor-space/posts/{pid}/hide", headers=ah).json()
    assert hidden["is_hidden"] is True
    assert client.get("/api/doctor-space/posts", headers=dh).json() == []                       # doctors no longer see it
    assert client.get("/api/doctor-space/posts", headers=ah).json()[0]["is_hidden"] is True     # admin still sees it
    assert client.put(f"/api/doctor-space/posts/{pid}", json=POST, headers=dh).status_code == 404   # author cannot edit a moderated post
    assert client.put(f"/api/doctor-space/posts/{pid}/hide", headers=dh).status_code == 403
    assert client.put(f"/api/doctor-space/posts/{pid}/unhide", headers=ah).json()["is_hidden"] is False
    assert len(client.get("/api/doctor-space/posts", headers=dh).json()) == 1
    assert client.delete(f"/api/doctor-space/posts/{pid}", headers=ah).status_code == 204       # admin may delete any post
    assert session.scalar(select(DoctorPost)) is None
    assert {"doctor_post_hidden", "doctor_post_unhidden"} <= {a.action for a in session.scalars(select(AuditLog))}


def test_admin_can_publish_in_the_space_and_is_labelled(client, world):
    ah, dh = login(client, "root"), login(client, "doc1")
    r = client.post("/api/doctor-space/posts", json={**POST, "category": "guideline"}, headers=ah)
    assert r.status_code == 201 and r.json()["author_name"] is None and r.json()["author_role"] == "admin"
    assert client.get("/api/doctor-space/posts", headers=dh).json()[0]["author_role"] == "admin"


def test_doctor_space_is_not_public(client, world):
    client.post("/api/doctor-space/posts", json=POST, headers=login(client, "doc1"))
    assert "Nouvelle étude" not in client.get("/api/public/content").text
    assert "Nouvelle étude" not in client.get("/api/public/videos").text
