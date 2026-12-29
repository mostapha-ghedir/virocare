import re
from datetime import timedelta

import jwt as pyjwt
from sqlalchemy import select

from backend.config import get_settings
from backend.models import AuditLog, PatientProfile, User
from backend.security.rate_limit import limiter
from backend.tests.helpers import PASSWORD, create_user, login, patient_payload, token_headers_for
from backend.utils.helpers import utcnow


# ---------------- registration ----------------
def test_register_patient_success(client, session):
    r = client.post("/api/auth/register", json=patient_payload())
    assert r.status_code == 201
    body = r.json()
    assert body["message_key"] == "register_success"
    assert body["user"]["role"] == "patient" and body["user"]["is_approved"] is True
    assert "hashed_password" not in r.text and PASSWORD not in r.text
    user = session.scalar(select(User).where(User.username == "alice"))
    profile = session.scalar(select(PatientProfile).where(PatientProfile.user_id == user.id))
    assert re.fullmatch(r"P-\d{6}", profile.patient_code)
    assert user.hashed_password.startswith("$2")  # bcrypt, never plaintext


def test_patient_codes_are_unique(client, session):
    for i in range(5):
        client.post("/api/auth/register", json=patient_payload(username=f"user{i}", email=f"u{i}@example.com"))
    codes = [p.patient_code for p in session.scalars(select(PatientProfile)).all()]
    assert len(codes) == 5 and len(set(codes)) == 5


def test_register_doctor_is_pending(client):
    r = client.post("/api/auth/register", json={
        "role": "doctor", "username": "drx", "email": "drx@example.com", "password": PASSWORD,
        "full_name": "Dr X", "specialty": "Infectiology", "license_number": "LIC-1"})
    assert r.status_code == 201
    assert r.json()["user"]["is_approved"] is False
    assert r.json()["message_key"] == "register_pending_approval"


def test_register_lab_is_pending(client):
    r = client.post("/api/auth/register", json={
        "role": "lab", "username": "labx", "email": "labx@example.com", "password": PASSWORD,
        "full_name": "Lab Owner", "lab_name": "Lab X", "address": "1 Rue Test"})
    assert r.status_code == 201 and r.json()["user"]["is_approved"] is False


def test_duplicate_username_and_email(client):
    assert client.post("/api/auth/register", json=patient_payload()).status_code == 201
    r1 = client.post("/api/auth/register", json=patient_payload(email="other@example.com"))
    r2 = client.post("/api/auth/register", json=patient_payload(username="alice2", email="ALICE@example.com"))
    assert r1.status_code == 409 and r2.status_code == 409
    assert r1.json()["error"]["code"] == "account_exists"


def test_admin_cannot_register_publicly(client):
    r = client.post("/api/auth/register", json=patient_payload(role="admin"))
    assert r.status_code == 422


def test_mass_assignment_rejected(client):
    r = client.post("/api/auth/register", json=patient_payload(is_approved=True))
    assert r.status_code == 422
    r = client.post("/api/auth/register", json=patient_payload(patient_code="P-000001"))
    assert r.status_code == 422


def test_weak_password_rejected_and_not_echoed(client):
    r = client.post("/api/auth/register", json=patient_payload(password="weak"))
    assert r.status_code == 422
    assert "weak" not in r.text.replace("password_too_short", "")
    assert r.json()["error"]["code"] == "validation_error"


# ---------------- login ----------------
def test_login_success_and_me(client):
    client.post("/api/auth/register", json=patient_payload())
    h = login(client, "alice")
    r = client.get("/api/auth/me", headers=h)
    assert r.status_code == 200 and r.json()["username"] == "alice"


def test_login_with_email(client):
    client.post("/api/auth/register", json=patient_payload())
    assert login(client, "alice@example.com")


