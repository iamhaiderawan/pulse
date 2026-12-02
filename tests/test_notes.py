import pytest
from sqlalchemy.exc import OperationalError

import app as webapp
import db


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Every test gets its own empty SQLite file, so tests never touch Cloud SQL."""
    monkeypatch.delenv("INSTANCE_CONNECTION_NAME", raising=False)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'notes.db'}")
    monkeypatch.setenv("SITES", "PeerEd dev|https://dev.example,Google|https://google.example")
    db.reset()
    yield webapp.app.test_client()
    db.reset()


def test_there_are_no_notes_at_the_start(client):
    data = client.get("/api/notes").get_json()

    assert data["notes"] == []
    assert data["storage"] == "SQLite (local)"


def test_a_new_note_is_saved_and_listed(client):
    response = client.post("/api/notes", json={"text": "  Staging slow after deploy  ", "site": "PeerEd dev"})

    assert response.status_code == 201
    notes = client.get("/api/notes").get_json()["notes"]
    assert len(notes) == 1
    assert notes[0]["text"] == "Staging slow after deploy"   # spaces around it are removed
    assert notes[0]["site"] == "PeerEd dev"
    assert notes[0]["edited"] is False


def test_newest_note_comes_first(client):
    client.post("/api/notes", json={"text": "first"})
    client.post("/api/notes", json={"text": "second"})

    notes = client.get("/api/notes").get_json()["notes"]

    assert [n["text"] for n in notes] == ["second", "first"]


def test_empty_note_is_refused(client):
    response = client.post("/api/notes", json={"text": "   "})

    assert response.status_code == 400
    assert client.get("/api/notes").get_json()["notes"] == []


def test_too_long_note_is_refused(client):
    response = client.post("/api/notes", json={"text": "x" * (db.MAX_TEXT + 1)})

    assert response.status_code == 400


def test_unknown_site_is_refused(client):
    response = client.post("/api/notes", json={"text": "hello", "site": "Not a site"})

    assert response.status_code == 400


def test_a_note_can_be_edited(client):
    note_id = client.post("/api/notes", json={"text": "old"}).get_json()["id"]

    response = client.put(f"/api/notes/{note_id}", json={"text": "new", "site": "Google"})

    assert response.status_code == 200
    note = client.get("/api/notes").get_json()["notes"][0]
    assert note["text"] == "new"
    assert note["site"] == "Google"


def test_a_note_can_be_deleted(client):
    note_id = client.post("/api/notes", json={"text": "remove me"}).get_json()["id"]

    assert client.delete(f"/api/notes/{note_id}").status_code == 204
    assert client.get("/api/notes").get_json()["notes"] == []


def test_editing_or_deleting_a_missing_note_gives_404(client):
    assert client.put("/api/notes/999", json={"text": "x"}).status_code == 404
    assert client.delete("/api/notes/999").status_code == 404


def test_notes_stop_at_the_limit(client, monkeypatch):
    monkeypatch.setattr(db, "MAX_NOTES", 2)
    client.post("/api/notes", json={"text": "one"})
    client.post("/api/notes", json={"text": "two"})

    response = client.post("/api/notes", json={"text": "three"})

    assert response.status_code == 400
    assert len(client.get("/api/notes").get_json()["notes"]) == 2


def test_database_down_gives_503_not_a_crash(client, monkeypatch):
    def broken():
        raise OperationalError("SELECT", {}, Exception("connection refused"))
    monkeypatch.setattr(db, "list_notes", broken)

    response = client.get("/api/notes")

    assert response.status_code == 503
    assert "not available" in response.get_json()["error"]