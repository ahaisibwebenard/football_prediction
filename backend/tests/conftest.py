import os
from pathlib import Path

os.environ["JWT_SECRET"] = "tests-use-an-isolated-signing-key-0123456789abcdef"
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
if not TEST_DATABASE_URL:
    raise RuntimeError("Set TEST_DATABASE_URL to an isolated PostgreSQL test database.")
if TEST_DATABASE_URL.startswith("sqlite"):
    raise RuntimeError("SQLite is not supported; TEST_DATABASE_URL must be PostgreSQL.")
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["POSTGRES_SSLMODE"] = os.getenv("POSTGRES_SSLMODE", "disable")
os.environ["APP_ENV"] = "development"
os.environ["APP_URL"] = "http://testserver"
os.environ["FOOTBALL_SYNC_ENABLED"] = "false"
os.environ["SEED_ADMIN_USERNAME"] = "admin"
TEST_ADMIN_PASSWORD = "test-only-admin-bootstrap-password"
os.environ["SEED_ADMIN_PASSWORD"] = TEST_ADMIN_PASSWORD
os.environ["SEED_ADMIN_EMAIL"] = "admin@predictpro.local"
import pytest
from fastapi.testclient import TestClient
from backend.main import app
from backend.db import engine, SessionLocal
from backend.models.entities import Base
from backend.seed.seed import main, seed_sample


@pytest.fixture
def client():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    main()
    with SessionLocal() as session:
        seed_sample(session)
        session.commit()
    with TestClient(app) as c:
        yield c
    Base.metadata.drop_all(engine)


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


def login(client, name="admin", password=TEST_ADMIN_PASSWORD):
    r = client.post("/api/auth/login", json={"login": name, "password": password})
    assert r.status_code == 200, r.text
    csrf = r.json()["csrf"]
    if name == "admin" and r.json()["user"]["must_change"]:
        r = client.post(
            "/api/auth/password",
            json={"current_password": password, "password": "Admin-secure-2026!"},
            headers={"x-csrf-token": csrf},
        )
        assert r.status_code == 200, r.text
        csrf = r.json()["csrf"]
    return {"x-csrf-token": csrf}


def signup(client, name="tester"):
    r = client.post(
        "/api/auth/signup",
        json={
            "name": "Benard Test",
            "username": name,
            "email": name + "@example.com",
            "password": "Test-password-2026!",
        },
    )
    assert r.status_code == 201, r.text
    return {"x-csrf-token": r.json()["csrf"]}, r.json()["user"]
