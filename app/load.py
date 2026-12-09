"""Treningsbelastning: RPE (1–10) × minutter per økt, summert per uke.

Brukes til å se om belastningen øker for brått (en vanlig skaderisiko), både totalt
og for fingrene alene – det er fingrene som oftest blir skadet hos klatrere.

"Forholdet" er belastningen siste 7 dager delt på snittet per 7 dager de siste 28 dagene (siste uke
medregnet, så én rolig uke før ikke gir et dramatisk tall). Grafen viser de samme 7-dagersperiodene,
med siste søyle = tallet øverst og streken = snittet det sammenlignes med.
Rundt 0,8–1,3 regnes som en trygg økning; over ca. 1,5 øker skaderisikoen. Det er en
tommelfingerregel (forskningen på eksakte grenser er omdiskutert), ikke en fasit.
"""

from datetime import date, timedelta

from . import db

DEFAULT_MINUTES = {"klatring": 90, "fjelltur": 180, "ski": 120, "løping": 45, "styrke": 45,
                   "fingerbrett": 30, "vedlikehold": 10, "mobilitet": 15}
# RPE når den mangler (eldre økter): anslått ut fra hardhet eller klatretype
RPE_FROM_INTENSITY = {"rolig": 3, "moderat": 5, "hard": 8}
RPE_FROM_CLIMB = {"prosjekt": 8, "hard": 8, "kommersiell": 8, "brett": 8, "utholdenhet": 7, "volum": 4}
FINGER_CLIMB_FOCUS = {"hard", "kommersiell", "brett"}
# Prosjekt på tau: mye av økta er oppvarming, pauser mellom støtene og sikring, så den teller ¾
PROJECT_FINGER_SHARE = 0.75
# Volum og utholdenhet sliter også på fingrene, men mindre på fingerstyrken: teller halvt. Utholdenhet har
# høyere RPE enn volum, så belastningen blir likevel høyere.
VOLUME_FINGER_SHARE = 0.5


def session_rpe(s: dict) -> int:
    return s["rpe"] or RPE_FROM_CLIMB.get(s["climb_focus"] or "") or RPE_FROM_INTENSITY.get(s["intensity"] or "") or 5


def session_load(s: dict) -> int:
    return session_rpe(s) * (s["duration_min"] or DEFAULT_MINUTES.get(s["type"], 45))


def finger_share(s: dict) -> float:
    """Hvor stor del av økta som regnes som fingerbelastning: 1 for fingerbrett, no hangs og buldring
    (kommersiell, brett), ¾ for prosjekt på tau, halvparten for annen klatring (volum, utholdenhet), 0 ellers."""
    if s["type"] in ("fingerbrett", "vedlikehold"):
        return 1
    if s["type"] == "klatring":
        if s["climb_focus"] == "prosjekt":
            return PROJECT_FINGER_SHARE
        return 1 if s["climb_focus"] in FINGER_CLIMB_FOCUS else VOLUME_FINGER_SHARE
    return 0


def _sum(sessions: list[dict], finger: bool = False) -> int:
    return round(sum(session_load(s) * (finger_share(s) if finger else 1) for s in sessions))


def ratios(today: date) -> dict:
    """Siste 7 dager mot snitt per 7 dager de siste 28 dagene, totalt og for fingrene. Uten økter før
    siste uke finnes det ikke noe å sammenligne med."""
    last28 = db.sessions_between((today - timedelta(days=27)).isoformat(), today.isoformat())
    week_start = (today - timedelta(days=6)).isoformat()
    last7 = [s for s in last28 if s["date"] >= week_start]
    history = any(s["date"] < week_start for s in last28)
    out = {}
    for key, finger in (("total", False), ("finger", True)):
        acute, chronic = _sum(last7, finger), _sum(last28, finger) / 4
        out[key] = {"acute": acute, "chronic": round(chronic),
                    "ratio": round(acute / chronic, 2) if chronic and history else None}
    return out


def overview(today: date, weeks: int = 8) -> dict:
    """Belastning per 7-dagersperiode som ender i dag (siste søyle = siste 7 dager)."""
    first = today - timedelta(days=7 * weeks - 1)
    sessions = db.sessions_between(first.isoformat(), today.isoformat())
    week_rows = []
    for i in range(weeks):
        start = first + timedelta(days=7 * i)
        end = start + timedelta(days=6)
        in_week = [s for s in sessions if start.isoformat() <= s["date"] <= end.isoformat()]
        finger = _sum(in_week, finger=True)
        week_rows.append({"week_start": start.isoformat(), "week_end": end.isoformat(),
                          "finger": finger, "other": _sum(in_week) - finger})
    return {"weeks": week_rows, **ratios(today)}


def summary_text(today: date) -> str:
    r = ratios(today)
    def line(name, d):
        if not d["chronic"]:
            return f"{name}: {d['acute']} siste 7 dager (for lite historikk til å sammenligne)."
        return (f"{name}: {d['acute']} siste 7 dager mot snitt {d['chronic']} per 7 dager de siste 4 ukene "
                f"→ forhold {d['ratio']:.2f}.")
    return ("Belastning (RPE × min; forhold over ~1,3 = brå økning, over ~1,5 = økt skaderisiko): "
            + line("Totalt", r["total"]) + " " + line("Fingre", r["finger"]))
