"""Web-serveren (FastAPI).

Den gjør to ting:
1. Tilbyr et JSON-API under /api/... som frontenden snakker med.
2. Serverer selve nettsiden (HTML/CSS/JS) fra static/-mappen.

Start med:  .venv/bin/uvicorn app.main:app --reload
"""

import asyncio
import hashlib
import hmac
import json
import logging
import os
import queue
import smtplib
import threading
from pathlib import Path

import anthropic
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

load_dotenv()  # leser .env (der API-nøkkelen ligger) før AI-klienten opprettes

from datetime import date, datetime, timedelta  # noqa: E402

from . import ai, chat, climbing, db, endurance, progression, report  # noqa: E402

app = FastAPI(title="Treningsapp")
db.init_db()


# ---------- Innlogging ----------
# Ett passord (APP_PASSWORD). Er det ikke satt, er innlogging slått av – praktisk lokalt.
# Etter innlogging får nettleseren en cookie med en HMAC-signatur: et "fingeravtrykk"
# av passordet laget med en hemmelig nøkkel. Serveren kan sjekke det, men ingen
# kan lage det uten å kjenne både passordet og nøkkelen.

APP_PASSWORD = os.environ.get("APP_PASSWORD", "")
SESSION_SECRET = os.environ.get("SESSION_SECRET", "")
CRON_SECRET = os.environ.get("CRON_SECRET", "")  # nøkkelen vekketjenesten bruker
AUTH_COOKIE = "treningsapp_auth"

# Sikkerhetssperre: på Fly (der FLY_APP_NAME alltid er satt) skal appen aldri kjøre uten passord.
if os.environ.get("FLY_APP_NAME") and not (APP_PASSWORD and SESSION_SECRET):
    raise RuntimeError("APP_PASSWORD og SESSION_SECRET må være satt på serveren")


def auth_token() -> str:
    return hmac.new(SESSION_SECRET.encode(), APP_PASSWORD.encode(), hashlib.sha256).hexdigest()


@app.middleware("http")
async def no_stale_files(request: Request, call_next):
    """Appfilene (HTML/CSS/JS) skal alltid sjekkes mot serveren, så en oppdatering
    aldri gir en blanding av gamle og nye filer på telefonen."""
    response = await call_next(request)
    if not request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.middleware("http")
async def require_login(request: Request, call_next):
    """Kjøres før hver forespørsel: alle /api/-kall krever innlogging."""
    path = request.url.path
    # /api/cron/ har sin egen nøkkel (se under), siden vekketjenesten ikke kan logge inn.
    if APP_PASSWORD and path.startswith("/api/") and path != "/api/login" and not path.startswith("/api/cron/"):
        if not hmac.compare_digest(request.cookies.get(AUTH_COOKIE, ""), auth_token()):
            return JSONResponse({"detail": "Ikke innlogget"}, status_code=401)
    return await call_next(request)


class LoginRequest(BaseModel):
    password: str


@app.post("/api/login")
async def login(req: LoginRequest, request: Request, response: Response) -> dict:
    if APP_PASSWORD and not hmac.compare_digest(req.password.encode(), APP_PASSWORD.encode()):
        await asyncio.sleep(1)  # bremser forsøk på å gjette passordet
        raise HTTPException(401, "Feil passord")
    # Bak Fly sin proxy kommer forespørselen inn som http; originalen står i X-Forwarded-Proto.
    https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    response.set_cookie(AUTH_COOKIE, auth_token(), max_age=365 * 24 * 3600,
                        httponly=True, secure=https, samesite="strict")
    return {"ok": True}


class ChatRequest(BaseModel):
    text: str


class SaveRequest(BaseModel):
    sessions: list[ai.Session]
    raw_text: str | None = None


@app.get("/api/chat")
def chat_get() -> dict:
    """Den pågående samtalen (tom hvis forrige samtale er gammel)."""
    conv_id = chat.active_conversation_id()
    return {"conversation_id": conv_id, "items": chat.ui_items(conv_id) if conv_id else []}


def friendly_error(e: Exception) -> str:
    """Gjør feil om til en melding som gir mening i appen."""
    if isinstance(e, ai.AIError):
        return str(e)
    if isinstance(e, anthropic.AuthenticationError):
        return "Ugyldig eller manglende API-nøkkel."
    if isinstance(e, anthropic.RateLimitError):
        return "For mange forespørsler. Vent litt og prøv igjen."
    if isinstance(e, anthropic.APIConnectionError):
        return "Fikk ikke kontakt med AI-tjenesten. Sjekk nettet."
    if isinstance(e, anthropic.APIStatusError):
        return f"AI-feil: {e.message}"
    logging.getLogger("uvicorn.error").exception("Uventet feil i chatten")
    return "Noe gikk galt. Prøv igjen."


