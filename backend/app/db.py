from collections.abc import Iterator

from sqlalchemy import Connection, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


_connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
# pre_ping: a hosted database that went to sleep drops its connections, so check one before using it.
engine = create_engine(settings.database_url, connect_args=_connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def add_missing_columns(connection: Connection) -> None:
    """create_all only creates missing tables, so columns added to an existing table later are added here."""
    tables = Base.metadata.tables
    for column in (tables["library_songs"].c.added_at, tables["artist_names"].c.checked_at):
        table = column.table.name
        if column.name not in {existing["name"] for existing in inspect(connection).get_columns(table)}:
            connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column.name} {column.type.compile(connection.dialect)}"))
