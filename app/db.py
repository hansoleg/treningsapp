"""Databaselaget: all kontakt med SQLite skjer her.

SQLite er en hel database lagret i én fil (data/trening.db). Vi bruker
Pythons innebygde sqlite3-modul og skriver SQL selv, slik at du ser
nøyaktig hva som skjer – ingen ORM-magi.
"""

import json
import os
import sqlite3
from datetime import date, timedelta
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
    discipline   TEXT,                     -- klatring: tau eller buldring
    climb_focus  TEXT,                     -- klatring: prosjekt, volum eller utholdenhet
    outdoor      INTEGER,                  -- klatring: 1 = ute
    max_grade    TEXT,                     -- klatring: hardeste toppet (fransk grad / farge)
    intensity    TEXT,                     -- kondisjon: rolig eller hard
    distance_km  REAL,                     -- kondisjon: hele øktas distanse
    elevation_m  INTEGER,                  -- kondisjon: høydemeter
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Én rad per øvelse i en økt (f.eks. "Hang 20mm, 6x10s, +12 kg")
CREATE TABLE IF NOT EXISTS exercises (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id   INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    name         TEXT NOT NULL,
    sets         INTEGER,
    reps         INTEGER,
    weight_kg    REAL,                     -- vekt; negativ = avlastning
    weight_mode  TEXT,                     -- ekstra, total eller trukket (se ai.Exercise)
    duration_s   INTEGER,                  -- f.eks. hengetid
    edge_mm      INTEGER,                  -- kantstørrelse på fingerbrett
    grip         TEXT,                     -- half crimp, open hand, ...
    distance_km  REAL,
    grade        TEXT,                     -- klatregrad, f.eks. 7a
    notes        TEXT
);

CREATE INDEX IF NOT EXISTS idx_exercises_name ON exercises(name);
CREATE INDEX IF NOT EXISTS idx_sessions_date ON sessions(date);

