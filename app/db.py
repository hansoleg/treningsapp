"""Databaselaget: all kontakt med SQLite skjer her.

SQLite er en hel database lagret i én fil (data/trening.db). Vi bruker
Pythons innebygde sqlite3-modul og skriver SQL selv, slik at du ser
nøyaktig hva som skjer – ingen ORM-magi.
"""

import json
import os
import re
import sqlite3
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import titles

# Lokalt: ./data. På serveren settes DATA_DIR til den faste disken (/data).
DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
DB_PATH = DATA_DIR / "trening.db"

# ---------- Hvem er brukeren? ----------
# Appen har flere brukere, og alle data tilhører én av dem. Hvem som er "innlogget" i
# denne forespørselen (eller tråden) ligger i en ContextVar, som settes ved innlogging
# (main.py) og for hver bruker i ukesbrev-jobben. Alle spørringer under filtrerer på den.
# Er den ikke satt, feiler uid() – heller en feil enn å vise feil persons data.
CURRENT_USER: ContextVar[int] = ContextVar("current_user")


def uid() -> int:
    return CURRENT_USER.get()


@contextmanager
def as_user(user_id: int):
    token = CURRENT_USER.set(user_id)
    try:
        yield
    finally:
        CURRENT_USER.reset(token)

SCHEMA = """
-- Brukerne. Logger inn med e-post + passord. Eieren (is_admin) kan invitere andre.
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    email         TEXT NOT NULL UNIQUE COLLATE NOCASE,  -- innlogging og ukesbrev
    password_hash TEXT,                    -- NULL til invitasjonen er tatt i bruk
    api_key       TEXT,                    -- brukerens egen Claude-nøkkel (eieren kan bruke serverens)
    is_admin      INTEGER NOT NULL DEFAULT 0,
    invite_token  TEXT UNIQUE,             -- engangslenke for å lage passord
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Én rad per treningsøkt
CREATE TABLE IF NOT EXISTS sessions (
    user_id     INTEGER NOT NULL DEFAULT 1 REFERENCES users(id),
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
    user_id     INTEGER NOT NULL DEFAULT 1 REFERENCES users(id),
    key         TEXT NOT NULL,
    content     TEXT NOT NULL,
    updated_at  TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, key)
);

-- Øvelser jeg liker: preferanser treneren tar hensyn til når den lager planen
CREATE TABLE IF NOT EXISTS favorites (
    user_id     INTEGER NOT NULL DEFAULT 1 REFERENCES users(id),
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
    user_id     INTEGER NOT NULL DEFAULT 1 REFERENCES users(id),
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
    user_id     INTEGER NOT NULL DEFAULT 1 REFERENCES users(id),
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
    user_id     INTEGER NOT NULL DEFAULT 1 REFERENCES users(id),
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
    user_id     INTEGER NOT NULL DEFAULT 1 REFERENCES users(id),
    week_start  TEXT NOT NULL,             -- mandagen i uken rapporten planlegger
    body        TEXT NOT NULL,
    sent_at     TEXT,
    UNIQUE (user_id, week_start)
);

-- Ukentlig oppfølging: treneren spør om uka én gang per uke (se chat.CHECKIN_PROMPT)
CREATE TABLE IF NOT EXISTS weekly_checkins (
    user_id     INTEGER NOT NULL REFERENCES users(id),
    week_start  TEXT NOT NULL,             -- mandagen i uka oppfølgingen gjelder
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, week_start)
);

-- Chat: én samtale har mange meldinger
CREATE TABLE IF NOT EXISTS conversations (
    user_id     INTEGER NOT NULL DEFAULT 1 REFERENCES users(id),
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    prompt_version TEXT,                  -- fingeravtrykk av instruksjoner + verktøy (se chat.py)
    summary        TEXT,                  -- kort sammendrag, lages når samtalen er ferdig
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Øvelser brukeren har stjernemerket, så de vises i Progresjon
CREATE TABLE IF NOT EXISTS pinned_exercises (
    user_id INTEGER NOT NULL REFERENCES users(id),
    name    TEXT NOT NULL COLLATE NOCASE,
    PRIMARY KEY (user_id, name)
);

-- Klatreturer: perioder uten fast plan (planen viser bare stedet), men trening logges som vanlig
CREATE TABLE IF NOT EXISTS trips (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id),
    name       TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date   TEXT NOT NULL,
    notes      TEXT
);

-- Egne målinger: noe en bruker vil følge med på (f.eks. falltrening), satt opp av treneren på forespørsel.
-- fields_json: [{"label": "Fall", "unit": "stk", "agg": "sum"}, ...]; values_json i samme rekkefølge.
CREATE TABLE IF NOT EXISTS trackers (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id),
    name        TEXT NOT NULL,
    fields_json TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS tracker_entries (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    tracker_id  INTEGER NOT NULL REFERENCES trackers(id) ON DELETE CASCADE,
    date        TEXT NOT NULL,
    values_json TEXT NOT NULL,
    notes       TEXT
);

-- Dager brukeren var syk (vises som «Syk» i stedet for hvile, og treneren tar hensyn til det)
CREATE TABLE IF NOT EXISTS sick_days (
    user_id INTEGER NOT NULL REFERENCES users(id),
    date    TEXT NOT NULL,
    PRIMARY KEY (user_id, date)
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
    "edge_mm", "grip", "distance_km", "grade", "notes", "warmup", "route_name",
]



def _exercise_values(ex: dict) -> list:
    """Verdiene i EXERCISE_FIELDS-rekkefølge. 0 kg er det samme som ingen vekt (kroppsvekt)."""
    return [None if f == "weight_kg" and ex.get(f) == 0 else ex.get(f) for f in EXERCISE_FIELDS]


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row          # rader kan leses som dict: row["name"]
    conn.execute("PRAGMA foreign_keys = ON")  # slik at ON DELETE CASCADE virker
    return conn


def init_db() -> None:
    DB_PATH.parent.mkdir(exist_ok=True)
    with connect() as conn:
        migrate_multi_user(conn)
        conn.executescript(SCHEMA)
        migrate_day_plan(conn)
        # Migreringer: legg til kolonner som eldre databaser mangler
        add_missing_columns(conn, "conversations", {"prompt_version": "TEXT", "summary": "TEXT"})
        add_missing_columns(conn, "sessions", {"discipline": "TEXT", "climb_focus": "TEXT",
                                               "outdoor": "INTEGER", "max_grade": "TEXT",
                                               "intensity": "TEXT", "distance_km": "REAL",
                                               "elevation_m": "INTEGER", "avg_hr": "INTEGER",
                                               "liked": "INTEGER",    # likte du økta? 1 nei, 2 ok, 3 ja
                                               "sent": "INTEGER"})    # prosjektet ble toppet (ellers ut fra rutene)
        add_missing_columns(conn, "weekly_checkins", {"answers_json": "TEXT"})
        add_missing_columns(conn, "exercises", {"weight_mode": "TEXT", "side": "TEXT", "warmup": "INTEGER",
                                                "route_name": "TEXT"})  # navn på et prosjekt (rute inne)
        conn.execute("UPDATE exercises SET weight_kg = NULL WHERE weight_kg = 0")  # 0 kg = ingen vekt
        if "start_time" in add_missing_columns(conn, "sessions", {"start_time": "TEXT"}):
            backfill_start_times(conn)
        # Engangs: faste titler. Den gamle tittelen tas vare på i title_orig, så den kan hentes tilbake.
        if "title_std" in add_missing_columns(conn, "sessions", {"title_std": "INTEGER", "title_orig": "TEXT"}):
            standardize_titles(conn)
        # Buldring har bare to typer: brett og kommersiell (vanlige bulder på senteret)
        conn.execute("UPDATE sessions SET climb_focus = 'kommersiell' WHERE discipline = 'buldring' "
                     "AND climb_focus IS NOT NULL AND climb_focus NOT IN ('brett', 'kommersiell')")
        if "title_v3" in add_missing_columns(conn, "sessions", {"title_v2": "INTEGER", "title_v3": "INTEGER"}):
            standardize_titles(conn)  # «Type: innhold»
        if "title_v4" in add_missing_columns(conn, "sessions", {"title_v4": "INTEGER"}):
            standardize_titles(conn, "styrke")  # muskelgruppene fra Progresjon (leg raises er kjerne, ikke bein)
        add_missing_columns(conn, "plan_items", {"date": "TEXT", "duration_min": "INTEGER", "intensity": "TEXT",
                                                 "exercises_json": "TEXT"})
        add_missing_columns(conn, "tests", {"right_kg": "REAL", "left_kg": "REAL"})
        # Senter og utstyr per bruker. Eieren hadde MX22 som fast testkant før dette ble en innstilling.
        add_missing_columns(conn, "users", {"nohang_json": "TEXT", "review_date": "TEXT"})
        if "test_edge" in add_missing_columns(conn, "users", {"test_edge": "TEXT", "boulder_colors": "TEXT"}):
            conn.execute("UPDATE users SET test_edge = 'MX22' WHERE id = 1")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id, date)")
        # «Når som helst denne uka» finnes ikke lenger: punkter uten dag legges på i dag (denne uka)
        # eller mandagen i uka de hører til
        conn.execute("""UPDATE plan_items SET date = CASE
                            WHEN week_start <= date('now') AND date('now') <= date(week_start, '+6 days') THEN date('now')
                            ELSE week_start END
                        WHERE date IS NULL""")
        # Eldre fingerbrett-/styrkeøkter uten tid får anslaget ut fra settene (bare de som mangler tid)
        conn.execute("""UPDATE sessions SET duration_min = 10 + 3 * (
                            SELECT SUM(COALESCE(e.sets, 1)) FROM exercises e WHERE e.session_id = sessions.id)
                        WHERE duration_min IS NULL AND type IN ('fingerbrett', 'styrke')
                          AND EXISTS (SELECT 1 FROM exercises e WHERE e.session_id = sessions.id)""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_plan_user ON plan_items(user_id, week_start)")


