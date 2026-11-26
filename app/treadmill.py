"""Mølleøkt: Claude lager et opplegg (deler med fart og stigning) ut fra det brukeren vil, tiden og hardheten,
basert på mølletesten, de siste løpeøktene og utøverprofilen. Appen kjører opplegget med en klokke.

Ett enkelt kall med strukturert svar (JSON etter et skjema). Svaret sjekkes og ryddes: delene sorteres,
henger sammen fra 0 til total tid, og fart/stigning holdes innenfor fornuftige grenser.
"""

import json
from datetime import date, timedelta

from . import ai, benchmarks, db, profile

SYSTEM = """Du lager én mølleøkt for en klatrer som også løper (på norsk). Svar bare med JSON etter skjemaet.

Regler:
- Delene dekker hele økta uten hull: første starter på 0, hver neste starter der forrige sluttet, siste slutter \
på total tid. Hele minutter (eller halve ved korte intervaller). Hver del minst 0,5 min. Maks ca. 30 deler.
- Start med oppvarming (5–10 min rolig, gjerne gradvis opp) og avslutt med 3–5 min nedjogg/gange, med mindre \
økta er veldig kort eller brukeren ber om noe annet.
- Fart i km/t (én desimal, 3–20) og stigning i % (heltall eller halve, 0–15). Bruk ca. 1 % stigning som \
«flatt» på mølle. Motbakke/gåing i bratt stigning er fint for fjellform.
- Treff hardheten brukeren ber om (1–10): 1–3 rolig prat-tempo, 4–6 jevnt anstrengende, 7–8 hardt \
(terskel/intervaller), 9–10 nær maks. Hardheten er for hele økta.
- Bruk fart og stigning fra brukerens tidligere mølle- og løpeøkter og mølletesten når de finnes. Mangler data, \
velg forsiktig og si det i summary.
- label: kort, f.eks. «Oppvarming», «Drag 3/5», «Pause (gå)», «Motbakke», «Nedjogg».
- summary: 1–2 korte setninger om økta (hva og hvorfor)."""

SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "segments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "start_min": {"type": "number"},
                    "end_min": {"type": "number"},
                    "speed_kmh": {"type": "number"},
                    "incline_pct": {"type": "number"},
                    "label": {"type": "string"},
                },
                "required": ["start_min", "end_min", "speed_kmh", "incline_pct", "label"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["summary", "segments"],
    "additionalProperties": False,
}


def _context(today: date) -> str:
    runs = db.sessions_between((today - timedelta(days=90)).isoformat(), today.isoformat(), "løping")[-12:]
    lines = []
    for s in runs:
        parts = [s["date"], s["title"], f"{s['duration_min']} min" if s["duration_min"] else "",
                 f"{s['distance_km']} km" if s["distance_km"] else "", f"{s['elevation_m']} hm" if s["elevation_m"] else "",
                 f"RPE {s['rpe']}" if s["rpe"] else "", s["intensity"] or ""]
        line = " · ".join(p for p in parts if p)
        if s["notes"]:
            line += f" – {s['notes'][:300]}"
        lines.append(line)
    return ("Utøverprofil:\n" + profile.snapshot_text()
            + "\n\n" + benchmarks.summary_text(today)
            + "\n\nLøpeøkter siste 90 dager (eldste først):\n" + ("\n".join(lines) or "(ingen)"))


def _clean(data: dict, minutes: int) -> dict:
    segs = sorted((s for s in data.get("segments", []) if s.get("end_min", 0) > s.get("start_min", 0)),
                  key=lambda s: s["start_min"])
    if not segs:
        raise ai.AIError("Fikk ikke laget et opplegg. Prøv igjen.")
    out, t = [], 0.0
    for s in segs:
        end = min(float(s["end_min"]), minutes)
        if end <= t:
            continue
        out.append({"start_min": round(t, 2), "end_min": round(end, 2),
                    "speed_kmh": round(min(20.0, max(2.0, float(s["speed_kmh"]))), 1),
                    "incline_pct": round(min(15.0, max(0.0, float(s["incline_pct"]))) * 2) / 2,
                    "label": str(s["label"])[:40]})
        t = end
    if t < minutes:  # mangler slutten: forleng siste del
        out[-1]["end_min"] = float(minutes)
    return {"summary": str(data.get("summary", ""))[:400], "segments": out}


def plan(description: str, minutes: int, effort: int, today: date) -> dict:
    request = (f"Ønsket økt: {description.strip() or '(ikke beskrevet – velg en fornuftig økt)'}\n"
               f"Total tid: {minutes} min\nHardhet (mål for hele økta): {effort} av 10\n\n" + _context(today))
    response = ai.client().beta.messages.create(
        model=ai.MODEL,
        max_tokens=8000,
        system=SYSTEM,
        messages=[{"role": "user", "content": request}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if response.stop_reason == "refusal":
        raise ai.AIError("Klarte ikke å lage økta. Prøv å beskrive den litt annerledes.")
    text = next((b.text for b in response.content if b.type == "text"), "")
    try:
        data = json.loads(text)
    except ValueError:
        raise ai.AIError("Fikk et uleselig svar. Prøv igjen.")
    return _clean(data, minutes)
