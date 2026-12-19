import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from backend.config import DB_URL

engine = create_engine(
    DB_URL,
    poolclass=NullPool,
    pool_pre_ping=True,
    connect_args={
        "connect_timeout": 5,
        "sslmode": os.getenv("POSTGRES_SSLMODE", "require"),
        "options": "-c statement_timeout=30000",
    },
    hide_parameters=True,
)


SessionLocal = sessionmaker(engine, expire_on_commit=False)


def get_db():
    with SessionLocal() as db:
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