def standardize_titles(conn: sqlite3.Connection, type_: str | None = None) -> None:
    """Gir alle økter (ev. bare én type) faste titler («Type: innhold») ut fra feltene deres."""
    for row in conn.execute("SELECT * FROM sessions WHERE ? IS NULL OR type = ?", (type_, type_)).fetchall():
        s = dict(row)
        ex = _title_exercises(conn, s["id"])
        s["title_orig"] = s.get("title_orig") or s["title"]  # den opprinnelige beskrivelsen tas vare på
        conn.execute("UPDATE sessions SET title_orig = ?, title = ?, title_std = 1 WHERE id = ?",
                     (s["title_orig"], titles.standard_title(s, ex), s["id"]))


def backfill_start_times(conn: sqlite3.Connection) -> None:
    """Engangs: økter ført i appen (øktloggeren, no hangs, mølle) får klokkeslett ut fra når de ble lagret
    minus varigheten. Økter logget i chatten (de står i samtaleloggen) får ikke – der vet vi ikke når de skjedde."""
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("Europe/Oslo")
    chat_logged = set()
    for (ui,) in conn.execute("SELECT ui_json FROM chat_messages WHERE ui_json LIKE '%session_saved%'"):
        for item in json.loads(ui):
            if item.get("kind") == "session_saved" and item.get("session", {}).get("id"):
                chat_logged.add(item["session"]["id"])
    for row in conn.execute("SELECT id, date, duration_min, created_at FROM sessions WHERE start_time IS NULL").fetchall():
        if row["id"] in chat_logged or not row["created_at"]:
            continue
        saved = datetime.fromisoformat(row["created_at"]).replace(tzinfo=timezone.utc).astimezone(tz)
        start = saved - timedelta(minutes=row["duration_min"] or 0)
        if start.date().isoformat() == row["date"]:
            conn.execute("UPDATE sessions SET start_time = ? WHERE id = ?", (start.strftime("%H:%M"), row["id"]))


