"""Faste titler på økter i Logg: «Type: innhold», laget av øktas felt (ikke fritekst), så loggen blir lik
uansett om økta er logget i chatten, i øktloggeren eller i møllen.

  Tau: volum 6a               Tau: utholdenhet 6b+ → 6b      Tau: prosjekt 7b
  Tau ute: Damtjern, Baker for smed                         Buldring: brett 7a     Buldring: kommersiell rød
  Styrke: bein                Styrke: fullkropp             Fingerbrett: Half crimp MX22, Lifts
  Løping: rolig 8 km          Mølle: moderat 6,5 km         Fjelltur: 12 km, 900 hm
  No hangs                    Mobilitet: bein               Annet: padel

Prosjekt: graden på prosjektet (hardeste rute utenom oppvarmingen, toppet eller ikke). Utholdenhet: beste hele
runde – rutene toppet på rad fra starten av runden, f.eks. «6b+ → 6b», eller «6c+» når neste i runden ikke
ble toppet. Når feltene ikke sier noe om innholdet (annet, mobilitet …), brukes den opprinnelige beskrivelsen
(title_orig, eller title når økta lagres).
"""

import re

LABELS = {"løping": "Løping", "fjelltur": "Fjelltur", "ski": "Ski", "styrke": "Styrke", "fingerbrett": "Fingerbrett",
          "mobilitet": "Mobilitet", "vedlikehold": "No hangs", "klatring": "Klatring", "annet": "Annet"}
CLIMB_FOCUS = {"prosjekt", "utholdenhet", "volum", "kommersiell", "brett"}
# Beskrivelser som ikke sier mer enn typen selv
GENERIC = {"økt", "styrkeøkt", "styrke", "fingerbrett", "no hangs", "mobilitet", "tøying", "løping",
           "klatring", "annet", "trening"}

# Styrke: bein, overkropp eller fullkropp ut fra øvelsene (core og ukjente teller ikke)
LEGS = re.compile(r"knebøy|squat|markløft|deadlift|utfall|lunge|beinpress|leg|hip thrust|step.?up|bulgar|pistol|"
                  r"rumensk|goblet|legg|hamstring|nordic|box jump|kettlebell swing|sving", re.IGNORECASE)
UPPER = re.compile(r"benk|press|pull.?up|chin|roing|row|dips|skulder|biceps|triceps|push|armhev|lat|face pull|"
                   r"curl|flies|militær|antagonist|pushup", re.IGNORECASE)


def _km(v) -> str:
    return (f"{v:.1f}".rstrip("0").rstrip(".")).replace(".", ",") + " km"


def _lower_first(text: str) -> str:
    """«Padel» → «padel», men «MX22» og «Damtjern, …» med stor bokstav nr. 2 beholdes."""
    return text[:1].lower() + text[1:] if len(text) > 1 and text[1].islower() else text


def _is_standard(text: str) -> bool:
    """En tittel som allerede er fast (gammelt «a · b» eller nytt «Type: …»)."""
    head = text.split(":", 1)[0].strip()
    return " · " in text or (":" in text and (head in LABELS.values() or head in ("Tau", "Tau ute", "Buldring",
                                                                                  "Buldring ute", "Mølle")))


def _description(s: dict) -> str | None:
    """Den opprinnelige beskrivelsen, hvis den sier noe mer enn typen (og ikke selv er en fast tittel)."""
    text = (s.get("title_orig") or s.get("title") or "").strip()
    if not text or _is_standard(text):
        return None
    label = LABELS.get(s.get("type") or "", "")
    low = text.lower()
    if low in GENERIC or low == label.lower() or (label and low.replace(label.lower(), "").strip() in ("", "økt")):
        return None
    if label and low.endswith(label.lower()):  # «Beinmobilitet» → «Bein»
        text = text[: -len(label)].strip(" -")
    return _lower_first(text)


def _place(s: dict) -> str | None:
    """Stedet/ruta for uteklatring, fra beskrivelsen etter kolon («Tau ute: Damtjern, Baker for smed»)."""
    text = s.get("title_orig") or s.get("title") or ""
    if " · " in text or ":" not in text:
        return None
    place = re.sub(r"\s*(prosjektering|prosjekt)\s*$", "", text.split(":", 1)[1].strip(), flags=re.IGNORECASE)
    return place or None


