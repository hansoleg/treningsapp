"""Web-serveren (FastAPI).

Den gjør to ting:
1. Tilbyr et JSON-API under /api/... som frontenden snakker med.
2. Serverer selve nettsiden (HTML/CSS/JS) fra static/-mappen.

Start med:  .venv/bin/uvicorn app.main:app --reload
"""

import asyncio
import contextvars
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
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from typing import Literal

from pydantic import BaseModel, Field

load_dotenv()  # leser .env (der API-nøkkelen ligger) før AI-klienten opprettes

from datetime import date, datetime, timedelta, timezone  # noqa: E402

from . import activity, ai, benchmarks, chat, climbing, db, endurance, highlights, images, load, planning, profile, progression, report, titles, treadmill, users  # noqa: E402

app = FastAPI(title="Treningsapp")
db.init_db()


# ---------- Innlogging ----------
# Hver bruker logger inn med e-post + passord (se users.py). Etter innlogging får nettleseren
# en signert cookie. For hver forespørsel finner middleware-en brukeren fra cookien og setter
# db.CURRENT_USER, så alle spørringer bare ser denne brukerens data.
# Lokalt uten SESSION_SECRET er innlogging slått av, og alt går som bruker 1.

CRON_SECRET = os.environ.get("CRON_SECRET", "")  # nøkkelen vekketjenesten bruker
AUTH_COOKIE = "treningsapp_auth"
OPEN_PATHS = ("/api/login", "/api/invite/")      # krever ikke innlogging

# Sikkerhetssperre: på Fly (der FLY_APP_NAME alltid er satt) skal appen aldri kjøre uten innlogging.
if os.environ.get("FLY_APP_NAME") and not (os.environ.get("APP_PASSWORD") and users.SESSION_SECRET):
    raise RuntimeError("APP_PASSWORD og SESSION_SECRET må være satt på serveren")
users.ensure_owner()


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
    """Kjøres før hver forespørsel: alle /api/-kall krever innlogging, og brukeren settes."""
    path = request.url.path
    # /api/cron/ har sin egen nøkkel (se under), siden vekketjenesten ikke kan logge inn.
    if not path.startswith("/api/") or path.startswith(OPEN_PATHS) or path.startswith("/api/cron/"):
        return await call_next(request)
    user = users.user_from_token(request.cookies.get(AUTH_COOKIE, "")) if users.AUTH_ENABLED else db.get_user(1)
    if not user:
        return JSONResponse({"detail": "Ikke innlogget"}, status_code=401)
    with db.as_user(user["id"]):
        return await call_next(request)


def set_auth_cookie(request: Request, response: Response, user: dict) -> None:
    # Bak Fly sin proxy kommer forespørselen inn som http; originalen står i X-Forwarded-Proto.
    https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    response.set_cookie(AUTH_COOKIE, users.make_token(user), max_age=365 * 24 * 3600,
                        httponly=True, secure=https, samesite="strict")


class LoginRequest(BaseModel):
    email: str
    password: str


@app.post("/api/login")
async def login(req: LoginRequest, request: Request, response: Response) -> dict:
    user = db.user_by_email(req.email)
    if not user or not users.check_password(req.password, user["password_hash"]):
        await asyncio.sleep(1)  # bremser forsøk på å gjette passordet
        raise HTTPException(401, "Feil e-post eller passord")
    set_auth_cookie(request, response, user)
    return {"ok": True}


@app.post("/api/logout")
def logout(response: Response) -> dict:
    response.delete_cookie(AUTH_COOKIE)
    return {"ok": True}


@app.get("/api/me")
def me() -> dict:
    return users.public(db.get_user(db.uid()))


