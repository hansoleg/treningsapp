# Treningslogg

En personlig treningsapp for klatring, fingerbrett, styrke, løping og fjell.
Du chatter med en AI-trener som logger øktene dine, husker mål og skader,
og slår opp i treningshistorikken din før den gir råd.

## Kom i gang

```bash
cd ~/Desktop/Treningsapp
cp .env.example .env          # lim inn API-nøkkelen din i .env
.venv/bin/uvicorn app.main:app --reload
```

Åpne http://localhost:8000.

**På mobilen (samme wifi):** start med `--host 0.0.0.0`, finn Mac-ens IP
(`ipconfig getifaddr en0`) og åpne `http://<ip>:8000` på telefonen.
I Safari: Del → «Legg til på Hjem-skjerm».

Første gang på en ny maskin: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`.

## Arkitektur

```
 Mobil/nettleser                     Mac (server)                       Anthropic
┌──────────────┐  fetch /api/...  ┌──────────────────────┐  HTTPS   ┌──────────┐
│ static/      │ ───────────────▶ │ app/main.py (FastAPI)│ ───────▶ │ Claude   │
│  index.html  │ ◀─────── JSON ── │   ├─ ai.py           │ ◀─────── │ API      │
│  app.js      │                  │   ├─ db.py ──▶ data/trening.db (SQLite)
│  style.css   │                  │   └─ progression.py  │          └──────────┘
└──────────────┘                  └──────────────────────┘
```

| Fil | Ansvar |
|---|---|
| `app/main.py` | HTTP-endepunkter. Tynt lag som kaller de andre modulene. |
| `app/chat.py` | Chatten: systemprompt, verktøy og agent-løkka. |
| `app/ai.py` | Modellvalg, API-klient og datamodellen for en økt. |
| `app/db.py` | SQL-skjema og alle spørringer. |
| `app/progression.py` | Regler for «hva bør jeg løfte neste gang». |
| `static/` | Frontend: vanlig HTML/CSS/JS, ingen byggesteg. |

### Hvordan chatten virker
1. Du skriver en melding → `POST /api/chat`.
2. `chat.py` sender samtalen + en liste med **verktøy** til Claude:
   `log_sessions`, `delete_session`, `get_sessions`, `get_exercise_history`, `remember`, `forget`.
3. Vil Claude bruke et verktøy, kjører vi det i Python og sender resultatet tilbake.
   Dette gjentas til Claude svarer med tekst («agent-løkka»).
4. Alt lagres i `chat_messages`, og lagrede økter vises som kort med «Angre»-knapp.

**Minnet er databasen.** Vi sender ikke hele historikken hver gang. AI-en slår opp
det den trenger. I starten av hver samtale får den et kort sammendrag: lagrede
fakta (`memories`) + økter siste 14 dager + kjente øvelsesnavn. Etter 6 timer
uten aktivitet starter en ny samtale automatisk.

**Prompt caching** gjør at gjentatte deler (instruksjoner, verktøy, tidligere
meldinger) koster ~10 % fra andre kall og utover. Serverloggen viser tokens og
pris per melding.

## API

| Metode | Sti | Hva |
|---|---|---|
| GET | `/api/chat` | Pågående samtale |
| POST | `/api/chat` | `{text}` → svar + kort |
| POST | `/api/chat/new` | Start ny samtale |
| GET/DELETE | `/api/memories[/{id}]` | Langtidsminnet |
| POST | `/api/sessions` | Lagre bekreftede økter |
| GET | `/api/sessions` | Siste økter |
| DELETE | `/api/sessions/{id}` | Slett økt |
| GET | `/api/exercises` | Alle øvelsesnavn |
| GET | `/api/progress?name=…` | Historikk + forslag for én øvelse |

FastAPI lager automatisk interaktiv dokumentasjon på http://localhost:8000/docs.
Der kan du teste API-et direkte.

## Veikart
- [x] Logging, historikk, vektprogresjon
- [x] Chat med verktøy og langtidsminne
- [ ] Hosting i skyen med innlogging, så appen virker på trening
- [ ] Apple Helse-import via iOS-snarvei
- [ ] Mål, ukeplan og ukentlig oppsummering