def add_missing_columns(conn: sqlite3.Connection, table: str, columns: dict[str, str]) -> list[str]:
    existing = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
    added = []
    for name, sql_type in columns.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}")
            added.append(name)
    return added


def migrate_multi_user(conn: sqlite3.Connection) -> None:
    """Engangs-migrering til flere brukere: alt som finnes fra før tilhører bruker 1 (eieren).

    De fleste tabellene får bare en user_id-kolonne. To tabeller må bygges på nytt, fordi
    nøkkelen deres skal gjelde per bruker (SQLite kan ikke endre en primærnøkkel på stedet).
    """
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if "sessions" not in tables:
        return  # ny, tom database: SCHEMA lager alt riktig
    for table in ["sessions", "goals", "plan_items", "tests", "conversations", "favorites"]:
        if table in tables:
            add_missing_columns(conn, table, {"user_id": "INTEGER NOT NULL DEFAULT 1"})
    rebuilds = {
        "athlete_profile": """CREATE TABLE athlete_profile_new (
            user_id INTEGER NOT NULL DEFAULT 1, key TEXT NOT NULL, content TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT (datetime('now')), PRIMARY KEY (user_id, key))""",
        "weekly_reports": """CREATE TABLE weekly_reports_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL DEFAULT 1,
            week_start TEXT NOT NULL, body TEXT NOT NULL, sent_at TEXT, UNIQUE (user_id, week_start))""",
    }
    for table, create in rebuilds.items():
        if table not in tables:
            continue
        cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({table})")]
        if "user_id" in cols:
            continue
        conn.execute(create)
        conn.execute(f"INSERT INTO {table}_new ({', '.join(cols)}) SELECT {', '.join(cols)} FROM {table}")
        conn.execute(f"DROP TABLE {table}")
        conn.execute(f"ALTER TABLE {table}_new RENAME TO {table}")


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


# Fingerbrett og styrke uten oppgitt tid: anslag ut fra settene (samme regel som øktloggeren)
SET_TIMED_TYPES = ("fingerbrett", "styrke")


def minutes_from_sets(exercises: list[dict]) -> int:
    """10 min oppvarming + ca. 3 min per sett (sett + pause)."""
    return 10 + 3 * sum(e.get("sets") or 1 for e in exercises)


def climb_focus(discipline: str | None, focus: str | None) -> str | None:
    """Buldring er enten brett eller kommersiell; alt annet på buldring (hard, volum …) er kommersiell."""
    return "kommersiell" if discipline == "buldring" and focus and focus != "brett" else focus


