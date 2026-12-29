import pytest
from sqlalchemy import func, select

from backend.models import Appointment, EducationalContent, LabRequest, LabResult, User
from backend.tests.helpers import login
from scripts.seed_data import reset, seed

PW = "Demo-Passw0rd-123"


def test_seed_populates_every_required_entity(client, session):
    seed(session, PW)
    count = lambda m, *w: session.scalar(select(func.count()).select_from(m).where(*w))   # noqa: E731
    assert count(User, User.role == "admin") == 1
    assert count(User, User.role == "doctor", User.is_approved.is_(True)) == 2
    assert count(User, User.role == "lab", User.parent_id.is_(None), User.is_approved.is_(True)) == 2
    assert count(User, User.role == "patient") == 5
    statuses = {s for (s,) in session.execute(select(LabRequest.status).distinct())}
    assert statuses == {"requested", "approved_by_lab", "scheduled", "sample_collected", "in_progress", "validated", "transmitted", "cancelled"}
    assert count(LabResult) >= 10 and count(Appointment) >= 4
    assert count(EducationalContent, EducationalContent.video_url.is_not(None)) == 3
    for e in session.scalars(select(EducationalContent)):
        assert e.title_fr and e.title_ar and e.title_en and e.content_fr and e.content_ar and e.content_en


def test_seeded_accounts_work_and_pending_ones_do_not(client, session):
    seed(session, PW)
    for name in ("admin_demo", "dr_benali", "lab_nord", "tech_nord", "patient1"):
        assert login(client, name, PW)
    assert client.post("/api/auth/login", data={"username": "dr_pending", "password": PW}).status_code == 403
    assert len(client.get("/api/admin/users/pending", headers=login(client, "admin_demo", PW)).json()) == 2


def test_seeded_history_is_visible_only_where_allowed(client, session):
    seed(session, PW)
    assert len(client.get("/api/patient/results", headers=login(client, "patient1", PW)).json()) == 4
    assert len(client.get("/api/patient/results", headers=login(client, "patient3", PW)).json()) == 2   # everything transmitted is visible
    assert len(client.get("/api/patient/results", headers=login(client, "patient4", PW)).json()) == 0
    docs = client.get("/api/doctor/results", headers=login(client, "dr_benali", PW)).json()
    assert len(docs) == 9 and all(d["released_at"] for d in docs) and {d["patient_code"] for d in docs}.isdisjoint({"P-0000"})
    kanban = client.get("/api/lab/requests", headers=login(client, "lab_nord", PW)).json()
    assert "patient_id" not in str(kanban) and "Démo" not in str(kanban).replace("Laboratoire Démo", "")


def test_seed_refuses_non_empty_db_and_reset_works(session):
    seed(session, PW)
    with pytest.raises(RuntimeError):
        seed(session, PW)
    reset(session)
    assert session.scalar(select(func.count()).select_from(User)) == 0
    seed(session, PW)


def test_seed_creates_doctor_space_posts(client, session):
    seed(session, PW)
    posts = client.get("/api/doctor-space/posts", headers=login(client, "dr_benali", PW)).json()
    assert len(posts) == 4 and {p["category"] for p in posts} == {"news", "discussion", "study", "guideline"}
    assert client.get("/api/doctor-space/posts", headers=login(client, "patient1", PW)).status_code == 403


def test_seed_creates_public_questions(client, session):
    seed(session, PW)
    public = client.get("/api/public/questions").json()
    assert len(public) == 3 and {q["language"] for q in public} == {"fr", "en", "ar"}
    assert all(q["answered_by_name"] for q in public)
    pending = client.get("/api/doctor-space/questions?status=pending", headers=login(client, "dr_benali", PW)).json()
    assert len(pending) == 2


def test_seed_contains_an_open_conversation(client, session):
    seed(session, PW)
    doc = client.get("/api/doctor/requests", headers=login(client, "dr_benali", PW)).json()
    waiting = [r for r in doc if r["awaiting"] == "doctor"]
    assert len(waiting) == 1 and waiting[0]["unread_messages"] == 1
    thread = client.get(f"/api/requests/{waiting[0]['id']}/thread", headers=login(client, "lab_nord", PW)).json()
    assert thread["messages"][0]["issue_type"] == "info_missing" and thread["awaiting"] == "doctor"


def test_seed_has_separate_doctor_and_laboratory_appointments(client, session):
    seed(session, PW)
    mine = client.get("/api/patient/appointments", headers=login(client, "patient1", PW)).json()
    assert {a["kind"] for a in mine} == {"consultation", "lab_visit"}
    consult = next(a for a in mine if a["kind"] == "consultation")
    visit = next(a for a in mine if a["kind"] == "lab_visit")
    assert consult["status"] == "finalized" and consult["doctor_name"] and consult["lab_name"] is None
    assert visit["status"] == "pending" and visit["lab_name"] and visit["doctor_name"] is None and visit["request_test_type"] == "full_panel"
    p2 = {a["kind"]: a for a in client.get("/api/patient/appointments", headers=login(client, "patient2", PW)).json()}
    assert p2["consultation"]["status"] == "confirmed_by_doctor" and p2["consultation"]["patient_confirmed"] is False
    assert p2["lab_visit"]["status"] == "confirmed_by_lab" and p2["lab_visit"]["patient_confirmed"] is False
    doc = client.get("/api/doctor/appointments", headers=login(client, "dr_benali", PW)).json()
    assert all("lab_name" not in a for a in doc) and len(doc) == 4
    lab = client.get("/api/lab/appointments", headers=login(client, "lab_nord", PW)).json()
    assert len(lab) == 3 and "Démo" not in str([a.get("patient_name") for a in lab])
    assert len(client.get("/api/patient/lab-requests", headers=login(client, "patient1", PW)).json()) == 6
