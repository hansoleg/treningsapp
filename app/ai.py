"""Felles AI-oppsett: modellvalg, API-klient og datamodellene for økter.

Pydantic-modellene under beskriver hvordan en økt ser ut. De brukes både
til å validere data i API-et og til å lage skjemaet AI-en må følge når
den logger en økt.
"""

import os
from typing import Literal, Optional

import anthropic
from pydantic import BaseModel, Field

MODEL = "claude-sonnet-5-5"

SessionType = Literal[
    "klatring", "fingerbrett", "styrke", "løping", "fjelltur", "ski", "mobilitet", "vedlikehold", "annet"
]


class Exercise(BaseModel):
    name: str = Field(description="Kort, konsistent øvelsesnavn, f.eks. 'Hang 20mm half crimp', 'Markløft', 'Pull-ups'")
    sets: Optional[int] = None
    reps: Optional[int] = None
    weight_kg: Optional[float] = Field(None, description="Vekt i kg. Negativ ved avlastning (trinse).")
    weight_mode: Optional[Literal["ekstra", "total", "trukket"]] = Field(
        None, description="ekstra = ekstravekt på kroppsvekt (hang, pull-ups), total = vekt på stang/manual "
                          "(benkpress), trukket = kg trukket på måleverktøy (Lattice, Tindeq)")
    duration_s: Optional[int] = Field(None, description="Varighet per sett i sekunder, f.eks. hengetid")
    side: Optional[Literal["høyre", "venstre"]] = Field(
        None, description="Hånd, for øvelser per hånd (lifts). Samme øvelsesnavn for begge hender.")
    edge_mm: Optional[int] = None
    grip: Optional[str] = None
    distance_km: Optional[float] = None
    grade: Optional[str] = Field(None, description="Klatregrad, f.eks. '7a' eller '6+'")
    notes: Optional[str] = None


class Session(BaseModel):
    date: str = Field(description="ISO-dato YYYY-MM-DD")
    type: SessionType
    title: str = Field(description="Kort tittel som beskriver selve økta, f.eks. 'Fingerbrett + pull', "
                                   "'Tøying', 'Tau: 7a-prosjekt'. Ikke kontekst som 'etter løping'.")
    duration_min: Optional[int] = Field(None, description="Varighet i minutter. Anslå grovt hvis den ikke er oppgitt.")
    intensity: Optional[Literal["rolig", "moderat", "hard"]] = Field(
        None, description="Hvor hard økta var totalt, for alle økttyper unntatt klatring (der brukes climb_focus): "
                          "rolig (lett, prat-tempo, vedlikehold), moderat (jevnt anstrengende), hard (nær maks, intervaller)")
    rpe: Optional[int] = Field(None, ge=1, le=10, description=(
        "Opplevd anstrengelse for hele økta, 1–10. Sett alltid: bruk tallet brukeren oppgir, ellers anslå ut "
        "fra teksten (rolig tur ≈ 3, jevnt anstrengende ≈ 5–6, hard økt ≈ 7–8, helt kjørt ≈ 9–10)."))
    notes: Optional[str] = None
    # Bare for klatreøkter (type="klatring"): grov registrering av hele økta, ikke enkeltruter
    discipline: Optional[Literal["tau", "buldring"]] = None
    climb_focus: Optional[Literal["prosjekt", "utholdenhet", "volum", "hard", "brett"]] = Field(
        None, description="Tau: prosjekt | utholdenhet (pump, 2–3 ruter på rad) | volum (lav intensitet). "
                          "Buldring: hard (hard buldring) | brett (Moon/Kilter/Tension) | volum (teknikk)")
    outdoor: Optional[bool] = Field(None, description="True hvis ute på klippen")
    max_grade: Optional[str] = Field(
        None, description="Hardeste toppet: fransk grad på tau (f.eks. '7b+'), farge på buldring inne "
                          "(hvit, grønn, blå, gul, rød, svart)")
    # For løping, fjelltur og ski: grovt
    distance_km: Optional[float] = Field(None, description="Hele øktas distanse, hvis kjent")
    elevation_m: Optional[int] = Field(None, description="Høydemeter. Mølle: fart (km/t) × tid (t) × stigning")
    exercises: list[Exercise]


class AIError(Exception):
    pass


_client: anthropic.Anthropic | None = None


def client() -> anthropic.Anthropic:
    # Opprettes først når den trengs, så appen kan starte uten API-nøkkel.
    global _client
    if _client is None:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise AIError("Mangler API-nøkkel. Kopier .env.example til .env og legg inn nøkkelen.")
        _client = anthropic.Anthropic()  # leser ANTHROPIC_API_KEY fra miljøet
    return _client
