"""Second notes store for Pulse, kept in Firestore.

On Cloud Run, FIRESTORE_DATABASE names the Firestore database (pulse-notes).
Pulse logs in with its service account automatically: there is no password.

Without FIRESTORE_DATABASE (on my laptop and in the tests) the notes are kept
in memory instead, so nothing has to be installed or signed in. Memory notes
disappear when the app restarts.
"""
import os
import threading
import uuid
from datetime import datetime, timezone

MAX_TEXT = 500
MAX_NOTES = 200
COLLECTION = "notes"

_store = None
_lock = threading.Lock()


class NotesFull(Exception):
    """Raised when MAX_NOTES is reached."""


def _now():
    return datetime.now(timezone.utc)


class MemoryStore:
    """Keeps notes in a dictionary. Used locally and in the tests."""

    label = "Memory (local)"

    def __init__(self):
        self._notes = {}
        self._lock = threading.Lock()

    def list(self):
        with self._lock:
            notes = [dict(n) for n in self._notes.values()]
        return sorted(notes, key=lambda n: n["created_at"], reverse=True)

    def add(self, text, site):
        with self._lock:
            if len(self._notes) >= MAX_NOTES:
                raise NotesFull(f"Notes are full ({MAX_NOTES}). Delete some first.")
            now = _now()
            note = {"id": uuid.uuid4().hex[:20], "site": site, "text": text,
                    "created_at": now, "updated_at": now}
            self._notes[note["id"]] = note
            return dict(note)

    def update(self, note_id, text, site):
        with self._lock:
            note = self._notes.get(note_id)
            if note is None:
                return None
            note.update(site=site, text=text, updated_at=_now())
            return dict(note)

    def delete(self, note_id):
        with self._lock:
            return self._notes.pop(note_id, None) is not None


class FirestoreStore:
    """Keeps notes as documents in the "notes" collection of a Firestore database."""

    label = "Firestore"

    def __init__(self, database):
        from google.cloud import firestore   # only needed on Cloud Run
        self._firestore = firestore
        self._col = firestore.Client(database=database).collection(COLLECTION)

    @staticmethod
    def _note(snapshot):
        data = snapshot.to_dict()
        return {"id": snapshot.id, "site": data.get("site", ""), "text": data.get("text", ""),
                "created_at": data["created_at"], "updated_at": data.get("updated_at", data["created_at"])}

    def list(self):
        query = self._col.order_by("created_at", direction=self._firestore.Query.DESCENDING).limit(MAX_NOTES)
        return [self._note(s) for s in query.stream()]

    def add(self, text, site):
        count = self._col.count().get()[0][0].value
        if count >= MAX_NOTES:
            raise NotesFull(f"Notes are full ({MAX_NOTES}). Delete some first.")
        now = _now()
        ref = self._col.document()                     # Firestore picks a random ID
        ref.set({"site": site, "text": text, "created_at": now, "updated_at": now})
        return {"id": ref.id, "site": site, "text": text, "created_at": now, "updated_at": now}

    def update(self, note_id, text, site):
        ref = self._col.document(note_id)
        if not ref.get().exists:
            return None
        ref.update({"site": site, "text": text, "updated_at": _now()})
        return self._note(ref.get())

    def delete(self, note_id):
        ref = self._col.document(note_id)
        if not ref.get().exists:
            return False
        ref.delete()
        return True


def get_store():
    """Connect on first use, not at start-up."""
    global _store
    with _lock:
        if _store is None:
            database = os.getenv("FIRESTORE_DATABASE")
            _store = FirestoreStore(database) if database else MemoryStore()
    return _store


def reset():
    """Forget the current store (used by the tests)."""
    global _store
    with _lock:
        _store = None