@app.post("/api/chat/stream")
def chat_stream(req: ChatRequest) -> StreamingResponse:
    """Svarer med Server-Sent Events: én linje "data: {...}" per hendelse fra agent-løkka.

    Selve jobben kjører i en egen tråd og legger hendelser i en kø. Mister telefonen
    forbindelsen (f.eks. skjermen låses), jobber tråden videre og lagrer samtalen.
    """
    text = req.text.strip()
    if not text:
        raise HTTPException(400, "Tom melding")
    events: queue.Queue = queue.Queue()

    def worker():
        try:
            for ev in chat.run_turn_stream(text):
                events.put(ev)
        except Exception as e:
            events.put({"type": "error", "message": friendly_error(e)})
        finally:
            events.put(None)  # signal: ferdig

    threading.Thread(target=worker, daemon=True).start()

    def sse():
        while (ev := events.get()) is not None:
            yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"

    return StreamingResponse(sse(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/chat/new")
def chat_new() -> dict:
    return {"conversation_id": chat.start_conversation()}


@app.get("/api/memories")
def memories() -> list[dict]:
    return db.list_memories()


class MemoryIn(BaseModel):
    text: str


@app.post("/api/memories")
def memory_add(req: MemoryIn) -> dict:
    if not req.text.strip():
        raise HTTPException(400, "Tom tekst")
    return {"id": db.add_memory(req.text.strip())}


@app.patch("/api/memories/{memory_id}")
def memory_update(memory_id: int, req: MemoryIn) -> dict:
    if not req.text.strip():
        raise HTTPException(400, "Tom tekst")
    if not db.update_memory(memory_id, req.text.strip()):
        raise HTTPException(404, "Fant ikke minnet")
    return {"ok": True}


@app.delete("/api/memories/{memory_id}")
def memory_delete(memory_id: int) -> dict:
    if not db.delete_memory(memory_id):
        raise HTTPException(404, "Fant ikke minnet")
    return {"ok": True}


@app.post("/api/sessions")
def save(req: SaveRequest) -> dict:
    ids = [db.save_session(s.model_dump(), req.raw_text) for s in req.sessions]
    return {"ids": ids}


@app.get("/api/sessions")
def sessions(limit: int = 50) -> list[dict]:
    return db.list_sessions(limit)


@app.delete("/api/sessions/{session_id}")
def delete(session_id: int) -> dict:
    if not db.delete_session(session_id):
        raise HTTPException(404, "Fant ikke økten")
    return {"ok": True}


@app.get("/api/exercises")
def exercises() -> list[str]:
    return db.exercise_names()


class NotesUpdate(BaseModel):
    notes: str | None = None


@app.patch("/api/sessions/{session_id}")
def session_notes(session_id: int, req: NotesUpdate) -> dict:
    """Kommentar på en økt."""
    if not db.set_session_notes(session_id, (req.notes or "").strip()):
        raise HTTPException(404, "Fant ikke økten")
    return {"ok": True}


@app.patch("/api/exercises/{exercise_id}")
def exercise_notes(exercise_id: int, req: NotesUpdate) -> dict:
    """Kommentar på en øvelse."""
    if not db.set_exercise_notes(exercise_id, (req.notes or "").strip()):
        raise HTTPException(404, "Fant ikke øvelsen")
    return {"ok": True}


@app.get("/api/climbing")
def climbing_overview() -> dict:
    return climbing.overview(datetime.now(chat.TZ).date())


@app.get("/api/endurance")
def endurance_overview() -> dict:
    return endurance.overview(datetime.now(chat.TZ).date())


class FavoriteCreate(BaseModel):
    title: str
    type: str | None = None
    details: str | None = None


@app.get("/api/favorites")
def favorites() -> list[dict]:
    return db.list_favorites()


@app.post("/api/favorites")
def favorite_add(req: FavoriteCreate) -> dict:
    if not req.title.strip():
        raise HTTPException(400, "Tom tittel")
    return {"id": db.add_favorite(req.title.strip(), req.type, req.details)}


@app.delete("/api/favorites/{fav_id}")
def favorite_delete(fav_id: int) -> dict:
    if not db.delete_favorite(fav_id):
        raise HTTPException(404, "Fant ikke favoritten")
    return {"ok": True}


@app.get("/api/progress/overview")
def progress_overview() -> list[dict]:
    return progression.overview(db.exercise_names(), db.exercise_history)


@app.get("/api/progress")
def progress(name: str) -> dict:
    history = db.exercise_history(name)
    return {"name": name, "history": history, "suggestion": progression.suggest_next(history)}


# ---------- Mål og plan ----------

@app.get("/api/goals")
def goals() -> list[dict]:
    return db.list_goals()


class GoalIn(BaseModel):
    title: str | None = None
    target_date: str | None = None  # YYYY-MM-DD, eller tom for åpent


@app.post("/api/goals")
def goal_add(req: GoalIn) -> dict:
    if not (req.title or "").strip():
        raise HTTPException(400, "Tom tittel")
    return {"id": db.add_goal({"title": req.title.strip(), "category": "annet",
                               "target_date": req.target_date or None})}


@app.patch("/api/goals/{goal_id}")
def goal_update(goal_id: int, req: GoalIn) -> dict:
    fields = {}
    if req.title is not None:
        if not req.title.strip():
            raise HTTPException(400, "Tom tittel")
        fields["title"] = req.title.strip()
    if req.target_date is not None:
        fields["target_date"] = req.target_date or None
    if not db.update_goal(goal_id, fields):
        raise HTTPException(404, "Fant ikke målet")
    return {"ok": True}


@app.delete("/api/goals/{goal_id}")
def goal_delete(goal_id: int) -> dict:
    if not db.delete_goal(goal_id):
        raise HTTPException(404, "Fant ikke målet")
    return {"ok": True}


@app.get("/api/week")
def week(start: str) -> dict:
    """Gjøremålslista for uka: det som gjenstår, og alt som er gjort (alle loggede økter)."""
    end = (date.fromisoformat(start) + timedelta(days=6)).isoformat()
    plan = db.plan_for_week(start)
    by_session = {p["session_id"]: p for p in plan if p["session_id"]}
    sessions = db.sessions_between(start, end)
    done = [{"session": s, "planned_title": by_session[s["id"]]["title"] if s["id"] in by_session else None}
            for s in reversed(sessions)]
    # Eldre avkrysninger uten økt (fra før avkrysning logget økta)
    done += [{"item": p} for p in plan if p["done_manual"] and not p["session_id"]]
    open_items = [p for p in plan if not p["session_id"] and not p["done_manual"]]
    return {"start": start, "end": end, "open": open_items, "done": done}


@app.post("/api/plan/{item_id}/complete")
def plan_item_complete(item_id: int) -> dict:
    """Kryss av = gjort som beskrevet: treneren logger økta og kobler den til punktet."""
    try:
        return chat.complete_plan_item(item_id)
    except Exception as e:
        raise HTTPException(502, friendly_error(e))


class PlanItemUpdate(BaseModel):
    done: bool


@app.patch("/api/plan/{item_id}")
def plan_item_update(item_id: int, req: PlanItemUpdate) -> dict:
    """Fjern en gammel avkrysning (uten økt)."""
    if not db.set_plan_item_done(item_id, req.done):
        raise HTTPException(404, "Fant ikke punktet")
    return {"ok": True}


@app.delete("/api/plan/{item_id}")
def plan_item_delete(item_id: int) -> dict:
    if not db.delete_plan_item(item_id):
        raise HTTPException(404, "Fant ikke punktet")
    return {"ok": True}


# ---------- Ukesrapport ----------

@app.post("/api/report/send")
def report_send() -> dict:
    """Lag og send ukesrapporten nå (for testing fra appen). Overskriver ukens rapport."""
    try:
        return report.generate_and_send(force=True)
    except ai.AIError as e:
        raise HTTPException(502, str(e))
    except smtplib.SMTPAuthenticationError:
        raise HTTPException(502, "Ukesbrevet ble laget (se chatten), men e-postserveren avviste "
                                 "innloggingen. Sjekk SMTP_USER og det app-spesifikke passordet.")
    except (smtplib.SMTPException, OSError) as e:
        raise HTTPException(502, f"Ukesbrevet ble laget (se chatten), men e-post feilet: {e}")


@app.post("/api/cron/weekly", status_code=202)
def cron_weekly(background: BackgroundTasks, authorization: str = Header("")) -> dict:
    """Kalles av cron-job.org mandag morgen. Svarer med en gang og jobber i bakgrunnen,
    siden rapporten tar lengre tid enn vekketjenesten venter på svar."""
    if not CRON_SECRET or not hmac.compare_digest(authorization, f"Bearer {CRON_SECRET}"):
        raise HTTPException(401, "Ugyldig nøkkel")
    background.add_task(run_weekly_report)
    return {"status": "startet"}


def run_weekly_report() -> None:
    try:
        result = report.generate_and_send()
        logging.getLogger("uvicorn.error").info("Ukesrapport: %s", result["status"])
    except Exception:
        logging.getLogger("uvicorn.error").exception("Ukesrapporten feilet")


# Til slutt: alt som ikke er /api/... serveres som statiske filer (nettsiden).
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
