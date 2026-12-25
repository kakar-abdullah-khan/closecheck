"""
CloseCheck, step 6a: approve, edit or reject comments, and log every action.

The log only grows. Nothing is overwritten: the current status of a comment is simply
its newest log entry. The database itself refuses to change or delete old entries.
"""
import json
import sqlite3
from datetime import datetime
from pathlib import Path

from commentary import check_comment, fingerprint

REVIEWS = Path(__file__).resolve().parent / "output" / "reviews.db"


class ReviewError(Exception):
    """An action that is not allowed. The message is shown to the user."""


def open_reviews(path=REVIEWS):
    if path != ":memory:":
        Path(path).parent.mkdir(exist_ok=True)
    db = sqlite3.connect(path, check_same_thread=False)     # Streamlit may change threads
    db.executescript("""
        CREATE TABLE IF NOT EXISTS log (
            id INTEGER PRIMARY KEY, time TEXT NOT NULL, person TEXT NOT NULL, action TEXT NOT NULL,
            month TEXT NOT NULL, line TEXT NOT NULL, comparison TEXT NOT NULL,
            statements TEXT NOT NULL, fingerprint TEXT NOT NULL, note TEXT NOT NULL);
        CREATE TRIGGER IF NOT EXISTS no_change BEFORE UPDATE ON log
            BEGIN SELECT RAISE(ABORT, 'The log cannot be changed'); END;
        CREATE TRIGGER IF NOT EXISTS no_delete BEFORE DELETE ON log
            BEGIN SELECT RAISE(ABORT, 'The log cannot be deleted'); END;""")
    return db


def write(db, person, action, comment, note=""):
    person = person.strip()
    if not person:
        raise ReviewError("Please enter your name first, so the log shows who did this.")
    db.execute("INSERT INTO log (time, person, action, month, line, comparison, statements, fingerprint, note) "
               "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
               (datetime.now().astimezone().isoformat(timespec="seconds"), person, action,
                comment["month"], comment["line"], comment["comparison"],
                json.dumps(comment["statements"], ensure_ascii=False), comment["fingerprint"], note.strip()))
    db.commit()


def current(db, saved):
    """The newest version of a comment. Without a log entry it is the unreviewed AI draft."""
    row = db.execute("SELECT time, person, action, statements, fingerprint, note FROM log "
                     "WHERE month = ? AND line = ? AND comparison = ? ORDER BY id DESC LIMIT 1",
                     (saved["month"], saved["line"], saved["comparison"])).fetchone()
    if row is None:
        return {**saved, "status": "draft", "person": "", "time": "", "note": ""}
    time, person, action, statements, mark, note = row
    return {**saved, "status": action, "person": person, "time": time, "note": note,
            "statements": json.loads(statements), "fingerprint": mark}


def approve(db, person, comment, package):
    """Only a comment that passes the fact check can be approved."""
    result = check_comment(comment, package)
    if not result["ok"]:
        raise ReviewError("This comment failed the fact check and cannot be approved.")
    write(db, person, "approved", comment)


def edit(db, person, comment, package, texts):
    """texts: [(English, German)] for each statement. If both are empty, the statement is removed.
    An edited comment always needs a new approval."""
    statements = [{**s, "en": en.strip(), "de": de.strip()}
                  for s, (en, de) in zip(comment["statements"], texts) if en.strip() or de.strip()]
    if statements == comment["statements"]:
        raise ReviewError("Nothing was changed.")
    if not statements or any(not s["en"] or not s["de"] for s in statements):
        raise ReviewError("Each statement needs an English and a German text.")
    write(db, person, "edited", {**comment, "statements": statements, "fingerprint": fingerprint(package)})


def reject(db, person, comment, reason):
    if not reason.strip():
        raise ReviewError("Please give a reason for rejecting this comment.")
    write(db, person, "rejected", comment, reason)


def history(db, month=None):
    """All log entries, newest first."""
    names = ["TIME", "PERSON", "ACTION", "MONTH", "LINE", "COMPARISON", "NOTE", "TEXT_EN"]
    rows = db.execute("SELECT time, person, action, month, line, comparison, note, statements FROM log "
                      "WHERE ? IS NULL OR month = ? ORDER BY id DESC", (month, month))
    return [dict(zip(names, (*r[:-1], " ".join(s["en"] for s in json.loads(r[-1]))))) for r in rows]
