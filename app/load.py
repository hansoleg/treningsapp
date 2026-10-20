"""Treningsbelastning: RPE (1–10) × minutter per økt, summert per uke.

Brukes til å se om belastningen øker for brått (en vanlig skaderisiko), både totalt
og for fingrene alene – det er fingrene som oftest blir skadet hos klatrere.

"Forholdet" er belastningen siste 7 dager delt på snittet per uke siste 28 dager.
Rundt 0,8–1,3 regnes som en trygg økning; over ca. 1,5 øker skaderisikoen. Det er en
tommelfingerregel (forskningen på eksakte grenser er omdiskutert), ikke en fasit.
"""

from datetime import date, timedelta

from . import db

DEFAULT_MINUTES = {"klatring": 90, "fjelltur": 180, "ski": 120, "løping": 45, "styrke": 45,
                   "fingerbrett": 30, "vedlikehold": 10, "mobilitet": 15}
# RPE når den mangler (eldre økter): anslått ut fra hardhet eller klatretype
RPE_FROM_INTENSITY = {"rolig": 3, "moderat": 5, "hard": 8}
RPE_FROM_CLIMB = {"prosjekt": 8, "hard": 8, "brett": 8, "utholdenhet": 7, "volum": 4}
FINGER_CLIMB_FOCUS = {"prosjekt", "hard", "brett", "utholdenhet"}  # volum regnes ikke som fingertungt


def session_rpe(s: dict) -> int:
    return s["rpe"] or RPE_FROM_CLIMB.get(s["climb_focus"] or "") or RPE_FROM_INTENSITY.get(s["intensity"] or "") or 5


def session_load(s: dict) -> int:
    return session_rpe(s) * (s["duration_min"] or DEFAULT_MINUTES.get(s["type"], 45))


def is_finger_session(s: dict) -> bool:
    return s["type"] in ("fingerbrett", "vedlikehold") or (
        s["type"] == "klatring" and s["climb_focus"] in FINGER_CLIMB_FOCUS)


def _sum(sessions: list[dict], finger: bool = False) -> int:
    return sum(session_load(s) for s in sessions if not finger or is_finger_session(s))


def ratios(today: date) -> dict:
    """Siste 7 dager mot snitt per uke siste 28 dager, totalt og for fingrene."""
    last28 = db.sessions_between((today - timedelta(days=27)).isoformat(), today.isoformat())
    last7 = [s for s in last28 if s["date"] >= (today - timedelta(days=6)).isoformat()]
    out = {}
    for key, finger in (("total", False), ("finger", True)):
        acute, chronic = _sum(last7, finger), _sum(last28, finger) / 4
        out[key] = {"acute": acute, "chronic": round(chronic),
                    "ratio": round(acute / chronic, 2) if chronic else None}
    return out


def overview(today: date, weeks: int = 8) -> dict:
    monday = today - timedelta(days=today.weekday())
    first = monday - timedelta(weeks=weeks - 1)
    sessions = db.sessions_between(first.isoformat(), today.isoformat())
    week_rows = []
    for i in range(weeks):
        start = first + timedelta(weeks=i)
        in_week = [s for s in sessions if start.isoformat() <= s["date"] <= (start + timedelta(days=6)).isoformat()]
        finger = _sum(in_week, finger=True)
        week_rows.append({"week_start": start.isoformat(), "finger": finger, "other": _sum(in_week) - finger})
    return {"weeks": week_rows, **ratios(today)}


def summary_text(today: date) -> str:
    r = ratios(today)
    def line(name, d):
        if not d["chronic"]:
            return f"{name}: {d['acute']} siste 7 dager (for lite historikk til å sammenligne)."
        return (f"{name}: {d['acute']} siste 7 dager mot snitt {d['chronic']} per uke siste 4 uker "
                f"→ forhold {d['ratio']:.2f}.")
    return ("Belastning (RPE × min; forhold over ~1,3 = brå økning, over ~1,5 = økt skaderisiko): "
            + line("Totalt", r["total"]) + " " + line("Fingre", r["finger"]))
