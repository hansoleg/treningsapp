"""Utøverprofilen: trenerens samlede bilde av brukeren som klatrer.

Faste seksjoner, som hver er kort fritekst (punktvis). Treneren holder dem oppdatert
(verktøyet update_profile), og brukeren kan se og redigere dem i appen. Erstatter den
gamle løse lista "Dette husker treneren".
"""

from . import db

# (nøkkel, tittel, hva som hører hjemme her – brukes som hint til både treneren og appen)
SECTIONS = [
    ("grunnfakta", "Grunnfakta",
     "Alder, vekt, høyde, år med klatring, år med systematisk trening, bakgrunn fra andre idretter."),
    ("niva", "Nivå",
     "Pers og typisk nivå: rødpunkt, onsight, buldring – inne og ute, per stil (crimp, overheng, sprekk, "
     "plate, slopers). Med dato for pers. Aktive prosjekter: grad, antall økter, hvor langt. "
     "(Uteruter logges i 8a.nu, ruter inne i klatreloggeren; dette er trenerens oversikt.)"),
    ("tester", "Tester og målinger",
     "Datert, det som ikke er i testbatteriet (som lagres for seg): makspuls, puls ved rolig/moderat, "
     "andre målinger. Kort oppsummering av siste testrunde."),
    ("styrker_svakheter", "Styrker og svakheter",
     "Hva brukeren er god på, hva som begrenser, hva som unngås. Teknikk, fysikk og mentalt (fall, prøve hardt)."),
    ("skader", "Skader",
     "Aktive og tidligere skader, hva som trigger dem, hva som hjelper, avtaler med fysio."),
    ("rammer", "Rammer",
     "Timer og økter per uke, faste dager/avtaler, utstyr hjemme, klatresenter, jobb/sesong, reise."),
    ("preferanser", "Preferanser",
     "Hva brukeren liker og ikke liker, hva som motiverer, hvordan brukeren vil bli coachet."),
    ("notater", "Notater til treneren",
     "Annet treneren bør vite som ikke passer over (f.eks. forbehold om data, særlige hensyn)."),
]
KEYS = [k for k, _, _ in SECTIONS]


def get() -> list[dict]:
    """Alle seksjoner i fast rekkefølge, med innhold (tomt hvis ikke fylt ut)."""
    stored = {r["key"]: r for r in db.profile_rows()}
    return [{"key": k, "title": t, "hint": h,
             "content": (stored.get(k) or {}).get("content") or "",
             "updated_at": (stored.get(k) or {}).get("updated_at")}
            for k, t, h in SECTIONS]


def snapshot_text() -> str:
    """Profilen slik treneren ser den i starten av en samtale."""
    lines, empty = [], []
    for s in get():
        if s["content"].strip():
            lines.append(f"## {s['title']} [{s['key']}]\n{s['content'].strip()}")
        else:
            empty.append(s["title"])
    text = "\n\n".join(lines) or "(tom – ingen seksjoner fylt ut ennå)"
    if empty:
        text += "\n\nIkke fylt ut ennå: " + ", ".join(empty)
    return text
