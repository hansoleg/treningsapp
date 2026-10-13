"""Klatring, registrert grovt per økt: tid, fokus og hardeste toppet.

Graderinger:
- Tau: fransk skala (6a, 6a+, 6b … 8a)
- Buldring inne: farger på senteret, fra lettest til tyngst: hvit, grønn, blå, gul, rød, svart
"""

import re
from datetime import date, timedelta

from . import db

BOULDER_COLORS = ["hvit", "grønn", "blå", "gul", "rød", "svart"]
FOCUSES = ["prosjekt", "volum", "utholdenhet"]
DEFAULT_MINUTES = 90  # økter uten oppgitt tid regnes som 1,5 t i tidsoversikten


def grade_value(grade: str | None, discipline: str | None) -> float | None:
    """Gjør en grad om til et tall som kan sorteres og tegnes. None hvis ukjent format."""
    if not grade:
        return None
    g = grade.strip().lower()
    if discipline == "buldring" or g in BOULDER_COLORS:
        return BOULDER_COLORS.index(g) + 1 if g in BOULDER_COLORS else None
    m = re.fullmatch(r"([3-9])([abc])(\+?)", g)
    if not m:
        return None
    # 6a = 12, 6a+ = 13, 6b = 14 … 8a = 24: ett steg per halvgrad
    return (int(m.group(1)) - 4) * 6 + "abc".index(m.group(2)) * 2 + (1 if m.group(3) else 0)


def climbing_sessions(from_date: str, to_date: str) -> list[dict]:
    return db.sessions_between(from_date, to_date, "klatring")


def overview(today: date, weeks: int = 8) -> dict:
    """Tid per uke fordelt på fokus, og hardeste toppet per økt (tau og buldring hver for seg)."""
    monday = today - timedelta(days=today.weekday())
    first = monday - timedelta(weeks=weeks - 1)
    sessions = climbing_sessions(first.isoformat(), today.isoformat())

    week_rows = []
    for i in range(weeks):
        start = first + timedelta(weeks=i)
        end = start + timedelta(days=6)
        in_week = [s for s in sessions if start.isoformat() <= s["date"] <= end.isoformat()]
        minutes = {f: 0 for f in FOCUSES + ["annet"]}
        for s in in_week:
            minutes[s["climb_focus"] if s["climb_focus"] in FOCUSES else "annet"] += s["duration_min"] or DEFAULT_MINUTES
        week_rows.append({"week_start": start.isoformat(), "sessions": len(in_week), "minutes": minutes})

    # Hardeste over tid henter hele historikken, ikke bare 8 uker
    all_sessions = climbing_sessions("0000-01-01", today.isoformat())
    hardest = {"tau": [], "buldring": []}
    for s in all_sessions:
        value = grade_value(s["max_grade"], s["discipline"])
        if value is not None and s["discipline"] in hardest:
            hardest[s["discipline"]].append({"date": s["date"], "grade": s["max_grade"],
                                             "value": value, "outdoor": bool(s["outdoor"])})
    return {"weeks": week_rows, "hardest": hardest, "summary": summary(today)}


def summary(today: date, days: int = 28) -> dict:
    """Kort sammendrag av siste fire uker – til oversikten og til treneren."""
    sessions = climbing_sessions((today - timedelta(days=days - 1)).isoformat(), today.isoformat())
    minutes = {f: 0 for f in FOCUSES + ["annet"]}
    best: dict[str, dict] = {}
    for s in sessions:
        minutes[s["climb_focus"] if s["climb_focus"] in FOCUSES else "annet"] += s["duration_min"] or DEFAULT_MINUTES
        value = grade_value(s["max_grade"], s["discipline"])
        if value is not None and s["discipline"] and (
                s["discipline"] not in best or value > best[s["discipline"]]["value"]):
            best[s["discipline"]] = {"grade": s["max_grade"], "value": value}
    return {"days": days, "sessions": len(sessions), "minutes": minutes,
            "hardest": {k: v["grade"] for k, v in best.items()}}


def summary_text(today: date) -> str:
    """Sammendraget som én linje til treneren."""
    s = summary(today)
    if not s["sessions"]:
        return f"Ingen klatreøkter siste {s['days']} dager."
    hours = lambda m: f"{m / 60:.1f}".rstrip("0").rstrip(".") + " t"
    total = sum(s["minutes"].values())
    parts = [f"{f} {hours(m)}" for f, m in s["minutes"].items() if m]
    hardest = ", ".join(f"{k}: {v}" for k, v in s["hardest"].items()) or "ikke oppgitt"
    return (f"Klatring siste {s['days']} dager: {s['sessions']} økter, ca. {hours(total)} "
            f"({', '.join(parts)}). Hardeste toppet – {hardest}. "
            f"(Økter uten tid regnes som {DEFAULT_MINUTES} min.)")
