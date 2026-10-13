"""Chatten: en samtale med AI-treneren, som har verktøy for å lese og skrive treningsdata.

Slik virker en tur i samtalen ("agent-løkka"):
1. Vi sender hele samtalen + verktøylisten til Claude.
2. Svarer Claude med et verktøykall (stop_reason == "tool_use"), kjører vi
   verktøyet her i Python og sender resultatet tilbake.
3. Dette gjentas til Claude svarer med vanlig tekst.

Minnet er databasen: AI-en slår opp økter og historikk med verktøy i stedet
for at vi stapper all historikk inn i hver forespørsel. I tillegg får den et
kort sammendrag (lagrede fakta + siste to uker) i starten av hver samtale.
"""

import json
import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Optional
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, ValidationError

from . import ai, db, progression

log = logging.getLogger("uvicorn.error")

MAX_STEPS = 10                          # maks antall API-kall per melding fra deg
NEW_CONVERSATION_AFTER = timedelta(hours=6)  # ny samtale etter så lang pause
CONTEXT_DAYS = 14                       # hvor mange dager med økter som tas med i sammendraget
TZ = ZoneInfo("Europe/Oslo")            # serveren går på UTC; "i dag" skal være norsk tid

SYSTEM_PROMPT = """Du er treningsassistenten og loggføreren i en personlig treningsapp. \
Brukeren er klatrer og trener også fingerstyrke, styrke, løping og fjellturer. \
Brukeren skriver som regel fra mobilen, ofte midt i en økt, så svar på norsk og kort: \
noen få setninger eller en kort liste. Gå bare i detalj når brukeren ber om en plan eller forklaring, \
og still maks ett oppfølgingsspørsmål om gangen.

Logging:
- Når brukeren beskriver en gjennomført økt, logg den med log_sessions med en gang. \
Spør bare først hvis noe vesentlig mangler (f.eks. vekt på en løftøvelse).
- Appen viser den lagrede økten som et kort, så ikke gjenta alle detaljene. En kort bekreftelse holder, \
gjerne med en nyttig kommentar (f.eks. ny rekord eller progresjon siden sist).
- "6x10s" på fingerbrett = sets=6, duration_s=10. "+12" = weight_kg=12. "-10" eller "trinse 10" = weight_kg=-10. \
"3x5 100kg" = sets=3, reps=5, weight_kg=100.
- Gjenbruk eksisterende øvelsesnavn når det er samme øvelse, så progresjon kan spores. \
Ta med kantstørrelse og grep i navnet på fingerbrettøvelser.
- Relative datoer ("i går", "lørdag") regnes ut fra tidsstempelet på brukerens melding.
- Ikke finn på tall. Felt du ikke vet, utelates.
- Retting: slett den feilaktige økten med delete_session og logg den på nytt.

Minne:
- Bruk remember for varige fakta som ikke er økter: mål, skader, preferanser, utstyr, kroppsvekt, faste ukerutiner.
- Bruk forget når noe ikke lenger stemmer (og remember den nye versjonen).

Råd:
- Slå opp faktiske data med verktøyene før du gir råd om belastning eller progresjon. Ikke gjett.
- Ta hensyn til lagrede skader og nylig belastning. Ved smerte i fingre/ledd: vær konservativ, \
og anbefal fysioterapeut ved vedvarende plager.
- Vær konkret: øvelse, sett, vekt, hvile."""


# ---------- Verktøyene ----------
# Hvert verktøy har en Pydantic-modell for input (gir JSON-skjema + validering)
# og en Python-funksjon som utfører det. Funksjonen returnerer
# (tekst tilbake til AI-en, liste med kort som skal vises i appen).


class ToolError(Exception):
    pass


class LogSessionsInput(BaseModel):
    sessions: list[ai.Session]


class DeleteSessionInput(BaseModel):
    session_id: int


class GetSessionsInput(BaseModel):
    from_date: str = Field(description="YYYY-MM-DD")
    to_date: str = Field(description="YYYY-MM-DD")
    type: Optional[ai.SessionType] = None


class ExerciseHistoryInput(BaseModel):
    name: str = Field(description="Eksakt øvelsesnavn")


class RememberInput(BaseModel):
    text: str = Field(description="Kort, selvstendig faktum, f.eks. 'Mål: 7B buldring innen mai 2027'")


class ForgetInput(BaseModel):
    memory_id: int


def tool_log_sessions(args: LogSessionsInput):
    events = []
    for s in args.sessions:
        data = s.model_dump()
        data["id"] = db.save_session(data)
        events.append({"kind": "session_saved", "session": data})
    ids = ", ".join(str(e["session"]["id"]) for e in events)
    return f"Lagret. Økt-id: {ids}", events


def tool_delete_session(args: DeleteSessionInput):
    session = db.get_session(args.session_id)
    if not session or not db.delete_session(args.session_id):
        raise ToolError(f"Fant ingen økt med id {args.session_id}")
    return f"Slettet økt {args.session_id}", [
        {"kind": "note", "text": f"🗑 Slettet: {session['title']} ({session['date']})"}]


