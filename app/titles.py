"""Faste titler på økter i Logg: «type · innhold», laget av øktas felt (ikke fritekst), så loggen blir lik
uansett om økta er logget i chatten, i øktloggeren eller i møllen.

  Tau · prosjekt · 7b        Buldring · hard        Tau ute · volum
  Fingerbrett · Half crimp MX22, Lifts
  Styrke · Knebøy, Benkpress
  Løping · rolig · 8 km      Mølle · moderat · 6,5 km
  Fjelltur · 12 km · 900 hm  No hangs                Mobilitet
"""

LABELS = {"løping": "Løping", "fjelltur": "Fjelltur", "ski": "Ski", "styrke": "Styrke", "fingerbrett": "Fingerbrett",
          "mobilitet": "Mobilitet", "vedlikehold": "No hangs", "klatring": "Klatring"}
CLIMB_FOCUS = {"prosjekt": "prosjekt", "utholdenhet": "utholdenhet", "volum": "volum", "hard": "hard", "brett": "brett"}


def _km(v) -> str:
    return (f"{v:.1f}".rstrip("0").rstrip(".")).replace(".", ",") + " km"


def standard_title(s: dict, exercises: list[dict] | None = None) -> str:
    t = s.get("type") or ""
    exercises = exercises if exercises is not None else s.get("exercises") or []
    if t == "klatring":
        base = {"tau": "Tau", "buldring": "Buldring"}.get(s.get("discipline") or "", "Klatring")
        if s.get("outdoor"):
            base += " ute"
        parts = [base, CLIMB_FOCUS.get(s.get("climb_focus") or ""), s.get("max_grade")]
    elif t in ("styrke", "fingerbrett"):
        names = []
        for e in exercises:
            if not e.get("warmup") and e.get("name") and e["name"] not in names:
                names.append(e["name"])
        shown = ", ".join(names[:3]) + (f" +{len(names) - 3}" if len(names) > 3 else "")
        parts = [LABELS[t], shown]
    elif t == "løping":
        mill = (s.get("notes") or "").startswith("Mølle.") or "mølle" in (s.get("title") or "").lower()
        parts = ["Mølle" if mill else "Løping", s.get("intensity"),
                 _km(s["distance_km"]) if s.get("distance_km") else None]
    elif t in ("fjelltur", "ski"):
        parts = [LABELS[t], _km(s["distance_km"]) if s.get("distance_km") else None,
                 f"{s['elevation_m']} hm" if s.get("elevation_m") else None]
    else:
        parts = [LABELS.get(t, t.capitalize() or "Økt")]
    return " · ".join(p for p in parts if p)[:80]
