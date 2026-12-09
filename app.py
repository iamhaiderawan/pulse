import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from flask import Flask, jsonify, render_template, request
from google.api_core.exceptions import GoogleAPIError
from sqlalchemy.exc import SQLAlchemyError

import db
import firestore_db
from checker import check_site

# Sites to check, as "Name|URL" pairs separated by commas.
# On Cloud Run the real list is set in the SITES environment variable,
# so private addresses never appear in the code or on the page.
DEFAULT_SITES = "Google|https://www.google.com,GitHub|https://github.com"

# Times are shown in this time zone (Pakistan by default).
DISPLAY_TZ = ZoneInfo(os.getenv("DISPLAY_TZ", "Asia/Karachi"))

app = Flask(__name__)


def parse_sites(text):
    """Turn "Name|URL,Name|URL" into a list of (name, url)."""
    sites = []
    for item in text.split(","):
        item = item.strip()
        if not item:
            continue
        if "|" in item:
            name, url = item.split("|", 1)
        else:
            name, url = item, item
        sites.append((name.strip(), url.strip()))
    return sites


def get_sites():
    return parse_sites(os.getenv("SITES", DEFAULT_SITES))


def to_local(moment):
    """Format a UTC datetime in the display time zone, e.g. '30 Nov 2026 15:19 PKT'."""
    return moment.astimezone(DISPLAY_TZ).strftime("%d %b %Y %H:%M %Z")


def format_build_time(value):
    """BUILD_TIME arrives as UTC, e.g. '2026-11-30T10:19:00Z'. Show it in local time."""
    try:
        moment = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return value
    return to_local(moment)


def build_info():
    # Stamped into the image when it is built (see the Dockerfile).
    return {
        "version": os.getenv("APP_VERSION", "dev"),
        "commit": os.getenv("GIT_COMMIT", "local"),
        "built": format_build_time(os.getenv("BUILD_TIME", "unknown")),
    }


def speed(result):
    """Label how fast a site answered: fast, slow, very-slow or down."""
    if not result["up"]:
        return "down"
    if result["ms"] < 500:
        return "fast"
    if result["ms"] < 1500:
        return "slow"
    return "very-slow"


def check_all():
    """Check every site at the same time and return the results in the original order."""
    sites = get_sites()
    if not sites:
        return []
    with ThreadPoolExecutor(max_workers=len(sites)) as pool:
        raw = list(pool.map(lambda site: check_site(site[1]), sites))
    results = []
    for (name, _url), r in zip(sites, raw):
        # The address is left out on purpose: only the friendly name is shown.
        result = {"name": name, "up": r["up"], "status": r["status"], "ms": r["ms"]}
        result["speed"] = speed(result)
        results.append(result)
    return results


def summary(results):
    down = sum(1 for r in results if not r["up"])
    if down == 0:
        return {"ok": True, "text": "All systems operational"}
    return {"ok": False, "text": f"{down} of {len(results)} down"}


def snapshot():
    results = check_all()
    return {
        "results": results,
        "summary": summary(results),
        "checked_at": to_local(datetime.now(timezone.utc)).split(" ", 3)[3],
        "build": build_info(),
    }


@app.route("/health")
def health():
    return "OK"


@app.route("/api/status")
def api_status():
    return jsonify(snapshot())


@app.route("/")
def index():
    return render_template("index.html", site_names=[name for name, _url in get_sites()],
                           max_text=db.MAX_TEXT, **snapshot())


@app.route("/work")
def work():
    """Pretend to do slow work, for load testing. ?ms=500 waits half a second (at most 2 s).
    It calls no other website, so a load test only loads Pulse itself."""
    ms = min(max(request.args.get("ms", default=500, type=int), 0), 2000)
    time.sleep(ms / 1000)
    return jsonify(worked_ms=ms)


# ---------- Notes (saved in Cloud SQL) ----------

def note_json(note):
    return {
        "id": note["id"],
        "site": note["site"],
        "text": note["text"],
        "created": to_local(note["created_at"].replace(tzinfo=timezone.utc)),
        "updated": to_local(note["updated_at"].replace(tzinfo=timezone.utc)),
        "edited": note["updated_at"] != note["created_at"],
    }


def read_note_input():
    """Check the text and site sent by the page. Returns (text, site, error)."""
    data = request.get_json(silent=True) or {}
    text = str(data.get("text", "")).strip()
    site = str(data.get("site", "")).strip()
    if not text:
        return None, None, "Write something first."
    if len(text) > db.MAX_TEXT:
        return None, None, f"A note can be at most {db.MAX_TEXT} characters."
    if site and site not in [name for name, _url in get_sites()]:
        return None, None, "Unknown site."
    return text, site, None


@app.errorhandler(SQLAlchemyError)
def database_error(error):
    app.logger.error("Database error: %s", error)
    return jsonify(error="The database is not available right now."), 503


@app.get("/api/notes")
def notes_list():
    notes = db.list_notes()
    return jsonify(notes=[note_json(n) for n in notes], max_notes=db.MAX_NOTES, storage=db.storage())


@app.post("/api/notes")
def notes_add():
    text, site, error = read_note_input()
    if error:
        return jsonify(error=error), 400
    try:
        note = db.add_note(text, site)
    except db.NotesFull as full:
        return jsonify(error=str(full)), 400
    return jsonify(note_json(note)), 201


@app.put("/api/notes/<int:note_id>")
def notes_edit(note_id):
    text, site, error = read_note_input()
    if error:
        return jsonify(error=error), 400
    note = db.update_note(note_id, text, site)
    if note is None:
        return jsonify(error="Note not found."), 404
    return jsonify(note_json(note))


@app.delete("/api/notes/<int:note_id>")
def notes_delete(note_id):
    if not db.delete_note(note_id):
        return jsonify(error="Note not found."), 404
    return "", 204


# ---------- Notes in Firestore (same features, second database) ----------

FS_ID = re.compile(r"^[A-Za-z0-9]{1,40}$")   # Firestore document IDs that Pulse creates


@app.errorhandler(GoogleAPIError)
def firestore_error(error):
    app.logger.error("Firestore error: %s", error)
    return jsonify(error="Firestore is not available right now."), 503


@app.get("/api/fs-notes")
def fs_notes_list():
    store = firestore_db.get_store()
    return jsonify(notes=[note_json(n) for n in store.list()],
                   max_notes=firestore_db.MAX_NOTES, storage=store.label)


@app.post("/api/fs-notes")
def fs_notes_add():
    text, site, error = read_note_input()
    if error:
        return jsonify(error=error), 400
    try:
        note = firestore_db.get_store().add(text, site)
    except firestore_db.NotesFull as full:
        return jsonify(error=str(full)), 400
    return jsonify(note_json(note)), 201


@app.put("/api/fs-notes/<note_id>")
def fs_notes_edit(note_id):
    if not FS_ID.match(note_id):
        return jsonify(error="Note not found."), 404
    text, site, error = read_note_input()
    if error:
        return jsonify(error=error), 400
    note = firestore_db.get_store().update(note_id, text, site)
    if note is None:
        return jsonify(error="Note not found."), 404
    return jsonify(note_json(note))


@app.delete("/api/fs-notes/<note_id>")
def fs_notes_delete(note_id):
    if not FS_ID.match(note_id) or not firestore_db.get_store().delete(note_id):
        return jsonify(error="Note not found."), 404
    return "", 204