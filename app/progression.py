"""Progresjon: hva gjorde du sist, og hva bør du prøve neste gang?

Bevisst enkle regler, så du forstår (og kan endre) dem. AI-treneren ser
forslaget som ett av flere innspill og kan overstyre det.
"""

import math
import re
from datetime import date, timedelta

FINGERBOARD_STEP_KG = 1.0
STRENGTH_STEP_KG = 2.5
LIGHT_STEP_KG = 1.0   # for lette øvelser (< 20 kg), der 2.5 kg er et stort hopp

# Øvelser der vekten er *ekstravekt* på kroppsvekt (vises med +), i motsetning
# til f.eks. benkpress der vekten er totalvekt.
ADDED_WEIGHT_PATTERN = re.compile(r"hang|heng|pull|chin|dip|muscle|lock|campus|lever", re.IGNORECASE)


def is_added_weight(name: str, session_type: str | None = None) -> bool:
    return session_type == "fingerbrett" or bool(ADDED_WEIGHT_PATTERN.search(name))


def fmt_kg(w: float, added: bool = True) -> str:
    sign = "+" if added and w > 0 else ""
    return f"{sign}{w:g} kg"


def weight_text(w: float, name: str, session_type: str | None = None, mode: str | None = None) -> str:
    """Vekt som tekst: "+15 kg" (ekstravekt), "62 kg" (totalvekt) eller "30 kg trukket" (Lattice o.l.).
    Bruker weight_mode når den er satt, ellers en gjetning ut fra navnet."""
    if mode == "trukket":
        return f"{w:g} kg trukket"
    added = mode == "ekstra" if mode else is_added_weight(name, session_type)
    return fmt_kg(w, added)


def top_sets_by_day(history: list[dict]) -> list[dict]:
    """Én rad per dag: settet med høyest vekt (ved likt: flest reps). Eldste først."""
    best: dict[str, dict] = {}
    for h in history:
        if h.get("weight_kg") is None:
            continue
        cur = best.get(h["date"])
        key = (h["weight_kg"], h.get("reps") or 0)
        if cur is None or key > (cur["weight_kg"], cur.get("reps") or 0):
            best[h["date"]] = h
    return [best[d] for d in sorted(best)]


def suggest_next(history: list[dict]) -> dict | None:
    """Tar historikken for én øvelse (eldste først) og foreslår neste økt."""
    if not history:
        return None
    tops = top_sets_by_day(history)
    if not tops:
        last = history[-1]
        if last.get("reps"):
            return {"text": f"Sist: {last['reps']} reps. Prøv {last['reps'] + 1} reps.", "weight_kg": None}
        return None

    top = tops[-1]
    weight = top["weight_kg"]
    wt = lambda w: weight_text(w, top["name"], top.get("type"), top.get("weight_mode"))
    if (top.get("rpe") or 0) >= 9:
        return {"text": f"Sist var tungt (RPE {top['rpe']}). Bli på {wt(weight)} til det sitter.",
                "weight_kg": weight, "last_kg": weight}

    if top.get("weight_mode") == "trukket":
        step = STRENGTH_STEP_KG  # måleverktøy: 2,5 kg-steg gir mening
    elif top.get("type") == "fingerbrett" or top.get("edge_mm") or top.get("duration_s"):
        step = FINGERBOARD_STEP_KG
    elif abs(weight) < 20:
        step = LIGHT_STEP_KG
    else:
        step = STRENGTH_STEP_KG
    if top.get("weight_mode") == "trukket":
        nxt = weight + step  # målt trekk: hvilken som helst verdi går (33 -> 35,5)
    else:  # rund opp til nærmeste vekt som går an å laste (62 -> 65, ikke 64.5)
        nxt = math.ceil((weight + step) / step - 1e-9) * step
    return {"text": f"Sist: {wt(weight)}. Prøv {wt(nxt)} neste gang.", "weight_kg": nxt, "last_kg": weight}


