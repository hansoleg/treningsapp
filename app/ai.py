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
    route_name: Optional[str] = Field(None, max_length=60, description="Navn på prosjektet, bare for prosjektruter "
                                      "brukeren har gitt navn (f.eks. 'Gul 7b').")
    warmup: Optional[bool] = Field(
        None, description="true når øvelsen bare var oppvarming (f.eks. lette lifts før økta). "
                          "Teller ikke i progresjonen.")


class Session(BaseModel):
    date: str = Field(description="ISO-dato YYYY-MM-DD")
    type: SessionType
    title: str = Field(description="Kort beskrivelse av økta. Appen lager selve tittelen i Logg etter et fast mønster "
                                   "(type · innhold) ut fra feltene, så fyll ut feltene nøyaktig.")
    duration_min: Optional[int] = Field(None, description="Varighet i minutter. Anslå grovt hvis den ikke er oppgitt.")
    intensity: Optional[Literal["rolig", "moderat", "hard"]] = Field(
        None, description="Hvor hard økta var totalt, for alle økttyper unntatt klatring (der brukes climb_focus): "
                          "rolig (lett, prat-tempo, vedlikehold), moderat (jevnt anstrengende), hard (nær maks, intervaller)")
    rpe: Optional[int] = Field(None, ge=1, le=10, description=(
        "Opplevd anstrengelse for hele økta, 1–10. Sett alltid: bruk tallet brukeren oppgir, ellers anslå ut "
        "fra teksten (rolig tur ≈ 3, jevnt anstrengende ≈ 5–6, hard økt ≈ 7–8, helt kjørt ≈ 9–10)."))
    notes: Optional[str] = Field(None, description="Det tallene ikke sier (følelse, kropp, forhold). Gjenta aldri "
                                                   "det som har eget felt; utelat hvis det ikke er noe å si.")
    start_time: Optional[str] = Field(
        None, pattern=r"^\d{2}:\d{2}$",
        description="Omtrent når økta startet (HH:MM), bare hvis brukeren sier det: «i morges» ≈ 07:00, «lunsj» ≈ 12:00, "
                    "«etter jobb» ≈ 17:00, «i kveld» ≈ 19:00. Brukes til å telle fingerbelastning i 6-timersvinduer.")
    # Bare for klatreøkter (type="klatring"): grov registrering av hele økta, ikke enkeltruter
    discipline: Optional[Literal["tau", "buldring"]] = None
    climb_focus: Optional[Literal["prosjekt", "utholdenhet", "volum", "kommersiell", "brett"]] = Field(
        None, description="Tau: prosjekt | utholdenhet (pump, 2–3 ruter på rad) | volum (lav intensitet). "
                          "Buldring: kommersiell (vanlige bulder på senteret, farger) | brett (Moon/Kilter/Tension)")
    outdoor: Optional[bool] = Field(None, description="True hvis ute på klippen")
    max_grade: Optional[str] = Field(
        None, description="Hardeste toppet: fransk grad på tau (f.eks. '7b+'), farge på buldring inne "
                          "(fargene på brukerens senter, se sammendraget)")
    # For løping, fjelltur og ski: grovt
    distance_km: Optional[float] = Field(None, description="Hele øktas distanse, hvis kjent")
    elevation_m: Optional[int] = Field(None, description="Høydemeter. Mølle: fart (km/t) × tid (t) × stigning")
    avg_hr: Optional[int] = Field(None, ge=30, le=230, description="Snittpuls (slag/min), f.eks. fra et skjermbilde "
                                                                  "av klokka. Bare når den er kjent.")
    liked: Optional[Literal[1, 2, 3]] = Field(None, description="Likte brukeren økta? 1 nei, 2 ok, 3 ja. Bare når "
                                                                "brukeren sier det tydelig; ikke spør, ikke gjett.")
    sent: Optional[bool] = Field(None, description="Bare prosjektøkter: true hvis prosjektet ble toppet, false hvis ikke")
    exercises: list[Exercise]


class AIError(Exception):
    pass


_clients: dict[str, anthropic.Anthropic] = {}


def client() -> anthropic.Anthropic:
    """API-klienten for innlogget bruker. Hver bruker bruker sin egen nøkkel; eieren kan
    bruke serverens (ANTHROPIC_API_KEY). Klientene lages først når de trengs."""
    from . import db  # her, for å unngå sirkulær import
    user = db.get_user(db.uid()) or {}
    key = user.get("api_key") or (os.environ.get("ANTHROPIC_API_KEY") if user.get("is_admin") else None)
    if not key:
        raise AIError("Mangler API-nøkkel. Legg inn din egen under Profil → Konto.")
    if key not in _clients:
        _clients[key] = anthropic.Anthropic(api_key=key)
    return _clients[key]
