"""«Hva har funket»: treningen uke for uke ved siden av ukessjekken, hva brukeren likte, testene og framgangen.

Appen regner bare ut tallene; treneren tolker dem (verktøyet get_training_review). Foreslås i ukessjekken
når det er nok nye svar siden forrige gjennomgang.
"""

import json
from collections import Counter, defaultdict
from datetime import date, timedelta

from . import benchmarks, db, highlights

LIKED = {1: "nei", 2: "ok", 3: "ja"}
MIN_CHECKINS = 8  # ukessjekker siden sist før en ny gjennomgang foreslås


def _kind(s: dict) -> str:
    if s["type"] == "klatring":
        return " ".join(x for x in (s.get("discipline") or "klatring", s.get("climb_focus"), "ute" if s.get("outdoor") else None) if x)
    if s["type"] in ("løping", "fjelltur", "ski") and s.get("intensity"):
        return f"{s['type']} {s['intensity']}"
    return "no hangs" if s["type"] == "vedlikehold" else s["type"]


def _checkin_text(a: dict) -> str:
    parts = [f"uka {a['overall']}/5" if a.get("overall") else None,
             f"fingre/ledd {a['body']}" if a.get("body") else None,
             "vondt i " + ", ".join(a["sore"]) if a.get("sore") else None,
             f"søvn {a['sleep']}" if a.get("sleep") else None,
             f"overskudd {a['energy']}" if a.get("energy") else None,
             f"«{a['comment']}»" if a.get("comment") else None]
    return "; ".join(p for p in parts if p)


def due(today: date) -> bool:
    since = (db.get_user(db.uid()) or {}).get("review_date") or ""
    return sum(1 for week, _ in db.checkin_answers() if week > since) >= MIN_CHECKINS


def text(today: date, weeks: int = 12) -> str:
    first = today - timedelta(days=today.weekday()) - timedelta(weeks=weeks - 1)
    sessions = db.sessions_between(first.isoformat(), today.isoformat())
    if not sessions:
        return "Ingen økter i perioden."
    answers = {week: json.loads(raw) for week, raw in db.checkin_answers()}
    sick = db.sick_days(first.isoformat(), today.isoformat())
    out = [f"Uke for uke fra {first} (type: antall, minutter):"]
    for i in range(weeks):
        start = first + timedelta(weeks=i)
        end = (start + timedelta(days=6)).isoformat()
        rows = [s for s in sessions if start.isoformat() <= s["date"] <= end]
        kinds: dict[str, list[int]] = defaultdict(list)
        for s in rows:
            kinds[_kind(s)].append(s.get("duration_min") or 0)
        line = f"- {start}: " + (", ".join(f"{k} {len(m)} ({sum(m)} min)" for k, m in sorted(kinds.items())) or "ingen økter")
        rpes = [s["rpe"] for s in rows if s.get("rpe")]
        if rpes:
            line += f" | snitt-RPE {sum(rpes) / len(rpes):.1f}"
        n_sick = sum(1 for d in sick if start.isoformat() <= d <= end)
        if n_sick:
            line += f" | syk {n_sick} dager"
        if start.isoformat() in answers:
            line += " | ukessjekk: " + _checkin_text(answers[start.isoformat()])
        out.append(line)

    liked: dict[str, Counter] = defaultdict(Counter)
    for s in sessions:
        if s.get("liked"):
            liked[_kind(s)][LIKED[s["liked"]]] += 1
    out.append("\nLikte økta (brukerens egne svar): "
               + ("; ".join(f"{k}: " + ", ".join(f"{v} {n}" for v, n in c.items()) for k, c in sorted(liked.items()))
                  or "ingen svar ennå"))
    sent = [f"{s['date']} {s['title']}" for s in sessions if highlights.project_sent(s)]
    out.append("Prosjekter toppet: " + (", ".join(sent) or "ingen"))
    tops: dict[tuple, dict[str, float]] = defaultdict(dict)
    for r in db.strength_rows():
        if r["date"] >= first.isoformat():
            day = tops[(r["name"], r["side"], r["weight_mode"])]
            day[r["date"]] = max(r["weight_kg"], day.get(r["date"], r["weight_kg"]))
    lifts = []
    for (name, side, _), days in tops.items():
        if len(days) > 1:
            a, b = min(days), max(days)
            lifts.append(f"{name}{f' ({side})' if side else ''} {days[a]:g} → {days[b]:g} kg ({a} → {b})")
    out.append("Styrke, tyngste sett første og siste gang: " + ("; ".join(lifts) or "for lite data"))
    out.append(benchmarks.summary_text(today))
    out.append(f"Ukessjekker med svar i perioden: {sum(1 for w in answers if w >= first.isoformat())} av {weeks}.")
    return "\n".join(out)
