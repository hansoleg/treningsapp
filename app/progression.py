"""Progresjon: hva gjorde du sist, og hva bør du prøve neste gang?

Bevisst enkle regler, så du forstår (og kan endre) dem. Senere kan AI-en
gi rikere forslag, men en forutsigbar baseline er nyttig å ha.
"""

FINGERBOARD_STEP_KG = 1.0
STRENGTH_STEP_KG = 2.5
LIGHT_STEP_KG = 1.0   # for lette øvelser (< 20 kg), der 2.5 kg er et stort hopp


def suggest_next(history: list[dict]) -> dict | None:
    """Tar historikken for én øvelse (eldste først) og foreslår neste økt."""
    if not history:
        return None
    last = history[-1]
    weight = last.get("weight_kg")
    hard = (last.get("rpe") or 0) >= 9

    if weight is None:
        if last.get("reps"):
            return {"text": f"Sist: {last['reps']} reps. Prøv {last['reps'] + 1} reps.", "weight_kg": None}
        return None

    if hard:
        return {"text": f"Sist var tungt (RPE {last['rpe']}). Bli på {fmt_kg(weight)} til det sitter.",
                "weight_kg": weight}

    if last.get("type") == "fingerbrett" or last.get("edge_mm") or last.get("duration_s"):
        step = FINGERBOARD_STEP_KG
    elif abs(weight) < 20:
        step = LIGHT_STEP_KG
    else:
        step = STRENGTH_STEP_KG
    nxt = weight + step
    return {"text": f"Sist: {fmt_kg(weight)}. Prøv {fmt_kg(nxt)} neste gang.", "weight_kg": nxt}


def fmt_kg(w: float) -> str:
    sign = "+" if w > 0 else ""
    return f"{sign}{w:g} kg"
