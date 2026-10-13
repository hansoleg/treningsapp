"""Databaselaget: all kontakt med SQLite skjer her.

SQLite er en hel database lagret i én fil (data/trening.db). Vi bruker
Pythons innebygde sqlite3-modul og skriver SQL selv, slik at du ser
nøyaktig hva som skjer – ingen ORM-magi.
"""

import os
import sqlite3
from pathlib import Path

# Lokalt: ./data. På serveren settes DATA_DIR til den faste disken (/data).
DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
DB_PATH = DATA_DIR / "trening.db"

SCHEMA = """
-- Én rad per treningsøkt
CREATE TABLE IF NOT EXISTS sessions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    date         TEXT NOT NULL,            -- ISO-dato, f.eks. 2026-10-13
    type         TEXT NOT NULL,            -- klatring, fingerbrett, styrke, løping, ...
    title        TEXT NOT NULL,
    duration_min INTEGER,
    rpe          INTEGER,                  -- opplevd anstrengelse 1–10
    notes        TEXT,
    raw_text     TEXT,                     -- det du faktisk skrev i chatten
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Én rad per øvelse i en økt (f.eks. "Hang 20mm, 6x10s, +12 kg")
CREATE TABLE IF NOT EXISTS exercises (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id   INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    name         TEXT NOT NULL,
    sets         INTEGER,
    reps         INTEGER,
    weight_kg    REAL,                     -- ekstravekt; negativ = avlastning
    duration_s   INTEGER,                  -- f.eks. hengetid
    edge_mm      INTEGER,                  -- kantstørrelse på fingerbrett
    grip         TEXT,                     -- half crimp, open hand, ...
    distance_km  REAL,
    grade        TEXT,                     -- klatregrad, f.eks. 7a
    notes        TEXT
);

CREATE INDEX IF NOT EXISTS idx_exercises_name ON exercises(name);
CREATE INDEX IF NOT EXISTS idx_sessions_date ON sessions(date);

-- Langtidsminne: ting AI-en skal huske som ikke er økter (mål, skader, preferanser)
CREATE TABLE IF NOT EXISTS memories (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    text        TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Chat: én samtale har mange meldinger
CREATE TABLE IF NOT EXISTS conversations (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role            TEXT NOT NULL,     -- 'user' eller 'assistant'
    content_json    TEXT NOT NULL,     -- nøyaktig det som sendes til API-et (inkl. verktøykall)
    ui_json         TEXT,              -- det som vises i appen (tekst, kort), eller NULL
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

EXERCISE_FIELDS = [
    "name", "sets", "reps", "weight_kg", "duration_s",
    "edge_mm", "grip", "distance_km", "grade", "notes",
]


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row          # rader kan leses som dict: row["name"]
    conn.execute("PRAGMA foreign_keys = ON")  # slik at ON DELETE CASCADE virker
    return conn


def init_db() -> None:
    DB_PATH.parent.mkdir(exist_ok=True)
    with connect() as conn:
        conn.executescript(SCHEMA)


def save_session(session: dict, raw_text: str | None = None) -> int:
    """Lagrer en økt med øvelser i én transaksjon. Returnerer ny id."""
    with connect() as conn:  # `with` = commit hvis alt går bra, rollback ved feil
        cur = conn.execute(
            """INSERT INTO sessions (date, type, title, duration_min, rpe, notes, raw_text)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (session["date"], session["type"], session["title"],
             session.get("duration_min"), session.get("rpe"),
             session.get("notes"), raw_text),
        )
        session_id = cur.lastrowid
        for ex in session.get("exercises", []):
            conn.execute(
                f"""INSERT INTO exercises (session_id, {", ".join(EXERCISE_FIELDS)})
                    VALUES (?, {", ".join("?" for _ in EXERCISE_FIELDS)})""",
                (session_id, *(ex.get(f) for f in EXERCISE_FIELDS)),
            )
        return session_id


def list_sessions(limit: int = 50) -> list[dict]:
    with connect() as conn:
        sessions = [dict(r) for r in conn.execute(
            "SELECT * FROM sessions ORDER BY date DESC, id DESC LIMIT ?", (limit,))]
        for s in sessions:
            s["exercises"] = [dict(r) for r in conn.execute(
                "SELECT * FROM exercises WHERE session_id = ? ORDER BY id", (s["id"],))]
        return sessions


def delete_session(session_id: int) -> bool:
    with connect() as conn:
        return conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,)).rowcount > 0


def exercise_names() -> list[str]:
    """Alle øvelsesnavn brukt før – sendes til AI-en så den gjenbruker samme navn."""
    with connect() as conn:
        return [r["name"] for r in conn.execute(
            "SELECT name, COUNT(*) AS n FROM exercises GROUP BY name ORDER BY n DESC")]


def exercise_history(name: str) -> list[dict]:
    """Alle loggførte forekomster av én øvelse, eldste først."""
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            """SELECT s.date, s.type, s.rpe, e.*
               FROM exercises e JOIN sessions s ON s.id = e.session_id
               WHERE e.name = ?
               ORDER BY s.date, e.id""", (name,))]


def sessions_between(from_date: str, to_date: str, type_: str | None = None) -> list[dict]:
    with connect() as conn:
        sql = "SELECT * FROM sessions WHERE date BETWEEN ? AND ?"
        params: list = [from_date, to_date]
        if type_:
            sql += " AND type = ?"
            params.append(type_)
        sessions = [dict(r) for r in conn.execute(sql + " ORDER BY date, id", params)]
        for s in sessions:
            s["exercises"] = [dict(r) for r in conn.execute(
                "SELECT * FROM exercises WHERE session_id = ? ORDER BY id", (s["id"],))]
        return sessions


# ---------- Minne ----------

def add_memory(text: str) -> int:
    with connect() as conn:
        return conn.execute("INSERT INTO memories (text) VALUES (?)", (text,)).lastrowid


def list_memories() -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM memories ORDER BY id")]


def delete_memory(memory_id: int) -> bool:
    with connect() as conn:
        return conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,)).rowcount > 0


# ---------- Samtaler ----------

def new_conversation() -> int:
    with connect() as conn:
        return conn.execute("INSERT INTO conversations DEFAULT VALUES").lastrowid


def latest_conversation() -> dict | None:
    """Siste samtale, med tidspunkt for siste melding."""
    with connect() as conn:
        row = conn.execute(
            """SELECT c.id, COALESCE(MAX(m.created_at), c.created_at) AS last_activity
               FROM conversations c LEFT JOIN chat_messages m ON m.conversation_id = c.id
               GROUP BY c.id ORDER BY c.id DESC LIMIT 1""").fetchone()
        return dict(row) if row else None


def add_chat_messages(conversation_id: int, messages: list[tuple[str, str, str | None]]) -> None:
    """messages: liste av (role, content_json, ui_json). Lagres i én transaksjon."""
    with connect() as conn:
        conn.executemany(
            "INSERT INTO chat_messages (conversation_id, role, content_json, ui_json) VALUES (?, ?, ?, ?)",
            [(conversation_id, *m) for m in messages])


def chat_messages(conversation_id: int) -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM chat_messages WHERE conversation_id = ? ORDER BY id", (conversation_id,))]


def get_session(session_id: int) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return dict(row) if row else None