def test_invalid_credentials_same_error_for_unknown_and_wrong(client):
    client.post("/api/auth/register", json=patient_payload())
    wrong = client.post("/api/auth/login", data={"username": "alice", "password": "Wrong-Password-1"})
    unknown = client.post("/api/auth/login", data={"username": "nobody", "password": "Wrong-Password-1"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.headers["www-authenticate"] == "Bearer"


def test_unapproved_account_cannot_login(client, session):
    create_user(session, "docp", "doctor", approved=False)
    r = client.post("/api/auth/login", data={"username": "docp", "password": PASSWORD})
    assert r.status_code == 403 and r.json()["error"]["code"] == "account_pending_approval"


def test_inactive_account_cannot_login(client, session):
    create_user(session, "gone", "patient", active=False)
    r = client.post("/api/auth/login", data={"username": "gone", "password": PASSWORD})
    assert r.status_code == 403 and r.json()["error"]["code"] == "account_disabled"


def test_unapproved_token_cannot_access_protected_endpoint(client, session):
    u = create_user(session, "docp", "doctor", approved=False)
    r = client.get("/api/auth/me", headers=token_headers_for(u.id))
    assert r.status_code == 403 and r.json()["error"]["code"] == "account_pending_approval"


def test_deactivated_user_existing_token_stops_working(client, session):
    u = create_user(session, "pat", "patient")
    h = login(client, "pat")
    assert client.get("/api/auth/me", headers=h).status_code == 200
    u.is_active = False
    session.commit()
    assert client.get("/api/auth/me", headers=h).status_code == 403


def test_subaccount_blocked_when_parent_deactivated(client, session):
    parent = create_user(session, "mainlab", "lab")
    create_user(session, "tech1", "lab", parent_id=parent.id)
    h = login(client, "tech1")
    parent.is_active = False
    session.commit()
    assert client.get("/api/auth/me", headers=h).status_code == 403


# ---------------- token validation ----------------
def test_missing_and_garbage_token(client):
    assert client.get("/api/auth/me").status_code == 401
    r = client.get("/api/auth/me", headers={"Authorization": "Bearer not.a.jwt"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_token"


def test_expired_token(client, session):
    u = create_user(session, "pat")
    s = get_settings()
    tok = pyjwt.encode({"sub": str(u.id), "exp": utcnow() - timedelta(minutes=1)}, s.jwt_secret_key, algorithm="HS256")
    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "token_expired"


def test_token_signed_with_wrong_secret_or_alg_none(client, session):
    u = create_user(session, "pat")
    exp = utcnow() + timedelta(minutes=5)
    forged = pyjwt.encode({"sub": str(u.id), "exp": exp}, "not-the-server-secret-" + "z" * 24, algorithm="HS256")   # never equal to the real one
    none_tok = pyjwt.encode({"sub": str(u.id), "exp": exp}, None, algorithm="none")
    for t in (forged, none_tok):
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {t}"}).status_code == 401


def test_token_for_deleted_user(client, session):
    u = create_user(session, "pat")
    h = token_headers_for(u.id)
    session.delete(session.get(PatientProfile, 1))
    session.delete(u)
    session.commit()
    assert client.get("/api/auth/me", headers=h).status_code == 401


# ---------------- audit, rate limit, headers ----------------
def test_login_attempts_are_audited_without_secrets(client, session):
    client.post("/api/auth/register", json=patient_payload())
    client.post("/api/auth/login", data={"username": "alice", "password": "Wrong-Password-1"})
    login(client, "alice")
    actions = [a.action for a in session.scalars(select(AuditLog)).all()]
    assert {"user_registered", "login_failed", "login_success"} <= set(actions)
    dump = " ".join(f"{a.details}" for a in session.scalars(select(AuditLog)).all())
    assert "Wrong-Password-1" not in dump and PASSWORD not in dump


def test_login_rate_limited(client):
    limiter.enabled = True
    limiter.reset()
    codes = [client.post("/api/auth/login", data={"username": "x", "password": "y"}).status_code for _ in range(12)]
    assert codes[:10] == [401] * 10 and 429 in codes[10:]


def test_security_headers_present(client):
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert "default-src 'none'" in r.headers["content-security-policy"]


def test_unexpected_error_does_not_leak_details(client):
    r = client.get("/api/does-not-exist")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


# ---------------- password change ----------------
def test_change_password_flow(client, session):
    create_user(session, "pat1", "patient")
    h = login(client, "pat1")
    new = "An0therStrongPass"
    wrong = client.put("/api/auth/password", headers=h, json={"current_password": "wrong", "new_password": new})
    assert wrong.status_code == 400 and wrong.json()["error"]["code"] == "invalid_current_password"   # never 401 (= expired session)
    assert client.get("/api/auth/me", headers=h).status_code == 200                                 # and the session is untouched
    assert client.put("/api/auth/password", headers=h, json={"current_password": PASSWORD, "new_password": "weak"}).status_code == 422
    r = client.put("/api/auth/password", headers=h, json={"current_password": PASSWORD, "new_password": PASSWORD})
    assert r.status_code == 409 and r.json()["error"]["code"] == "password_unchanged"
    assert client.put("/api/auth/password", headers=h, json={"current_password": PASSWORD, "new_password": new}).status_code == 204
    assert client.post("/api/auth/login", data={"username": "pat1", "password": PASSWORD}).status_code == 401
    assert login(client, "pat1", new)
    actions = [a.action for a in session.scalars(select(AuditLog))]
    assert "password_changed" in actions and "password_change_failed" in actions
    assert new not in " ".join(a.details or "" for a in session.scalars(select(AuditLog)))


def test_change_password_requires_authentication(client):
    assert client.put("/api/auth/password", json={"current_password": "x", "new_password": "An0therStrongPass"}).status_code == 401


def test_production_refuses_to_start_without_rate_limiting_or_secret(monkeypatch):
    import pytest
    from pydantic import ValidationError
    from backend.config import Settings
    with pytest.raises(ValidationError):
        Settings(environment="production", jwt_secret_key="k" * 40, rate_limit_enabled=False)
    with pytest.raises(ValidationError):
        Settings(environment="production", jwt_secret_key="")
    assert Settings(environment="production", jwt_secret_key="k" * 40).rate_limit_enabled is True
    assert Settings(environment="development", jwt_secret_key="k" * 40, rate_limit_enabled=False).rate_limit_enabled is False
