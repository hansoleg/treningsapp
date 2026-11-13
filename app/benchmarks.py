"""Testbatteriet: noen få standardiserte tester som gjentas hver 6.–8. uke.

Resultatene lagres med dato og kroppsvekt, så vi kan regne ut styrke i % av kroppsvekt og
sammenligne med hva klatrere på ulike grader typisk har. Selve vurderingen (sterk/svak for
graden, hva som begrenser) gjør treneren, med referansene og tolkningsreglene i håndboka.
"""

from datetime import date

from . import db

# kind: added = ekstravekt på kroppsvekt, pulled = kg målt med kraftmåler (Tindeq o.l.), hr = puls
# hands: resultat per hånd (høyre/venstre); result = snittet.
# Én-hånds-testene (half crimp, drag, CF) tas på brukerens faste kant (users.test_edge, f.eks. "MX22"),
# satt under Profil → Senter og utstyr. {kant} i tittel og protokoll fylles inn per bruker.
# Bare max hang 20 mm sammenlignes med grad; de andre følges over tid i kg og % av kroppsvekt.
# (Nøklene mx22_hc/mx22_drag er beholdt av historiske grunner.)
TESTS = {
    "maxhang": {
        "title": "Max hang 20 mm", "kind": "added", "unit": "kg ekstra",
        "protocol": "20 mm list, half crimp, to hender, 7 s. Øk vekta til du så vidt klarer 7 s; "
                    "beste av 2–3 forsøk med 3 min pause. Resultat = ekstravekt (negativ ved trinse).",
    },
    "mx22_hc": {
        "title": "Half crimp {kant}", "kind": "pulled", "unit": "kg", "hands": True,
        "protocol": "Kraftmåler (f.eks. Tindeq) på {kanten}, half crimp, én hånd, maks drag i 5–7 s. "
                    "Beste av 2–3 forsøk per hånd, 3 min pause. Resultat = beste for høyre og venstre.",
    },
    "mx22_drag": {
        "title": "Drag {kant}", "kind": "pulled", "unit": "kg", "hands": True,
        "protocol": "Kraftmåler på {kanten}, drag (samme fingre hver gang, noter 3 eller 4), én hånd, "
                    "maks drag i 5–7 s. Beste av 2–3 forsøk per hånd. Resultat = beste for høyre og venstre.",
    },
    "pullup": {
        "title": "Pull-up 1RM", "kind": "added", "unit": "kg ekstra",
        "protocol": "Stang, skulderbredt overhåndsgrep, fra strake armer til haka over stanga. "
                    "Én repetisjon med mest mulig ekstravekt, 3–4 min pause mellom forsøk.",
    },
    "cf": {
        "title": "Kritisk kraft (CF)", "kind": "pulled", "unit": "kg",
        "protocol": "Kraftmåler (Tindeq o.l.) på {kanten}, half crimp, én hånd, 4 min all-out: 7 s drag / 3 s pause, maks hvert drag. "
                    "CF = snittet av de siste drag (Tindeq regner det ut). Måler utholdenhet i fingrene.",
    },
    "molle": {
        "title": "Mølletest (puls)", "kind": "hr", "unit": "slag/min",
        "protocol": "10 min oppvarming, så 20 min på nøyaktig samme fart og stigning hver gang "
                    "(f.eks. 6 km/t og 12 %). Resultat = snittpuls de siste 10 min. Uthvilt, samme tid på dagen. "
                    "Lavere puls = bedre aerob form.",
    },
}
KEYS = list(TESTS)


def tests(edge: str | None = None) -> dict:
    """Testene med brukerens kant fylt inn. edge=None: generell tekst (verktøybeskrivelsen)."""
    def fill(text: str) -> str:
        return (text.replace("{kant}", edge or "(én hånd)")
                .replace("{kanten}", f"kanten {edge}" if edge else "brukerens faste kant (samme hver gang)"))
    return {k: {**t, "title": fill(t["title"]).replace("crimp (én hånd)", "crimp, én hånd")
                .replace("Drag (én hånd)", "Drag, én hånd"), "protocol": fill(t["protocol"])}
            for k, t in TESTS.items()}


def user_tests() -> dict:
    user = db.get_user(db.uid())
    return tests((user or {}).get("test_edge"))

FONT = {3: "6A", 4: "6B", 5: "6C", 6: "7A", 7: "7A+", 8: "7B", 9: "7C", 10: "7C+",
        11: "8A", 12: "8A+", 13: "8B", 14: "8B+", 15: "8C", 16: "8C+", 17: "9A"}

