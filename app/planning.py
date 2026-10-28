"""Ukelista: økter i prioritert rekkefølge, uten faste dager (bortsett fra faste avtaler).

To ting regnes ut i kode, fordi regler i kode er mer pålitelige enn at modellen husker alt:
- check_week: kontroll når treneren lagrer lista (for mange tunge økter, for lite tid igjen).
- readiness: hvilke punkter som passer i dag, ut fra hva som faktisk er logget de siste dagene.
  Da tilpasser lista seg selv når planene endrer seg, uten at treneren må flytte noe.
"""

import re
from datetime import date, timedelta

from . import db, load

WEEKDAYS = ["man", "tir", "ons", "tor", "fre", "lør", "søn"]
LIGHT_TYPES = {"mobilitet", "vedlikehold"}  # teller ikke som treningsdag
FINGER_CLIMB = re.compile(r"prosjekt|brett|moon|kilter|tension|hard|utholdenhet|4x4|pump", re.IGNORECASE)
HARD_RUN = re.compile(r"intervall|motbakke|terskel|hard", re.IGNORECASE)
FINGER_REST_DAYS = 2   # tunge fingerøkter ~48 t fra hverandre
LEGS_REST_DAYS = 2     # ikke løping dagen etter lang tur eller hard løping
MAX_STREAK = 6         # så mange treningsdager på rad før vi foreslår hviledag


def is_finger_heavy(item: dict) -> bool:
    """Max hangs/lifts, og klatring som ikke er volum (prosjekt, brett, hard buldring, utholdenhet)."""
    if item["type"] == "fingerbrett":
        return True
    return item["type"] == "klatring" and bool(FINGER_CLIMB.search(item["title"])) \
        and "volum" not in item["title"].lower()


def _label(d: date) -> str:
    return f"{WEEKDAYS[d.weekday()]} {d.day}.{d.month}"


def _when(d: date, today: date) -> str:
    if d == today + timedelta(days=1):
        return "i morgen"
    if d == today + timedelta(days=2):
        return "i overmorgen"
    return _label(d)


def check_week(week_start: str, today: date) -> list[str]:
    """Regelbrudd for uka. Bare punkter med fast dag kan sjekkes dag for dag."""
    monday = date.fromisoformat(week_start)
    items = db.plan_for_week(week_start)
    open_items = [p for p in items if not p["done"]]
    problems = []

    # 1) Plass til minst én hviledag
    training = [p for p in items if p["type"] not in LIGHT_TYPES]
    if len(training) > 6:
        problems.append(f"{len(training)} treningsøkter i uka – da blir det ingen hviledag. Maks 6.")

    # 2) Tunge fingerøkter: maks 3 i uka, og nok dager igjen til ~48 t mellom dem
    finger = [p for p in items if is_finger_heavy(p)]
    if len(finger) > 3:
        problems.append(f"{len(finger)} tunge fingerøkter i uka – vurder maks 3.")
    days_left = (monday + timedelta(days=7) - max(today, monday)).days
    open_finger = [p for p in open_items if is_finger_heavy(p)]
    if open_finger and 2 * len(open_finger) - 1 > days_left:
        problems.append(f"{len(open_finger)} tunge fingerøkter igjen, men bare {days_left} dager igjen av uka – "
                        f"ikke plass til en dag mellom. Fjern eller flytt noe til neste uke.")

    # 3) Faste dager: tunge fingerøkter to dager på rad
    dated = sorted((date.fromisoformat(p["date"]), p) for p in items if p["date"] and is_finger_heavy(p))
    for (a, pa), (b, pb) in zip(dated, dated[1:]):
        if (b - a).days == 1:
            problems.append(f"Tunge fingerøkter to dager på rad: {_label(a)} «{pa['title']}» → "
                            f"{_label(b)} «{pb['title']}».")
    return problems


def _last_finger_day(sessions: list[dict]) -> date | None:
    days = [date.fromisoformat(s["date"]) for s in sessions
            if load.is_finger_session(s) and s["type"] != "vedlikehold"]
    return max(days) if days else None


def _last_legs_day(sessions: list[dict]) -> date | None:
    days = [date.fromisoformat(s["date"]) for s in sessions
            if s["type"] in ("fjelltur", "ski") or (s["type"] == "løping" and s["intensity"] == "hard")]
    return max(days) if days else None


def readiness(today: date) -> dict:
    """Hva passer i dag? Per åpent punkt i ukas liste: klar, eller tidligst når og hvorfor.
    Pluss et hint om hviledag etter mange treningsdager på rad."""
    monday = today - timedelta(days=today.weekday())
    recent = db.sessions_between((today - timedelta(days=10)).isoformat(), today.isoformat())
    finger_day, legs_day = _last_finger_day(recent), _last_legs_day(recent)

    items = {}
    for p in db.plan_for_week(monday.isoformat()):
        if p["done"]:
            continue
        earliest, reason = today, None
        if p["date"]:
            d = date.fromisoformat(p["date"])
            if d != today:
                earliest, reason = d, "fast dag"
        elif is_finger_heavy(p) and finger_day and finger_day + timedelta(days=FINGER_REST_DAYS) > today:
            earliest, reason = finger_day + timedelta(days=FINGER_REST_DAYS), "fingrene trenger hvile"
        elif p["type"] == "løping" and legs_day and legs_day + timedelta(days=LEGS_REST_DAYS) > today:
            earliest, reason = legs_day + timedelta(days=LEGS_REST_DAYS), "beina trenger hvile"
        ready = earliest == today
        if ready:
            note = None
        elif reason == "fast dag":
            note = _label(earliest) if earliest > today else f"{_label(earliest)} (passert)"
        else:
            note = f"{_when(earliest, today)} – {reason}"
        items[p["id"]] = {"ready": ready, "note": note}

    # Treningsdager på rad (lett mobilitet/no hangs teller ikke), regnet bakover fra i går
    days = {s["date"] for s in recent if s["type"] not in LIGHT_TYPES}
    streak, d = 0, today - timedelta(days=1)
    while d.isoformat() in days:
        streak, d = streak + 1, d - timedelta(days=1)
    rest_hint = (f"{streak} treningsdager på rad – i dag passer det med hvile eller noe lett."
                 if streak >= MAX_STREAK and today.isoformat() not in days else None)
    return {"items": items, "rest_hint": rest_hint}


def readiness_text(today: date) -> str:
    """Til treneren: hva som passer i dag, i lista sin rekkefølge."""
    r = readiness(today)
    monday = today - timedelta(days=today.weekday())
    lines = []
    for p in db.plan_for_week(monday.isoformat()):
        st = r["items"].get(p["id"])
        if st:
            lines.append(f"[{p['id']}] {p['title']}: " + ("klar i dag" if st["ready"] else
                                                   f"fast dag {st['note']}" if p["date"] else f"tidligst {st['note']}"))
    if r["rest_hint"]:
        lines.append(r["rest_hint"])
    return "\n".join(lines)


def upcoming_text(today: date, weeks: int = 12) -> str:
    """Kompakt oversikt over planen framover (utover denne og neste uke), så treneren ser helheten."""
    monday = today - timedelta(days=today.weekday())
    lines = []
    for i in range(2, weeks):
        ws = monday + timedelta(weeks=i)
        items = db.plan_for_week(ws.isoformat())
        if not items:
            continue
        titles = "; ".join(p["title"] + (f" ({_label(date.fromisoformat(p['date']))})" if p["date"] else "")
                           for p in items)
        lines.append(f"Uke fra {ws.isoformat()}: {titles}")
    return "\n".join(lines)
