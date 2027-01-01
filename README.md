# Treningslogg

*English summary below · [norsk beskrivelse lenger ned](#norsk)*

A personal training app for climbing, fingerboard, strength and running, built around an AI coach.
I built it for my own training and it has been in daily use by two people since October 2026.

You talk to the coach (Claude) in a chat. It logs sessions, keeps a day-by-day weekly plan, remembers goals and
injuries, and looks up your history before giving advice. Structured loggers for strength, fingerboard, indoor
climbing (route by route), no-hangs and treadmill runs save sessions directly, and the Progress tab turns it all
into training load, weekly activity and progression per exercise.

| Log | Strength logger | Climbing logger | Session |
|---|---|---|---|
| ![Log](docs/screenshots/log.png) | ![Strength logger](docs/screenshots/strength.png) | ![Climbing logger](docs/screenshots/climb.png) | ![Session](docs/screenshots/detail.png) |

**How it works**

- **Agent loop with tool use:** the coach calls 27 tools (log sessions, set the plan, read exercise history, log tests,
  set goals, web search, and more). Each tool has a Pydantic model that gives both the JSON schema and validation,
  and replies are streamed to the app with Server-Sent Events.
- **Rules in code, judgement in the model:** training load (RPE × minutes in 7-day windows vs. the 4-week average),
  finger sessions per 6-hour window, progression suggestions and a check of every plan the coach writes (rest days,
  hard finger days 48 h apart) are plain Python the coach gets as input, so they are testable and explainable.
- **Context:** each conversation starts with a compact snapshot (profile, goals, plan, recent sessions, load, tests),
  plus short summaries of recent conversations and a coaching handbook written for the app.
- **Feedback loop:** a short weekly check-in form on Sundays, a "did you like this session?" tap and a
  "what has worked?" review that lines up training, check-ins and test results.
- **Stack:** FastAPI and SQLite on Fly.io (one small machine with a volume), vanilla JavaScript PWA with no build step,
  Anthropic API, multiple users with their own data and API key, weekly e-mail report, automatic backups, unit tests
  for the rules.

The rest of this README is the detailed (Norwegian) documentation I keep for myself.

---

<a id="norsk"></a>

## Norsk

En personlig treningsapp for klatring, fingerbrett, styrke, løping og fjell.
Du chatter med en AI-trener (Claude) som logger øktene dine, holder en
ukeplan, husker mål og skader, og slår opp i historikken
før den gir råd. Hver mandag kommer et ukesbrev på e-post med en oppsummering av uka som var.

Appen er en PWA (nettside som installeres på hjemskjermen) og kjører på [Fly.io](https://fly.io).

**Flere brukere:** hver bruker logger inn med e-post og passord, har sine egne data og
sin egen trener, og bruker sin egen Claude API-nøkkel. Eieren inviterer nye brukere
under Profil → Brukere (engangslenke der den nye lager passord og legger inn nøkkelen).

## Hva appen gjør

| Fane | Innhold |
|---|---|
| **Trener** | Chat. Treneren kan søke på nettet (maks 3 søk per svar) når du spør om forskning, felt, utstyr o.l., og oppgir kildene. En tom samtale har snarveier («Hva skal jeg gjøre i dag?», «Start fingerbrett», «Start styrkeøkt», «Jeg er syk»). Skriv «start mølleøkt» (eller «Start på mølle» på en løpeøkt i planen): beskriv økta, velg tid og hardhet, så lager treneren et opplegg med fart og stigning per del (ut fra mølletesten og løpeøktene); klokka teller ned for hver del (og blir oransje de siste sekundene før bytte), med totaltid under; fart og stigning vises stort med +/–, det piper før hver endring, og med telefonen på siden får du et liggende oppsett; og økta lagres som løping med distanse og høydemeter (justeringer i notatet). Skriv «start no hangs» for en tidtaker (10 s på / 20 s av × 20, eller 10 s / 50 s × 20 med beinmobilitet i pausene; grepene går på rundgang, lyd ved hvert heng, skjermen holdes på; lagres automatisk, med mobiliteten som egen økt – tiden deles likt, så en full økt med mobilitet blir 10 min no hangs + 10 min mobilitet – grepene og øvelsene kan treneren endre). Skriv «start styrkeøkt», «start fingerbrett» eller «start klatreøkt» (eller trykk «Start økta» på en økt i planen) for øktloggeren: før reps og kg sett for sett underveis, utfylt fra forrige gang (✓ gir nytt sett til og med sett 3); høyre/venstre for øvelser per hånd; kommentar per øvelse, og forrige kommentar vises når øvelsen legges til; stoppeklokke på fingerbrett. Klatreøkta (inne): starter i oppvarming (rutene teller ikke i Ruter inne; «Ferdig oppvarmet» når hoveddelen starter), så tau eller buldring, type økt, og hver rute med grad (eller farge) og toppet/ikke; lenke-knappen setter ruter gjort på rad uten pause på samme linje (6b → 6c → 6c+), og trykk på en rute bytter toppet/ikke. Kommentaren som vises er bare den fra forrige gang. Stoppeklokka på fingerbrett er stor og blir stående øverst. Økta får navn når den lagres. Snarveiene ligger også som en rad over skrivefeltet. Økta ligger lokalt til du trykker Ferdig, og treneren får beskjed med neste melding. Skriv hva du har gjort («max hangs 20mm 6x10s +16, pull-ups 4x6 +10») eller spør om råd. Legg ved bilder (opptil 6 per melding, f.eks. skjermbilde fra Tindeq eller klokka) med bildeknappen eller lim dem rett inn i tekstfeltet; de gjøres mindre i appen før de sendes. Svaret strømmes mens det skrives. Første gang du åpner appen fra søndag av, stiller treneren noen spørsmål om uka og justerer planen framover ut fra svarene. |
| **Plan** | Ukeplanen dag for dag fra i dag (det du har gjort står i Logg). Det du har gjort, vises med ✓ – også økter som ikke stod i planen; en økt ført i øktloggeren huker av et åpent punkt av samme type samme dag. Du kan bla fram til uker som har en plan eller en klatretur, maks 3 uker fram; mangler neste ukes plan når ukesoppfølgingen starter, lager treneren et utkast med en gang. Dagen i dag lyser svakt opp; sykedager vises som «Syk». På klatreturer (treneren lagrer sted og datoer når du forteller om turen) står bare stedet i planen; du logger som vanlig, og dagboka viser stedet over dagens økter. Hold inne på en økt og dra den til en annen dag; bryter det reglene for planen, vises et varsel. Treneren lager og tilpasser den; alle økter ligger på en dag (fleksible på mest sannsynlige dag – dra dem om nødvendig). Trykk på en økt for oppvarming, hoveddel, avslutning og tips. |
| **Progresjon** | Belastning (RPE × min, med varsel ved brå økning; bytt mellom Totalt og Fingre, søyler per uke med stiplet 4-ukers snitt), en Strava-aktig aktivitetsboks (velg totalt (alle økter), klatring (inkl. fingerbrett: tiden teller alltid, som egen økt bare fra 20 min; fingerbrett/styrke uten oppgitt tid får anslag 10 min + 3 min per sett), løping, fjelltur, ski, styrke eller mobilitet; tid per uke de siste 8 ukene som graf du kan trykke/dra i, tall for valgt uke (økter, tid, og distanse/høydemeter der det passer), og *Statistikk* med snitt per uke, i år og totalt; grader vises ikke – ruter logges i 8a.nu, og treneren holder nivået oppdatert i utøverprofilen), kort for klatring (tau fordelt på type, buldring som én del), *Ruter inne* (fra klatreloggeren: fliser med hardeste toppet per type – prosjekt, utholdenhet, volum; hard, brett, volum på buldring – der én type alltid er valgt, og stolper per grad der mørk del er toppet og lys er forsøk; flisene viser også antall runder på rad; med utholdenhet eller volum valgt viser radene rundene du har gått (f.eks. «6b+, 6b»), og stolpen hvor mange ganger – mørk del fullført, lys ikke fullført; flisene viser tyngste fullførte runde, og antall ruter der en runde på rad teller som én (lang) rute; tau/buldring og periode 30 dager / 3 måneder / i år; ute føres i 8a.nu), knapp for en totalvurdering fra treneren (all trening, mål og helse), øvelsene du har stjernemerket (★; før noe er valgt: de du har gjort minst to ganger siste 6 uker, resten under «Vis alle») med minigraf og forslag til neste vekt, kortet Fingre (tallet øverst er denne uka; Totalt = fingerøkter – klatring, fingerbrett og no hangs, der det som skjer innen 6 timer teller som én (økter fra appen får klokkeslett automatisk, treneren setter det når du nevner det; uten klokkeslett teller en dag som én) – med stiplet mål på 6 (mål 6–8 i uka); eller bare fingerbrett / no hangs; hvor mange økter per uke), *egne målinger* (bare for brukere som har bedt treneren om det, f.eks. falltrening: antall fall og nervøsitet – ett kort per måling med søyler per uke), testbatteriet (styrke i % av kroppsvekt og hvilken grad det typisk tilsvarer). |
| **Logg** | Treningsdagbok per dag. Øktene har faste titler («type · innhold», f.eks. «Tau · prosjekt · 7b», «Mølle · rolig · 3,3 km») laget av feltene, og står i den rekkefølgen de ble gjort. Trykk på en økt for et dagbokoppslag med øvelser og notater. Under Rediger kan du også endre datoen (planen oppdateres: punkt på gammel dag blir åpent igjen, punkt av samme type på ny dag hukes av); treneren gjør det samme med move_session. Øvelser som bare var oppvarming (f.eks. lette lifts før buldring) teller ikke i progresjonen; treneren skjønner det ut fra sammenhengen og spør ved tvil. Dager uten økter vises som hvile, eller «Syk» når du har vært syk: si det til treneren (den markerer dagene og legger opp en rolig vei tilbake), eller trykk på dagen og velg «Var syk». |
| **Profil** (ikon øverst, låst bak passordet) | Meny med *Slik bruker du appen* (kort innføring; vises automatisk første gang for nye brukere uten økter), egne sider for mål (med målprofil), utøverprofilen (grunnfakta, nivå, tester, styrker/svakheter, skader, rammer, preferanser, bli-kjent-samtale), *Øvelser jeg liker* (preferanser: treneren velger dem når de gjør samme jobb som et alternativ), *Senter og utstyr* (buldrefargene på senteret og kanten én-hånds-testene tas på), ukesbrev, konto (API-nøkkel, passord, last ned alle dataene dine som én JSON-fil, logg ut) og – for eieren – brukere. |

## Kjøre lokalt

```bash
cd ~/Desktop/Treningsapp
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt   # første gang
cp .env.example .env                                                 # legg inn ANTHROPIC_API_KEY
.venv/bin/uvicorn app.main:app --reload
```

Åpne http://localhost:8000. Lokalt er innlogging av (ingen `SESSION_SECRET`),
alt går som bruker 1, og data ligger i `data/trening.db`. FastAPI lager API-dokumentasjon på
http://localhost:8000/docs.

### Ideer og uttatte funksjoner

[docs/ideer-og-uttatt.md](docs/ideer-og-uttatt.md) samler funksjoner som er tatt ut (med commit, så de kan
hentes tilbake) og ideer som er vurdert, men ikke laget.

### Tester

Reglene (hva som teller som økt, anslag ut fra sett, belastning, planens kontroll, sykdom, turer,
oppvarming og egne målinger) har tester som kjører på en tom database i en midlertidig mappe:

```bash
.venv/bin/python -m unittest discover tests
```

Start en lokal testserver med tom `ANTHROPIC_API_KEY=`, ellers kan den automatiske ukesoppfølgingen
kalle Claude med nøkkelen i `.env`.

## Arkitektur

```
 iPhone (PWA)                      Fly.io (Stockholm)                     Anthropic
┌──────────────┐  /api/... (JSON)  ┌────────────────────────────┐  HTTPS  ┌──────────┐
│ static/      │ ────────────────▶ │ app/main.py  (FastAPI)     │ ──────▶ │ Claude   │
│  index.html  │ ◀── JSON / SSE ── │   chat.py    agent-løkka   │ ◀────── │ API      │
│  app.js      │                   │   db.py ──▶ /data/trening.db (SQLite, fast disk)
│  style.css   │                   │   report.py ──▶ iCloud SMTP ──▶ e-post
└──────────────┘                   └────────────────────────────┘
                     cron-job.org ──▶ POST /api/cron/weekly (mandag 07:00)
```

| Fil | Ansvar |
|---|---|
| `app/main.py` | HTTP-endepunkter, innlogging, strømming (SSE). Tynt lag over de andre modulene. |
| `app/chat.py` | Treneren: systemprompt (med håndboka), verktøy, agent-løkka og samtaleminne. |
| `app/ai.py` | Modellvalg, API-klient og datamodellen for en økt (Pydantic). |
| `app/db.py` | SQL-skjema, migreringer og alle spørringer. |
| `app/progression.py` | Vektprogresjon: toppsett per dag, forslag til neste vekt, visning av vekttype. |
| `app/climbing.py` | Klatring per økt: tid per type og hardeste grad (fransk skala / fargegrader). |
| `app/endurance.py` | Kondisjon (rolig/moderat/hard, høydemeter), mobilitet og no hangs. |
| `app/planning.py` | Kontroll av planen (hviledag, tunge fingerøkter tett, bein dagen etter lang tur – også over ukeskifter) og oversikt over planen framover. |
| `app/benchmarks.py` | Testbatteriet (max hang, lift, pull-up, kritisk kraft, mølletest): protokoller, % av kroppsvekt og referanser for styrke mot grad. |
| `app/users.py` | Brukere: passord (scrypt), signert innloggings-cookie, eier og invitasjoner. |
| `app/profile.py` | Utøverprofilen: faste seksjoner som treneren holder oppdatert og du kan redigere. |
| `app/trenerhandbok.md` | Trenerhåndboka: generelle prinsipper for alle typer klatremål. Ligger i treneren sin systemprompt. |
| `app/load.py` | Belastning (RPE × min) per uke, og forholdet siste 7 dager mot 4-ukers snitt – totalt og for fingrene (fingerbrett, no hangs og hard klatring fullt, volumklatring halvt). |
| `app/report.py` | Ukesbrevet: kjører treneren med en fast bestilling (bare oppsummering, endrer ikke planen) og sender e-post. |
| `static/` | Frontend: vanlig HTML/CSS/JS, ingen rammeverk eller byggesteg. |
| `scripts/test_smtp.py` | Tester e-postinnlogging lokalt. |

### Hvordan treneren virker

1. Meldingen din sendes til `POST /api/chat/stream`. Svaret kommer tilbake som
   Server-Sent Events, så teksten vises mens Claude skriver.
2. `chat.py` sender samtalen og en liste **verktøy** til Claude (`log_sessions`,
   `get_sessions`, `get_exercise_history`, `set_plan`, `set_notes`, `remember`,
   `set_goal`, `add_favorite` …).
3. Vil Claude bruke et verktøy, kjøres det i Python og resultatet sendes
   tilbake. Dette gjentas til Claude svarer med tekst («agent-løkka»).
4. Jobben kjører i en egen tråd, så den fullføres selv om telefonen mister
   forbindelsen.

**Minnet er databasen.** Treneren slår opp det den trenger. I starten av hver
samtale får den et sammendrag: utøverprofil, mål, *Øvelser jeg liker*, ukas
plan, klatre-/kondisjonssammendrag, økter siste 14 dager, og korte notater
fra samtalene siste 7 dager. En ny samtale starter etter 6 timer uten aktivitet.

**`PROMPT_VERSION`:** Claude binder tankeblokker til nøyaktig den systemprompten
og de verktøyene som gjaldt da de ble laget. Når de endres (ny versjon av
appen), starter en ny samtale automatisk. `drop_block` er sikkerhetsnett.

**Prompt caching** gjør at gjentatte deler koster ~10 % fra andre kall og
utover. Serverloggen viser tokens og pris per melding (`fly logs`).

### Datamodell (SQLite)

`sessions` (økter, med klatre- og kondisjonsfelt, RPE) → `exercises` (øvelser/sett) ·
`plan_items` (planen: dag eller «når som helst», koblet til økta som fullførte dem) · `goals` ·
`athlete_profile` · `tests` (testbatteriet) · `favorites` (Øvelser jeg liker) · `conversations` → `chat_messages` ·
`weekly_reports`, alle med `user_id` → `users`. Innlogget bruker settes per forespørsel
(`db.CURRENT_USER`), og alle spørringer filtrerer på den. Nye kolonner legges til med migreringer i `db.init_db()`
ved oppstart, så eksisterende data beholdes.

Bilder fra chatten ligger som filer i `DATA_DIR/images/<bruker-id>/`. I `chat_messages` lagres bare
filnavnet (`app_image`), og bildet legges inn igjen hver gang samtalen sendes til Claude (prompt caching gjør
det billig etter første gang).

## API

| Metode | Sti | Hva |
|---|---|---|
| POST | `/api/login` · `/api/logout` | Inn-/utlogging (e-post + passord, signert cookie) |
| GET / PATCH | `/api/me` | Innlogget bruker; bytt passord eller API-nøkkel |
| GET / POST / DELETE | `/api/users` | Eieren: list, inviter (gir lenke), slett |
| GET / POST | `/api/invite/{kode}` | Invitasjon: se e-post / lag passord + legg inn nøkkel |
| GET | `/api/chat` | Pågående samtale |
| POST | `/api/chat/stream` | Send melding (tekst + ev. bilder som base64-JPEG), svar som SSE |
| GET | `/api/images/{navn}` | Et av dine bilder fra chatten |
| GET | `/api/sessions` | Økter (nyeste først) |
| PATCH / DELETE | `/api/sessions/{id}` | Notat på økt / slett økt |
| PATCH | `/api/exercises/{id}` | Kommentar på øvelse |
| GET | `/api/week?start=` | Uka: plan (med dag) og loggede økter |
| POST | `/api/workout` | Lagre en økt fra øktloggeren (styrke/fingerbrett), ev. koblet til planen |
| PATCH | `/api/plan/{id}` | Flytt en økt til en annen dag i samme uke (gir nye regelbrudd som varsel) |
| GET | `/api/progress/overview` · `/api/progress?name=` | Øvelsesoversikt · én øvelse |
| PUT | `/api/pinned` | Stjernemerk en øvelse (vises i Progresjon) |
| GET | `/api/activity` | Aktivitetsboksen: uker og statistikk per aktivitet |
| GET | `/api/climbing` · `/api/endurance` · `/api/load` | Klatre-, kondisjons- og belastningskort |
| GET / POST / PATCH / DELETE | `/api/goals` | Mål (inkl. målprofil i notes) |
| GET / PUT | `/api/profile[/{key}]` | Utøverprofilen |
| GET / POST / DELETE | `/api/favorites` | Øvelser jeg liker |
| GET / DELETE | `/api/tests[/{id}]` | Testbatteriet |
| POST | `/api/report/send` | Lag og send ukesbrev nå |
| POST | `/api/cron/weekly` | Kalles av cron-job.org (egen nøkkel) |

## Drift (Fly.io)

```bash
fly deploy --ha=false --remote-only   # publiser ny versjon
fly logs                              # serverlogg (tokens, verktøykall, feil)
fly secrets list                      # hemmeligheter (verdiene vises aldri)
```

Hemmeligheter settes med `fly secrets set NAVN=verdi` (hold hele kommandoen på
én linje):

| Navn | Hva |
|---|---|
| `ANTHROPIC_API_KEY` | Eierens Claude-nøkkel (andre brukere legger inn sin egen i appen) |
| `APP_PASSWORD` / `SESSION_SECRET` | Eierens første passord (byttes i appen) og nøkkelen som signerer cookies. Appen nekter å starte på Fly uten disse. |
| `SMTP_USER` / `SMTP_PASSWORD` | iCloud-adresse + app-spesifikt passord. Ukesbrevene sendes herfra til hver brukers e-post, og dette er også eierens innloggings-e-post. |
| `CRON_SECRET` | Nøkkelen cron-job.org sender i `Authorization: Bearer …` |

Databasen ligger på en fast disk (`/data`) med daglige snapshots hos Fly.
Serveren stopper når den ikke brukes og starter ved neste besøk.

**Kostnad:** Fly ca. 2–20 kr/mnd. Claude (Sonnet 5.5) ca. 1–2 øre per melding,
ca. 5 øre per ukesbrev.

## Feilsøking

- **Tastatur/layout på iPhone:** trykk 5 ganger på overskriften for målemodus
  (viser skjerm- og viewport-tall).
- **E-post feiler:** `.venv/bin/python scripts/test_smtp.py`.
- **Treneren svarer ikke:** sjekk `fly logs` og at API-nøkkelen ikke er utløpt.
