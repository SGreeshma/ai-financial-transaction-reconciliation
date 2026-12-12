from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import Numeric, String, create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.types import TypeDecorator

from ..configuration import settings


class Dec(TypeDecorator):
    """Exact decimals: NUMERIC on PostgreSQL, text on SQLite (SQLite NUMERIC would use floats)."""

    impl = String(48)
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(Numeric(30, 10))
        return dialect.type_descriptor(String(48))

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, float):
            raise TypeError("float values are not accepted for financial columns")
        number = Decimal(value)
        return number if dialect.name == "postgresql" else format(number, "f")

    def process_result_value(self, value, dialect):
        return None if value is None else Decimal(str(value))


class Base(DeclarativeBase):
    pass


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


SessionLocal = sessionmaker(autoflush=True, expire_on_commit=False)
_engine = None


def configure(url: str | None = None):
    global _engine
    if _engine is not None:
        _engine.dispose()
    url = url or settings.database_url()
    args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    _engine = create_engine(url, connect_args=args)
    if url.startswith("sqlite"):
        @event.listens_for(_engine, "connect")
        def _pragmas(conn, _record):
            conn.execute("PRAGMA foreign_keys=ON")
    SessionLocal.configure(bind=_engine)
    return _engine


def get_engine():
    return _engine or configure()


def get_session():
    get_engine()
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