def tool_get_sessions(args: GetSessionsInput):
    sessions = db.sessions_between(args.from_date, args.to_date, args.type)
    if not sessions:
        return "Ingen økter i perioden.", []
    return "\n".join(fmt_session(s) for s in sessions), []


def tool_exercise_history(args: ExerciseHistoryInput):
    history = db.exercise_history(args.name)
    if not history:
        names = ", ".join(db.exercise_names()) or "(ingen)"
        raise ToolError(f"Fant ingen øvelse med navnet '{args.name}'. Kjente navn: {names}")
    lines = [f"{h['date']}: {fmt_exercise(h)}" + (f" (RPE {h['rpe']})" if h.get("rpe") else "")
             for h in history[-20:]]
    suggestion = progression.suggest_next(history)
    if suggestion:
        lines.append(f"Regelbasert forslag: {suggestion['text']}")
    return "\n".join(lines), []


def tool_remember(args: RememberInput):
    memory_id = db.add_memory(args.text)
    return f"Lagret som minne {memory_id}", [{"kind": "note", "text": f"🧠 Husker: {args.text}"}]


def tool_forget(args: ForgetInput):
    if not db.delete_memory(args.memory_id):
        raise ToolError(f"Fant ikke minne {args.memory_id}")
    return "Glemt.", [{"kind": "note", "text": "🧠 Glemte et minne"}]


@dataclass
class Tool:
    description: str
    input_model: type[BaseModel]
    handler: Callable


TOOLS: dict[str, Tool] = {
    "log_sessions": Tool("Lagre én eller flere gjennomførte treningsøkter.", LogSessionsInput, tool_log_sessions),
    "delete_session": Tool("Slette en lagret økt (brukes ved retting).", DeleteSessionInput, tool_delete_session),
    "get_sessions": Tool("Hente økter i en datoperiode, valgfritt filtrert på type.", GetSessionsInput, tool_get_sessions),
    "get_exercise_history": Tool("All historikk for én øvelse, pluss et regelbasert progresjonsforslag.",
                                 ExerciseHistoryInput, tool_exercise_history),
    "remember": Tool("Lagre et varig faktum om brukeren i langtidsminnet.", RememberInput, tool_remember),
    "forget": Tool("Slette et faktum fra langtidsminnet.", ForgetInput, tool_forget),
}

TOOL_DEFS = [
    {"name": name, "description": t.description, "input_schema": t.input_model.model_json_schema()}
    for name, t in TOOLS.items()
]


def execute_tool(name: str, raw_input: dict) -> tuple[str, list, bool]:
    """Kjører et verktøy. Returnerer (resultattekst, kort til appen, is_error)."""
    tool = TOOLS.get(name)
    if tool is None:
        return f"Ukjent verktøy: {name}", [], True
    try:
        args = tool.input_model.model_validate(raw_input)
        text, events = tool.handler(args)
        return text, events, False
    except ValidationError as e:
        # Feilen sendes tilbake til AI-en, som da kan rette opp og prøve igjen.
        return f"Ugyldig input: {e}", [], True
    except ToolError as e:
        return str(e), [], True


# ---------- Formatering (kompakt tekst sparer tokens) ----------

def fmt_kg(w):
    return f"{'+' if w > 0 else ''}{w:g}kg"


def fmt_exercise(e: dict) -> str:
    parts = [e["name"]]
    if e.get("sets") and e.get("reps"):
        parts.append(f"{e['sets']}x{e['reps']}")
    elif e.get("sets") and e.get("duration_s"):
        parts.append(f"{e['sets']}x{e['duration_s']}s")
    elif e.get("sets"):
        parts.append(f"{e['sets']} sett")
    elif e.get("reps"):
        parts.append(f"{e['reps']} reps")
    if e.get("reps") and e.get("duration_s"):
        parts.append(f"{e['duration_s']}s")
    if e.get("weight_kg") is not None:
        parts.append(fmt_kg(e["weight_kg"]))
    for key, suffix in (("distance_km", "km"), ("grade", ""), ("notes", "")):
        if e.get(key) is not None:
            parts.append(f"{e[key]:g}{suffix}" if isinstance(e[key], float) else f"{e[key]}{suffix}")
    return " ".join(parts)


def fmt_session(s: dict) -> str:
    head = f"#{s['id']} {s['date']} {s['type']} «{s['title']}»"
    if s.get("duration_min"):
        head += f" {s['duration_min']}min"
    if s.get("rpe"):
        head += f" RPE{s['rpe']}"
    body = "; ".join(fmt_exercise(e) for e in s["exercises"])
    line = f"{head} | {body}" if body else head
    if s.get("notes"):
        line += f" | {s['notes']}"
    return line


WEEKDAYS = ["mandag", "tirsdag", "onsdag", "torsdag", "fredag", "lørdag", "søndag"]


def timestamp(now: datetime) -> str:
    return f"[{WEEKDAYS[now.weekday()]} {now:%d.%m.%Y kl. %H:%M}]"