# Typisk styrke (% av kroppsvekt) per buldregrad, menn. Kilde: Lattice Trainings data slik de er
# tilnærmet av wmgclimbing (2024): to-hånds heng 20 mm 7 s.
# Kvinner ligger lavere i absolutte tall; se håndboka.
REFERENCE = {
    "maxhang": {4: 128, 5: 134, 6: 140, 7: 146, 8: 152, 9: 158, 10: 164, 11: 170},
}


def relative(test: str, result: float, bodyweight: float | None) -> float | None:
    """Resultatet i % av kroppsvekt (ekstravekt regnes med kroppsvekta). None for puls."""
    kind = TESTS[test]["kind"]
    if kind == "hr" or not bodyweight:
        return None
    total = bodyweight + result if kind == "added" else result
    return round(total / bodyweight * 100)


def typical_grade(test: str, rel: float | None) -> str | None:
    """Buldregraden der klatrere typisk har denne styrken, f.eks. 'V7 (7A+)'."""
    table = REFERENCE.get(test)
    if not table or rel is None:
        return None
    grades = sorted(table)
    if rel < table[grades[0]]:
        return f"under V{grades[0]} ({FONT[grades[0]]})"
    if rel > table[grades[-1]] + 3:
        return f"over V{grades[-1]} ({FONT[grades[-1]]})"
    v = min(grades, key=lambda g: abs(table[g] - rel))
    return f"V{v} ({FONT[v]})"


def enrich(r: dict) -> dict:
    """Legger til % av kroppsvekt, forskjell mellom hendene og typisk grad (bare max hang)."""
    rel = relative(r["test"], r["result"], r["bodyweight_kg"])
    hands = [r.get("right_kg"), r.get("left_kg")]
    asym = (round(abs(hands[0] - hands[1]) / max(hands) * 100) if all(hands) else None)
    return {**r, "rel": rel, "asym": asym, "typical": typical_grade(r["test"], rel)}


def overview() -> list[dict]:
    """Alle testene i fast rekkefølge, med resultater (eldste først)."""
    rows = [enrich(r) for r in db.list_tests()]
    return [{"key": k, **t, "results": [r for r in rows if r["test"] == k]} for k, t in user_tests().items()]


def fmt_result(t: dict, r: dict) -> str:
    unit = t["unit"].replace("kg ekstra", "kg")
    value = f"{r['result']:+g} {unit}" if t["kind"] == "added" else f"{r['result']:g} {unit}"
    if r.get("right_kg") and r.get("left_kg"):
        value = (f"snitt {r['result']:g} {unit} (høyre {r['right_kg']:g}, venstre {r['left_kg']:g}, "
                 f"forskjell {r['asym']} %)")
    extra = [f"{r['rel']} % av kroppsvekt" if r["rel"] is not None else None,
             f"kroppsvekt {r['bodyweight_kg']:g} kg" if r["bodyweight_kg"] and t["kind"] != "hr" else None,
             f"typisk for {r['typical']}" if r["typical"] else None]
    line = f"#{r['id']} {r['date']}: {value} (" + ", ".join(e for e in extra if e) + ")"
    return line.replace(" ()", "") + (f" – {r['notes']}" if r.get("notes") else "")


def summary_text(today: date) -> str:
    """Testene som tekst til treneren: siste resultater per test, og når det ble testet sist."""
    tests = overview()
    done = [r for t in tests for r in t["results"]]
    if not done:
        return ("Testbatteri: ingen tester ennå. Foreslå en testdag når det passer (se håndboka, kap. 9).")
    last = max(r["date"] for r in done)
    weeks = (today - date.fromisoformat(last)).days // 7
    edge = (db.get_user(db.uid()) or {}).get("test_edge")
    lines = [f"Testbatteri (sist testet {last}, {weeks} uker siden; anbefalt hver 6.–8. uke). "
             f"Kant for én-hånds-testene: {edge or 'ikke satt (Profil → Senter og utstyr)'}:"]
    for t in tests:
        if not t["results"]:
            lines.append(f"- {t['title']}: ikke testet")
            continue
        lines.append(f"- {t['title']}: " + "; ".join(fmt_result(t, r) for r in t["results"][-3:]))
    hc = next((t["results"][-1] for t in tests if t["key"] == "mx22_hc" and t["results"]), None)
    drag = next((t["results"][-1] for t in tests if t["key"] == "mx22_drag" and t["results"]), None)
    if hc and drag:
        lines.append(f"- Drag / half crimp (samme kant): {round(drag['result'] / hc['result'] * 100)} %")
    cf = next((t["results"][-1] for t in tests if t["key"] == "cf" and t["results"]), None)
    # Utholdenhet mot maks: CF som andel av maks half crimp, begge på samme kant
    if hc and cf:
        lines.append(f"- CF / maks half crimp (samme kant): {round(cf['result'] / hc['result'] * 100)} % "
                     f"(half crimp {hc['date']}, CF {cf['date']})")
    return "\n".join(lines)
