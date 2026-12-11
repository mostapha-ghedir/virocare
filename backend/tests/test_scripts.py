import pytest
from sqlalchemy import select

from backend.models import User
from backend.tests.helpers import login
from scripts.create_admin import create_admin


def test_create_admin_and_login(client, session):
    create_admin(session, "Root_Admin", "Root@Example.test", "Str0ngPassword1")
    u = session.scalar(select(User).where(User.username == "root_admin"))
    assert u.role == "admin" and u.is_approved and u.hashed_password.startswith("$2")
    assert login(client, "root_admin")


def test_create_admin_rejects_weak_password_and_duplicates(session):
    with pytest.raises(ValueError):
        create_admin(session, "root1", "r@example.com", "weak")
    create_admin(session, "root1", "r@example.com", "Str0ngPassword1")
    with pytest.raises(ValueError):
        create_admin(session, "root1", "other@example.com", "Str0ngPassword1")
