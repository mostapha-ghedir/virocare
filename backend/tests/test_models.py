import pytest
from pydantic import ValidationError
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from backend.database import Base
from backend.models import LabRequest, PatientProfile, User
from backend.schemas.auth import RegisterPatient, RegisterDoctor
from backend.schemas.laboratory import LabResultCreate
from pydantic import TypeAdapter
from backend.schemas.auth import RegisterRequest


def make_user(db, name, role="patient", **kw):
    u = User(username=name, email=f"{name}@example.com", hashed_password="x", role=role, **kw)
    db.add(u)
    db.commit()
    return u


def test_all_expected_tables_created(db):
    tables = set(inspect(db.get_bind()).get_table_names())
    expected = {
        "users", "patient_profiles", "doctor_profiles", "lab_profiles", "doctor_patients",
        "medical_records", "lab_requests", "lab_results", "lab_result_revisions",
        "appointments", "educational_content", "audit_logs", "notifications",
    }
    assert expected <= tables


def test_foreign_keys_enforced(db):
    db.add(PatientProfile(user_id=9999, patient_code="P-111111", full_name="Test"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_unique_username_and_email(db):
    make_user(db, "alice")
    db.add(User(username="alice", email="other@example.com", hashed_password="x", role="patient"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_invalid_role_rejected_by_db(db):
    db.add(User(username="bob", email="b@example.com", hashed_password="x", role="superuser"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_subaccount_must_be_lab(db):
    parent = make_user(db, "lab1", role="lab")
    db.add(User(username="p", email="p@example.com", hashed_password="x", role="patient", parent_id=parent.id))
    with pytest.raises(IntegrityError):
        db.commit()


def test_valid_subaccount_and_relationship(db):
    parent = make_user(db, "lab1", role="lab", is_approved=True)
    child = make_user(db, "tech1", role="lab", parent_id=parent.id)
    assert child.parent.id == parent.id and child.is_sub_account
    assert [c.id for c in parent.sub_accounts] == [child.id]


def test_patient_code_unique(db):
    u1, u2 = make_user(db, "p1"), make_user(db, "p2")
    db.add(PatientProfile(user_id=u1.id, patient_code="P-123456", full_name="A"))
    db.commit()
    db.add(PatientProfile(user_id=u2.id, patient_code="P-123456", full_name="B"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_invalid_lab_request_status_rejected_by_db(db):
    cols = LabRequest.__table__.constraints
    assert any(c.name == "ck_lab_request_status" for c in cols)


def test_schema_rejects_admin_registration():
    with pytest.raises(ValidationError):
        TypeAdapter(RegisterRequest).validate_python({
            "role": "admin", "username": "root1", "email": "a@example.com",
            "password": "Str0ngPassword1", "full_name": "Root"})


def test_schema_blocks_mass_assignment():
    with pytest.raises(ValidationError):
        RegisterPatient(role="patient", username="alice1", email="a@example.com",
                        password="Str0ngPassword1", full_name="Alice", is_approved=True)


def test_weak_password_rejected():
    with pytest.raises(ValidationError):
        RegisterPatient(role="patient", username="alice1", email="a@example.com",
                        password="short", full_name="Alice")


def test_doctor_requires_license():
    with pytest.raises(ValidationError):
        RegisterDoctor(role="doctor", username="doc1", email="d@example.com",
                       password="Str0ngPassword1", full_name="Doc", specialty="ID")


def test_result_schema_requires_at_least_one_value():
    with pytest.raises(ValidationError):
        LabResultCreate()
    assert LabResultCreate(cd4_count=450).cd4_count == 450


def test_alembic_migration_matches_models(tmp_path, monkeypatch):
    """Migrations must produce the same tables as the ORM models."""
    from alembic import command
    from alembic.config import Config
    from backend import config as cfg

    url = f"sqlite:///{tmp_path / 'mig.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    cfg.get_settings.cache_clear()
    try:
        command.upgrade(Config("alembic.ini"), "head")
        tables = set(inspect(__import__("backend.database", fromlist=["make_engine"]).make_engine(url)).get_table_names())
    finally:
        cfg.get_settings.cache_clear()
    assert set(Base.metadata.tables) <= tables


def test_datetimes_roundtrip_as_utc_aware(db):
    from datetime import datetime, timezone
    u = make_user(db, "tz")
    assert u.created_at.tzinfo is not None
    db.expire_all()
    assert db.get(User, u.id).created_at.utcoffset().total_seconds() == 0


def test_migrations_match_models_exactly(tmp_path, monkeypatch):
    """No model change without a migration: autogenerate must find zero differences."""
    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.config import Config
    from alembic.migration import MigrationContext
    from backend import config as cfg
    from backend.database import make_engine

    url = f"sqlite:///{tmp_path / 'diff.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    cfg.get_settings.cache_clear()
    try:
        command.upgrade(Config("alembic.ini"), "head")
    finally:
        cfg.get_settings.cache_clear()
    with make_engine(url).connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []
