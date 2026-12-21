"""Aktivitet: tid per uke for hver aktivitet (Strava-aktig graf), og statistikk for året og totalt.

Hver aktivitet er en gruppe økter (klatring, løping, fjelltur, ski, styrke, mobilitet). Tau og
buldring er slått sammen til klatring. Fingerbrett hører også til klatring: tiden telles alltid med, men som egen økt bare når den varte
mer enn FINGER_SESSION_MIN minutter. Det samme gjelder no hangs og mobilitet (no hangs er med i Totalt, ikke i klatring). Fingerbrett uten
oppgitt tid har fått et anslag ut fra settene når den ble lagret (db.minutes_from_sets). Grader vises ikke her (de er i Ruter inne).
Grafen viser tid per uke de siste ukene; tallene for valgt uke vises over grafen.
"""

from datetime import date, timedelta

from . import climbing, db, endurance

# key: (tittel, type, vis distanse/høydemeter)
ACTIVITIES = {
    "klatring": ("Klatring", "klatring", False),
    "løping": ("Løping", "løping", True),
    "fjelltur": ("Fjelltur", "fjelltur", True),
    "ski": ("Ski", "ski", True),
    "styrke": ("Styrke", "styrke", False),
    "mobilitet": ("Mobilitet", "mobilitet", False),
}


FINGER_SESSION_MIN = 30


def _all_sessions() -> list[dict]:
    with db.connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT date, type, discipline, duration_min, distance_km, elevation_m "
            "FROM sessions WHERE user_id = ? ORDER BY date", (db.uid(),))]


def _minutes(s: dict) -> int:
    if s["type"] == "klatring":
        return s["duration_min"] or climbing.DEFAULT_MINUTES
    return s["duration_min"] or endurance.DEFAULT_MINUTES.get(s["type"], 60)


# Fingerbrett, no hangs og mobilitet telles alltid som tid, men som egen økt bare når de varte mer enn 30 min
SHORT_AS_TIME = ("fingerbrett", "vedlikehold", "mobilitet")


# I Totalt teller andre korte økter (f.eks. 15 min styrke rett før en løpetur) også bare som tid
TOTAL_SESSION_MIN = 20


def _counts_as_session(s: dict, key: str = "") -> bool:
    if s["type"] in SHORT_AS_TIME:
        return _minutes(s) > FINGER_SESSION_MIN
    return key != "totalt" or _minutes(s) >= TOTAL_SESSION_MIN


def _totals(sessions: list[dict], key: str = "") -> dict:
    return {"sessions": sum(_counts_as_session(s, key) for s in sessions), "minutes": sum(_minutes(s) for s in sessions),
            "km": round(sum(s["distance_km"] or 0 for s in sessions), 1),
            "elevation_m": sum(s["elevation_m"] or 0 for s in sessions)}


def overview(today: date, weeks: int = 8, avg_weeks: int = 12) -> list[dict]:
    """Totalt (alle økter), og så aktivitetene som har minst én økt, med uker (eldste først) og statistikk."""
    rows = _all_sessions()
    monday = today - timedelta(days=today.weekday())
    first = monday - timedelta(weeks=weeks - 1)
    year_start = date(today.year, 1, 1).isoformat()
    avg_start = (monday - timedelta(weeks=avg_weeks)).isoformat()  # hele uker før denne
    result = []
    # Totalt: alt, der korte økter bare er tid (fingerbrett, no hangs, mobilitet ≤ 30 min, resten < 20 min)
    groups = [("totalt", "Totalt", rows, False)] if rows else []
    groups += [(key, title, [s for s in rows if s["type"] == type_
                             or (key == "klatring" and s["type"] == "fingerbrett")], distance)
               for key, (title, type_, distance) in ACTIVITIES.items()]
    for key, title, sessions, distance in groups:
        if not sessions:
            continue
        week_rows = []
        for i in range(weeks):
            start = (first + timedelta(weeks=i)).isoformat()
            end = (first + timedelta(weeks=i, days=6)).isoformat()
            week_rows.append({"week_start": start,
                              **_totals([s for s in sessions if start <= s["date"] <= end], key)})
        recent = _totals([s for s in sessions if avg_start <= s["date"] < monday.isoformat()], key)
        result.append({
            "key": key, "title": title, "distance": distance,
            "weeks": week_rows,
            "average": {"weeks": avg_weeks, "sessions": round(recent["sessions"] / avg_weeks, 1),
                        "minutes": round(recent["minutes"] / avg_weeks), "km": round(recent["km"] / avg_weeks, 1),
                        "elevation_m": round(recent["elevation_m"] / avg_weeks)},
            "year": _totals([s for s in sessions if s["date"] >= year_start], key),
            "all": {**_totals(sessions, key), "since": sessions[0]["date"]},
        })
    return result
