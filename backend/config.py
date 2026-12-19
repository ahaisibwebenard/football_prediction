import os
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
ENV = os.getenv("APP_ENV", "development")
URL = (
    os.getenv("APP_URL")
    or (
        f"https://{os.getenv('VERCEL_URL')}"
        if os.getenv("VERCEL_URL")
        else "http://localhost:8000"
    )
).rstrip("/")
SECRET = os.getenv("JWT_SECRET", "")
if len(SECRET) < 32:
    raise RuntimeError("Set JWT_SECRET to at least 32 random characters in .env.")
if ENV == "production" and not URL.startswith("https://"):
    raise RuntimeError("Production requires an HTTPS APP_URL.")


def database_url():
    value = (
        os.getenv("DATABASE_URL")
        or os.getenv("POSTGRES_URL")
        or os.getenv("POSTGRES_URL_NON_POOLING")
    )
    if not value:
        raise RuntimeError(
            "Set DATABASE_URL, POSTGRES_URL, or POSTGRES_URL_NON_POOLING "
            "to a PostgreSQL connection URL."
        )
    if value.startswith("postgres://"):
        value = "postgresql+psycopg2://" + value[len("postgres://") :]
    elif value.startswith("postgresql://"):
        value = "postgresql+psycopg2://" + value[len("postgresql://") :]
    elif not value.startswith("postgresql+psycopg2://"):
        raise RuntimeError("Only PostgreSQL database URLs are supported.")
    return value


DB_URL = database_url()
COOKIE = "__Host-predictpro" if ENV == "production" else "predictpro"
SECURE = ENV == "production"
configured_hosts = os.getenv("ALLOWED_HOSTS")
if configured_hosts:
    HOSTS = [x.strip() for x in configured_hosts.split(",") if x.strip()]
elif os.getenv("VERCEL"):
    HOSTS = [urlsplit(URL).hostname or "localhost", "*.vercel.app"]
else:
    HOSTS = ["localhost", "127.0.0.1", "testserver"]
