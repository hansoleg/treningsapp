"""Aktivitet: tid per uke for hver aktivitet (Strava-aktig graf), og statistikk for året og totalt.

Hver aktivitet er en gruppe økter (tau, buldring, løping, fjelltur, ski, styrke, mobilitet).
Grafen viser tid per uke de siste ukene; tallene for valgt uke vises over grafen.
"""

from datetime import date, timedelta

from . import climbing, db, endurance

# key: (tittel, type, disiplin eller None, vis distanse/høydemeter, vis hardeste grad)
ACTIVITIES = {
    "tau": ("Tau", "klatring", "tau", False, True),
    "buldring": ("Buldring", "klatring", "buldring", False, True),
    "løping": ("Løping", "løping", None, True, False),
    "fjelltur": ("Fjelltur", "fjelltur", None, True, False),
    "ski": ("Ski", "ski", None, True, False),
    "styrke": ("Styrke", "styrke", None, False, False),
    "mobilitet": ("Mobilitet", "mobilitet", None, False, False),
}


def _all_sessions() -> list[dict]:
    with db.connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT date, type, discipline, duration_min, distance_km, elevation_m, max_grade "
            "FROM sessions WHERE user_id = ? ORDER BY date", (db.uid(),))]


def _minutes(s: dict) -> int:
    if s["type"] == "klatring":
        return s["duration_min"] or climbing.DEFAULT_MINUTES
    return s["duration_min"] or endurance.DEFAULT_MINUTES.get(s["type"], 60)


def _totals(sessions: list[dict], disc: str | None) -> dict:
    hardest = None
    for s in sessions:
        v = climbing.grade_value(s["max_grade"], disc) if disc else None
        if v is not None and (hardest is None or v > hardest[0]):
            hardest = (v, s["max_grade"])
    return {"sessions": len(sessions), "minutes": sum(_minutes(s) for s in sessions),
            "km": round(sum(s["distance_km"] or 0 for s in sessions), 1),
            "elevation_m": sum(s["elevation_m"] or 0 for s in sessions),
            "hardest": hardest[1] if hardest else None}


def overview(today: date, weeks: int = 16, avg_weeks: int = 12) -> list[dict]:
    """Aktivitetene som har minst én økt, med uker (eldste først) og statistikk."""
    rows = _all_sessions()
    monday = today - timedelta(days=today.weekday())
    first = monday - timedelta(weeks=weeks - 1)
    year_start = date(today.year, 1, 1).isoformat()
    avg_start = (monday - timedelta(weeks=avg_weeks)).isoformat()  # hele uker før denne
    result = []
    for key, (title, type_, disc, distance, grade) in ACTIVITIES.items():
        sessions = [s for s in rows if s["type"] == type_ and (disc is None or s["discipline"] == disc)]
        if not sessions:
            continue
        week_rows = []
        for i in range(weeks):
            start = (first + timedelta(weeks=i)).isoformat()
            end = (first + timedelta(weeks=i, days=6)).isoformat()
            week_rows.append({"week_start": start,
                              **_totals([s for s in sessions if start <= s["date"] <= end], disc)})
        recent = _totals([s for s in sessions if avg_start <= s["date"] < monday.isoformat()], disc)
        result.append({
            "key": key, "title": title, "distance": distance, "grade": grade,
            "weeks": week_rows,
            "average": {"weeks": avg_weeks, "sessions": round(recent["sessions"] / avg_weeks, 1),
                        "minutes": round(recent["minutes"] / avg_weeks), "km": round(recent["km"] / avg_weeks, 1),
                        "elevation_m": round(recent["elevation_m"] / avg_weeks)},
            "year": _totals([s for s in sessions if s["date"] >= year_start], disc),
            "all": {**_totals(sessions, disc), "since": sessions[0]["date"]},
        })
    return result
