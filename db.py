"""Notes storage for Pulse.

On Cloud Run the notes are kept in Cloud SQL (MySQL). Cloud Run's built-in
Cloud SQL connection gives a socket at /cloudsql/<connection name>, and the
app logs in with DB_USER / DB_PASS.

Without INSTANCE_CONNECTION_NAME (on my laptop and in the tests) the notes go
into a small SQLite file instead, so nothing else has to be installed.
"""
import os
import threading
from datetime import datetime, timezone

from sqlalchemy import (Column, DateTime, Integer, MetaData, String, Table,
                        create_engine, delete, func, insert, select, update)
from sqlalchemy.engine import URL

MAX_TEXT = 500     # longest note, in characters
MAX_NOTES = 200    # keep the table small (my mentor asked to keep the cost low)

metadata = MetaData()

notes = Table(
    "notes", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("site", String(100), nullable=False, default=""),   # "" means General
    Column("text", String(MAX_TEXT), nullable=False),
    Column("created_at", DateTime, nullable=False),
    Column("updated_at", DateTime, nullable=False),
)

_engine = None
_lock = threading.Lock()


class NotesFull(Exception):
    """Raised when MAX_NOTES is reached."""


def database_url():
    connection_name = os.getenv("INSTANCE_CONNECTION_NAME")
    if connection_name:
        return URL.create(
            "mysql+pymysql",
            username=os.environ["DB_USER"],
            password=os.environ["DB_PASS"],
            database=os.getenv("DB_NAME", "pulse"),
            query={"unix_socket": f"/cloudsql/{connection_name}"},
        )
    return os.getenv("DATABASE_URL", "sqlite:////tmp/pulse-notes.db")


def storage():
    """Where the notes are kept, shown on the page: 'Cloud SQL (MySQL)' or 'SQLite (local)'."""
    return "Cloud SQL (MySQL)" if os.getenv("INSTANCE_CONNECTION_NAME") else "SQLite (local)"


def get_engine():
    """Connect on first use (not at start-up), and create the table if it is missing."""
    global _engine
    with _lock:
        if _engine is None:
            url = database_url()
            if str(url).startswith("sqlite"):
                engine = create_engine(url)
            else:
                # Small pool: up to 5 containers x 4 connections stays far below MySQL's limit.
                engine = create_engine(url, pool_size=2, max_overflow=2,
                                       pool_pre_ping=True, pool_recycle=1800)
            metadata.create_all(engine)
            _engine = engine
    return _engine


def reset():
    """Forget the current connection (used by the tests)."""
    global _engine
    with _lock:
        if _engine is not None:
            _engine.dispose()
        _engine = None


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)   # stored as UTC


def _row(r):
    return {"id": r.id, "site": r.site, "text": r.text,
            "created_at": r.created_at, "updated_at": r.updated_at}


def list_notes():
    with get_engine().connect() as conn:
        rows = conn.execute(select(notes).order_by(notes.c.id.desc())).all()
    return [_row(r) for r in rows]


def add_note(text, site=""):
    with get_engine().begin() as conn:
        count = conn.execute(select(func.count()).select_from(notes)).scalar_one()
        if count >= MAX_NOTES:
            raise NotesFull(f"Notes are full ({MAX_NOTES}). Delete some first.")
        now = _now()
        new_id = conn.execute(insert(notes).values(
            site=site, text=text, created_at=now, updated_at=now)).inserted_primary_key[0]
        row = conn.execute(select(notes).where(notes.c.id == new_id)).one()
    return _row(row)


def update_note(note_id, text, site=""):
    """Returns the changed note, or None if there is no note with this id."""
    with get_engine().begin() as conn:
        changed = conn.execute(update(notes).where(notes.c.id == note_id).values(
            site=site, text=text, updated_at=_now())).rowcount
        if not changed:
            return None
        row = conn.execute(select(notes).where(notes.c.id == note_id)).one()
    return _row(row)


def delete_note(note_id):
    """Returns True if a note was deleted."""
    with get_engine().begin() as conn:
        return conn.execute(delete(notes).where(notes.c.id == note_id)).rowcount > 0