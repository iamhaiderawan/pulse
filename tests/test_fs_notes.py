import pytest
from google.api_core.exceptions import ServiceUnavailable

import app as webapp
import firestore_db


@pytest.fixture
def client(monkeypatch):
    """Without FIRESTORE_DATABASE the notes are kept in memory, so tests never touch Firestore."""
    monkeypatch.delenv("FIRESTORE_DATABASE", raising=False)
    monkeypatch.setenv("SITES", "PeerEd dev|https://dev.example,Google|https://google.example")
    firestore_db.reset()
    yield webapp.app.test_client()
    firestore_db.reset()


def test_there_are_no_notes_at_the_start(client):
    data = client.get("/api/fs-notes").get_json()

    assert data["notes"] == []
    assert data["storage"] == "Memory (local)"


def test_a_new_note_is_saved_and_listed(client):
    response = client.post("/api/fs-notes", json={"text": "  Checked Firestore  ", "site": "Google"})

    assert response.status_code == 201
    notes = client.get("/api/fs-notes").get_json()["notes"]
    assert len(notes) == 1
    assert notes[0]["text"] == "Checked Firestore"
    assert notes[0]["site"] == "Google"
    assert notes[0]["id"].isalnum()


def test_wrong_input_is_refused(client):
    assert client.post("/api/fs-notes", json={"text": "   "}).status_code == 400
    assert client.post("/api/fs-notes", json={"text": "x" * 501}).status_code == 400
    assert client.post("/api/fs-notes", json={"text": "hi", "site": "Not a site"}).status_code == 400


def test_a_note_can_be_edited_and_deleted(client):
    note_id = client.post("/api/fs-notes", json={"text": "old"}).get_json()["id"]

    assert client.put(f"/api/fs-notes/{note_id}", json={"text": "new"}).status_code == 200
    assert client.get("/api/fs-notes").get_json()["notes"][0]["text"] == "new"
    assert client.delete(f"/api/fs-notes/{note_id}").status_code == 204
    assert client.get("/api/fs-notes").get_json()["notes"] == []


def test_missing_or_strange_ids_give_404(client):
    assert client.put("/api/fs-notes/doesnotexist", json={"text": "x"}).status_code == 404
    assert client.delete("/api/fs-notes/doesnotexist").status_code == 404
    assert client.delete("/api/fs-notes/bad.id").status_code == 404


def test_notes_stop_at_the_limit(client, monkeypatch):
    monkeypatch.setattr(firestore_db, "MAX_NOTES", 1)
    client.post("/api/fs-notes", json={"text": "one"})

    assert client.post("/api/fs-notes", json={"text": "two"}).status_code == 400


def test_firestore_down_gives_503_not_a_crash(client, monkeypatch):
    class Broken:
        label = "Firestore"
        def list(self):
            raise ServiceUnavailable("Firestore unreachable")
    monkeypatch.setattr(firestore_db, "get_store", lambda: Broken())

    response = client.get("/api/fs-notes")

    assert response.status_code == 503
    assert "not available" in response.get_json()["error"]