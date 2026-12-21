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


# Alle økter som belaster fingrene (sener og ringbånd svarer på hvor ofte de belastes: mål ca. 6–8 i uka)
FINGER_LOAD_TYPES = ("klatring", "fingerbrett", "vedlikehold")
FINGER_WINDOW_H = 6  # belastning innenfor 6 timer teller som én (vevet trenger ca. 6 t før det svarer igjen)


def finger_windows(sessions: list[dict]) -> int:
    """Antall fingervinduer: per dag telles økter med klokkeslett i vinduer på 6 timer (et nytt vindu starter
    når det har gått minst 6 timer siden starten av forrige). Økter uten klokkeslett slås sammen med de andre
    samme dag – en dag uten klokkeslett teller derfor som ett vindu (teller aldri for mye)."""
    by_day: dict[str, list[dict]] = {}
    for s in sessions:
        if s["type"] in FINGER_LOAD_TYPES:
            by_day.setdefault(s["date"], []).append(s)
    total = 0
    for day in by_day.values():
        times = sorted(int(t[:2]) * 60 + int(t[3:]) for t in (s.get("start_time") for s in day) if t)
        windows, start = 0, None
        for t in times:
            if start is None or t - start >= FINGER_WINDOW_H * 60:
                windows, start = windows + 1, t
        total += max(1, windows)
    return total


RUN_SPLIT = 10  # siste løpeøkter som vises; målet er ca. 80 % rolige


def run_split(today: date) -> list[dict]:
    """Hardheten på de siste løpeøktene, eldste først. Telles i økter, ikke minutter (en intervalløkt har også
    rolig oppvarming og pauser)."""
    rows = [s for s in _sessions(today - timedelta(days=365), today, ("løping",))]
    return [{"date": s["date"], "intensity": _intensity(s)} for s in rows[-RUN_SPLIT:]]


def run_split_text(today: date) -> str:
    runs = [r["intensity"] for r in run_split(today)]
    if not runs:
        return ""
    return (f" Løping, siste {len(runs)} økter: {runs.count('rolig')} rolige, {runs.count('moderat')} moderate, "
            f"{runs.count('hard')} harde (mål ca. 80 % rolige, resten harde).")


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
            "finger_total_count": finger_windows([s for s in finger_all if start.isoformat() <= s["date"] <= end]),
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
            "finger_total": finger_windows(finger_all), "finger_total_last": finger_all[-1]["date"] if finger_all else None,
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
    return endurance + run_split_text(today) + f" Styrke: {s['strength_sessions']} økter, {s['strength_min']} min. Mobilitet: {s['mobility_min']} min. No hangs (vedlikehold): {s['maintenance_count']} økter." \
        + f" Fingerøkter totalt (klatring + fingerbrett + no hangs; belastning innen 6 t teller som én; brukerens mål 6–8 i uka): {s['finger_total']} " \
        + f"siste {s['days']} dager (snitt {s['finger_total'] * 7 / s['days']:.1f} per uke)."