def grade_rank(g: str | None) -> int:
    """Fransk grad som tall (6a < 6a+ < 6b …); -1 hvis ukjent."""
    m = re.fullmatch(r"([3-9])([abc])(\+?)", (g or "").strip().lower())
    return (int(m.group(1)) * 6 + "abc".index(m.group(2)) * 2 + (1 if m.group(3) else 0)) if m else -1


def _routes(exercises: list[dict]) -> list[list[dict]]:
    """Rutene fra klatreloggeren (uten oppvarming) delt i runder (ruter på rad)."""
    groups = []
    for e in exercises:
        if e.get("name") not in ("Rute", "Problem") or not e.get("grade") or e.get("warmup"):
            continue
        notes = e.get("notes") or ""
        r = {"grade": e["grade"], "topped": "ikke toppet" not in notes}
        if "på rad" in notes and groups:
            groups[-1].append(r)
        else:
            groups.append([r])
    return groups


def best_round(groups: list[list[dict]]) -> list[str]:
    """Beste hele runde: det som ble toppet på rad fra starten av hver runde; hardeste rute avgjør, så lengden."""
    best = []
    for g in groups:
        done = []
        for r in g:
            if not r["topped"]:
                break
            done.append(r["grade"])
        if done and (not best or (max(map(grade_rank, done)), len(done)) > (max(map(grade_rank, best)), len(best))):
            best = done
    return best


def _climb_grade(s: dict, exercises: list[dict]) -> str | None:
    focus, groups = s.get("climb_focus"), _routes(exercises)
    if s.get("discipline") != "buldring" and groups:
        if focus == "utholdenhet":
            return " → ".join(best_round(groups)) or None
        if focus == "prosjekt":
            return max((r["grade"] for g in groups for r in g), key=grade_rank)
    return s.get("max_grade")


def _strength(exercises: list[dict]) -> str | None:
    names = [e["name"] for e in exercises if not e.get("warmup") and e.get("name")]
    # Hver øvelse telles én gang: beinøvelse først (så «beinpress» ikke også blir overkropp)
    legs = any(LEGS.search(n) for n in names)
    upper = any(UPPER.search(n) and not LEGS.search(n) for n in names)
    return "fullkropp" if legs and upper else "bein" if legs else "overkropp" if upper else None


def standard_title(s: dict, exercises: list[dict] | None = None) -> str:
    t = s.get("type") or ""
    exercises = exercises if exercises is not None else s.get("exercises") or []
    label = LABELS.get(t, t.capitalize() or "Økt")
    head, body = label, []
    if t == "klatring":
        head = {"tau": "Tau", "buldring": "Buldring"}.get(s.get("discipline") or "", "Klatring")
        focus = s.get("climb_focus") if s.get("climb_focus") in CLIMB_FOCUS else None
        if s.get("outdoor"):
            head += " ute"
            body = [_place(s) or focus]
        else:
            body = [focus, _climb_grade(s, exercises)]
    elif t == "styrke":
        names = list(dict.fromkeys(e["name"] for e in exercises if not e.get("warmup") and e.get("name")))
        body = [_strength(exercises) or (", ".join(names[:3]) if names else None) or _description(s)]
    elif t == "fingerbrett":
        names = list(dict.fromkeys(e["name"] for e in exercises if not e.get("warmup") and e.get("name")))
        body = [(", ".join(names[:3]) + (f" +{len(names) - 3}" if len(names) > 3 else "")) or _description(s)]
    elif t == "løping":
        mill = (s.get("notes") or "").startswith("Mølle.") or "mølle" in (s.get("title_orig") or s.get("title") or "").lower()
        head = "Mølle" if mill else "Løping"
        body = [s.get("intensity"), _km(s["distance_km"]) if s.get("distance_km") else None]
    elif t in ("fjelltur", "ski"):
        body = [", ".join(p for p in (_km(s["distance_km"]) if s.get("distance_km") else None,
                                      f"{s['elevation_m']} hm" if s.get("elevation_m") else None) if p)]
    elif t != "vedlikehold":  # mobilitet, annet …: typen, og beskrivelsen når den sier noe mer
        body = [_description(s)]
    text = " ".join(p for p in body if p)
    return (f"{head}: {text}" if text else head)[:80]
