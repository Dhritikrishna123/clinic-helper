from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.settings import get_settings


class Base(DeclarativeBase):
    """Declarative base for all SQLAlchemy models."""


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    settings = get_settings()
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        pool_timeout=1.2,
        hide_parameters=True,
        connect_args={"connect_timeout": 2},
    )


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(
        bind=get_engine(),
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


def get_db_session() -> Generator[Session, None, None]:
    """Yield one isolated database session per request. Use cases own commit/rollback."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def check_db_connection(engine: Engine | None = None) -> bool:
    """Return True if PostgreSQL responds to a lightweight SELECT 1 probe."""
    target = engine if engine is not None else get_engine()
    try:
        with target.connect() as conn:
            result = conn.execute(text("SELECT 1")).scalar_one()
            return bool(result == 1)
    except Exception:
        return False
