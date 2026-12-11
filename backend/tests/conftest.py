import os

# Must be set before backend modules read settings.
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-not-for-production-0123456789")
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_unused.db")
os.environ.setdefault("BCRYPT_ROUNDS", "4")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

import backend.models  # noqa: F401
from backend.database import Base, get_db, make_engine
from backend.main import app
from backend.security.rate_limit import limiter


@pytest.fixture()
def db(tmp_path):
    """Fresh temporary SQLite database per test (no HTTP)."""
    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture()
def client(tmp_path):
    """TestClient wired to a temporary database. Rate limiting is off unless a test enables it."""
    engine = make_engine(f"sqlite:///{tmp_path / 'api.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def override_get_db():
        s = factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_get_db
    limiter.enabled = False
    limiter.reset()
    with TestClient(app) as c:
        c.session_factory = factory
        yield c
    app.dependency_overrides.clear()
    limiter.enabled = True
    engine.dispose()


@pytest.fixture()
def session(client):
    s = client.session_factory()
    yield s
    s.close()


@pytest.fixture()
def world(client, session):
    """Two labs (one with a technician), two doctors, two patients; doc1 <-> pat1 assigned."""
    from types import SimpleNamespace
    from backend.tests.helpers import create_user, link
    w = SimpleNamespace(
        lab=create_user(session, "lab1", "lab"), lab2=create_user(session, "lab2", "lab"),
        doc=create_user(session, "doc1", "doctor"), doc2=create_user(session, "doc2", "doctor"),
        pat=create_user(session, "pat1", "patient"), pat2=create_user(session, "pat2", "patient"),
        admin=create_user(session, "root", "admin", with_profile=False))
    w.tech = create_user(session, "tech1", "lab", parent_id=w.lab.id)
    link(session, w.doc, w.pat)
    return w