def save_session(session: dict, raw_text: str | None = None) -> int:
    """Lagrer en økt med øvelser i én transaksjon. Returnerer ny id."""
    session = {**session, "climb_focus": climb_focus(session.get("discipline"), session.get("climb_focus"))}
    if session.get("type") != "klatring" and session.get("rpe"):
        session = {**session, "intensity": intensity_from_rpe(session["rpe"])}  # RPE bestemmer hardheten
    if not session.get("duration_min") and session.get("type") in SET_TIMED_TYPES and session.get("exercises"):
        session = {**session, "duration_min": minutes_from_sets(session["exercises"])}
    # Fast mønster «type · innhold»; beskrivelsen (fra treneren eller loggeren) tas vare på i title_orig
    orig = session.get("title_orig") or session.get("title")
    session = {**session, "title_orig": orig, "title": titles.standard_title({**session, "title_orig": orig})}
    with connect() as conn:  # `with` = commit hvis alt går bra, rollback ved feil
        cur = conn.execute(
            """INSERT INTO sessions (user_id, date, type, title, duration_min, rpe, notes, raw_text,
                                     discipline, climb_focus, outdoor, max_grade,
                                     intensity, distance_km, elevation_m, start_time, title_orig, avg_hr,
                                     liked, sent)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (uid(), session["date"], session["type"], session["title"],
             session.get("duration_min"), session.get("rpe"),
             session.get("notes"), raw_text,
             session.get("discipline"), session.get("climb_focus"),
             None if session.get("outdoor") is None else int(session["outdoor"]),
             session.get("max_grade"),
             session.get("intensity"), session.get("distance_km"), session.get("elevation_m"),
             session.get("start_time"), session.get("title_orig"), session.get("avg_hr"),
             session.get("liked"), None if session.get("sent") is None else int(session["sent"])),
        )
        session_id = cur.lastrowid
        for ex in session.get("exercises", []):
            conn.execute(
                f"""INSERT INTO exercises (session_id, {", ".join(EXERCISE_FIELDS)})
                    VALUES (?, {", ".join("?" for _ in EXERCISE_FIELDS)})""",
                (session_id, *_exercise_values(ex)),
            )
        return session_id


def list_sessions(limit: int = 50) -> list[dict]:
    with connect() as conn:
        sessions = [dict(r) for r in conn.execute(
            "SELECT * FROM sessions WHERE user_id = ? ORDER BY date DESC, id DESC LIMIT ?", (uid(), limit))]
        for s in sessions:
            s["exercises"] = [dict(r) for r in conn.execute(
                "SELECT * FROM exercises WHERE session_id = ? ORDER BY id", (s["id"],))]
        return sessions


def delete_session(session_id: int) -> bool:
    with connect() as conn:
        return conn.execute("DELETE FROM sessions WHERE id = ? AND user_id = ?", (session_id, uid())).rowcount > 0


def exercise_names() -> list[str]:
    """Alle øvelsesnavn brukt før – sendes til AI-en så den gjenbruker samme navn."""
    with connect() as conn:
        return [r["name"] for r in conn.execute(
            """SELECT e.name, COUNT(*) AS n FROM exercises e JOIN sessions s ON s.id = e.session_id
               WHERE s.user_id = ? GROUP BY e.name ORDER BY n DESC""", (uid(),))]


def pinned_exercises() -> set[str]:
    with connect() as conn:
        return {r["name"].lower() for r in conn.execute(
            "SELECT name FROM pinned_exercises WHERE user_id = ?", (uid(),))}


def set_pinned(name: str, pinned: bool) -> None:
    with connect() as conn:
        if pinned:
            conn.execute("INSERT OR IGNORE INTO pinned_exercises (user_id, name) VALUES (?, ?)", (uid(), name))
        else:
            conn.execute("DELETE FROM pinned_exercises WHERE user_id = ? AND name = ?", (uid(), name))


def sick_days(from_date: str, to_date: str) -> list[str]:
    with connect() as conn:
        return [r["date"] for r in conn.execute(
            "SELECT date FROM sick_days WHERE user_id = ? AND date BETWEEN ? AND ? ORDER BY date",
            (uid(), from_date, to_date))]


def set_sick(dates: list[str], sick: bool) -> None:
    with connect() as conn:
        for d in dates:
            if sick:
                conn.execute("INSERT OR IGNORE INTO sick_days (user_id, date) VALUES (?, ?)", (uid(), d))
            else:
                conn.execute("DELETE FROM sick_days WHERE user_id = ? AND date = ?", (uid(), d))


def logged_routes(from_date: str) -> list[dict]:
    """Ruter og buldreproblemer ført i klatreloggeren (inne): dato, disiplin, økttype, grad og om den ble toppet."""
    with connect() as conn:
        rows = conn.execute(
            """SELECT s.id AS session_id, s.date, s.discipline, s.climb_focus, e.grade, e.notes, e.route_name
               FROM exercises e JOIN sessions s ON s.id = e.session_id
               WHERE s.user_id = ? AND s.type = 'klatring' AND COALESCE(s.outdoor, 0) = 0
                 AND e.name IN ('Rute', 'Problem') AND e.grade IS NOT NULL AND s.date >= ?
                 AND COALESCE(e.warmup, 0) = 0
               ORDER BY s.date, e.id""", (uid(), from_date)).fetchall()
    return [{"session": r["session_id"], "date": r["date"], "discipline": r["discipline"] or "tau",
             "focus": r["climb_focus"], "grade": r["grade"], "topped": "ikke toppet" not in (r["notes"] or ""),
             "chain": "på rad" in (r["notes"] or ""), "pump": _pump(r["notes"]), "name": r["route_name"]} for r in rows]


def _pump(notes: str | None) -> str | None:
    """Hvor pumpa runden var («lett», «passe», «pumpa»), ført på siste rute i runden."""
    m = re.search(r"\b(lett|passe|pumpa)\b", notes or "")
    return m.group(1) if m else None


def trips_between(from_date: str, to_date: str) -> list[dict]:
    """Turer som overlapper perioden, eldste først."""
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            """SELECT * FROM trips WHERE user_id = ? AND start_date <= ? AND end_date >= ?
               ORDER BY start_date""", (uid(), to_date, from_date))]


def save_trip(trip: dict, trip_id: int | None = None) -> int | None:
    """Ny tur, eller endre en (returnerer id, eller None hvis turen ikke fantes)."""
    with connect() as conn:
        if trip_id is None:
            return conn.execute("INSERT INTO trips (user_id, name, start_date, end_date, notes) VALUES (?, ?, ?, ?, ?)",
                                (uid(), trip["name"], trip["start_date"], trip["end_date"], trip.get("notes"))).lastrowid
        n = conn.execute("""UPDATE trips SET name = ?, start_date = ?, end_date = ?, notes = ?
                            WHERE id = ? AND user_id = ?""",
                         (trip["name"], trip["start_date"], trip["end_date"], trip.get("notes"), trip_id, uid())).rowcount
        return trip_id if n else None


def delete_trip(trip_id: int) -> bool:
    with connect() as conn:
        return conn.execute("DELETE FROM trips WHERE id = ? AND user_id = ?", (trip_id, uid())).rowcount > 0


def list_trackers() -> list[dict]:
    with connect() as conn:
        trackers = [dict(r) for r in conn.execute("SELECT * FROM trackers WHERE user_id = ? ORDER BY id", (uid(),))]
        for t in trackers:
            t["fields"] = json.loads(t.pop("fields_json"))
            t["entries"] = [{**dict(r), "values": json.loads(r["values_json"])} for r in conn.execute(
                "SELECT id, date, values_json, notes FROM tracker_entries WHERE tracker_id = ? ORDER BY date, id",
                (t["id"],))]
            for e in t["entries"]:
                del e["values_json"]
        return trackers


def add_tracker(name: str, fields: list[dict]) -> int:
    with connect() as conn:
        return conn.execute("INSERT INTO trackers (user_id, name, fields_json) VALUES (?, ?, ?)",
                            (uid(), name, json.dumps(fields, ensure_ascii=False))).lastrowid


def delete_tracker(tracker_id: int) -> bool:
    with connect() as conn:
        return conn.execute("DELETE FROM trackers WHERE id = ? AND user_id = ?", (tracker_id, uid())).rowcount > 0


def add_tracker_entry(tracker_id: int, day: str, values: list, notes: str | None) -> int | None:
    with connect() as conn:
        if not conn.execute("SELECT 1 FROM trackers WHERE id = ? AND user_id = ?", (tracker_id, uid())).fetchone():
            return None
        return conn.execute("INSERT INTO tracker_entries (tracker_id, date, values_json, notes) VALUES (?, ?, ?, ?)",
                            (tracker_id, day, json.dumps(values), notes)).lastrowid


def delete_tracker_entry(entry_id: int) -> bool:
    with connect() as conn:
        return conn.execute("""DELETE FROM tracker_entries WHERE id = ? AND tracker_id IN
                               (SELECT id FROM trackers WHERE user_id = ?)""", (entry_id, uid())).rowcount > 0


def exercise_history(name: str) -> list[dict]:
    """Alle loggførte forekomster av én øvelse, eldste først. Oppvarming er ikke med (teller ikke i progresjon)."""
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            """SELECT s.date, s.type, s.rpe, s.notes AS session_notes, e.*
               FROM exercises e JOIN sessions s ON s.id = e.session_id
               WHERE e.name = ? AND s.user_id = ? AND COALESCE(e.warmup, 0) = 0
               ORDER BY s.date, e.id""", (name, uid()))]


def set_exercise_warmup(session_id: int, name: str, warmup: bool) -> bool:
    """Marker en øvelse i en økt som oppvarming (eller ikke). Gjelder alle settene av øvelsen i økta."""
    with connect() as conn:
        ok = conn.execute(
            """UPDATE exercises SET warmup = ? WHERE session_id = ? AND name = ?
               AND session_id IN (SELECT id FROM sessions WHERE user_id = ?)""",
            (1 if warmup else None, session_id, name, uid())).rowcount > 0
        if ok:
            retitle(conn, session_id)
        return ok


def sessions_between(from_date: str, to_date: str, type_: str | None = None) -> list[dict]:
    with connect() as conn:
        sql = "SELECT * FROM sessions WHERE user_id = ? AND date BETWEEN ? AND ?"
        params: list = [uid(), from_date, to_date]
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
        return conn.execute("INSERT INTO conversations (user_id, prompt_version) VALUES (?, ?)",
                            (uid(), prompt_version)).lastrowid


def latest_conversation() -> dict | None:
    """Siste samtale, med tidspunkt for siste melding."""
    with connect() as conn:
        row = conn.execute(
            """SELECT c.id, c.prompt_version, COALESCE(MAX(m.created_at), c.created_at) AS last_activity
               FROM conversations c LEFT JOIN chat_messages m ON m.conversation_id = c.id
               WHERE c.user_id = ? AND c.prompt_version IS NOT 'ukesbrev'
               GROUP BY c.id ORDER BY c.id DESC LIMIT 1""", (uid(),)).fetchone()
        return dict(row) if row else None


def add_chat_messages(conversation_id: int, messages: list[tuple[str, str, str | None]]) -> None:
    """messages: liste av (role, content_json, ui_json). Lagres i én transaksjon."""
    with connect() as conn:
        if not conn.execute("SELECT 1 FROM conversations WHERE id = ? AND user_id = ?",
                            (conversation_id, uid())).fetchone():
            raise PermissionError("Samtalen tilhører en annen bruker")
        conn.executemany(
            "INSERT INTO chat_messages (conversation_id, role, content_json, ui_json) VALUES (?, ?, ?, ?)",
            [(conversation_id, *m) for m in messages])


def chat_messages(conversation_id: int) -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            """SELECT m.* FROM chat_messages m JOIN conversations c ON c.id = m.conversation_id
               WHERE m.conversation_id = ? AND c.user_id = ? ORDER BY m.id""", (conversation_id, uid()))]


def get_session(session_id: int) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE id = ? AND user_id = ?", (session_id, uid())).fetchone()
        return dict(row) if row else None


# ---------- Mål ----------

def add_goal(goal: dict) -> int:
    with connect() as conn:
        return conn.execute(
            "INSERT INTO goals (user_id, title, category, target_date, notes) VALUES (?, ?, ?, ?, ?)",
            (uid(), goal["title"], goal["category"], goal.get("target_date"), goal.get("notes"))).lastrowid


def update_goal(goal_id: int, fields: dict) -> bool:
    fields = {k: v for k, v in fields.items() if k in ("title", "target_date", "status", "notes")}
    if not fields:
        return False
    with connect() as conn:
        sets = ", ".join(f"{k} = ?" for k in fields)
        return conn.execute(f"UPDATE goals SET {sets} WHERE id = ? AND user_id = ?",
                            (*fields.values(), goal_id, uid())).rowcount > 0


def list_goals(active_only: bool = False) -> list[dict]:
    with connect() as conn:
        sql = "SELECT * FROM goals WHERE user_id = ?" + (" AND status = 'aktiv'" if active_only else "")
        return [dict(r) for r in conn.execute(sql + " ORDER BY target_date IS NULL, target_date, id", (uid(),))]


def delete_goal(goal_id: int) -> bool:
    with connect() as conn:
        return conn.execute("DELETE FROM goals WHERE id = ? AND user_id = ?", (goal_id, uid())).rowcount > 0


# ---------- Plan (ukelister) ----------

def week_of(iso_date: str) -> str:
    """Mandagen i uka en ISO-dato ligger i."""
    d = date.fromisoformat(iso_date)
    return (d - timedelta(days=d.weekday())).isoformat()


def replace_open_plan(week_start: str, items: list[dict]) -> tuple[list[int], int]:
    """Erstatter de åpne punktene i uka. Fullførte punkter beholdes.
    Returnerer (nye id-er, antall fullførte som ble beholdt)."""
    with connect() as conn:
        conn.execute("""DELETE FROM plan_items WHERE user_id = ? AND week_start = ?
                        AND session_id IS NULL AND done_manual = 0""", (uid(), week_start))
        kept = conn.execute("SELECT COUNT(*) FROM plan_items WHERE user_id = ? AND week_start = ?",
                            (uid(), week_start)).fetchone()[0]
        ids = [conn.execute(
            """INSERT INTO plan_items (user_id, week_start, date, type, title, details, duration_min, intensity,
                                       exercises_json, sort) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (uid(), week_start, i.get("date"), i["type"], i["title"], i.get("details"), i.get("duration_min"),
             i.get("intensity"), json.dumps(i["exercises"], ensure_ascii=False) if i.get("exercises") else None,
             kept + n)).lastrowid
            for n, i in enumerate(items)]
        return ids, kept