def suggestions(history: list[dict]) -> list[dict]:
    """Forslag til neste økt. Øvelser per hånd får ett forslag per hånd (høyre først)."""
    sides = [s for s in ("høyre", "venstre") if any(h.get("side") == s for h in history)]
    if not sides:
        s = suggest_next(history)
        return [s] if s else []
    result = []
    for side in sides:
        s = suggest_next([h for h in history if h.get("side") == side])
        if s:
            result.append({**s, "side": side, "text": f"{side.capitalize()}: " + s["text"].replace("Sist: ", "sist ").replace("Sist ", "sist ")})
    return result


# Muskelgruppe ut fra navnet, for å gruppere øvelsene i Progresjon og øktloggeren. Første treff gjelder.
GROUPS = [
    ("Kjerne", r"leg raise|beinsenk|beinhev|planke|plank|twist|dead ?bug|mountain climber|sit.?up|crunch|hollow|"
               r"ab.?wheel|mage|kjerne|core|toes to bar|l-sit"),
    ("Bein", r"knebøy|squat|markløft|deadlift|\brdl\b|utfall|lunge|beinpress|\bleg\b|hip thrust|seteløft|glute|step.?up|"
             r"bulgar|pistol|goblet|rumensk|legg|calf|hamstring|nordic|box jump|tåhev|sving|swing"),
    ("Rygg", r"pull.?up|chin|nedtrekk|\blats?\b|pulldown|roing|\brow|rygg|lock.?off"),
    ("Bryst og skuldre", r"benk|bench|militær|antagonist|press|push.?up|armhev|dips|skulder|face pull|flies|sidehev|rotasjon|bryst"),
    ("Armer", r"curl|biceps|triceps|underarm|håndledd"),
]


def muscle_group(name: str, type_: str | None) -> str:
    if type_ == "fingerbrett":
        return "Fingre"
    return next((g for g, pattern in GROUPS if re.search(pattern, name, re.IGNORECASE)), "Annet")


CARD_TYPES = ("klatring", "løping", "fjelltur", "ski", "mobilitet")


def overview(names: list[str], history_for) -> list[dict]:
    """Én rad per øvelse til Progresjon-fanen, sist trente øverst.

    history_for: funksjon som gir historikken for et øvelsesnavn (db.exercise_history).
    """
    rows = []
    for name in names:
        history = history_for(name)
        if not history:
            continue
        tops = top_sets_by_day(history)
        if not tops and all(h.get("type") in CARD_TYPES for h in history):
            continue  # klatring/kondisjon/mobilitet uten vekt vises i egne kort, ikke her
        if all(h.get("type") == "vedlikehold" for h in history):
            continue  # no hangs telles i vedlikeholdskortet, ikke som egne øvelser
        recent_from = (date.today() - timedelta(days=42)).isoformat()
        row = {"name": name, "type": history[-1].get("type"),
               "group": muscle_group(name, history[-1].get("type")), "last_date": history[-1]["date"],
               "sessions": len({h["date"] for h in history}),
               "recent": len({h["date"] for h in history if h["date"] >= recent_from}),  # økter siste 6 uker
               "points": [], "last": None, "change_4w": None}
        sides = {h["side"] for h in history if h.get("side")}
        if sides:  # øvelser per hånd: tyngste sett siste dag for hver hånd
            row["sides"] = {side: top_sets_by_day([h for h in history if h.get("side") == side])[-1]["weight_kg"]
                            for side in sides if any(h.get("weight_kg") is not None
                                                     for h in history if h.get("side") == side)}
        if tops:
            top = tops[-1]
            row["last"] = {"weight_kg": top["weight_kg"], "reps": top.get("reps"),
                           "sets": top.get("sets"), "duration_s": top.get("duration_s")}
            row["added"] = is_added_weight(name, top.get("type"))
            row["weight_mode"] = top.get("weight_mode") or ("ekstra" if row["added"] else "total")
            row["points"] = [{"date": t["date"], "weight_kg": t["weight_kg"]} for t in tops[-12:]]
            # Endring siste 4 uker: mot siste toppsett som er minst 28 dager eldre enn det nyeste
            cutoff = (date.fromisoformat(top["date"]) - timedelta(days=28)).isoformat()
            older = [t for t in tops if t["date"] <= cutoff]
            if older:
                row["change_4w"] = round(top["weight_kg"] - older[-1]["weight_kg"], 2)
        rows.append(row)
    return sorted(rows, key=lambda r: r["last_date"], reverse=True)
