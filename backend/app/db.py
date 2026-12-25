from collections.abc import Iterator

from sqlalchemy import Connection, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


_connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=_connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def add_missing_columns(connection: Connection) -> None:
    """create_all only creates missing tables, so columns added to an existing table later are added here."""
    column = Base.metadata.tables["library_songs"].c.added_at
    if column.name not in {existing["name"] for existing in inspect(connection).get_columns("library_songs")}:
        connection.execute(text(f"ALTER TABLE library_songs ADD COLUMN {column.name} {column.type.compile(connection.dialect)}"))