@app.get("/api/export")
def export() -> Response:
    """Last ned alle dataene dine som én JSON-fil (egen sikkerhetskopi)."""
    body = json.dumps({"exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                       **db.export_user()}, ensure_ascii=False, indent=1)
    name = f"treningslogg-{date.today().isoformat()}.json"
    return Response(body, media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


def check_api_key(key: str) -> None:
    """Sjekker at en Claude-nøkkel virker (et gratis oppslag), før den lagres."""
    try:
        anthropic.Anthropic(api_key=key).models.list(limit=1)
    except anthropic.AuthenticationError:
        raise HTTPException(400, "API-nøkkelen virker ikke. Sjekk at du kopierte hele.")
    except anthropic.APIError as e:
        raise HTTPException(400, f"Klarte ikke å sjekke API-nøkkelen: {e}")


class AccountUpdate(BaseModel):
    current_password: str | None = None
    new_password: str | None = None
    api_key: str | None = None
    test_edge: str | None = Field(None, max_length=40)        # Senter og utstyr
    boulder_colors: str | None = Field(None, max_length=200)


@app.patch("/api/me")
def account_update(req: AccountUpdate, request: Request, response: Response) -> dict:
    user = db.get_user(db.uid())
    fields = {}
    if req.new_password is not None:
        if not users.check_password(req.current_password or "", user["password_hash"]):
            raise HTTPException(400, "Feil nåværende passord")
        if len(req.new_password) < users.MIN_PASSWORD:
            raise HTTPException(400, f"Passordet må ha minst {users.MIN_PASSWORD} tegn")
        fields["password_hash"] = users.hash_password(req.new_password)
    if req.api_key is not None:
        key = req.api_key.strip()
        if key:
            check_api_key(key)
        elif not user["is_admin"]:
            raise HTTPException(400, "Du må ha en API-nøkkel")
        fields["api_key"] = key or None  # tom for eieren = bruk serverens nøkkel
    if req.test_edge is not None:
        fields["test_edge"] = req.test_edge.strip() or None
    if req.boulder_colors is not None:
        colors = climbing.parse_colors(req.boulder_colors)
        fields["boulder_colors"] = None if colors == climbing.BOULDER_COLORS else ", ".join(colors)
    db.update_user(user["id"], fields)
    user = db.get_user(user["id"])
    if "password_hash" in fields:
        set_auth_cookie(request, response, user)  # ny cookie, siden den gamle er bundet til passordet
    return users.public(user)


# ---------- Brukere og invitasjoner ----------

def require_admin() -> None:
    if not db.get_user(db.uid())["is_admin"]:
        raise HTTPException(403, "Bare eieren kan administrere brukere")


@app.get("/api/users")
def users_list() -> list[dict]:
    require_admin()
    return [users.public(u) for u in db.list_users()]


class InviteIn(BaseModel):
    email: str


@app.post("/api/users")
def user_invite(req: InviteIn, request: Request) -> dict:
    require_admin()
    email = req.email.strip()
    if "@" not in email:
        raise HTTPException(400, "Ugyldig e-post")
    if db.user_by_email(email):
        raise HTTPException(400, "Det finnes allerede en bruker med den e-posten")
    token = users.invite(email)
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    return {"link": f"{proto}://{request.url.netloc}/?invite={token}"}


@app.delete("/api/users/{user_id}")
def user_delete(user_id: int) -> dict:
    require_admin()
    if user_id == db.uid():
        raise HTTPException(400, "Du kan ikke slette deg selv")
    db.delete_user(user_id)
    images.delete_user_images(user_id)
    return {"ok": True}


@app.get("/api/invite/{token}")
def invite_get(token: str) -> dict:
    user = db.user_by_invite(token)
    if not user:
        raise HTTPException(404, "Invitasjonen er ugyldig eller allerede brukt")
    return {"email": user["email"]}


class InviteAccept(BaseModel):
    password: str
    api_key: str


@app.post("/api/invite/{token}")
def invite_accept(token: str, req: InviteAccept, request: Request, response: Response) -> dict:
    user = db.user_by_invite(token)
    if not user:
        raise HTTPException(404, "Invitasjonen er ugyldig eller allerede brukt")
    if len(req.password) < users.MIN_PASSWORD:
        raise HTTPException(400, f"Passordet må ha minst {users.MIN_PASSWORD} tegn")
    key = req.api_key.strip()
    check_api_key(key)
    db.update_user(user["id"], {"password_hash": users.hash_password(req.password), "api_key": key,
                                "invite_token": None})
    set_auth_cookie(request, response, db.get_user(user["id"]))
    return {"ok": True}


class MissedSession(BaseModel):
    title: str = Field(max_length=120)
    date: str | None = Field(None, max_length=10)
    reason: str | None = Field(None, max_length=40)


class CheckinAnswers(BaseModel):
    overall: int | None = Field(None, ge=1, le=5)
    body: str | None = Field(None, max_length=40)
    sore: list[str] = Field(default_factory=list, max_length=10)
    sleep: str | None = Field(None, max_length=40)
    energy: str | None = Field(None, max_length=40)
    missed: list[MissedSession] = Field(default_factory=list, max_length=20)
    next_week: list[str] = Field(default_factory=list, max_length=10)
    comment: str = Field("", max_length=1000)


class ChatRequest(BaseModel):
    text: str = ""
    note: str = Field("", max_length=4000)  # beskjed fra appen til treneren (f.eks. økt ført i øktloggeren)
    checkin: CheckinAnswers | None = None  # svarene fra ukessjekken (teksten til treneren lages på serveren)
    images: list[str] = Field(default_factory=list, max_length=images.MAX_IMAGES)  # base64-JPEG


@app.get("/api/checkin")
def checkin_status() -> dict:
    """Er ukessjekken klar (søndag fra kl. 20 til den er gjort)? I så fall også øktene som ikke ble gjort."""
    now = datetime.now(chat.TZ)
    due = chat.checkin_due(now.date(), now.hour)
    return {"due": due, "missed": chat.checkin_missed(now.date(), now.hour) if due else []}


class PasswordCheck(BaseModel):
    password: str


@app.post("/api/me/verify")
async def verify_password(req: PasswordCheck) -> dict:
    """Profilen er låst bak passordet (sensitiv info hvis man viser appen til andre)."""
    user = db.get_user(db.uid())
    if users.AUTH_ENABLED and not users.check_password(req.password, user["password_hash"]):
        await asyncio.sleep(1)
        raise HTTPException(400, "Feil passord")
    return {"ok": True}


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
    text, show_user, checkin_key = req.text.strip(), True, None
    if req.checkin:
        now = datetime.now(chat.TZ)
        checkin_key = chat.checkin_week(now.date(), now.hour).isoformat()
        if not db.claim_checkin(checkin_key, req.checkin.model_dump()):
            raise HTTPException(409, "Ukessjekken er allerede sendt")
        text, show_user = chat.checkin_text(now.date(), req.checkin.model_dump(), now.hour), False
    if not text and not req.images:
        raise HTTPException(400, "Tom melding")
    try:
        files = [images.save(b) for b in req.images] if not req.checkin else []
    except images.ImageError as e:
        raise HTTPException(400, str(e))
    events: queue.Queue = queue.Queue()

    def worker():
        try:
            for ev in chat.run_turn_stream(text, show_user, files, req.note.strip()):
                events.put(ev)
        except Exception as e:
            if checkin_key:
                db.release_checkin(checkin_key)  # prøv igjen neste gang appen åpnes
            events.put({"type": "error", "message": friendly_error(e)})
        finally:
            events.put(None)  # signal: ferdig

    # Tråden får en kopi av konteksten, så den vet hvilken bruker den jobber for.
    threading.Thread(target=contextvars.copy_context().run, args=(worker,), daemon=True).start()

    def sse():
        while (ev := events.get()) is not None:
            yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"

    return StreamingResponse(sse(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/images/{name}")
def image_get(name: str) -> FileResponse:
    """Et av dine egne bilder fra chatten."""
    p = images.path(name)
    if not p:
        raise HTTPException(404, "Fant ikke bildet")
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=31536000, immutable"})


@app.get("/api/profile")
def profile_get() -> list[dict]:
    return profile.get()


class ProfileSectionIn(BaseModel):
    content: str


@app.put("/api/profile/{key}")
def profile_set(key: str, req: ProfileSectionIn) -> dict:
    if key not in profile.KEYS:
        raise HTTPException(404, "Ukjent seksjon")
    db.set_profile_section(key, req.content.strip())
    return {"ok": True}


@app.get("/api/sessions")
def sessions(limit: int = 50) -> list[dict]:
    return highlights.decorate(db.list_sessions(limit), db.strength_rows())


@app.delete("/api/sessions/{session_id}")
def delete(session_id: int) -> dict:
    if not db.delete_session(session_id):
        raise HTTPException(404, "Fant ikke økten")
    return {"ok": True}


class NotesUpdate(BaseModel):
    notes: str | None = None


class SessionUpdate(BaseModel):
    date: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    notes: str | None = None
    duration_min: int | None = None
    rpe: int | None = Field(None, ge=1, le=10)
    intensity: Literal["rolig", "moderat", "hard"] | None = None
    climb_focus: Literal["prosjekt", "utholdenhet", "volum", "kommersiell", "hard", "brett"] | None = None
    distance_km: float | None = Field(None, ge=0, le=500)
    elevation_m: int | None = Field(None, ge=0, le=20000)
    avg_hr: int | None = Field(None, ge=30, le=230)
    liked: int | None = Field(None, ge=1, le=3)


@app.patch("/api/sessions/{session_id}")
def session_update(session_id: int, req: SessionUpdate) -> dict:
    """Endre notater, tid, RPE, hardhet eller klatretype på en økt. Bare feltene som sendes, endres."""
    fields = req.model_dump(exclude_unset=True)
    if fields.get("date"):
        if not db.move_session(session_id, fields.pop("date")):
            raise HTTPException(404, "Fant ikke økten")
        if not fields:
            return {"ok": True}
    if "notes" in fields:
        fields["notes"] = (fields["notes"] or "").strip() or None
    if not db.update_session(session_id, fields):
        raise HTTPException(404, "Fant ikke økten")
    return {"ok": True}


class RoutesUpdate(BaseModel):
    discipline: Literal["tau", "buldring"]
    max_grade: str | None = Field(None, max_length=20)
    routes: list[ai.Exercise] = Field(default_factory=list, max_length=150)


@app.put("/api/sessions/{session_id}/routes")
def routes_update(session_id: int, req: RoutesUpdate) -> dict:
    """Rutene i en klatreøkt, redigert i klatreloggeren (erstatter de gamle)."""
    if any(r.name not in ("Rute", "Problem") for r in req.routes):
        raise HTTPException(422, "Bare ruter og problemer")
    if not db.replace_routes(session_id, req.discipline, req.max_grade, [r.model_dump() for r in req.routes]):
        raise HTTPException(404, "Fant ikke klatreøkta")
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


@app.get("/api/load")
def load_overview() -> dict:
    return load.overview(datetime.now(chat.TZ).date())


@app.get("/api/activity")
def activity_overview() -> list[dict]:
    return activity.overview(datetime.now(chat.TZ).date())


@app.get("/api/endurance")
def endurance_overview() -> dict:
    return endurance.overview(datetime.now(chat.TZ).date())


class FavoriteCreate(BaseModel):
    title: str
    type: str | None = None
    details: str | None = None


@app.get("/api/tests")
def tests() -> list[dict]:
    return benchmarks.overview()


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
    pinned = db.pinned_exercises()
    return [{**r, "pinned": r["name"].lower() in pinned}
            for r in progression.overview(db.exercise_names(), db.exercise_history)]


class SickIn(BaseModel):
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    sick: bool


@app.get("/api/sick")
def sick_days() -> list[str]:
    return db.sick_days("0000-01-01", "9999-12-31")


@app.put("/api/sick")
def set_sick(req: SickIn) -> dict:
    """Marker en dag i dagboka som syk (eller fjern det)."""
    db.set_sick([req.date], req.sick)
    return {"ok": True}


class PinIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    pinned: bool


@app.put("/api/pinned")
def pin_exercise(req: PinIn) -> dict:
    """Stjernemerk en øvelse (vises i Progresjon) eller fjern stjernen."""
    db.set_pinned(req.name.strip(), req.pinned)
    return {"ok": True}


@app.get("/api/progress")
def progress(name: str) -> dict:
    history = db.exercise_history(name)
    return {"name": name, "history": history, "suggestions": progression.suggestions(history),
            "pinned": name.lower() in db.pinned_exercises()}


# ---------- Mål og plan ----------

@app.get("/api/goals")
def goals() -> list[dict]:
    return db.list_goals()


class GoalIn(BaseModel):
    title: str | None = None
    target_date: str | None = None  # YYYY-MM-DD, eller tom for åpent
    notes: str | None = None        # målprofilen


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
    if req.notes is not None:
        fields["notes"] = req.notes.strip() or None
    if not db.update_goal(goal_id, fields):
        raise HTTPException(404, "Fant ikke målet")
    return {"ok": True}


@app.delete("/api/goals/{goal_id}")
def goal_delete(goal_id: int) -> dict:
    if not db.delete_goal(goal_id):
        raise HTTPException(404, "Fant ikke målet")
    return {"ok": True}


# ---------- Øktloggeren (styrke og fingerbrett, sett for sett underveis) ----------

class WorkoutIn(BaseModel):
    type: Literal["styrke", "fingerbrett", "klatring", "vedlikehold", "mobilitet", "løping"]
    date: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")  # standard: i dag
    start_time: str | None = Field(None, pattern=r"^\d{2}:\d{2}$")  # når økta startet (fra appen)
    title: str = Field(max_length=80)
    duration_min: int | None = Field(None, ge=1, le=600)
    rpe: int | None = Field(None, ge=1, le=10)
    plan_item_id: int | None = None
    exercises: list[ai.Exercise] = Field(default_factory=list, max_length=100)
    # Bare klatreøkter
    discipline: Literal["tau", "buldring"] | None = None
    climb_focus: Literal["prosjekt", "utholdenhet", "volum", "kommersiell", "hard", "brett"] | None = None
    max_grade: str | None = Field(None, max_length=20)
    notes: str | None = Field(None, max_length=4000)
    liked: int | None = Field(None, ge=1, le=3)  # likte du økta? 1 nei, 2 ok, 3 ja
    # Bare mølle/løping
    distance_km: float | None = Field(None, ge=0, le=100)
    elevation_m: int | None = Field(None, ge=0, le=10000)


@app.post("/api/workout")
def workout_save(req: WorkoutIn) -> dict:
    """Lagrer en økt ført i appen. Gir økta tilbake (som kortet i chatten), og om planen ble huket av."""
    if req.type in ("styrke", "fingerbrett") and not req.exercises:
        raise HTTPException(422, "Økta har ingen sett")
    today = datetime.now(chat.TZ).date().isoformat()
    data = {"date": min(req.date or today, today), "type": req.type, "title": req.title.strip(),
            "duration_min": req.duration_min, "rpe": req.rpe, "notes": req.notes, "start_time": req.start_time, "liked": req.liked,
            "exercises": [e.model_dump() for e in req.exercises]}
    if req.type == "klatring":
        data.update(discipline=req.discipline, climb_focus=req.climb_focus, max_grade=req.max_grade, outdoor=False)
    if req.type == "løping":
        data.update(distance_km=req.distance_km, elevation_m=req.elevation_m)
    data["title_orig"] = data["title"]
    data["title"] = titles.standard_title(data)
    data["id"] = db.save_session(data)
    # Startet fra chatten (ikke fra planen): huk av et åpent planpunkt av samme type samme dag, hvis det finnes
    item_id = req.plan_item_id or db.open_plan_item_on(data["date"], req.type)
    linked = bool(item_id and db.link_plan_item(item_id, data["id"]))
    return {"session": data, "linked": linked}


class PlanMove(BaseModel):
    date: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")  # None = når som helst


@app.patch("/api/plan/{item_id}")
def plan_move(item_id: int, req: PlanMove) -> dict:
    """Flytt en økt i planen til en annen dag (dra og slipp). Nye regelbrudd sendes tilbake som varsel."""
    current_week = db.plan_item_week(item_id)
    before = set(planning.check_week(current_week)) if current_week else set()
    week_start = db.move_plan_item(item_id, req.date)
    if not week_start:
        raise HTTPException(404, "Fant ikke økta i denne uka")
    return {"ok": True, "warnings": [w for w in planning.check_week(week_start) if w not in before]}


class PlanAdd(BaseModel):
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    type: ai.SessionType
    title: str = Field(min_length=1, max_length=80)
    duration_min: int | None = Field(None, ge=1, le=600)


@app.post("/api/plan")
def plan_add(req: PlanAdd) -> dict:
    """Legg til en økt i planen for hånd (+ på en dag). Nye regelbrudd sendes tilbake som varsel."""
    before = set(planning.check_week(db.week_of(req.date)))
    item_id, week_start = db.add_plan_item(req.model_dump())
    return {"id": item_id, "warnings": [w for w in planning.check_week(week_start) if w not in before]}


@app.delete("/api/plan/{item_id}")
def plan_delete(item_id: int) -> dict:
    if not db.delete_plan_item(item_id):
        raise HTTPException(404, "Fant ikke økta i planen (eller den er allerede gjort)")
    return {"ok": True}


PLAN_WEEKS_AHEAD = 3  # denne uka + 3 til i Plan


@app.get("/api/week")
def week(start: str) -> dict:
    """Uka: planen, med dag hvis satt. Frontend setter den sammen dag for dag."""
    end = (date.fromisoformat(start) + timedelta(days=6)).isoformat()
    nxt = date.fromisoformat(start) + timedelta(days=7)
    this_monday = datetime.now(chat.TZ).date() - timedelta(days=datetime.now(chat.TZ).date().weekday())
    # Bla fram bare til uker som har en plan eller en klatretur, og maks PLAN_WEEKS_AHEAD uker fram
    has_next = (nxt <= this_monday + timedelta(weeks=PLAN_WEEKS_AHEAD)
                and bool(db.plan_for_week(nxt.isoformat())
                         or db.trips_between(nxt.isoformat(), (nxt + timedelta(days=6)).isoformat())))
    plan = db.plan_for_week(start)
    linked = {p["session_id"] for p in plan if p["session_id"]}
    # Økter som er gjort i uka uten å være koblet til planen, vises også (med ✓) i Plan
    extra = [{"id": s["id"], "date": s["date"], "type": s["type"], "title": s["title"], "duration_min": s["duration_min"]}
             for s in db.sessions_between(start, end) if s["id"] not in linked]
    return {"start": start, "end": end, "plan": plan, "trips": db.trips_between(start, end),
            "has_next": has_next, "sessions": extra}


class TreadmillIn(BaseModel):
    description: str = Field("", max_length=1000)
    minutes: int = Field(ge=5, le=180)
    effort: int = Field(ge=1, le=10)


@app.post("/api/treadmill/plan")
def treadmill_plan(req: TreadmillIn) -> dict:
    """Lag et mølleopplegg (deler med fart og stigning) ut fra ønsket økt, tid og hardhet."""
    try:
        return treadmill.plan(req.description, req.minutes, req.effort, datetime.now(chat.TZ).date())
    except Exception as e:  # noqa: BLE001 – vis en forståelig melding i appen
        raise HTTPException(502, friendly_error(e))


@app.get("/api/routes")
def routes() -> dict:
    """Rutene fra klatreloggeren siste år (Progresjon → Ruter), og buldrefargene i rekkefølge."""
    since = (datetime.now(chat.TZ).date() - timedelta(days=366)).isoformat()
    return {"routes": db.logged_routes(since), "boulder_colors": climbing.boulder_colors()}


@app.get("/api/trackers")
def trackers() -> list[dict]:
    """Egne målinger med registreringer (Progresjon viser et kort per måling)."""
    return db.list_trackers()


@app.get("/api/trips")
def trips() -> list[dict]:
    return db.trips_between("0000-01-01", "9999-12-31")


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
    """Ukesbrev til hver bruker som er i gang (har passord og en API-nøkkel å bruke)."""
    log = logging.getLogger("uvicorn.error")
    for user in db.list_users():
        if not user["password_hash"] or not (user["api_key"] or user["is_admin"]):
            continue
        with db.as_user(user["id"]):
            try:
                result = report.generate_and_send()
                log.info("Ukesrapport for bruker %s: %s", user["id"], result["status"])
            except Exception:
                log.exception("Ukesrapporten feilet for bruker %s", user["id"])


# Til slutt: alt som ikke er /api/... serveres som statiske filer (nettsiden).
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