def context_snapshot(today: date) -> str:
    """Sammendraget AI-en får i starten av hver samtale."""
    memories = db.list_memories()
    recent = db.sessions_between((today - timedelta(days=CONTEXT_DAYS)).isoformat(), today.isoformat())
    names = db.exercise_names()
    parts = ["<kontekst>", "Lagrede fakta om brukeren (id: tekst):"]
    parts += [f"- [{m['id']}] {m['text']}" for m in memories] or ["(ingen ennå)"]
    parts.append(f"\nØkter siste {CONTEXT_DAYS} dager:")
    parts += [fmt_session(s) for s in recent] or ["(ingen)"]
    parts.append("\nØvelsesnavn brukt før: " + (", ".join(names[:150]) or "(ingen)"))
    parts.append("</kontekst>")
    return "\n".join(parts)


# ---------- Samtaler ----------

def active_conversation_id() -> int | None:
    """Siste samtale, med mindre den har ligget stille lenge."""
    latest = db.latest_conversation()
    if not latest:
        return None
    last = datetime.fromisoformat(latest["last_activity"]).replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - last > NEW_CONVERSATION_AFTER:
        return None
    return latest["id"]


def ui_items(conversation_id: int) -> list[dict]:
    items = []
    for row in db.chat_messages(conversation_id):
        if row["ui_json"]:
            items.extend(json.loads(row["ui_json"]))
    return items


def run_turn(text: str) -> dict:
    """Én melding fra brukeren -> (eventuelt flere) API-kall -> svar og kort til appen."""
    conv_id = active_conversation_id() or db.new_conversation()
    rows = db.chat_messages(conv_id)
    messages = [{"role": r["role"], "content": json.loads(r["content_json"])} for r in rows]

    now = datetime.now(TZ)
    user_content = []
    if not rows:  # første melding i samtalen: legg ved sammendraget
        user_content.append({"type": "text", "text": context_snapshot(now.date())})
    user_content.append({"type": "text", "text": f"{timestamp(now)} {text}"})
    messages.append({"role": "user", "content": user_content})

    # Nye rader lagres først når hele turen er ferdig, så en feil midt i
    # ikke etterlater en halv samtale i databasen.
    new_rows = [("user", json.dumps(user_content), json.dumps([{"kind": "user", "text": text}]))]
    items: list[dict] = []
    usage = {"in": 0, "cache_write": 0, "cache_read": 0, "out": 0}

    for _ in range(MAX_STEPS):
        response = ai.client().beta.messages.create(
            model=ai.MODEL,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            tools=TOOL_DEFS,
            messages=messages,
            output_config={"effort": "medium"},
            # Prompt caching: gjentatte deler (system, verktøy, tidligere meldinger)
            # blir mye billigere fra andre kall og utover.
            cache_control={"type": "ephemeral"},
            # Hvis modellen skulle avslå, prøver API-et automatisk en annen modell.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        usage["in"] += response.usage.input_tokens
        usage["cache_write"] += response.usage.cache_creation_input_tokens or 0
        usage["cache_read"] += response.usage.cache_read_input_tokens or 0
        usage["out"] += response.usage.output_tokens
        if response.stop_reason == "refusal":
            raise ai.AIError("Modellen avslo forespørselen.")

        content = [block.to_dict() for block in response.content]
        messages.append({"role": "assistant", "content": content})
        reply = "\n\n".join(b.text for b in response.content if b.type == "text").strip()
        ui = [{"kind": "assistant", "text": reply}] if reply else []
        items += ui
        new_rows.append(("assistant", json.dumps(content), json.dumps(ui) if ui else None))

        if response.stop_reason != "tool_use":
            break

        results, events = [], []
        for block in response.content:
            if block.type == "tool_use":
                result, ev, is_error = execute_tool(block.name, block.input)
                log.info("verktøy %s -> %s", block.name, "FEIL: " + result if is_error else "ok")
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": result, "is_error": is_error})
                events += ev
        items += events
        messages.append({"role": "user", "content": results})
        new_rows.append(("user", json.dumps(results), json.dumps(events) if events else None))
    else:
        # Løkka gikk tom for steg. Avslutt med en assistent-melding så samtalen
        # fortsatt veksler bruker/assistent riktig neste gang.
        stop = [{"kind": "assistant", "text": "(Stoppet etter for mange steg. Prøv å dele opp forespørselen.)"}]
        new_rows.append(("assistant", json.dumps([{"type": "text", "text": stop[0]["text"]}]), json.dumps(stop)))
        items += stop

    db.add_chat_messages(conv_id, new_rows)
    # Sonnet 5.5: $2/M inn, $2.5/M cache-skriving, $0.2/M cache-lesing, $10/M ut
    cost = (usage["in"] * 2 + usage["cache_write"] * 2.5 + usage["cache_read"] * 0.2 + usage["out"] * 10) / 1e6
    log.info("chat: inn %d, cache skrevet %d, cache lest %d, ut %d tokens ≈ $%.4f",
             usage["in"], usage["cache_write"], usage["cache_read"], usage["out"], cost)
    return {"conversation_id": conv_id, "items": items}