def add_plan_item(item: dict) -> tuple[int, str]:
    """Ett punkt lagt til for hånd i planen (sist på dagen). Gir (id, uka)."""
    week_start = week_of(item["date"])
    with connect() as conn:
        sort = conn.execute("SELECT COALESCE(MAX(sort), -1) + 1 FROM plan_items WHERE user_id = ? AND week_start = ?",
                            (uid(), week_start)).fetchone()[0]
        item_id = conn.execute(
            """INSERT INTO plan_items (user_id, week_start, date, type, title, duration_min, sort)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (uid(), week_start, item["date"], item["type"], item["title"], item.get("duration_min"), sort)).lastrowid
        return item_id, week_start


def delete_plan_item(item_id: int) -> bool:
    """Fjerner et åpent punkt fra planen (punkter som er gjort, blir stående)."""
    with connect() as conn:
        return conn.execute("""DELETE FROM plan_items WHERE id = ? AND user_id = ?
                               AND session_id IS NULL AND done_manual = 0""", (item_id, uid())).rowcount > 0


def plan_for_week(week_start: str) -> list[dict]:
    """Ukeplanen, dag for dag, med status: done og (hvis koblet) økta som fullførte punktet."""
    with connect() as conn:
        rows = [dict(r) for r in conn.execute(
            """SELECT p.*, (p.session_id IS NOT NULL OR p.done_manual = 1) AS done,
                      s.date AS session_date, s.title AS session_title
               FROM plan_items p LEFT JOIN sessions s ON s.id = p.session_id
               WHERE p.user_id = ? AND p.week_start = ? ORDER BY p.date IS NULL, p.date, p.sort, p.id""",
            (uid(), week_start))]
    for r in rows:
        r["exercises"] = json.loads(r.pop("exercises_json") or "[]")
    return rows


def open_plan_item_on(day: str, type_: str) -> int | None:
    """Første åpne planpunkt av en type på en bestemt dag (for å huke av når økta føres i appen)."""
    with connect() as conn:
        row = conn.execute("""SELECT id FROM plan_items WHERE user_id = ? AND date = ? AND type = ?
                              AND session_id IS NULL AND done_manual = 0 ORDER BY sort, id LIMIT 1""",
                           (uid(), day, type_)).fetchone()
        return row["id"] if row else None


def plan_item_week(item_id: int) -> str | None:
    with connect() as conn:
        row = conn.execute("SELECT week_start FROM plan_items WHERE id = ? AND user_id = ?",
                           (item_id, uid())).fetchone()
        return row["week_start"] if row else None


def move_plan_item(item_id: int, new_date: str | None) -> str | None:
    """Flytter et punkt til en annen dag i samme uke (None = når som helst). Gir uka, eller None."""
    with connect() as conn:
        row = conn.execute("SELECT week_start FROM plan_items WHERE id = ? AND user_id = ?",
                           (item_id, uid())).fetchone()
        if not row or (new_date and week_of(new_date) != row["week_start"]):
            return None
        conn.execute("UPDATE plan_items SET date = ? WHERE id = ? AND user_id = ?", (new_date, item_id, uid()))
        return row["week_start"]


def link_plan_item(item_id: int, session_id: int) -> bool:
    with connect() as conn:
        return conn.execute("""UPDATE plan_items SET session_id = ? WHERE id = ? AND user_id = ?
                               AND ? IN (SELECT id FROM sessions WHERE user_id = ?)""",
                            (session_id, item_id, uid(), session_id, uid())).rowcount > 0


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
        row = conn.execute("SELECT * FROM weekly_reports WHERE user_id = ? AND week_start = ?",
                           (uid(), week_start)).fetchone()
        return dict(row) if row else None


def save_report(week_start: str, body: str) -> None:
    with connect() as conn:
        conn.execute("""INSERT INTO weekly_reports (user_id, week_start, body) VALUES (?, ?, ?)
                        ON CONFLICT(user_id, week_start) DO UPDATE SET body = excluded.body, sent_at = NULL""",
                     (uid(), week_start, body))


def mark_report_sent(week_start: str) -> None:
    with connect() as conn:
        conn.execute("UPDATE weekly_reports SET sent_at = datetime('now') WHERE user_id = ? AND week_start = ?",
                     (uid(), week_start))


# ---------- Kommentarer ----------

def move_session(session_id: int, new_date: str) -> bool:
    """Flytt en økt til en annen dato. Planpunkter den hadde huket av på en annen dag, blir åpne igjen,
    og et åpent planpunkt av samme type på den nye dagen hukes av."""
    with connect() as conn:
        row = conn.execute("SELECT type FROM sessions WHERE id = ? AND user_id = ?", (session_id, uid())).fetchone()
        if not row:
            return False
        conn.execute("UPDATE sessions SET date = ? WHERE id = ?", (new_date, session_id))
        conn.execute("""UPDATE plan_items SET session_id = NULL
                        WHERE user_id = ? AND session_id = ? AND (date IS NULL OR date != ?)""",
                     (uid(), session_id, new_date))
        linked = conn.execute("SELECT 1 FROM plan_items WHERE session_id = ?", (session_id,)).fetchone()
        if not linked:
            item = conn.execute("""SELECT id FROM plan_items WHERE user_id = ? AND date = ? AND type = ?
                                   AND session_id IS NULL AND done_manual = 0 ORDER BY sort, id LIMIT 1""",
                                (uid(), new_date, row["type"])).fetchone()
            if item:
                conn.execute("UPDATE plan_items SET session_id = ? WHERE id = ?", (session_id, item["id"]))
        return True


def replace_routes(session_id: int, discipline: str, max_grade: str | None, routes: list[dict]) -> bool:
    """Bytter ut rutene (Rute/Problem) i en klatreøkt inne, f.eks. etter redigering i klatreloggeren."""
    with connect() as conn:
        row = conn.execute("SELECT type FROM sessions WHERE id = ? AND user_id = ?", (session_id, uid())).fetchone()
        if not row or row["type"] != "klatring":
            return False
        conn.execute("UPDATE sessions SET discipline = ?, max_grade = ?, outdoor = COALESCE(outdoor, 0) WHERE id = ?",
                     (discipline, max_grade, session_id))
        conn.execute("DELETE FROM exercises WHERE session_id = ? AND name IN ('Rute', 'Problem')", (session_id,))
        for ex in routes:
            conn.execute(f"""INSERT INTO exercises (session_id, {", ".join(EXERCISE_FIELDS)})
                             VALUES (?, {", ".join("?" for _ in EXERCISE_FIELDS)})""",
                         (session_id, *_exercise_values(ex)))
        retitle(conn, session_id)
        return True


def update_session(session_id: int, fields: dict) -> bool:
    """Endre enkeltfelt på en økt (notater, tid, RPE, hardhet, klatretype, distanse, høydemeter, snittpuls)."""
    fields = {k: v for k, v in fields.items()
              if k in ("notes", "duration_min", "rpe", "intensity", "climb_focus", "distance_km", "elevation_m", "avg_hr",
                       "liked", "sent")}
    if not fields:
        return False
    with connect() as conn:
        if "rpe" in fields:  # ny RPE gir ny hardhet (ikke for klatring, der klatretypen brukes)
            row = conn.execute("SELECT type FROM sessions WHERE id = ? AND user_id = ?", (session_id, uid())).fetchone()
            if row and row["type"] != "klatring":
                fields["intensity"] = intensity_from_rpe(fields["rpe"])
        if fields.get("climb_focus"):
            row = conn.execute("SELECT discipline FROM sessions WHERE id = ?", (session_id,)).fetchone()
            fields["climb_focus"] = climb_focus(row["discipline"] if row else None, fields["climb_focus"])
        sets = ", ".join(f"{k} = ?" for k in fields)
        ok = conn.execute(f"UPDATE sessions SET {sets} WHERE id = ? AND user_id = ?",
                          (*fields.values(), session_id, uid())).rowcount > 0
        if ok:
            retitle(conn, session_id)  # tittelen følger feltene (f.eks. klatretype, hardhet)
        return ok


def retitle(conn: sqlite3.Connection, session_id: int) -> None:
    s = dict(conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone())
    conn.execute("UPDATE sessions SET title = ? WHERE id = ?", (titles.standard_title(s, _title_exercises(conn, session_id)), session_id))


def _title_exercises(conn: sqlite3.Connection, session_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT name, warmup, grade, notes FROM exercises WHERE session_id = ? ORDER BY id",
                                          (session_id,))]


def set_session_notes(session_id: int, notes: str | None) -> bool:
    with connect() as conn:
        return conn.execute("UPDATE sessions SET notes = ? WHERE id = ? AND user_id = ?",
                            (notes or None, session_id, uid())).rowcount > 0


def set_exercise_notes(exercise_id: int, notes: str | None) -> bool:
    with connect() as conn:
        return conn.execute("""UPDATE exercises SET notes = ? WHERE id = ?
                               AND session_id IN (SELECT id FROM sessions WHERE user_id = ?)""",
                            (notes or None, exercise_id, uid())).rowcount > 0


def first_exercise_id(session_id: int, name: str) -> int | None:
    """Første rad med dette øvelsesnavnet i økta (ignorerer store/små bokstaver)."""
    with connect() as conn:
        row = conn.execute("""SELECT e.id FROM exercises e JOIN sessions s ON s.id = e.session_id
                              WHERE e.session_id = ? AND s.user_id = ? AND lower(e.name) = lower(?)
                              ORDER BY e.id LIMIT 1""", (session_id, uid(), name)).fetchone()
        return row["id"] if row else None


# ---------- Øvelser jeg liker (favoritter) ----------

def list_favorites() -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM favorites WHERE user_id = ? ORDER BY type IS NULL, type, title", (uid(),))]


def add_favorite(title: str, type_: str | None = None, details: str | None = None) -> int:
    with connect() as conn:
        return conn.execute("INSERT INTO favorites (user_id, title, type, details) VALUES (?, ?, ?, ?)",
                            (uid(), title, type_, details)).lastrowid


def update_favorite(fav_id: int, fields: dict) -> bool:
    fields = {k: v for k, v in fields.items() if k in ("title", "type", "details")}
    if not fields:
        return False
    with connect() as conn:
        sets = ", ".join(f"{k} = ?" for k in fields)
        return conn.execute(f"UPDATE favorites SET {sets} WHERE id = ? AND user_id = ?",
                            (*fields.values(), fav_id, uid())).rowcount > 0


def delete_favorite(fav_id: int) -> bool:
    with connect() as conn:
        return conn.execute("DELETE FROM favorites WHERE id = ? AND user_id = ?", (fav_id, uid())).rowcount > 0


def recent_conversations(since_utc: str, before_id: int) -> list[dict]:
    """Ferdige samtaler (eldre enn before_id) med meldinger siden et tidspunkt (UTC)."""
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            """SELECT c.id, c.summary, MIN(m.created_at) AS started, MAX(m.created_at) AS last_activity
               FROM conversations c JOIN chat_messages m ON m.conversation_id = c.id
               WHERE c.user_id = ? AND c.id < ? AND c.prompt_version IS NOT 'ukesbrev'
               GROUP BY c.id HAVING MAX(m.created_at) >= ?
               ORDER BY c.id""", (uid(), before_id, since_utc))]


def set_conversation_summary(conversation_id: int, summary: str) -> None:
    with connect() as conn:
        conn.execute("UPDATE conversations SET summary = ? WHERE id = ? AND user_id = ?",
                     (summary, conversation_id, uid()))


def profile_rows() -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM athlete_profile WHERE user_id = ?", (uid(),))]


def set_profile_section(key: str, content: str) -> None:
    with connect() as conn:
        conn.execute("""INSERT INTO athlete_profile (user_id, key, content, updated_at)
                        VALUES (?, ?, ?, datetime('now'))
                        ON CONFLICT(user_id, key) DO UPDATE SET content = excluded.content,
                                                                updated_at = excluded.updated_at""",
                     (uid(), key, content))


# ---------- Testbatteriet ----------

def list_tests() -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM tests WHERE user_id = ? ORDER BY date, id", (uid(),))]


def add_test(row: dict) -> int:
    with connect() as conn:
        return conn.execute("""INSERT INTO tests (user_id, date, test, result, bodyweight_kg, right_kg, left_kg,
                                                  notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                            (uid(), row["date"], row["test"], row["result"], row.get("bodyweight_kg"),
                             row.get("right_kg"), row.get("left_kg"), row.get("notes"))).lastrowid


def latest_bodyweight() -> float | None:
    with connect() as conn:
        row = conn.execute("""SELECT bodyweight_kg FROM tests WHERE user_id = ? AND bodyweight_kg IS NOT NULL
                              ORDER BY date DESC, id DESC LIMIT 1""", (uid(),)).fetchone()
        return row["bodyweight_kg"] if row else None


def delete_test(test_id: int) -> bool:
    with connect() as conn:
        return conn.execute("DELETE FROM tests WHERE id = ? AND user_id = ?", (test_id, uid())).rowcount > 0


# ---------- Ukentlig oppfølging ----------

def checkin_done(week_start: str) -> bool:
    with connect() as conn:
        return conn.execute("SELECT 1 FROM weekly_checkins WHERE user_id = ? AND week_start = ?",
                            (uid(), week_start)).fetchone() is not None


def checkin_answers() -> list[tuple[str, str]]:
    """(uke, svarene som JSON) for ukessjekkene med lagrede svar, eldste først."""
    with connect() as conn:
        return [tuple(r) for r in conn.execute(
            "SELECT week_start, answers_json FROM weekly_checkins WHERE user_id = ? AND answers_json IS NOT NULL "
            "ORDER BY week_start", (uid(),))]


def strength_rows() -> list[dict]:
    """Alle styrkesett med vekt (uten oppvarming), eldste økt først."""
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            """SELECT s.id AS session_id, s.date, e.name, e.side, e.weight_mode, e.weight_kg
               FROM exercises e JOIN sessions s ON s.id = e.session_id
               WHERE s.user_id = ? AND s.type = 'styrke' AND e.weight_kg IS NOT NULL AND COALESCE(e.warmup, 0) = 0
               ORDER BY s.date, s.id, e.id""", (uid(),))]


