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
    assert len(client.get("/api/patient/results", headers=login(client, "patient3", PW)).json()) == 1   # newest HCV not released yet
    assert len(client.get("/api/patient/results", headers=login(client, "patient4", PW)).json()) == 0
    docs = client.get("/api/doctor/results", headers=login(client, "dr_benali", PW)).json()
    assert len(docs) == 9 and sum(1 for d in docs if d["released_at"] is None) == 1 and {d["patient_code"] for d in docs}.isdisjoint({"P-0000"})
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
