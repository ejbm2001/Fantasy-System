"""Request-scoped SQLAlchemy sessions with one cached engine per database URL."""

from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


@lru_cache(maxsize=8)
def _cached_session_factory(database_url: str) -> sessionmaker[Session]:
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    engine = create_engine(database_url, connect_args=connect_args, pool_pre_ping=True)
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def build_session_factory(database_url: str | None = None) -> sessionmaker[Session]:
    """Return a cached factory; production must provide a durable database URL."""
    url = database_url or get_settings().database_url
    return _cached_session_factory(url)


def get_db_session() -> Generator[Session, None, None]:
    factory = build_session_factory()
    with factory() as session:
        yield session
