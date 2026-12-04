"""Faste titler på økter i Logg: «type · innhold», laget av øktas felt (ikke fritekst), så loggen blir lik
uansett om økta er logget i chatten, i øktloggeren eller i møllen.

  Tau · volum · 6a            Buldring · brett · 7a       Tau · prosjekt (uten grad, se under)
  Tau ute · prosjekt · Damtjern, Baker for smed
  Fingerbrett · Half crimp MX22, Lifts
  Styrke · Knebøy, Benkpress
  Løping · rolig · 8 km       Mølle · moderat · 6,5 km
  Fjelltur · 12 km · 900 hm   No hangs      Annet · Padel

Prosjektøkter får ikke grad i tittelen: hardeste toppede rute er der som regel oppvarmingen. Prosjektene
følges i utøverprofilen (nivå). Når feltene ikke sier noe om innholdet (annet, mobilitet, styrke uten
øvelser …), brukes den opprinnelige beskrivelsen (title_orig, eller title når økta lagres).
"""

import re

LABELS = {"løping": "Løping", "fjelltur": "Fjelltur", "ski": "Ski", "styrke": "Styrke", "fingerbrett": "Fingerbrett",
          "mobilitet": "Mobilitet", "vedlikehold": "No hangs", "klatring": "Klatring", "annet": "Annet"}
CLIMB_FOCUS = {"prosjekt": "prosjekt", "utholdenhet": "utholdenhet", "volum": "volum", "hard": "hard", "brett": "brett"}
# Beskrivelser som ikke sier mer enn typen selv
GENERIC = {"økt", "styrkeøkt", "styrke", "fingerbrett", "no hangs", "mobilitet", "tøying", "løping",
           "klatring", "annet", "trening"}


def _km(v) -> str:
    return (f"{v:.1f}".rstrip("0").rstrip(".")).replace(".", ",") + " km"


def _description(s: dict) -> str | None:
    """Den opprinnelige beskrivelsen, hvis den sier noe mer enn typen (og ikke selv er en fast tittel)."""
    text = (s.get("title_orig") or s.get("title") or "").strip()
    if not text or " · " in text:
        return None
    label = LABELS.get(s.get("type") or "", "")
    low = text.lower()
    if low in GENERIC or low == label.lower() or (label and low.replace(label.lower(), "").strip() in ("", "økt")):
        return None
    if label and low.endswith(label.lower()):  # «Beinmobilitet» → «Bein»
        text = text[: -len(label)].strip(" -")
        text = text[:1].upper() + text[1:]
    return text


def _place(s: dict) -> str | None:
    """Stedet/ruta for uteklatring, fra beskrivelsen etter kolon («Tau ute: Damtjern, Baker for smed»)."""
    text = s.get("title_orig") or s.get("title") or ""
    if " · " in text or ":" not in text:
        return None
    place = re.sub(r"\s*(prosjektering|prosjekt)\s*$", "", text.split(":", 1)[1].strip(), flags=re.IGNORECASE)
    return place or None


def standard_title(s: dict, exercises: list[dict] | None = None) -> str:
    t = s.get("type") or ""
    exercises = exercises if exercises is not None else s.get("exercises") or []
    label = LABELS.get(t, t.capitalize() or "Økt")
    if t == "klatring":
        base = {"tau": "Tau", "buldring": "Buldring"}.get(s.get("discipline") or "", "Klatring")
        focus = s.get("climb_focus") or ""
        if s.get("outdoor"):
            parts = [base + " ute", CLIMB_FOCUS.get(focus), _place(s)]
        else:
            parts = [base, CLIMB_FOCUS.get(focus), None if focus == "prosjekt" else s.get("max_grade")]
    elif t in ("styrke", "fingerbrett"):
        names = []
        for e in exercises:
            if not e.get("warmup") and e.get("name") and e["name"] not in names:
                names.append(e["name"])
        shown = ", ".join(names[:3]) + (f" +{len(names) - 3}" if len(names) > 3 else "")
        parts = [label, shown or _description(s)]
    elif t == "løping":
        mill = (s.get("notes") or "").startswith("Mølle.") or "mølle" in (s.get("title_orig") or s.get("title") or "").lower()
        parts = ["Mølle" if mill else "Løping", s.get("intensity"),
                 _km(s["distance_km"]) if s.get("distance_km") else None]
    elif t in ("fjelltur", "ski"):
        parts = [label, _km(s["distance_km"]) if s.get("distance_km") else None,
                 f"{s['elevation_m']} hm" if s.get("elevation_m") else None]
    elif t == "vedlikehold":
        parts = [label]
    else:  # mobilitet, annet …: typen, og beskrivelsen når den sier noe mer
        parts = [label, _description(s)]
    return " · ".join(p for p in parts if p)[:80]
