"""SQLAlchemy engine/session setup."""
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings


def _sqlalchemy_url(url: str) -> str:
    """Force the psycopg3 dialect regardless of how DATABASE_URL is written.

    .env.example, docker-compose, and Supabase's connection string are all
    plain `postgresql://...` — that's the format users copy-paste from
    everywhere, so we don't want to make them edit it. SQLAlchemy just needs
    to be told explicitly to use psycopg (v3), which is what's installed
    (see requirements.txt) instead of the legacy psycopg2 default.
    """
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


engine = create_engine(_sqlalchemy_url(settings.database_url), pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    """FastAPI dependency: yields a session, closes it after the request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
