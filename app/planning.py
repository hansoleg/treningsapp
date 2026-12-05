"""Kontroll av planen: enkle regler for restitusjon, sjekket i kode.

Når treneren lagrer en ukeplan, sjekker vi den sammen med uka før og etter (så
søndag → mandag også blir sjekket), og sender eventuelle brudd tilbake. Treneren
retter da selv. Regler i kode er mer pålitelige enn at modellen husker alt.
"""

import re
from datetime import date, timedelta

from . import db, endurance

FINGER_TARGET = 6  # minst 6 fingerøkter (6-timersvinduer) i uka: klatring + fingerbrett + no hangs (mål 6–8)

WEEKDAYS = ["man", "tir", "ons", "tor", "fre", "lør", "søn"]
LIGHT_TYPES = {"mobilitet"}  # teller ikke mot hviledag (no hangs gjør det: én dag i uka helt uten fingerbelastning)
FINGER_CLIMB = re.compile(r"prosjekt|brett|moon|kilter|tension|hard|kommersiell|buldring", re.IGNORECASE)
HARD_RUN = re.compile(r"intervall|motbakke|terskel|hard", re.IGNORECASE)


def is_finger_heavy(item: dict) -> bool:
    """Max hangs/lifts, og tung klatring (prosjekt, buldring: kommersiell og brett). Volum og utholdenhet er ikke tunge."""
    if item["type"] == "fingerbrett":
        return True
    return item["type"] == "klatring" and bool(FINGER_CLIMB.search(item["title"])) \
        and "volum" not in item["title"].lower()


def _label(d: date) -> str:
    return f"{WEEKDAYS[d.weekday()]} {d.day}.{d.month}"


def check_week(week_start: str) -> list[str]:
    """Regelbrudd for uka, med naboukene tatt med for overgangene."""
    monday = date.fromisoformat(week_start)
    items = []
    for ws in (monday - timedelta(days=7), monday, monday + timedelta(days=7)):
        items += [p for p in db.plan_for_week(ws.isoformat()) if p["date"]]
    by_day: dict[date, list[dict]] = {}
    for p in items:
        by_day.setdefault(date.fromisoformat(p["date"]), []).append(p)

    week_days = [monday + timedelta(days=i) for i in range(7)]
    window = [monday + timedelta(days=i) for i in range(-1, 8)]  # søndag før til mandag etter
    problems = []

    # 0) Ingen plan på klatreturer: der gjør brukeren det vær og energi tillater
    for trip in db.trips_between(week_days[0].isoformat(), week_days[-1].isoformat()):
        on_trip = [p for d in week_days if trip["start_date"] <= d.isoformat() <= trip["end_date"]
                   for p in by_day.get(d, [])]
        if on_trip:
            problems.append(f"«{on_trip[0]['title']}» ligger i klatreturen {trip['name']} "
                            f"({trip['start_date']}–{trip['end_date']}) – ikke planlegg økter på turer.")

    # 1) Minst én hviledag i uka (bare lett mobilitet teller som hvile; no hangs er fingerbelastning)
    if all(any(p["type"] not in LIGHT_TYPES for p in by_day.get(d, [])) for d in week_days):
        problems.append(f"Uka {week_start} har ingen hviledag – legg inn minst én.")

    # 2) Tunge fingerøkter to dager på rad
    for a, b in zip(window, window[1:]):
        fa = [p["title"] for p in by_day.get(a, []) if is_finger_heavy(p)]
        fb = [p["title"] for p in by_day.get(b, []) if is_finger_heavy(p)]
        if fa and fb and (a in week_days or b in week_days):
            problems.append(f"Tunge fingerøkter to dager på rad: {_label(a)} «{fa[0]}» → {_label(b)} «{fb[0]}».")

    # 3) For mange tunge fingerøkter i uka
    finger_days = [d for d in week_days if any(is_finger_heavy(p) for p in by_day.get(d, []))]
    if len(finger_days) > 3:
        problems.append(f"{len(finger_days)} dager med tunge fingerøkter i uka – vurder maks 3.")

    # 3b) For lite fingerbelastning: målet er 6–8 fingerøkter i uka (senene svarer på hyppighet). Dager som har
    # vært teller det som faktisk ble gjort; resten teller det planlagte (maks 2 per dag: no hangs + klatring
    # med minst 6 t imellom). Gjelder ikke uker med klatretur eller sykdom.
    today = date.today()
    last_day = week_days[-1].isoformat()
    disturbed = (db.trips_between(week_days[0].isoformat(), last_day)
                 or db.sick_days(week_days[0].isoformat(), last_day))
    if week_days[-1] >= today and not disturbed:
        done = db.sessions_between(week_days[0].isoformat(), (today - timedelta(days=1)).isoformat())
        windows = endurance.finger_windows(done)
        for d in week_days:
            if d >= today:
                windows += min(2, sum(1 for p in by_day.get(d, []) if p["type"] in endurance.FINGER_LOAD_TYPES))
        if windows < FINGER_TARGET:
            problems.append(f"Uka har bare {windows} fingerøkter (mål 6–8: klatring, fingerbrett og no hangs, innen 6 t "
                            f"teller som én) – legg inn no hangs på dager uten klatring og tung fingertrening, ev. "
                            f"minst 6 t fra klatringen, eller si hvorfor (lett uke o.l.).")

    # 4) Bein: lang tur eller hard løping, og så løping dagen etter
    for a, b in zip(window, window[1:]):
        legs = [p for p in by_day.get(a, []) if p["type"] in ("fjelltur", "ski")
                or (p["type"] == "løping" and HARD_RUN.search(p["title"] + " " + (p["details"] or "")))]
        runs = [p for p in by_day.get(b, []) if p["type"] == "løping"]
        if legs and runs and (a in week_days or b in week_days):
            problems.append(f"Tunge bein {_label(a)} «{legs[0]['title']}» og løping dagen etter "
                            f"{_label(b)} «{runs[0]['title']}» – bevisst, eller bør {_label(b)} være hvile?")
    return problems


def upcoming_text(today: date, weeks: int = 12) -> str:
    """Kompakt oversikt over planen framover (utover denne og neste uke), så treneren ser helheten."""
    monday = today - timedelta(days=today.weekday())
    lines = []
    for i in range(2, weeks):
        ws = monday + timedelta(weeks=i)
        items = db.plan_for_week(ws.isoformat())
        if not items:
            continue
        days = "; ".join(
            f"{WEEKDAYS[date.fromisoformat(p['date']).weekday()] if p['date'] else 'når som helst'} {p['title']}"
            for p in items)
        lines.append(f"Uke fra {ws.isoformat()}: {days}")
    return "\n".join(lines)