def claim_checkin(week_start: str, answers: dict | None = None) -> bool:
    """Merker uka som fulgt opp, og tar vare på svarene. False hvis den allerede var det (f.eks. åpnet på to enheter samtidig)."""
    with connect() as conn:
        return conn.execute("INSERT OR IGNORE INTO weekly_checkins (user_id, week_start, answers_json) VALUES (?, ?, ?)",
                            (uid(), week_start, json.dumps(answers, ensure_ascii=False) if answers else None)).rowcount > 0


def release_checkin(week_start: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM weekly_checkins WHERE user_id = ? AND week_start = ?", (uid(), week_start))


# ---------- Brukere ----------
# Disse er ikke knyttet til innlogget bruker (de brukes for å finne ut hvem det er).

def get_user(user_id: int) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return dict(row) if row else None


def user_by_email(email: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email.strip(),)).fetchone()
        return dict(row) if row else None


def user_by_invite(token: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE invite_token = ?", (token,)).fetchone()
        return dict(row) if row else None


def list_users() -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM users ORDER BY id")]


def add_user(email: str, password_hash: str | None = None, is_admin: bool = False,
             invite_token: str | None = None) -> int:
    with connect() as conn:
        return conn.execute("""INSERT INTO users (email, password_hash, is_admin, invite_token)
                               VALUES (?, ?, ?, ?)""",
                            (email.strip(), password_hash, int(is_admin), invite_token)).lastrowid


def update_user(user_id: int, fields: dict) -> None:
    fields = {k: v for k, v in fields.items()
              if k in ("password_hash", "api_key", "invite_token", "email", "test_edge", "boulder_colors", "nohang_json",
                       "review_date")}
    if fields:
        with connect() as conn:
            sets = ", ".join(f"{k} = ?" for k in fields)
            conn.execute(f"UPDATE users SET {sets} WHERE id = ?", (*fields.values(), user_id))


def export_user() -> dict:
    """Alle dataene til innlogget bruker, for nedlasting (uten passord og API-nøkkel)."""
    tables = ["sessions", "plan_items", "tests", "goals", "favorites", "athlete_profile", "weekly_reports",
              "weekly_checkins", "pinned_exercises", "sick_days", "trips", "trackers"]
    with connect() as conn:
        data = {t: [dict(r) for r in conn.execute(f"SELECT * FROM {t} WHERE user_id = ?", (uid(),))]
                for t in tables}
        for s in data["sessions"]:
            s["exercises"] = [dict(r) for r in conn.execute(
                "SELECT * FROM exercises WHERE session_id = ? ORDER BY id", (s["id"],))]
        for t in data["trackers"]:
            t["entries"] = [dict(r) for r in conn.execute(
                "SELECT date, values_json, notes FROM tracker_entries WHERE tracker_id = ? ORDER BY date", (t["id"],))]
        data["conversations"] = [dict(r) for r in conn.execute(
            "SELECT * FROM conversations WHERE user_id = ? ORDER BY id", (uid(),))]
        for c in data["conversations"]:
            c["messages"] = [dict(r) for r in conn.execute(
                "SELECT role, content_json, created_at FROM chat_messages WHERE conversation_id = ? ORDER BY id",
                (c["id"],))]
    return data


def delete_user(user_id: int) -> None:
    """Sletter en bruker og alle dataene deres (ikke eieren)."""
    with connect() as conn:
        for table in ["plan_items", "tests", "goals", "favorites", "athlete_profile", "weekly_reports",
                      "weekly_checkins", "pinned_exercises", "sick_days", "trips", "trackers"]:
            conn.execute(f"DELETE FROM {table} WHERE user_id = ?", (user_id,))  # målingene følger med trackers
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))        # øvelser følger med
        conn.execute("DELETE FROM conversations WHERE user_id = ?", (user_id,))   # meldinger følger med
        conn.execute("DELETE FROM users WHERE id = ? AND is_admin = 0", (user_id,))
