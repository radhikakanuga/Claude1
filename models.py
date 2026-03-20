import sqlite3
import uuid
from datetime import datetime, timezone


DB_PATH = "polls.db"


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS polls (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            description TEXT,
            poll_type TEXT NOT NULL DEFAULT 'single',
            created_at TEXT NOT NULL,
            expires_at TEXT
        );

        CREATE TABLE IF NOT EXISTS options (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            poll_id TEXT NOT NULL,
            text TEXT NOT NULL,
            FOREIGN KEY (poll_id) REFERENCES polls(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS votes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            poll_id TEXT NOT NULL,
            option_id INTEGER NOT NULL,
            voter_id TEXT NOT NULL,
            voted_at TEXT NOT NULL,
            FOREIGN KEY (poll_id) REFERENCES polls(id) ON DELETE CASCADE,
            FOREIGN KEY (option_id) REFERENCES options(id) ON DELETE CASCADE
        );
    """)
    conn.commit()
    conn.close()


def create_poll(title, description, poll_type, options, expires_at=None):
    poll_id = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc).isoformat()
    conn = get_db()
    conn.execute(
        "INSERT INTO polls (id, title, description, poll_type, created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
        (poll_id, title, description, poll_type, now, expires_at),
    )
    for option_text in options:
        conn.execute(
            "INSERT INTO options (poll_id, text) VALUES (?, ?)",
            (poll_id, option_text),
        )
    conn.commit()
    conn.close()
    return poll_id


def get_poll(poll_id):
    conn = get_db()
    poll = conn.execute("SELECT * FROM polls WHERE id = ?", (poll_id,)).fetchone()
    if not poll:
        conn.close()
        return None
    options = conn.execute(
        "SELECT * FROM options WHERE poll_id = ?", (poll_id,)
    ).fetchall()
    conn.close()
    return dict(poll), [dict(o) for o in options]


def get_results(poll_id):
    conn = get_db()
    rows = conn.execute(
        """
        SELECT o.id, o.text, COUNT(v.id) as vote_count
        FROM options o
        LEFT JOIN votes v ON o.id = v.option_id
        WHERE o.poll_id = ?
        GROUP BY o.id
        ORDER BY o.id
        """,
        (poll_id,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def cast_vote(poll_id, option_ids, voter_id):
    """Cast vote(s). option_ids is a list for multi-choice polls."""
    conn = get_db()
    now = datetime.now(timezone.utc).isoformat()

    # Check if voter already voted on this poll
    existing = conn.execute(
        "SELECT id FROM votes WHERE poll_id = ? AND voter_id = ?",
        (poll_id, voter_id),
    ).fetchone()
    if existing:
        conn.close()
        return False

    for option_id in option_ids:
        conn.execute(
            "INSERT INTO votes (poll_id, option_id, voter_id, voted_at) VALUES (?, ?, ?, ?)",
            (poll_id, option_id, voter_id, now),
        )
    conn.commit()
    conn.close()
    return True


def is_poll_expired(poll):
    if not poll.get("expires_at"):
        return False
    expires = datetime.fromisoformat(poll["expires_at"])
    return datetime.now(timezone.utc) >= expires


def get_all_polls():
    conn = get_db()
    polls = conn.execute(
        "SELECT * FROM polls ORDER BY created_at DESC"
    ).fetchall()
    conn.close()
    return [dict(p) for p in polls]
