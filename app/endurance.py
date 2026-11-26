"""Kondisjon (løping, fjelltur, ski), styrke og mobilitet, registrert grovt per økt.

Kondisjon måles i tid fordelt på rolig/hardt pluss høydemeter – km gir lite mening
for intervaller og motbakke på mølle. Styrke (vanlig styrketrening, ikke fingerbrett) og
mobilitet måles bare i antall økter og tid.
"""

from datetime import date, timedelta

from . import db

ENDURANCE_TYPES = ("løping", "fjelltur", "ski")
DEFAULT_MINUTES = {"løping": 45, "fjelltur": 180, "ski": 120, "mobilitet": 15, "styrke": 60, "fingerbrett": 30,
                   "vedlikehold": 10}


def _minutes(s: dict) -> int:
    return s["duration_min"] or DEFAULT_MINUTES.get(s["type"], 60)


def _intensity(s: dict) -> str:
    """Økter uten oppgitt intensitet telles som moderat."""
    return s["intensity"] if s["intensity"] in ("rolig", "moderat", "hard") else "moderat"


def _sessions(start: date, end: date, types) -> list[dict]:
    rows = db.sessions_between(start.isoformat(), end.isoformat())
    return [s for s in rows if s["type"] in types]


# Alle økter som belaster fingrene (sener og ringbånd svarer på hvor ofte de belastes: mål ca. 5–7 i uka)
FINGER_LOAD_TYPES = ("klatring", "fingerbrett", "vedlikehold")


def overview(today: date, weeks: int = 8) -> dict:
    monday = today - timedelta(days=today.weekday())
    first = monday - timedelta(weeks=weeks - 1)
    endurance = _sessions(first, today, ENDURANCE_TYPES)
    mobility = _sessions(first, today, ("mobilitet",))
    maintenance = _sessions(first, today, ("vedlikehold",))
    strength = _sessions(first, today, ("styrke",))
    finger = _sessions(first, today, ("fingerbrett",))
    finger_all = _sessions(first, today, FINGER_LOAD_TYPES)

    week_rows = []
    for i in range(weeks):
        start = first + timedelta(weeks=i)
        end = (start + timedelta(days=6)).isoformat()
        in_week = [s for s in endurance if start.isoformat() <= s["date"] <= end]
        minutes = {"rolig": 0, "moderat": 0, "hard": 0}
        for s in in_week:
            minutes[_intensity(s)] += _minutes(s)
        week_rows.append({
            "week_start": start.isoformat(),
            "minutes": minutes,
            "elevation_m": sum(s["elevation_m"] or 0 for s in in_week),
            "km": round(sum(s["distance_km"] or 0 for s in in_week), 1),
            "mobility_min": sum(_minutes(s) for s in mobility if start.isoformat() <= s["date"] <= end),
            "maintenance_count": sum(1 for s in maintenance if start.isoformat() <= s["date"] <= end),
            "strength_min": sum(_minutes(s) for s in strength if start.isoformat() <= s["date"] <= end),
            "finger_count": sum(1 for s in finger if start.isoformat() <= s["date"] <= end),
            "finger_total_count": sum(1 for s in finger_all if start.isoformat() <= s["date"] <= end),
        })
    return {"weeks": week_rows, "summary": summary(today)}


def summary(today: date, days: int = 28) -> dict:
    start = today - timedelta(days=days - 1)
    endurance = _sessions(start, today, ENDURANCE_TYPES)
    mobility = _sessions(start, today, ("mobilitet",))
    maintenance = _sessions(start, today, ("vedlikehold",))
    strength = _sessions(start, today, ("styrke",))
    finger = _sessions(start, today, ("fingerbrett",))
    finger_all = _sessions(start, today, FINGER_LOAD_TYPES)
    minutes = {"rolig": 0, "moderat": 0, "hard": 0}
    for s in endurance:
        minutes[_intensity(s)] += _minutes(s)
    return {"days": days, "sessions": len(endurance), "minutes": minutes,
            "elevation_m": sum(s["elevation_m"] or 0 for s in endurance),
            "km": round(sum(s["distance_km"] or 0 for s in endurance), 1),
            "mobility_min": sum(_minutes(s) for s in mobility), "mobility_sessions": len(mobility),
            "maintenance_count": len(maintenance),
            "strength_sessions": len(strength), "strength_min": sum(_minutes(s) for s in strength),
            "finger_sessions": len(finger), "finger_min": sum(_minutes(s) for s in finger),
            "finger_last": finger[-1]["date"] if finger else None,
            "finger_total": len(finger_all), "finger_total_last": finger_all[-1]["date"] if finger_all else None,
            "maintenance_last": maintenance[-1]["date"] if maintenance else None}


def summary_text(today: date) -> str:
    s = summary(today)
    hours = lambda m: f"{m / 60:.1f}".rstrip("0").rstrip(".") + " t"
    total = sum(s["minutes"].values())
    endurance = (f"Kondisjon (løping/fjell/ski) siste {s['days']} dager: {s['sessions']} økter, ca. {hours(total)} "
                 f"(rolig {hours(s['minutes']['rolig'])}, moderat {hours(s['minutes']['moderat'])}, "
                 f"hard {hours(s['minutes']['hard'])}), "
                 f"{s['elevation_m']} høydemeter" + (f", {s['km']} km" if s["km"] else "") + "."
                 if s["sessions"] else f"Ingen kondisjonsøkter siste {s['days']} dager.")
    return endurance + f" Styrke: {s['strength_sessions']} økter, {s['strength_min']} min. Mobilitet: {s['mobility_min']} min. No hangs (vedlikehold): {s['maintenance_count']} økter." \
        + f" Fingerøkter totalt (klatring + fingerbrett + no hangs, mål for senene ca. 5–7 i uka): {s['finger_total']} " \
        + f"siste {s['days']} dager (snitt {s['finger_total'] * 7 / s['days']:.1f} per uke)."