-- Utøverprofilen: én rad per seksjon (se profile.py)
CREATE TABLE IF NOT EXISTS athlete_profile (
    key         TEXT PRIMARY KEY,
    content     TEXT NOT NULL,
    updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Mine øvelser: favoritter treneren plukker fra når den lager ukelister
CREATE TABLE IF NOT EXISTS favorites (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,             -- f.eks. "Max hangs 20mm"
    type        TEXT,                      -- klatring, fingerbrett, styrke, løping, mobilitet …
    details     TEXT,                      -- f.eks. "6×10s, 3 min pause"
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Gammelt langtidsminne – erstattet av athlete_profile. Beholdes så eldre data ikke går tapt.
CREATE TABLE IF NOT EXISTS memories (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    text        TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Mål: det treningen sikter mot
CREATE TABLE IF NOT EXISTS goals (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,             -- f.eks. "Klatre 8a på tau"
    category    TEXT NOT NULL,             -- klatregrad, fjell, fingerstyrke, form, annet
    target_date TEXT,                      -- ISO-dato, eller NULL hvis åpent
    status      TEXT NOT NULL DEFAULT 'aktiv',  -- aktiv, nådd, droppet
    notes       TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Ukelisten: økter som skal gjøres i løpet av uka, i valgfri rekkefølge.
-- Et punkt er fullført når det er koblet til en logget økt, eller krysset av for hånd.
CREATE TABLE IF NOT EXISTS plan_items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    week_start  TEXT NOT NULL,             -- mandagen i uka
    date        TEXT,                      -- planlagt dag (YYYY-MM-DD), eller NULL = når som helst i uka
    type        TEXT NOT NULL,
    title       TEXT NOT NULL,
    details     TEXT,                      -- tips og hensyn, én per linje
    duration_min INTEGER,
    intensity   TEXT,
    exercises_json TEXT,                   -- innholdet del for del (se PlannedExercise i chat.py)
    sort        INTEGER NOT NULL DEFAULT 0,
    session_id  INTEGER REFERENCES sessions(id) ON DELETE SET NULL,  -- økta som fullførte punktet
    done_manual INTEGER NOT NULL DEFAULT 0,  -- krysset av for hånd
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_plan_week ON plan_items(week_start);

-- Testbatteriet (se benchmarks.py): ett resultat per test og dato
CREATE TABLE IF NOT EXISTS tests (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    date          TEXT NOT NULL,
    test          TEXT NOT NULL,           -- maxhang, lift, pullup, cf, molle
    result        REAL NOT NULL,           -- kg (ekstra eller trukket) eller puls
    bodyweight_kg REAL,                    -- kroppsvekt den dagen, for % av kroppsvekt
    right_kg      REAL,                    -- tester per hånd: høyre og venstre (result = snittet)
    left_kg       REAL,
    notes         TEXT,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Ukesrapporter (e-postene), så vi ikke sender samme uke to ganger
CREATE TABLE IF NOT EXISTS weekly_reports (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    week_start  TEXT NOT NULL UNIQUE,      -- mandagen i uken rapporten planlegger
    body        TEXT NOT NULL,
    sent_at     TEXT
);

-- Chat: én samtale har mange meldinger
CREATE TABLE IF NOT EXISTS conversations (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    prompt_version TEXT,                  -- fingeravtrykk av instruksjoner + verktøy (se chat.py)
    summary        TEXT,                  -- kort sammendrag, lages når samtalen er ferdig
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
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
    "name", "side", "sets", "reps", "weight_kg", "weight_mode", "duration_s",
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
        migrate_day_plan(conn)
        # Migreringer: legg til kolonner som eldre databaser mangler
        add_missing_columns(conn, "conversations", {"prompt_version": "TEXT", "summary": "TEXT"})
        add_missing_columns(conn, "sessions", {"discipline": "TEXT", "climb_focus": "TEXT",
                                               "outdoor": "INTEGER", "max_grade": "TEXT",
                                               "intensity": "TEXT", "distance_km": "REAL",
                                               "elevation_m": "INTEGER"})
        add_missing_columns(conn, "exercises", {"weight_mode": "TEXT", "side": "TEXT"})
        add_missing_columns(conn, "plan_items", {"date": "TEXT", "duration_min": "INTEGER", "intensity": "TEXT",
                                                 "exercises_json": "TEXT"})
        add_missing_columns(conn, "tests", {"right_kg": "REAL", "left_kg": "REAL"})
        # Buldring bruker "hard" i stedet for "prosjekt" (klatretypene ble delt på tau/buldring)
        conn.execute("UPDATE sessions SET climb_focus = 'hard' "
                     "WHERE discipline = 'buldring' AND climb_focus = 'prosjekt'")


def add_missing_columns(conn: sqlite3.Connection, table: str, columns: dict[str, str]) -> None:
    existing = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
    for name, sql_type in columns.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}")


def migrate_day_plan(conn: sqlite3.Connection) -> None:
    """Engangs-migrering: den gamle dagplanen (planned_sessions) blir til ukelister.

    En "migrering" er kode som endrer strukturen i en database som allerede har data,
    uten å miste noe. Den kjører ved oppstart og gjør ingenting hvis den alt er gjort.
    """
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'planned_sessions'").fetchone()
    if not exists:
        return
    # date(d, 'weekday 0', '-6 days') = mandagen i uka datoen ligger i
    conn.execute("""INSERT INTO plan_items (week_start, type, title, details, sort)
                    SELECT date(date, 'weekday 0', '-6 days'), type, title, details, id
                    FROM planned_sessions ORDER BY date, id""")
    weeks = [r[0] for r in conn.execute("SELECT DISTINCT week_start FROM plan_items")]
    for week in weeks:
        for s in conn.execute("""SELECT id, date, type FROM sessions
                                 WHERE date(date, 'weekday 0', '-6 days') = ? ORDER BY date, id""", (week,)):
            autolink(conn, s["id"], s["date"], s["type"])
    conn.execute("DROP TABLE planned_sessions")


def intensity_from_rpe(rpe: int | None) -> str | None:
    """rolig/moderat/hard ut fra RPE 1–10 (1–4 / 5–6 / 7–10)."""
    if not rpe:
        return None
    return "rolig" if rpe <= 4 else "moderat" if rpe <= 6 else "hard"


def save_session(session: dict, raw_text: str | None = None) -> int:
    """Lagrer en økt med øvelser i én transaksjon. Returnerer ny id."""
    if session.get("type") != "klatring" and session.get("rpe"):
        session = {**session, "intensity": intensity_from_rpe(session["rpe"])}  # RPE bestemmer hardheten
    with connect() as conn:  # `with` = commit hvis alt går bra, rollback ved feil
        cur = conn.execute(
            """INSERT INTO sessions (date, type, title, duration_min, rpe, notes, raw_text,
                                     discipline, climb_focus, outdoor, max_grade,
                                     intensity, distance_km, elevation_m)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (session["date"], session["type"], session["title"],
             session.get("duration_min"), session.get("rpe"),
             session.get("notes"), raw_text,
             session.get("discipline"), session.get("climb_focus"),
             None if session.get("outdoor") is None else int(session["outdoor"]),
             session.get("max_grade"),
             session.get("intensity"), session.get("distance_km"), session.get("elevation_m")),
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
            """SELECT s.date, s.type, s.rpe, s.notes AS session_notes, e.*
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


# ---------- Samtaler ----------

def new_conversation(prompt_version: str | None = None) -> int:
    with connect() as conn:
        return conn.execute("INSERT INTO conversations (prompt_version) VALUES (?)",
                            (prompt_version,)).lastrowid


def latest_conversation() -> dict | None:
    """Siste samtale, med tidspunkt for siste melding."""
    with connect() as conn:
        row = conn.execute(
            """SELECT c.id, c.prompt_version, COALESCE(MAX(m.created_at), c.created_at) AS last_activity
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


# ---------- Mål ----------

def add_goal(goal: dict) -> int:
    with connect() as conn:
        return conn.execute(
            "INSERT INTO goals (title, category, target_date, notes) VALUES (?, ?, ?, ?)",
            (goal["title"], goal["category"], goal.get("target_date"), goal.get("notes"))).lastrowid


def update_goal(goal_id: int, fields: dict) -> bool:
    fields = {k: v for k, v in fields.items() if k in ("title", "target_date", "status", "notes")}
    if not fields:
        return False
    with connect() as conn:
        sets = ", ".join(f"{k} = ?" for k in fields)
        return conn.execute(f"UPDATE goals SET {sets} WHERE id = ?",
                            (*fields.values(), goal_id)).rowcount > 0


def list_goals(active_only: bool = False) -> list[dict]:
    with connect() as conn:
        sql = "SELECT * FROM goals" + (" WHERE status = 'aktiv'" if active_only else "")
        return [dict(r) for r in conn.execute(sql + " ORDER BY target_date IS NULL, target_date, id")]


def delete_goal(goal_id: int) -> bool:
    with connect() as conn:
        return conn.execute("DELETE FROM goals WHERE id = ?", (goal_id,)).rowcount > 0


# ---------- Plan (ukelister) ----------

def week_of(iso_date: str) -> str:
    """Mandagen i uka en ISO-dato ligger i."""
    d = date.fromisoformat(iso_date)
    return (d - timedelta(days=d.weekday())).isoformat()


def replace_open_plan(week_start: str, items: list[dict]) -> tuple[list[int], int]:
    """Erstatter de åpne punktene i uka. Fullførte punkter beholdes.
    Returnerer (nye id-er, antall fullførte som ble beholdt)."""
    with connect() as conn:
        conn.execute("""DELETE FROM plan_items
                        WHERE week_start = ? AND session_id IS NULL AND done_manual = 0""", (week_start,))
        kept = conn.execute("SELECT COUNT(*) FROM plan_items WHERE week_start = ?", (week_start,)).fetchone()[0]
        ids = [conn.execute(
            """INSERT INTO plan_items (week_start, date, type, title, details, duration_min, intensity,
                                       exercises_json, sort) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (week_start, i.get("date"), i["type"], i["title"], i.get("details"), i.get("duration_min"),
             i.get("intensity"), json.dumps(i["exercises"], ensure_ascii=False) if i.get("exercises") else None,
             kept + n)).lastrowid
            for n, i in enumerate(items)]
        return ids, kept


def plan_for_week(week_start: str) -> list[dict]:
    """Ukeplanen, dag for dag, med status: done og (hvis koblet) økta som fullførte punktet."""
    with connect() as conn:
        rows = [dict(r) for r in conn.execute(
            """SELECT p.*, (p.session_id IS NOT NULL OR p.done_manual = 1) AS done,
                      s.date AS session_date, s.title AS session_title
               FROM plan_items p LEFT JOIN sessions s ON s.id = p.session_id
               WHERE p.week_start = ? ORDER BY p.date IS NULL, p.date, p.sort, p.id""", (week_start,))]
    for r in rows:
        r["exercises"] = json.loads(r.pop("exercises_json") or "[]")
    return rows


def link_plan_item(item_id: int, session_id: int) -> bool:
    with connect() as conn:
        return conn.execute("UPDATE plan_items SET session_id = ? WHERE id = ?",
                            (session_id, item_id)).rowcount > 0


def autolink(conn: sqlite3.Connection, session_id: int, session_date: str, session_type: str) -> int | None:
    """Kobler en logget økt til første åpne punkt av samme type i samme uke."""
    row = conn.execute(
        """SELECT id FROM plan_items WHERE week_start = ? AND type = ?
           AND session_id IS NULL AND done_manual = 0 ORDER BY sort, id LIMIT 1""",
        (week_of(session_date), session_type)).fetchone()
    if row:
        conn.execute("UPDATE plan_items SET session_id = ? WHERE id = ?", (session_id, row["id"]))
        return row["id"]
    return None


# ---------- Ukesrapporter ----------

def get_report(week_start: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM weekly_reports WHERE week_start = ?", (week_start,)).fetchone()
        return dict(row) if row else None


def save_report(week_start: str, body: str) -> None:
    with connect() as conn:
        conn.execute("""INSERT INTO weekly_reports (week_start, body) VALUES (?, ?)
                        ON CONFLICT(week_start) DO UPDATE SET body = excluded.body, sent_at = NULL""",
                     (week_start, body))


def mark_report_sent(week_start: str) -> None:
    with connect() as conn:
        conn.execute("UPDATE weekly_reports SET sent_at = datetime('now') WHERE week_start = ?", (week_start,))


# ---------- Kommentarer ----------

def update_session(session_id: int, fields: dict) -> bool:
    """Endre enkeltfelt på en økt (notater, tid, RPE, hardhet, klatretype)."""
    fields = {k: v for k, v in fields.items() if k in ("notes", "duration_min", "rpe", "intensity", "climb_focus")}
    if not fields:
        return False
    with connect() as conn:
        if "rpe" in fields:  # ny RPE gir ny hardhet (ikke for klatring, der klatretypen brukes)
            row = conn.execute("SELECT type FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if row and row["type"] != "klatring":
                fields["intensity"] = intensity_from_rpe(fields["rpe"])
        sets = ", ".join(f"{k} = ?" for k in fields)
        return conn.execute(f"UPDATE sessions SET {sets} WHERE id = ?", (*fields.values(), session_id)).rowcount > 0


def set_session_notes(session_id: int, notes: str | None) -> bool:
    with connect() as conn:
        return conn.execute("UPDATE sessions SET notes = ? WHERE id = ?",
                            (notes or None, session_id)).rowcount > 0


def set_exercise_notes(exercise_id: int, notes: str | None) -> bool:
    with connect() as conn:
        return conn.execute("UPDATE exercises SET notes = ? WHERE id = ?",
                            (notes or None, exercise_id)).rowcount > 0


def first_exercise_id(session_id: int, name: str) -> int | None:
    """Første rad med dette øvelsesnavnet i økta (ignorerer store/små bokstaver)."""
    with connect() as conn:
        row = conn.execute("""SELECT id FROM exercises WHERE session_id = ? AND lower(name) = lower(?)
                              ORDER BY id LIMIT 1""", (session_id, name)).fetchone()
        return row["id"] if row else None


# ---------- Mine øvelser (favoritter) ----------

def list_favorites() -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM favorites ORDER BY type IS NULL, type, title")]


def add_favorite(title: str, type_: str | None = None, details: str | None = None) -> int:
    with connect() as conn:
        return conn.execute("INSERT INTO favorites (title, type, details) VALUES (?, ?, ?)",
                            (title, type_, details)).lastrowid


def update_favorite(fav_id: int, fields: dict) -> bool:
    fields = {k: v for k, v in fields.items() if k in ("title", "type", "details")}
    if not fields:
        return False
    with connect() as conn:
        sets = ", ".join(f"{k} = ?" for k in fields)
        return conn.execute(f"UPDATE favorites SET {sets} WHERE id = ?", (*fields.values(), fav_id)).rowcount > 0


def delete_favorite(fav_id: int) -> bool:
    with connect() as conn:
        return conn.execute("DELETE FROM favorites WHERE id = ?", (fav_id,)).rowcount > 0


def recent_conversations(since_utc: str, before_id: int) -> list[dict]:
    """Ferdige samtaler (eldre enn before_id) med meldinger siden et tidspunkt (UTC)."""
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            """SELECT c.id, c.summary, MIN(m.created_at) AS started, MAX(m.created_at) AS last_activity
               FROM conversations c JOIN chat_messages m ON m.conversation_id = c.id
               WHERE c.id < ? GROUP BY c.id HAVING MAX(m.created_at) >= ?
               ORDER BY c.id""", (before_id, since_utc))]


def set_conversation_summary(conversation_id: int, summary: str) -> None:
    with connect() as conn:
        conn.execute("UPDATE conversations SET summary = ? WHERE id = ?", (summary, conversation_id))


def profile_rows() -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM athlete_profile")]


def set_profile_section(key: str, content: str) -> None:
    with connect() as conn:
        conn.execute("""INSERT INTO athlete_profile (key, content, updated_at) VALUES (?, ?, datetime('now'))
                        ON CONFLICT(key) DO UPDATE SET content = excluded.content, updated_at = excluded.updated_at""",
                     (key, content))


# ---------- Testbatteriet ----------

def list_tests() -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM tests ORDER BY date, id")]


def add_test(row: dict) -> int:
    with connect() as conn:
        return conn.execute("""INSERT INTO tests (date, test, result, bodyweight_kg, right_kg, left_kg, notes)
                               VALUES (?, ?, ?, ?, ?, ?, ?)""",
                            (row["date"], row["test"], row["result"], row.get("bodyweight_kg"),
                             row.get("right_kg"), row.get("left_kg"), row.get("notes"))).lastrowid


def latest_bodyweight() -> float | None:
    with connect() as conn:
        row = conn.execute("""SELECT bodyweight_kg FROM tests WHERE bodyweight_kg IS NOT NULL
                              ORDER BY date DESC, id DESC LIMIT 1""").fetchone()
        return row["bodyweight_kg"] if row else None


def delete_test(test_id: int) -> bool:
    with connect() as conn:
        return conn.execute("DELETE FROM tests WHERE id = ?", (test_id,)).rowcount > 0
