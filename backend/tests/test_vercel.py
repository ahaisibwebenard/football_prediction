from starlette.requests import Request

from backend.config import database_url
from backend.main import cron_secret_valid


def test_database_url_normalizes_postgres_scheme(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@host/db")
    monkeypatch.delenv("POSTGRES_URL", raising=False)
    monkeypatch.delenv("POSTGRES_URL_NON_POOLING", raising=False)

    assert database_url() == "postgresql+psycopg2://user:pass@host/db"


def test_database_url_prefers_postgres_url(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("POSTGRES_URL", "postgresql://user:pass@host/db")
    monkeypatch.delenv("POSTGRES_URL_NON_POOLING", raising=False)

    assert database_url() == "postgresql+psycopg2://user:pass@host/db"


def test_database_url_rejects_sqlite(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./predictpro.db")
    monkeypatch.delenv("POSTGRES_URL", raising=False)
    monkeypatch.delenv("POSTGRES_URL_NON_POOLING", raising=False)

    try:
        database_url()
    except RuntimeError as exc:
        assert "Only PostgreSQL" in str(exc)
    else:
        raise AssertionError("SQLite database URL was accepted")


def test_cron_secret_requires_matching_bearer(monkeypatch):
    monkeypatch.setenv("CRON_SECRET", "test-cron-secret")
    request = Request(
        {
            "type": "http",
            "headers": [(b"authorization", b"Bearer test-cron-secret")],
        }
    )

    assert cron_secret_valid(request)
