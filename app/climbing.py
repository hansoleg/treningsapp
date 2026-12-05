"""Klatring, registrert grovt per økt: tid og type – tau og buldring hver for seg.

Ruter inne føres rute for rute i klatreloggeren (Ruter inne); ute føres i 8a.nu. Nivået (rødpunkt, onsight, prosjekter) holder
treneren oppdatert i utøverprofilen. En økt kan likevel ha en grad (max_grade) hvis brukeren nevner
den, f.eks. graden på prosjektet; den vises i loggen og i sammendraget til treneren, men ikke som graf.

Graderinger:
- Tau: fransk skala (6a, 6a+, 6b … 8a)
- Brett (Kilter, Moon …): fontskala (6a, 6a+ … 8b)
- Buldring inne (kommersiell): fargene på brukerens senter, fra lettest til tyngst (users.boulder_colors, satt under
  Profil → Senter og utstyr). Standard: hvit, grønn, blå, gul, rød, svart
"""

from datetime import date, timedelta

from . import db

BOULDER_COLORS = ["hvit", "grønn", "blå", "gul", "rød", "svart"]  # standard


def parse_colors(raw: str | None) -> list[str]:
    """"hvit, grønn, blå …" → liste. Tom = standardskalaen."""
    colors = [c.strip().lower() for c in (raw or "").replace("→", ",").split(",") if c.strip()]
    return colors or BOULDER_COLORS


def boulder_colors() -> list[str]:
    return parse_colors((db.get_user(db.uid()) or {}).get("boulder_colors"))
# Klatretyper per disiplin, fra mest til minst intens
FOCUSES = {
    "tau": ["prosjekt", "utholdenhet", "volum"],
    "buldring": ["brett", "kommersiell"],
}
DEFAULT_MINUTES = 90  # økter uten oppgitt tid regnes som 1,5 t


def _focus(s: dict) -> str:
    """Typen økta telles som. Ukjent type havner i den letteste kategorien."""
    options = FOCUSES[s["discipline"]]
    return s["climb_focus"] if s["climb_focus"] in options else options[-1]


def _sessions(start: date, end: date, discipline: str) -> list[dict]:
    rows = db.sessions_between(start.isoformat(), end.isoformat(), "klatring")
    return [s for s in rows if s["discipline"] == discipline]


def summary(today: date, discipline: str, days: int = 28) -> dict:
    sessions = _sessions(today - timedelta(days=days - 1), today, discipline)
    minutes = {f: 0 for f in FOCUSES[discipline]}
    for s in sessions:
        minutes[_focus(s)] += s["duration_min"] or DEFAULT_MINUTES
    grades = [{"grade": s["max_grade"], "date": s["date"]} for s in sessions if s["max_grade"]]
    return {"days": days, "sessions": len(sessions), "minutes": minutes, "grades": grades}


def overview(today: date, weeks: int = 8) -> dict:
    """Per disiplin: tid per uke fordelt på type, og sammendrag."""
    monday = today - timedelta(days=today.weekday())
    first = monday - timedelta(weeks=weeks - 1)
    result = {}
    for disc, focuses in FOCUSES.items():
        sessions = _sessions(first, today, disc)
        week_rows = []
        for i in range(weeks):
            start = first + timedelta(weeks=i)
            end = (start + timedelta(days=6)).isoformat()
            minutes = {f: 0 for f in focuses}
            for s in sessions:
                if start.isoformat() <= s["date"] <= end:
                    minutes[_focus(s)] += s["duration_min"] or DEFAULT_MINUTES
            week_rows.append({"week_start": start.isoformat(), "minutes": minutes})
        result[disc] = {"weeks": week_rows, "summary": summary(today, disc)}
    return result


def summary_text(today: date) -> str:
    """Sammendraget som tekst til treneren."""
    hours = lambda m: f"{m / 60:.1f}".rstrip("0").rstrip(".") + " t"
    lines = []
    for disc in FOCUSES:
        s = summary(today, disc)
        if not s["sessions"]:
            lines.append(f"{disc.capitalize()}: ingen økter siste {s['days']} dager.")
            continue
        parts = ", ".join(f"{f} {hours(m)}" for f, m in s["minutes"].items() if m)
        grades = [f"{x['grade']} {x['date'][5:]}" for x in s["grades"]]
        lines.append(f"{disc.capitalize()} siste {s['days']} dager: {s['sessions']} økter, "
                     f"ca. {hours(sum(s['minutes'].values()))} ({parts})."
                     + (f" Grader nevnt: {', '.join(grades)}." if grades else ""))
    return ("Klatring – " + " ".join(lines)
            + f" Buldrefarger på senteret (lett → tung): {', '.join(boulder_colors())}.")
