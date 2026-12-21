"""Små tegn i loggen: ✓ når prosjektet ble toppet, ★ når du løftet tyngre enn før på en styrkeøvelse."""

from . import titles


def project_sent(s: dict) -> bool:
    """Prosjektet ble toppet: satt på økta, ellers ut fra rutene (den hardeste du gikk for, utenom oppvarming)."""
    if s.get("type") != "klatring" or s.get("climb_focus") != "prosjekt":
        return False
    if s.get("sent") is not None:
        return bool(s["sent"])
    tries = [e for e in s.get("exercises", []) if e.get("grade") and not e.get("warmup")]
    if not tries:
        return False
    hardest = max(titles.grade_rank(e["grade"]) for e in tries)
    return any(titles.grade_rank(e["grade"]) == hardest and (e.get("notes") or "").startswith("toppet") for e in tries)


def records(rows: list[dict]) -> dict[int, list[str]]:
    """Økt-id -> øvelser med ny rekord i vekt. rows: styrkesett med vekt, eldste økt først.
    Første gang du gjør en øvelse er ikke en rekord."""
    best: dict[tuple, float] = {}
    by_session: dict[int, dict[tuple, float]] = {}
    for r in rows:
        key = (r["name"], r["side"], r["weight_mode"])
        tops = by_session.setdefault(r["session_id"], {})
        tops[key] = max(r["weight_kg"], tops.get(key, r["weight_kg"]))
    result: dict[int, list[str]] = {}
    for sid, tops in by_session.items():
        for key, kg in tops.items():
            if key in best and kg > best[key] and key[0] not in result.get(sid, []):
                result.setdefault(sid, []).append(key[0])
            best[key] = max(kg, best.get(key, kg))
    return result


def decorate(sessions: list[dict], strength_rows: list[dict]) -> list[dict]:
    prs = records(strength_rows)
    for s in sessions:
        s["sent"] = project_sent(s)
        s["records"] = prs.get(s["id"], [])
    return sessions
