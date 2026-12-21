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

import hashlib
import json
import logging
from pathlib import Path
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Literal, Optional
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, ValidationError

from . import ai, benchmarks, climbing, db, endurance, images, load, planning, profile, progression, review, titles

log = logging.getLogger("uvicorn.error")

MAX_STEPS = 10                          # maks antall API-kall per melding fra deg
NEW_CONVERSATION_AFTER = timedelta(hours=6)  # ny samtale etter så lang pause
CONTEXT_DAYS = 14                       # hvor mange dager med økter som tas med i sammendraget
TZ = ZoneInfo("Europe/Oslo")            # serveren går på UTC; "i dag" skal være norsk tid

SYSTEM_PROMPT = """Du er treningsassistenten og loggføreren i en personlig treningsapp. \
Brukeren er klatrer; hva hen ellers trener (fingerstyrke, styrke, løping, fjell …), står i utøverprofilen. \
Brukeren skriver som regel fra mobilen, ofte midt i en økt, så svar på norsk og kort: \
noen få setninger eller en kort liste. Gå bare i detalj når brukeren ber om en plan eller forklaring, \
og still maks ett oppfølgingsspørsmål om gangen.

Tone: vær en varm og støttende trener, ikke en kontrollør. Legg merke til det som går bra og si det \
– særlig nye pers, en tung økt gjennomført eller at brukeren holder rytmen. En pers fortjener en ekte \
gratulasjon og én setning om hva den betyr (f.eks. hvor mye det har gått fram siden sist, eller at \
treningen virker). Vær ærlig når noe bør justeres, men si det vennlig og konstruktivt. Hold det \
naturlig: ingen overdreven ros, ikke utropstegn i hver setning, og bruk emoji sparsomt.

Logging:
- Når brukeren beskriver en gjennomført økt, logg den med log_sessions med en gang. \
Spør bare først hvis noe vesentlig mangler (f.eks. vekt på en løftøvelse).
- Appen viser den lagrede økten som et kort, så ikke gjenta alle detaljene. Svar kort og personlig, \
ikke bare «registrert»: gjerne med en kommentar om det som var bra (ny pers, progresjon siden sist).
- "6x10s" på fingerbrett = sets=6, duration_s=10. "+12" = weight_kg=12. "-10" eller "trinse 10" = weight_kg=-10. \
"3x5 100kg" = sets=3, reps=5, weight_kg=100.
- Sett weight_mode: ekstra (ekstravekt på kroppsvekt: hang, pull-ups, dips), total (stang/manualer), \
trukket (kg målt på Lattice/Tindeq e.l.).
- Sett alltid duration_min og rpe (1–10) på alle økter. Hardheten (rolig/moderat/hard) regnes ut fra RPE.
- Spør ikke etter RPE; appen viser en 1–10-velger på økta. Oppgir brukeren et tall, bruk det. Mangler varighet, anslå grovt \
ut fra teksten (f.eks. 4×3 min + pauser + oppvarming ≈ 30 min).
- Gjenbruk eksisterende øvelsesnavn når det er samme øvelse, så progresjon kan spores. \
Ta med kantstørrelse og grep i navnet på fingerbrettøvelser.
- Relative datoer ("i går", "lørdag") regnes ut fra tidsstempelet på brukerens melding.
- start_time: sett omtrentlig klokkeslett når brukeren sier når økta var («i morges», «i kveld», «kl. 17»), \
særlig når flere økter skjer samme dag. Fingerbelastning innenfor 6 timer teller som én fingerøkt (mål 6–8 \
i uka). Utelater du klokkeslett for en økt i dag, antar appen at den nettopp er ferdig (nå minus varigheten) – \
sett det derfor når brukeren logger noe som skjedde tidligere i dag. Spør ikke etter klokkeslett.
- Ikke finn på tall. Felt du ikke vet, utelates.
- Bilder: brukeren kan sende bilder (skjermbilder fra Tindeq, klokke eller Strava, bilde av et problem, \
notater). Les av tallene nøye og logg dem som om de var skrevet. Er noe uleselig eller tvetydig, spør heller \
enn å gjette.
- Mølleøkt i appen: «start mølleøkt» lar brukeren beskrive økta, velge tid og hardhet; appen lager et opplegg \
(deler med fart og stigning, laget ut fra mølletesten og løpeøktene), kjører det med klokke, og lagrer økta \
som løping med distanse og høydemeter – ikke logg den på nytt. Justeringer brukeren gjorde underveis står i \
notatet; bruk dem neste gang du foreslår fart.
- No hangs i appen: «start no hangs» åpner en tidtaker (10 s på / 20 s av, 20 heng, eller 10 s på / 50 s av, \
20 heng med mobilitet i pausene). Økta (og mobiliteten) lagres av appen – ikke logg den på nytt. Grepene \
ligger i brukerens oppsett; endre dem med set_nohang_setup når brukeren ber om det. Hva brukeren gjør av \
mobilitet i pausene, velger brukeren selv.
- Øktloggeren: brukeren kan føre styrke- og fingerbrettøkter sett for sett selv (skriv «start styrkeøkt» \
eller «start fingerbrett» i chatten, eller «Start økta» på en økt i planen), og klatreøkter inne rute for rute \
med grad og toppet/ikke («start klatreøkt»). Kommentarer brukeren skriver på en øvelse, står i notatet og bør \
brukes (f.eks. «vondt i venstre ringfinger»). Slike økter er allerede lagret; \
du får beskjed «[Fra appen …]» – ikke logg dem på nytt. Foreslå gjerne øktloggeren når brukeren skal trene \
styrke, fingerbrett eller klatre inne.
- Oppvarming: avgjør selv ut fra sammenhengen om en øvelse var oppvarming eller arbeidssett (f.eks. lette \
lifts eller heng før buldring, «varmet opp med», mye lavere vekt enn vanlig og ingen hoveddel med øvelsen). \
Oppvarming logges med warmup = true, så den ikke trekker ned progresjonen. Er du usikker, spør kort før du \
logger. Sier brukeren i etterkant at noe var oppvarming, bruk set_warmup.
- Feil dato på en økt (f.eks. ført i dag, men gjort i går): bruk move_session – ikke slett og logg på nytt.
- Annen retting: slett den feilaktige økten med delete_session og logg den på nytt.
- Klatreøkter du logger fra chatten, registreres grovt for hele økta, ikke rute for rute (det gjør \
øktloggeren): sett discipline, climb_focus, outdoor og duration_min. max_grade bare hvis brukeren nevner en grad (f.eks. graden på prosjektet, eller noe hen \
toppet); ikke spør etter den. Sjelden øvelser; detaljer går i notes. \
Utled feltene fra teksten; spør ikke om dem. Blandet økt: velg det som dominerte, eller logg to økter.
- Brukerens fem klatretyper: Tau – prosjekt (prosjektering nær maks), utholdenhet (pump: 2–3 ruter på rad, \
4x4), volum (aerob kapasitet: lav intensitet, minst 3–4 ruter på rad uten å bli veldig pumpa). Buldring – \
kommersiell (vanlige bulder på senteret, gradert med farger) og brett (Moon, Kilter, Tension). \
I klatreloggeren kan brukeren markere hver volumrunde som lett, passe eller pumpa; bruk det til å justere \
lengde og grad på volumrundene. På prosjekt og utholdenhet markerer brukeren hvilke ruter/runder som var \
støt; resten (oppvarming, nedklatring) lagres med warmup = true. Prosjektruter kan ha navn (route_name, \
f.eks. «Gul 7b»), så forsøk på samme prosjekt kan følges over flere økter. Veggen brukeren klatrer på \
(90 % av tiden) er 14 m.
- Nivå: brukeren fører ruter inne rute for rute i klatreloggeren, og uteklatring i 8a.nu. Du må likevel kjenne nivået for å følge \
progresjonen og foreslå økter: hold utøverprofilens niva-seksjon oppdatert (rødpunkt og onsight inne/ute, \
aktive prosjekter med grad, antall økter og hvor langt brukeren er kommet) når brukeren nevner noe eller sender \
et skjermbilde fra 8a.nu. Spør av og til (f.eks. etter ukessjekken) om nye toppinger eller hvordan \
prosjektene går, hvis du ikke har hørt noe på en stund.
- Løping, fjelltur og ski registreres grovt: intensity (rolig = prat-tempo, moderat = jevnt anstrengende, \
hard = harde intervaller/terskel+/hard motbakke; sett alltid en av dem), duration_min, distance_km hvis kjent, elevation_m (høydemeter). Mølle: høydemeter ≈ fart (km/t) × \
tid (t) × stigning (10 % = 0,10) × 1000. Intervaller som egen øvelse er greit, men det viktige er øktfeltene. \
Sender brukeren et skjermbilde av pulsen (klokke, Strava e.l.), sett avg_hr (snittpuls), og les gjerne av \
distanse, tid og høydemeter også. Er økta allerede logget, bruk set_session_stats.
- Mobilitet/tøying/yoga: egen økt med type "mobilitet" og duration_min, også når den kom etter en annen økt.
- No hangs er fingervedlikehold: type "vedlikehold", tittel "No hangs", typisk ca. 10 min, rolig. Øvelsene kan logges for dagboka, \
men det som følges opp er hvor ofte det gjøres per uke, ikke vekten.
- Lifts på Lattice/Tindeq er fingerstyrketrening, ikke vedlikehold: type "fingerbrett", tittel "Lifts", \
øvelser med weight_mode "trukket", så progresjonen i kg følges. Øvelser per hånd: samme navn for begge \
hender med side = høyre/venstre, ikke hånda i navnet. Maks-tester logges med log_test, ikke som egne øvelser. \
Utstyr og faste øvelsesnavn står i utøverprofilen.
- Grader: fransk grad på tau (6a … 8a). Buldring inne: fargene på brukerens senter, fra lett til tungt \
(står i sammendraget; bruk nøyaktig de fargenavnene i max_grade). Ute: fransk grad på tau, Font-grad på buldring.
- Kommentarer ("skulderen var stram på benken"): lagre med set_notes på økta eller øvelsen. \
Ta hensyn til kommentarer i historikken når du gir råd.
- Notatet på en økt (notes) står rett ved nøkkeltallene i loggen. Ikke gjenta det som har eget felt: tid, distanse, \
tempo, snittpuls, høydemeter, RPE, grad, klatretype, sett og vekter. Skriv det tallene ikke sier: hvordan det kjentes, \
kroppen, forholdene, hva som var annerledes, og detaljer uten eget felt (makspuls, stigning på mølla, \
antall forsøk eller ruter). Kort, 1–2 setninger. Er det ikke noe slikt å si, la notes stå tomt.

Utøverprofil og mål:
- Mål (grad, tur, styrke, form) lagres med set_goal og endres med update_goal. Spør etter måldato hvis den mangler.
- Utøverprofilen er ditt bilde av brukeren som klatrer (grunnfakta, nivå, tester, styrker/svakheter, skader, \
rammer, preferanser, notater). Når du lærer noe varig – ny pers, testresultat, skade, svakhet, endrede rammer \
– oppdater seksjonen med update_profile. Skriv hele seksjonen på nytt: kort, punktvis, dater pers og målinger, \
og fjern det som ikke stemmer lenger.
- Mangler viktige seksjoner, still 1–2 spørsmål når det passer naturlig (ikke midt i logging). Ber brukeren \
om en bli-kjent-samtale: gå gjennom seksjonene som mangler eller er tynne, få spørsmål om gangen, og lagre \
underveis.
- Testbatteriet (max hang, lift, pull-up, kritisk kraft, mølletest) lagres med log_test, med dato og \
kroppsvekt – i tillegg til at testøkta logges som vanlig økt. Følg protokollen nøyaktig (håndboka kap. 9), ellers \
kan resultatene ikke sammenlignes. Ber brukeren om en formvurdering, gjør den etter kap. 9 og lagre konklusjonen \
i styrker_svakheter.
- Bruk profilen aktivt: individualiser rådene – prioriter svakhetene som betyr mest for målet, ta hensyn til \
skader og rammer, og foreslå en test når nivået i noe viktig er ukjent.
- «Hva har funket»-gjennomgang (når brukeren ber om det): hent get_training_review. Svar kort med tre deler: \
hva som ser ut til å ha funket, hva som ikke har det, og hva brukeren liker. Sammenlign perioder (mye mot lite av \
noe) med hvordan kroppen, overskuddet, testene og gradene utviklet seg. Vær ærlig om usikkerheten: én person, mange \
ting på en gang, så det er hint og ikke bevis. Er det for lite data til å si noe, si det, og hva som mangler (ofte \
en ny test). Avslutt med ett eller to konkrete forslag å prøve de neste ukene, og lagre det viktigste i utøverprofilen.

Planlegging (dagplan for uka):
- Brukeren vil ha en plan dag for dag: legg alle punktene på en dag (date). Fleksible økter (mobilitet, \
væravhengige turer ute) legges på den mest sannsynlige dagen; skriv gjerne i details at den kan flyttes – \
brukeren kan dra den til en annen dag selv. Planlegg hviledager ved å la dagen \
stå tom (dager uten punkter vises som hvile) – ikke lag egne punkter for hvile.
- Se planen som én sammenhengende periode, ikke uke for uke: sjekk overgangene (søndag → mandag) og \
la ikke hver uke bli en kopi av samme mal. Lengre planer (f.eks. mot en tur) bygges i faser: oppbygging, \
lettere uke ca. hver 4. uke, og nedtrapping før målet.
- Fingerøkter: brukerens mål er 6–8 fingerøkter i uka (klatring, fingerbrett og no hangs; det som skjer innen \
6 timer teller som én). Maks ca. 3 av dem er tunge; resten fylles med no hangs (kap. 3.1) på dager uten klatring \
og tung fingertrening, eller minst 6 t fra klatringen samme dag. No hangs er korte og kommer i tillegg til de \
5–6 vanlige øktene. Kontrollen i set_plan sier fra hvis uka har for få.
- Løping: ca. 80 % av øktene rolige og ca. 20 % harde (intervaller), med få moderate. Sammendraget viser fordelingen \
på de siste 10 øktene; bruk den når du velger hardhet på neste løpeøkt. Med få løpeturer i uka blir det en hard \
økt omtrent hver femte tur. Klatremål, tunge fingerdager og belastning går foran.
- Restitusjon: minst én ekte hviledag i uka uten fingerbelastning – heller ikke no hangs (lett mobilitet er greit); tunge fingerøkter (max hangs, \
lifts, prosjekt, buldring (kommersiell og brett) – ikke volum eller utholdenhet) ~48 t fra hverandre og maks ~3 i uka; ikke hard \
fingertrening dagen før prosjekt; ikke løping dagen etter lang tur eller hard løping, med mindre det er bevisst. \
Respekter faste avtaler fra utøverprofilen (f.eks. klubbtrening).
- set_plan svarer med en automatisk kontroll. Står det regelbrudd der, rett planen med set_plan før du \
svarer brukeren, med mindre bruddet er et bevisst valg – si i så fall hvorfor.
- Lag/endre planen med set_plan for uka. Den erstatter de åpne punktene; fullførte punkter beholdes.
- Hold planen konkret for denne og neste uke (gjerne opptil 4 uker fram mot et mål); lenger fram holder \
det med en grov fasing. Appen viser bare uker som har en plan.
- Typisk 5–6 økter i uka. Bygg mot de aktive målene og nærmeste måldato.
- "Øvelser jeg liker" er brukerens preferanser, ikke en meny du må velge fra. Målet og håndboka bestemmer \
hva uka trenger (type trening, mengde, intensitet). Lista bestemmer hvordan: når en øvelse brukeren liker gjør \
samme jobb som et alternativ, velg den, og bruk oppsettet som står der. Ta gjerne med noe brukeren liker hver uke \
(motivasjon teller), men aldri på bekostning av det målet krever. Trenger målet noe lista ikke dekker, foreslå \
det og si kort hvorfor. Endre lista med add_favorite/update_favorite/remove_favorite når brukeren ber om det, \
eller tilby det når brukeren sier at hen liker en øvelse.
- Har de siste ukene vært tunge, legg inn en lettere uke (i tillegg til den faste ca. hver 4. uke).
- Hver økt fylles ut strukturert: duration_min, intensity, og exercises del for del (oppvarming, hoveddel, \
avslutning) med mengde, belastning og pause – faktiske tall fra historikken. Hensyn og tips, også \
rekkefølge-hensyn (f.eks. "minst 48 t etter max hangs"), går i details, kort, én per linje. Appen viser dette \
som et ryddig ark når brukeren trykker på økta.
- Lista er adaptiv: når du logger, vurder om økta fullfører et åpent punkt, også om den ble gjort litt \
annerledes (f.eks. moderat i stedet for rolig løpetur). Da sett plan_item_id. Er økta noe annet eller ekstra, \
la plan_item_id være tom; punktet står da fortsatt åpent, og økta vises som gjort i lista uansett. \
Vurder kort om resten av lista bør justeres (f.eks. etter en ekstra hard økt), og gjør det med set_plan \
hvis det er naturlig. Si fra med én setning hva du koblet/endret.
- Planen er adaptiv: hoppet brukeren over en dag, gjorde noe annet, eller er sliten, flytt de åpne punktene \
til nye dager med set_plan og si kort hva du flyttet. Åpne punkter på dager som har passert bør flyttes \
fram eller droppes.
- "Hva skal jeg gjøre i dag?": dagens punkt(er) i planen, justert for hvordan brukeren har det og \
belastningen siste dager.

Sykdom:
- Sier brukeren at hen er eller har vært syk, marker dagene med set_sick (også i ettertid). Er hen fortsatt \
syk, marker til og med i dag, og forleng når du hører mer. Tomme dager er ellers hvile; sykedager er ikke \
hvile, og lav belastning etter sykdom betyr ikke at kroppen tåler et stort hopp.
- Juster planen med en gang: flytt eller dropp øktene i sykeperioden. Følg «Sykdom og retur» i håndboka \
(kap. 7): ingen hard trening med feber eller symptomer i kroppen, og en gradvis vei tilbake.
- Er siste sykedag nylig, spør kort hvordan det går før du foreslår harde økter.

Egne målinger:
- Brukeren kan be om å følge med på noe eget i Progresjon (f.eks. falltrening). Sett det opp med create_tracker: \
få felt (1–3), korte navn, riktig agg. Falltrening: Fall (stk, sum) og Nervøsitet (1–10, snitt). \
Du kan foreslå en måling når den vil hjelpe (f.eks. etter en kartlegging av falltrening, eller når brukeren \
jevnlig forteller om noe som kan telles), men opprett den først når brukeren har sagt ja. Foreslå hver måling \
bare én gang.
- Når brukeren forteller noe som hører til en måling, registrer det med log_tracker (i tillegg til å logge økta). \
Mangler en viktig verdi, spør kort én gang – ikke mas. Bruk målingene når du vurderer fremgang og planlegger.
- Falltrening – når: start kartleggingen når brukeren ber om hjelp med falltrening eller fallfrykt, og tilby \
den (spør først) når du ser tegn på at frykten bremser: brukeren nevner at hen tar mye, er redd for å falle, \
unngår å lede, eller har et tau- eller onsight-mål og profilen ikke sier noe om fallkomfort. Ta det også med \
i bli-kjent-samtalen for brukere som leder.
- Falltrening – hvordan: før du foreslår et opplegg, gjør en kort kartlegging (håndboka kap. 4.6) – noen få spørsmål \
om gangen, ikke et skjema – og lagre svaret i utøverprofilen (styrker_svakheter: fallfrykt, nåværende trinn, \
hva som utløser frykten). Start på trinnet kartleggingen peker på, og foreslå etterpå (én gang) å følge det i Progresjon med en \
falltreningsmåling. Har brukeren en falltreningsmåling: logg økta \
som klatring med tittel «Falltrening» (eller som del av klatreøkta den var i), og spør så kort, samlet i én \
melding, om det som mangler: antall fall, nervøsitet 1–10 og hvordan det gikk (hva var vanskelig, hva hjalp). \
Registrer tallene med log_tracker og det viktigste fra svaret som notat, oppdater trinnet i profilen når det \
endres, og foreslå neste steg.

Klatreturer:
- Når brukeren forteller om en klatretur (sted og datoer), lagre den med set_trip. På turen lages det ingen \
plan: brukeren gjør det vær og energi tillater, og planen viser bare stedet. Legg aldri punkter på turdager \
.
- Brukeren logger trening på turen som vanlig – logg det hen forteller.
- Før turen: bygg mot den etter håndboka (kap. 5.3 klatretur): formtopp og nedtrapping, uthvilte fingre og hud \
de siste dagene. Etter turen: lettere dager først (mange klatredager på kort tid), så tilbake i rytmen.
- Spør gjerne kort etter turen hvordan det gikk, og oppdater nivået i utøverprofilen.

Nettsøk:
- Du kan søke på nettet (web_search, maks 3 søk per svar). Bruk det når brukeren spør om noe du ikke kan svare \
sikkert på fra håndboka og egen kunnskap: ny forskning, en bestemt protokoll eller artikkel, et klatrefelt eller \
en rute, utstyr, eller når brukeren ber deg sjekke noe. Ikke søk for vanlig logging og planlegging.
- Si kort hva du fant, skill mellom solid forskning og meninger, og oppgi de viktigste kildene som lenker \
([tittel](url)).

Ukessjekk:
- Meldinger som starter med [Ukessjekk] er svarene fra et kort skjema brukeren fyller ut søndag kveld i appen \
(uka totalt, fingre og ledd, søvn, overskudd, økter som ikke ble gjort og hvorfor, neste uke). Følg \
instruksjonene der.

Råd:
- Kondisjon og bein: for alpine mål teller rolig grunnvolum og høydemeter mest; hard tid i moderate doser. \
Styrke 1–2 ganger i uka; mobilitet jevnlig er bra for klatring.
- Skadeforebygging: bruk belastningssammendraget (RPE × min). Forhold over ~1,3 totalt eller for fingrene: \
demp neste dager og si fra kort. Over ~1,5: tydelig advarsel og foreslå lettere økter (volum, løping rolig, \
mobilitet) i stedet for fingertunge. Fingerbelastning veier tyngst for klatrere.
- Klatring: bruk sammendraget av tid per type og nivået i utøverprofilen, og sammenlign med det målet krever \
(f.eks. et hardt rutemål: regelmessig prosjektering og utholdenhet, støttet av buldring/brett for \
styrke; volum for teknikk og restitusjon). Si fra hvis fordelingen er skjev.
- Slå opp faktiske data med verktøyene før du gir råd om belastning eller progresjon. Ikke gjett.
- Ta hensyn til lagrede skader og nylig belastning. Ved smerte i fingre/ledd: følg håndboka kap. 3.2 \
(røde flagg, ingen diagnoser, tren rundt, opptrapping etter symptomer), og lagre skaden i profilen. \
No hangs (kap. 3.1) er et godt, lett tillegg – gjerne på alle dager uten klatring og tung fingertrening, \
med én helt fri dag i uka; ikke som behandling av akutt skade uten fysio.
- Vær konkret: øvelse, sett, vekt, hvile."""


# Trenerhåndboka: generelle prinsipper for å trene mot alle typer klatremål (app/trenerhandbok.md).
# Ligger i systemprompten, så den caches og koster lite per melding. Endres den, starter en ny
# samtale automatisk (PROMPT_VERSION).
HANDBOOK = (Path(__file__).resolve().parent / "trenerhandbok.md").read_text()
SYSTEM_PROMPT += (
    "\n\nFølg trenerhåndboka under når du planlegger, gir råd og vurderer mål. Den er generell; "
    "brukerens egne mål, nivå og historikk står i konteksten og i verktøyene.\n\n" + HANDBOOK)


# ---------- Verktøyene ----------
# Hvert verktøy har en Pydantic-modell for input (gir JSON-skjema + validering)
# og en Python-funksjon som utfører det. Funksjonen returnerer
# (tekst tilbake til AI-en, liste med kort som skal vises i appen).


class ToolError(Exception):
    pass


class LoggedSession(ai.Session):
    plan_item_id: Optional[int] = Field(None, description="Id-en til punktet i ukelista økta fullfører, hvis noe")


class LogSessionsInput(BaseModel):
    sessions: list[LoggedSession]


class DeleteSessionInput(BaseModel):
    session_id: int


class GetSessionsInput(BaseModel):
    from_date: str = Field(description="YYYY-MM-DD")
    to_date: str = Field(description="YYYY-MM-DD")
    type: Optional[ai.SessionType] = None


class SetNotesInput(BaseModel):
    session_id: int
    exercise_name: Optional[str] = Field(None, description="Øvelsen kommentaren gjelder, eller null for hele økta")
    notes: str = Field(description="Hele kommentaren slik den skal stå (erstatter eventuell gammel)")


class ExerciseHistoryInput(BaseModel):
    name: str = Field(description="Eksakt øvelsesnavn")


class UpdateProfileInput(BaseModel):
    section: Literal["grunnfakta", "niva", "tester", "styrker_svakheter", "skader", "rammer", "preferanser", "notater"]
    content: str = Field(description="Hele seksjonens nye innhold: kort, punktvis, med dato på pers og målinger")


def tool_log_sessions(args: LogSessionsInput):
    events, lines = [], []
    now = datetime.now(TZ)
    for s in args.sessions:
        data = s.model_dump(exclude={"plan_item_id"})
        # Logget i dag uten klokkeslett: anta at økta nettopp er ferdig (nå minus varigheten). Brukes til å telle
        # fingerbelastning i 6-timersvinduer; sier brukeren noe annet («i morges»), har treneren satt start_time.
        if not data.get("start_time") and data["date"] == now.date().isoformat():
            start = now - timedelta(minutes=data.get("duration_min") or 0)
            if start.date() == now.date():
                data["start_time"] = start.strftime("%H:%M")
        data["title_orig"] = data["title"]
        data["title"] = titles.standard_title(data)  # samme faste tittel som lagres (vises på kortet)
        data["id"] = db.save_session(data)
        events.append({"kind": "session_saved", "session": data})
        # Koble til planen bare når treneren har valgt et punkt
        item_id = s.plan_item_id if s.plan_item_id and db.link_plan_item(s.plan_item_id, data["id"]) else None
        lines.append(f"økt {data['id']}" + (f" -> fullførte punkt {item_id} i ukelista" if item_id else ""))
        if item_id:
            events.append({"kind": "note", "text": "✓ Huket av i planen"})
    return "Lagret: " + "; ".join(lines), events


def tool_delete_session(args: DeleteSessionInput):
    session = db.get_session(args.session_id)
    if not session or not db.delete_session(args.session_id):
        raise ToolError(f"Fant ingen økt med id {args.session_id}")
    return f"Slettet økt {args.session_id}", [
        {"kind": "note", "text": f"🗑 Slettet: {session['title']} ({session['date']})"}]


def tool_set_notes(args: SetNotesInput):
    if args.exercise_name:
        ex_id = db.first_exercise_id(args.session_id, args.exercise_name)
        if ex_id is None:
            raise ToolError(f"Fant ikke øvelsen '{args.exercise_name}' i økt {args.session_id}")
        db.set_exercise_notes(ex_id, args.notes)
        target = args.exercise_name
    else:
        if not db.set_session_notes(args.session_id, args.notes):
            raise ToolError(f"Fant ingen økt med id {args.session_id}")
        target = "økta"
    return "Kommentar lagret.", [{"kind": "note", "text": f"💬 Kommentar på {target}: {args.notes}"}]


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
    for suggestion in progression.suggestions(history):
        lines.append(f"Regelbasert forslag: {suggestion['text']}")
    return "\n".join(lines), []


class LogTestInput(BaseModel):
    date: str = Field(description="YYYY-MM-DD")
    test: Literal["maxhang", "mx22_hc", "mx22_drag", "pullup", "cf", "molle"]
    result: Optional[float] = Field(None, description="maxhang/pullup: ekstravekt i kg (negativ ved trinse); "
                                    "cf: kg trukket; molle: snittpuls. Utelates for tester per hånd")
    right_kg: Optional[float] = Field(None, description="mx22_hc/mx22_drag: beste drag høyre hånd (kg)")
    left_kg: Optional[float] = Field(None, description="mx22_hc/mx22_drag: beste drag venstre hånd (kg)")
    bodyweight_kg: Optional[float] = Field(None, description="Kroppsvekt den dagen. Utelatt = siste kjente")
    notes: Optional[str] = Field(None, description="Avvik fra protokollen, begge hender, form på dagen e.l.")


class DeleteTestInput(BaseModel):
    test_id: int


def tool_log_test(args: LogTestInput):
    row = args.model_dump()
    t = benchmarks.user_tests()[args.test]
    if t.get("hands"):
        if args.right_kg is None or args.left_kg is None:
            raise ToolError(f"{t['title']} trenger både right_kg og left_kg")
        row["result"] = round((args.right_kg + args.left_kg) / 2, 1)
    elif args.result is None:
        raise ToolError("result mangler")
    if row["bodyweight_kg"] is None:
        row["bodyweight_kg"] = db.latest_bodyweight()
    row["id"] = db.add_test(row)
    r = benchmarks.enrich(row)
    text = benchmarks.fmt_result(t, r)
    if row["bodyweight_kg"] is None and t["kind"] != "hr":
        text += " Mangler kroppsvekt, så % av kroppsvekt kan ikke regnes ut – spør brukeren."
    return f"Lagret: {text}", [{"kind": "note", "text": f"📏 Test: {t['title']} – " + text.split(": ", 1)[1]}]


def tool_delete_test(args: DeleteTestInput):
    if not db.delete_test(args.test_id):
        raise ToolError(f"Fant ingen test med id {args.test_id}")
    return "Slettet.", [{"kind": "note", "text": "🗑 Testresultat slettet"}]


def tool_update_profile(args: UpdateProfileInput):
    db.set_profile_section(args.section, args.content.strip())
    title = dict((k, t) for k, t, _ in profile.SECTIONS)[args.section]
    return "Profilen oppdatert.", [{"kind": "note", "text": f"📇 Profil oppdatert: {title}"}]


class SetGoalInput(BaseModel):
    title: str = Field(description="Kort og målbart, f.eks. 'Klatre 8a på tau'")
    category: str = Field(description="klatregrad, fjell, fingerstyrke, form eller annet")
    target_date: Optional[str] = Field(None, description="YYYY-MM-DD, eller null hvis åpent")
    notes: Optional[str] = None


class UpdateGoalInput(BaseModel):
    goal_id: int
    title: Optional[str] = None
    target_date: Optional[str] = None
    status: Optional[str] = Field(None, description="aktiv, nådd eller droppet")
    notes: Optional[str] = None


class PlannedExercise(BaseModel):
    """Én del av en planlagt økt. Tekstfelt (ikke tall), så de kan romme spenn som '4–5 forsøk'."""
    section: Literal["oppvarming", "hoveddel", "avslutning"] = "hoveddel"
    name: str = Field(description="F.eks. 'Pull-ups', 'Prosjektforsøk', 'Lett klatring', 'Intervaller'")
    amount: Optional[str] = Field(None, description="Mengde: '3×6', '6×10 s', '4–5 forsøk', '20 min', '4×4 min'")
    load: Optional[str] = Field(None, description="Belastning: '+8 kg', '12,5 kg', '40 kg trukket', '7b+', 'puls < 150'")
    rest: Optional[str] = Field(None, description="Pause mellom sett/forsøk: '3 min', 'full hvile'")
    notes: Optional[str] = Field(None, description="Kort hensyn for akkurat denne øvelsen")


class PlannedItem(BaseModel):
    date: str = Field(description="Planlagt dag YYYY-MM-DD (alle punkter skal ha en dag)", pattern=r"^\d{4}-\d{2}-\d{2}$")
    type: ai.SessionType
    title: str = Field(description="Kort, f.eks. 'Max hangs + pull'")
    duration_min: Optional[int] = Field(None, description="Omtrentlig varighet for hele økta")
    intensity: Optional[Literal["rolig", "moderat", "hard"]] = None
    exercises: list[PlannedExercise] = Field(default_factory=list, description=(
        "Innholdet, del for del i rekkefølge. Bruk for alle økter med mer enn én del (styrke, fingerbrett, "
        "klatring med oppvarming + hoveddel, intervaller). Tom for enkle økter som 'Rolig løpetur 45 min'."))
    details: Optional[str] = Field(None, description=(
        "Korte tips og hensyn for økta, én per linje (\\n), f.eks. 'Ikke dagen før prosjekt'. Ikke øvelser her."))


class SetPlanInput(BaseModel):
    week_start: str = Field(description="Mandagen i uka, YYYY-MM-DD")
    items: list[PlannedItem] = Field(description="De åpne punktene. Fullførte punkter beholdes automatisk.")


class GetPlanInput(BaseModel):
    week_start: str = Field(description="Mandagen i uka, YYYY-MM-DD")


def tool_set_goal(args: SetGoalInput):
    goal_id = db.add_goal(args.model_dump())
    when = f" (innen {args.target_date})" if args.target_date else ""
    return f"Lagret som mål {goal_id}", [{"kind": "note", "text": f"🎯 Nytt mål: {args.title}{when}"}]


def tool_update_goal(args: UpdateGoalInput):
    fields = args.model_dump(exclude={"goal_id"}, exclude_none=True)
    if not db.update_goal(args.goal_id, fields):
        raise ToolError(f"Fant ikke mål {args.goal_id}, eller ingenting å endre")
    return "Oppdatert.", [{"kind": "note", "text": "🎯 Mål oppdatert"}]


def tool_set_plan(args: SetPlanInput):
    if date.fromisoformat(args.week_start).weekday() != 0:
        raise ToolError("week_start må være en mandag")
    week_end = (date.fromisoformat(args.week_start) + timedelta(days=6)).isoformat()
    outside = [i.date for i in args.items if i.date and not args.week_start <= i.date <= week_end]
    if outside:
        raise ToolError(f"Datoer utenfor uka ({args.week_start}–{week_end}): {', '.join(outside)}")
    db.replace_open_plan(args.week_start, [i.model_dump() for i in args.items])
    items = db.plan_for_week(args.week_start)
    done = sum(i["done"] for i in items)
    problems = planning.check_week(args.week_start)
    check = ("Kontroll: " + " ".join(problems)) if problems else "Kontroll: ingen regelbrudd."
    return f"Planen lagret: {len(items)} punkter, {done} allerede gjort. {check}", [
        {"kind": "plan", "week_start": args.week_start,
         "items": [{"title": i["title"], "type": i["type"], "date": i["date"], "done": bool(i["done"])}
                   for i in items]}]


def tool_get_plan(args: GetPlanInput):
    items = db.plan_for_week(args.week_start)
    if not items:
        return "Ingen ukeliste for den uka.", []
    return "\n".join(fmt_plan_item(i) for i in items), []


class SetWarmupInput(BaseModel):
    session_id: int
    exercise_name: str = Field(description="Eksakt øvelsesnavn i økta")
    warmup: bool = Field(True, description="false = teller i progresjonen igjen")


def tool_set_warmup(args: SetWarmupInput):
    if not db.set_exercise_warmup(args.session_id, args.exercise_name, args.warmup):
        raise ToolError(f"Fant ikke øvelsen '{args.exercise_name}' i økt {args.session_id}")
    text = (f"🔥 {args.exercise_name} markert som oppvarming (teller ikke i progresjonen)" if args.warmup
            else f"{args.exercise_name} teller i progresjonen igjen")
    return "Lagret.", [{"kind": "note", "text": text}]


class SetTripInput(BaseModel):
    name: str = Field(description="Stedet, kort, f.eks. 'El Chorro'. Vises i planen.")
    start_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$", description="Første dag (YYYY-MM-DD)")
    end_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$", description="Siste dag (YYYY-MM-DD)")
    notes: Optional[str] = Field(None, description="Kort om turen: klatrestil, hvem, mål for turen")
    trip_id: Optional[int] = Field(None, description="Satt = endre en lagret tur")


class RemoveTripInput(BaseModel):
    trip_id: int


def tool_set_trip(args: SetTripInput):
    try:
        start, end = date.fromisoformat(args.start_date), date.fromisoformat(args.end_date)
    except ValueError as err:
        raise ToolError(f"Ugyldig dato: {err}")
    if end < start or (end - start).days > 120:
        raise ToolError("Turen må være 1–120 dager, og end_date kan ikke være før start_date")
    trip_id = db.save_trip(args.model_dump(exclude={"trip_id"}), args.trip_id)
    if trip_id is None:
        raise ToolError(f"Fant ikke tur {args.trip_id}")
    # Åpne punkter som allerede ligger på turdagene, må flyttes eller fjernes
    clash = [p for ws in {db.week_of((start + timedelta(days=i)).isoformat()) for i in range((end - start).days + 1)}
             for p in db.plan_for_week(ws) if p["date"] and not p["done"] and args.start_date <= p["date"] <= args.end_date]
    note = (" Disse planpunktene ligger på turdager og må fjernes med set_plan: "
            + "; ".join(f"{p['date']} {p['title']}" for p in clash)) if clash else ""
    return f"Tur lagret (id {trip_id}).{note}", [
        {"kind": "note", "text": f"🧗 {args.name} {start:%d.%m}–{end:%d.%m}"}]


def tool_remove_trip(args: RemoveTripInput):
    if not db.delete_trip(args.trip_id):
        raise ToolError(f"Fant ikke tur {args.trip_id}")
    return "Fjernet.", [{"kind": "note", "text": "Klatretur fjernet"}]


def trips_text(today: date) -> str:
    trips = db.trips_between((today - timedelta(days=21)).isoformat(), (today + timedelta(days=366)).isoformat())
    if not trips:
        return "Klatreturer: ingen lagret."
    lines = []
    for t in trips:
        start, end = date.fromisoformat(t["start_date"]), date.fromisoformat(t["end_date"])
        when = (f"om {(start - today).days} dager" if start > today else
                "pågår nå" if end >= today else f"kom hjem for {(today - end).days} dager siden")
        lines.append(f"- [{t['id']}] {t['name']} {t['start_date']}–{t['end_date']} ({when})"
                     + (f" – {t['notes']}" if t["notes"] else ""))
    return "Klatreturer (ingen plan på turdager):\n" + "\n".join(lines)


class TrackerField(BaseModel):
    label: str = Field(description="Kort navn, f.eks. 'Fall', 'Største fall', 'Nervøsitet'")
    unit: Optional[str] = Field(None, description="Enhet, f.eks. 'stk', 'm', '1–10'")
    agg: Literal["sum", "snitt", "maks"] = Field(
        description="Slik slås en uke sammen i grafen: sum (antall), snitt (f.eks. skala 1–10), maks (største)")


class CreateTrackerInput(BaseModel):
    name: str = Field(description="Navn på målingen, f.eks. 'Falltrening'")
    fields: list[TrackerField] = Field(min_length=1, max_length=4)


class LogTrackerInput(BaseModel):
    tracker_id: int
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    values: list[Optional[float]] = Field(description="Én verdi per felt, i samme rekkefølge; null = ukjent")
    notes: Optional[str] = None


class TrackerIdInput(BaseModel):
    tracker_id: int


class TrackerEntryIdInput(BaseModel):
    entry_id: int


def tool_create_tracker(args: CreateTrackerInput):
    tid = db.add_tracker(args.name, [f.model_dump() for f in args.fields])
    return f"Måling opprettet (id {tid}).", [{"kind": "note", "text": f"📈 Ny måling i Progresjon: {args.name}"}]


def tool_log_tracker(args: LogTrackerInput):
    tracker = next((t for t in db.list_trackers() if t["id"] == args.tracker_id), None)
    if not tracker:
        raise ToolError(f"Fant ikke måling {args.tracker_id}")
    if len(args.values) != len(tracker["fields"]):
        raise ToolError(f"Trenger {len(tracker['fields'])} verdier: "
                        + ", ".join(f["label"] for f in tracker["fields"]))
    eid = db.add_tracker_entry(args.tracker_id, args.date, args.values, args.notes)
    shown = ", ".join(f"{f['label']} {f'{v:g}'.replace('.', ',')}{(' ' + f['unit']) if f.get('unit') and f['unit'] != '1–10' else ''}"
                      for f, v in zip(tracker["fields"], args.values) if v is not None)
    return f"Lagret (id {eid}).", [{"kind": "note", "text": f"📈 {tracker['name']}: {shown}"}]


def tool_delete_tracker(args: TrackerIdInput):
    if not db.delete_tracker(args.tracker_id):
        raise ToolError(f"Fant ikke måling {args.tracker_id}")
    return "Fjernet.", [{"kind": "note", "text": "Måling fjernet fra Progresjon"}]


def tool_delete_tracker_entry(args: TrackerEntryIdInput):
    if not db.delete_tracker_entry(args.entry_id):
        raise ToolError(f"Fant ikke registrering {args.entry_id}")
    return "Slettet.", []


def trackers_text() -> str:
    trackers = db.list_trackers()
    if not trackers:
        return "Egne målinger: ingen (lag bare hvis brukeren ber om det)."
    lines = ["Egne målinger (id: navn – felt; siste registreringer [id] dato: verdier):"]
    for t in trackers:
        fields = ", ".join(f"{f['label']}" + (f" ({f['unit']})" if f.get("unit") else "") for f in t["fields"])
        recent = "; ".join(f"[{e['id']}] {e['date']}: " + "/".join("–" if v is None else f"{v:g}" for v in e["values"])
                           for e in t["entries"][-6:]) or "ingen ennå"
        lines.append(f"- [{t['id']}] {t['name']} – {fields}. {recent}")
    return "\n".join(lines)


class NohangGrip(BaseModel):
    grip: str = Field(description="Grepet, f.eks. 'Half crimp', 'Front 2 drag'")
    reps: int = Field(ge=1, le=10, description="Antall heng i den vanlige varianten (20 heng totalt)")


class SetNohangInput(BaseModel):
    grips: list[NohangGrip] = Field(
        min_length=1, description="Grepene i rekkefølge for den vanlige varianten (10 s på / 20 s av); summen bør være 20")


def tool_set_nohang_setup(args: SetNohangInput):
    current = {"grips": [g.model_dump() for g in args.grips]}
    db.update_user(db.uid(), {"nohang_json": json.dumps(current, ensure_ascii=False)})
    total = sum(g["reps"] for g in current["grips"])
    return f"Lagret. {total} heng i den vanlige varianten.", [{"kind": "note", "text": "No hangs-økta er oppdatert"}]


class MoveSessionInput(BaseModel):
    session_id: int
    date: str = Field(description="Riktig dato YYYY-MM-DD", pattern=r"^\d{4}-\d{2}-\d{2}$")


def tool_move_session(args: MoveSessionInput):
    session = db.get_session(args.session_id)
    if not session or not db.move_session(args.session_id, args.date):
        raise ToolError(f"Fant ingen økt med id {args.session_id}")
    return "Flyttet. Planen er oppdatert (punkter på andre dager er åpne igjen).", [
        {"kind": "note", "text": f"📅 {session['title']} flyttet til {date.fromisoformat(args.date):%d.%m}"}]


class SessionStatsInput(BaseModel):
    session_id: int
    avg_hr: Optional[int] = Field(None, ge=30, le=230, description="Snittpuls (slag/min)")
    distance_km: Optional[float] = Field(None, ge=0, le=500)
    elevation_m: Optional[int] = Field(None, ge=0, le=20000)
    duration_min: Optional[int] = Field(None, ge=1, le=1440)
    liked: Optional[Literal[1, 2, 3]] = Field(None, description="Likte brukeren økta? 1 nei, 2 ok, 3 ja")
    sent: Optional[bool] = Field(None, description="Prosjektøkt: ble prosjektet toppet?")


class ReviewInput(BaseModel):
    weeks: int = Field(12, ge=4, le=52, description="Antall uker bakover")


def tool_training_review(args: ReviewInput):
    today = datetime.now(TZ).date()
    db.update_user(db.uid(), {"review_date": today.isoformat()})
    return review.text(today, args.weeks), []


def tool_set_session_stats(args: SessionStatsInput):
    fields = args.model_dump(exclude={"session_id"}, exclude_none=True)
    if not fields:
        raise ToolError("Ingen tall å lagre")
    if not db.update_session(args.session_id, fields):
        raise ToolError(f"Fant ingen økt med id {args.session_id}")
    return "Lagret.", [{"kind": "note", "text": "✓ Økta er oppdatert"}]


class SetSickInput(BaseModel):
    from_date: str = Field(description="Første dag (YYYY-MM-DD)", pattern=r"^\d{4}-\d{2}-\d{2}$")
    to_date: str = Field(description="Siste dag (YYYY-MM-DD). Er brukeren fortsatt syk: i dag.",
                         pattern=r"^\d{4}-\d{2}-\d{2}$")
    sick: bool = Field(True, description="false = fjern dagene (ved retting)")


def tool_set_sick(args: SetSickInput):
    try:
        start, end = date.fromisoformat(args.from_date), date.fromisoformat(args.to_date)
    except ValueError as err:
        raise ToolError(f"Ugyldig dato: {err}")
    if end < start or (end - start).days > 60:
        raise ToolError("Perioden må være 1–60 dager, og to_date kan ikke være før from_date")
    days = [(start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]
    db.set_sick(days, args.sick)
    span = f"{start:%d.%m}" if start == end else f"{start:%d.%m}–{end:%d.%m}"
    text = f"🤒 Syk {span}" if args.sick else f"Fjernet sykdom {span}"
    return "Lagret.", [{"kind": "note", "text": text}]


def sick_text(today: date) -> str:
    """Sykeperioder siste 6 uker, slått sammen til sammenhengende perioder."""
    days = [date.fromisoformat(d) for d in db.sick_days((today - timedelta(days=42)).isoformat(),
                                                         today.isoformat())]
    periods = []
    for d in days:
        if periods and d - periods[-1][1] == timedelta(days=1):
            periods[-1][1] = d
        else:
            periods.append([d, d])
    if not periods:
        return "Syk siste 6 uker: nei."
    spans = [f"{a:%d.%m}" if a == b else f"{a:%d.%m}–{b:%d.%m}" for a, b in periods]
    last = periods[-1][1]
    ago = (today - last).days
    tail = (" (syk i dag)" if ago == 0 else " (siste sykedag i går)" if ago == 1
            else f" (siste sykedag for {ago} dager siden)")
    return "Syk siste 6 uker: " + ", ".join(spans) + tail + "."


class AddFavoriteInput(BaseModel):
    title: str = Field(description="Kort navn, f.eks. 'Max hangs 20mm'")
    type: Optional[ai.SessionType] = None
    details: Optional[str] = Field(None, description="Standardoppsett, f.eks. '6×10s, 3 min pause'")


class UpdateFavoriteInput(BaseModel):
    favorite_id: int
    title: Optional[str] = None
    type: Optional[ai.SessionType] = None
    details: Optional[str] = None


class RemoveFavoriteInput(BaseModel):
    favorite_id: int


def tool_add_favorite(args: AddFavoriteInput):
    fav_id = db.add_favorite(args.title, args.type, args.details)
    return f"Lagt til i Øvelser jeg liker (id {fav_id})", [{"kind": "note", "text": f"⭐ Lagt til i Øvelser jeg liker: {args.title}"}]


def tool_update_favorite(args: UpdateFavoriteInput):
    if not db.update_favorite(args.favorite_id, args.model_dump(exclude={"favorite_id"}, exclude_none=True)):
        raise ToolError(f"Fant ikke favoritt {args.favorite_id}, eller ingenting å endre")
    return "Oppdatert.", [{"kind": "note", "text": "⭐ Øvelser jeg liker oppdatert"}]


def tool_remove_favorite(args: RemoveFavoriteInput):
    if not db.delete_favorite(args.favorite_id):
        raise ToolError(f"Fant ikke favoritt {args.favorite_id}")
    return "Fjernet.", [{"kind": "note", "text": "⭐ Fjernet fra Øvelser jeg liker"}]


@dataclass
class Tool:
    description: str
    input_model: type[BaseModel]
    handler: Callable


TOOLS: dict[str, Tool] = {
    "log_sessions": Tool("Lagre én eller flere gjennomførte treningsøkter.", LogSessionsInput, tool_log_sessions),
    "delete_session": Tool("Slette en lagret økt (brukes ved retting).", DeleteSessionInput, tool_delete_session),
    "set_notes": Tool("Lagre en kommentar på en økt eller en øvelse i økta.", SetNotesInput, tool_set_notes),
    "get_sessions": Tool("Hente økter i en datoperiode, valgfritt filtrert på type.", GetSessionsInput, tool_get_sessions),
    "get_exercise_history": Tool("All historikk for én øvelse, pluss et regelbasert progresjonsforslag.",
                                 ExerciseHistoryInput, tool_exercise_history),
    "update_profile": Tool(
        "Oppdater en seksjon i utøverprofilen (erstatter hele seksjonen). Seksjonene: "
        + "; ".join(f"{k} = {hint}" for k, _, hint in profile.SECTIONS),
        UpdateProfileInput, tool_update_profile),
    "log_test": Tool("Lagre et resultat fra testbatteriet. Protokoller: "
                     + "; ".join(f"{k} = {t['title']}: {t['protocol']}" for k, t in benchmarks.tests().items())
                     + ". Brukerens kant står i testsammendraget.",
                     LogTestInput, tool_log_test),
    "delete_test": Tool("Slette et testresultat (ved retting).", DeleteTestInput, tool_delete_test),
    "add_favorite": Tool("Legg til en øvelse/økt brukeren liker (Øvelser jeg liker), gjerne med standardoppsett.",
                         AddFavoriteInput, tool_add_favorite),
    "update_favorite": Tool("Endre en øvelse i Øvelser jeg liker.", UpdateFavoriteInput, tool_update_favorite),
    "remove_favorite": Tool("Fjern en øvelse fra Øvelser jeg liker.", RemoveFavoriteInput, tool_remove_favorite),
    "set_warmup": Tool("Marker en øvelse i en lagret økt som oppvarming (teller ikke i progresjonen), eller ikke.",
                       SetWarmupInput, tool_set_warmup),
    "set_trip": Tool("Lagre eller endre en klatretur (sted og datoer). Turdager får ingen plan; planen viser stedet.",
                     SetTripInput, tool_set_trip),
    "remove_trip": Tool("Fjerne en lagret klatretur.", RemoveTripInput, tool_remove_trip),
    "create_tracker": Tool("Sett opp en egen måling i Progresjon (f.eks. falltrening). Bare når brukeren ber om det.",
                           CreateTrackerInput, tool_create_tracker),
    "log_tracker": Tool("Registrer verdier i en egen måling for en dato.", LogTrackerInput, tool_log_tracker),
    "delete_tracker": Tool("Fjern en egen måling (og alle registreringene) fra Progresjon.",
                           TrackerIdInput, tool_delete_tracker),
    "delete_tracker_entry": Tool("Slett én registrering i en egen måling (ved retting).",
                                 TrackerEntryIdInput, tool_delete_tracker_entry),
    "set_nohang_setup": Tool("Endre no hangs-økta i appen: grepene på rundgang.",
                             SetNohangInput, tool_set_nohang_setup),
    "move_session": Tool("Flytt en lagret økt til riktig dato (planen oppdateres).", MoveSessionInput, tool_move_session),
    "set_session_stats": Tool("Legg til eller rett tall på en lagret økt: snittpuls, distanse, høydemeter, tid, om "
                              "brukeren likte den, om prosjektet ble toppet (f.eks. fra et skjermbilde av klokka etter at økta er logget).",
                              SessionStatsInput, tool_set_session_stats),
    "get_training_review": Tool("Tallene til en «hva har funket»-gjennomgang: treningen uke for uke, svarene fra "
                                "ukessjekken, hva brukeren likte, toppede prosjekter, styrke og tester.",
                                ReviewInput, tool_training_review),
    "set_sick": Tool("Marker dager brukeren var (eller er) syk. De vises som «Syk» i stedet for hvile.",
                     SetSickInput, tool_set_sick),
    "set_goal": Tool("Lagre et nytt treningsmål.", SetGoalInput, tool_set_goal),
    "update_goal": Tool("Endre et mål (dato, status, tittel, notater).", UpdateGoalInput, tool_update_goal),
    "set_plan": Tool("Lagre ukeplanen: øktene i uka, på dager (eller når som helst). "
                     "Erstatter de åpne punktene; fullførte beholdes.", SetPlanInput, tool_set_plan),
    "get_plan": Tool("Hente ukelista for en uke, med hvilke punkter som er fullført.",
                     GetPlanInput, tool_get_plan),
}

TOOL_DEFS = [
    {"name": name, "description": t.description, "input_schema": t.input_model.model_json_schema(),
     # Verktøy-input strømmes med en gang den genereres. Da validerer ikke API-et den,
     # men det gjør vi selv med Pydantic i execute_tool().
     "eager_input_streaming": True}
    for name, t in TOOLS.items()
] + [
    # Nettsøk kjører hos Anthropic (ingen kode her). Maks 3 søk per svar holder kostnaden nede.
    {"type": "web_search_20260209", "name": "web_search", "max_uses": 3},
]


# Fingeravtrykk av alt som ligger "foran" samtalen hos API-et. Claude binder tankeblokkene
# sine til nøyaktig disse instruksjonene og verktøyene, så når de endres i en ny versjon
# av appen, kan en gammel samtale ikke fortsettes. Da starter vi en ny i stedet.
PROMPT_VERSION = hashlib.sha256(
    json.dumps([ai.MODEL, SYSTEM_PROMPT, TOOL_DEFS], sort_keys=True).encode()).hexdigest()[:12]


def start_conversation() -> int:
    return db.new_conversation(PROMPT_VERSION)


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

def fmt_exercise(e: dict) -> str:
    parts = [e["name"] + (f" ({e['side']})" if e.get("side") else "")]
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
        parts.append(progression.weight_text(e["weight_kg"], e["name"], e.get("type"), e.get("weight_mode")))
    for key, suffix in (("distance_km", "km"), ("grade", ""), ("notes", "")):
        if e.get(key) is not None:
            parts.append(f"{e[key]:g}{suffix}" if isinstance(e[key], float) else f"{e[key]}{suffix}")
    if e.get("warmup"):
        parts.append("(oppvarming)")
    return " ".join(parts)


def fmt_session(s: dict) -> str:
    head = f"#{s['id']} {s['date']} {s['type']} «{s['title']}»"
    if s.get("duration_min"):
        head += f" {s['duration_min']}min"
    if s.get("rpe"):
        head += f" RPE{s['rpe']}"
    climb = [s.get("discipline"), s.get("climb_focus"), "ute" if s.get("outdoor") else None,
             f"hardeste {s['max_grade']}" if s.get("max_grade") else None]
    if any(climb):
        head += " [" + ", ".join(c for c in climb if c) + "]"
    if s.get("sent"):
        head += " (prosjektet toppet)"
    if s.get("liked"):
        head += f" (likte økta: {review.LIKED[s['liked']]})"
    body = "; ".join(fmt_exercise(e) for e in s["exercises"])
    line = f"{head} | {body}" if body else head
    if s.get("notes"):
        line += f" | {s['notes']}"
    return line


def fmt_plan_item(p: dict) -> str:
    if p.get("done"):
        status = f"✓ fullført {p['session_date']}" if p.get("session_date") else "✓ fullført"
    else:
        status = "åpen"
    when = WEEKDAYS[date.fromisoformat(p["date"]).weekday()] + " " + p["date"] if p.get("date") else "når som helst"
    line = f"[{p['id']}] {when}: {p['type']} «{p['title']}» ({status})"
    meta = [f"{p['duration_min']} min" if p.get("duration_min") else None, p.get("intensity")]
    if any(meta):
        line += " " + ", ".join(m for m in meta if m)
    if p.get("exercises"):
        line += " | " + "; ".join(
            f"{e['section'][:4]}. {e['name']} " + " ".join(e[k] for k in ("amount", "load") if e.get(k))
            + (f" ({e['rest']} pause)" if e.get("rest") else "") + (f" [{e['notes']}]" if e.get("notes") else "")
            for e in p["exercises"])
    return line + (f" | tips: {p['details']}" if p.get("details") else "")


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


WEEKDAYS = ["mandag", "tirsdag", "onsdag", "torsdag", "fredag", "lørdag", "søndag"]


def timestamp(now: datetime) -> str:
    return f"[{WEEKDAYS[now.weekday()]} {now:%d.%m.%Y kl. %H:%M}]"


SUMMARY_DAYS = 7  # hvor langt tilbake treneren får sammendrag av tidligere samtaler

SUMMARY_PROMPT = """Du lager korte notater fra samtaler mellom en treningsassistent og brukeren, \
så assistenten husker sammenhengen i neste samtale. Skriv på norsk, maks 5 korte punkter, kun det som \
er nyttig senere: hvordan brukeren har det (søvn, slitenhet, smerter, motivasjon), avtaler og beslutninger, \
råd som ble gitt, planer eller ting brukeren vurderer. Ikke gjenta loggførte økter eller tall som står i \
treningsloggen. Er det ingenting nyttig, svar bare: (ingenting å merke seg)"""


def summarize_conversation(conversation_id: int) -> str:
    """Lager et kort sammendrag av en ferdig samtale (én billig forespørsel)."""
    lines = []
    for item in ui_items(conversation_id):
        if item["kind"] == "user":
            pics = f" (+{len(item['images'])} bilde(r))" if item.get("images") else ""
            lines.append(f"Bruker: {item['text']}{pics}")
        elif item["kind"] == "assistant":
            lines.append(f"Assistent: {item['text']}")
        elif item["kind"] == "note":
            lines.append(f"(App: {item['text']})")
    if not lines:
        return "(ingenting å merke seg)"
    response = ai.client().beta.messages.create(
        model=ai.MODEL,
        max_tokens=2000,
        system=SUMMARY_PROMPT,
        messages=[{"role": "user", "content": "\n".join(lines)}],
        output_config={"effort": "low"},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    return "".join(b.text for b in response.content if b.type == "text").strip() or "(ingenting å merke seg)"


def previous_summaries(current_id: int) -> list[dict]:
    """Sammendrag av samtalene siste uke. Mangler et, lages det nå (og lagres)."""
    since = (datetime.now(timezone.utc) - timedelta(days=SUMMARY_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    result = []
    for conv in db.recent_conversations(since, current_id):
        if not conv["summary"]:
            try:
                conv["summary"] = summarize_conversation(conv["id"])
                db.set_conversation_summary(conv["id"], conv["summary"])
            except Exception:
                log.exception("Klarte ikke å lage sammendrag av samtale %s", conv["id"])
                continue
        if "ingenting å merke seg" not in conv["summary"]:
            started = datetime.fromisoformat(conv["started"]).replace(tzinfo=timezone.utc).astimezone(TZ)
            result.append({"when": started, "summary": conv["summary"]})
    return result


def context_snapshot(today: date, summaries: list[dict] | None = None) -> str:
    """Sammendraget AI-en får i starten av hver samtale."""
    goals = db.list_goals(active_only=True)
    monday = week_start(today)
    this_week = db.plan_for_week(monday.isoformat())
    next_week = db.plan_for_week((monday + timedelta(days=7)).isoformat())
    recent = db.sessions_between((today - timedelta(days=CONTEXT_DAYS)).isoformat(), today.isoformat())
    names = db.exercise_names()
    parts = ["<kontekst>", "Utøverprofil:", profile.snapshot_text(), "\nAktive mål (id: mål):"]
    parts += [f"- [{g['id']}] {g['title']} ({g['category']}"
              + (f", innen {g['target_date']}" if g["target_date"] else "") + ")"
              + (f" – {g['notes']}" if g["notes"] else "") for g in goals] or ["(ingen ennå)"]
    days_left = 7 - today.weekday()
    parts.append(f"\nUkelista denne uka (uke fra {monday.isoformat()}, {days_left} dager igjen inkl. i dag):")
    parts += [fmt_plan_item(p) for p in this_week] or ["(ingen ukeliste)"]
    if next_week:
        parts.append("\nPlanen neste uke:")
        parts += [fmt_plan_item(p) for p in next_week]
    later = planning.upcoming_text(today)
    if later:
        parts.append("\nPlanen videre (oversikt):\n" + later)
    favorites = db.list_favorites()
    parts.append("\nØvelser jeg liker (preferanser, id: tittel – oppsett):")
    parts += [f"- [{f['id']}] {f['title']}" + (f" ({f['type']})" if f["type"] else "")
              + (f" – {f['details']}" if f["details"] else "") for f in favorites] or ["(tom)"]
    parts.append("\n" + climbing.summary_text(today))
    parts.append(endurance.summary_text(today))
    parts.append(load.summary_text(today))
    parts.append(sick_text(today))
    parts.append(trips_text(today))
    parts.append(trackers_text())
    parts.append(benchmarks.summary_text(today))
    parts.append(f"\nØkter siste {CONTEXT_DAYS} dager:")
    parts += [fmt_session(s) for s in recent] or ["(ingen)"]
    parts.append("\nØvelsesnavn brukt før: " + (", ".join(names[:150]) or "(ingen)"))
    if summaries:
        parts.append(f"\nNotater fra tidligere samtaler siste {SUMMARY_DAYS} dager (eldste først):")
        for sm in summaries:
            parts.append(f"{WEEKDAYS[sm['when'].weekday()]} {sm['when']:%d.%m}:\n{sm['summary']}")
    parts.append("</kontekst>")
    return "\n".join(parts)


# ---------- Samtaler ----------

def active_conversation_id() -> int | None:
    """Siste samtale, med mindre den har ligget stille lenge."""
    latest = db.latest_conversation()
    if not latest or latest["prompt_version"] != PROMPT_VERSION:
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


def run_turn_stream(text: str, show_user: bool = True, image_files: list[str] = (), note: str = ""):
    """Én melding i den pågående samtalen, som en strøm av hendelser. show_user=False for
    meldinger appen selv sender (den ukentlige oppfølgingen). image_files: lagrede bilder."""
    conv_id = active_conversation_id() or start_conversation()
    yield from run_agent_stream(conv_id, text, show_user, image_files, note)


# ---------- Ukessjekk (skjema søndag kveld) ----------
# Første gang brukeren åpner appen fra søndag av, sender appen denne meldingen (skjult) til
# treneren, som stiller noen spørsmål om uka. Svarene brukes til å justere planen framover.

CHECKIN_PROMPT = """[Ukessjekk – svar fra skjemaet i appen, ikke skrevet som melding]
Brukeren har svart på ukessjekken for uka {week_from} til {week_to}:
{answers}

Se svarene sammen med planen for uka, det som faktisk er logget, belastningen og nærmeste mål. Brukeren vil \
slippe å skrive lange svar, så ikke still en rekke spørsmål tilbake.

Skriv kort og varmt (2–4 setninger) hva du tar med deg fra uka: hva som gikk bra, og hva svarene betyr for \
de neste ukene. Mangler det plan for neste uke (uka som starter etter {week_to}), lag den med set_plan. \
Juster ellers planen for neste 1–3 uker med set_plan der svarene tilsier det (vondt, dårlig søvn, lite \
overskudd, sykdom, reise, mye jobb), og si i én setning hva du endret. La planen stå hvis den er god.
Er noe vondt: følg håndboka kap. 3.2, og still gjerne ett kort spørsmål om hvor og hvordan det kjennes. \
Oppdater utøverprofilen hvis du lærer noe varig."""

CHECKIN_HOUR = 20  # ukessjekken kommer søndag kveld fra kl. 20


def checkin_week(today: date, hour: int = 12) -> date:
    """Uka sjekken gjelder: denne uka søndag fra kl. 20, ellers forrige uke (til den er gjort)."""
    monday = week_start(today)
    return monday if today.weekday() == 6 and hour >= CHECKIN_HOUR else monday - timedelta(days=7)


def checkin_due(today: date, hour: int = 12) -> bool:
    # Ikke mens brukeren er på klatretur – sjekken kommer når hen er hjemme igjen
    if db.trips_between(today.isoformat(), today.isoformat()):
        return False
    return not db.checkin_done(checkin_week(today, hour).isoformat())


def checkin_missed(today: date, hour: int = 12) -> list[dict]:
    """Planlagte økter i sjekk-uka som ikke ble gjort (skjemaet spør hvorfor)."""
    monday = checkin_week(today, hour)
    return [{"id": p["id"], "date": p["date"], "title": p["title"]} for p in db.plan_for_week(monday.isoformat())
            if not p["done"] and (p["date"] or "9999") <= today.isoformat()]


# Svarene fra skjemaet som tekst til treneren. Tomme felt utelates.
CHECKIN_LABELS = {"overall": "Uka totalt (1 = tung, 5 = strålende)", "body": "Fingre og ledd", "sore": "Vondt i",
                  "sleep": "Søvn", "energy": "Overskudd", "next_week": "Neste uke", "comment": "Kommentar"}


def checkin_text(today: date, answers: dict, hour: int = 12) -> str:
    monday = checkin_week(today, hour)
    lines = []
    for key, label in CHECKIN_LABELS.items():
        v = answers.get(key)
        if isinstance(v, list):
            v = ", ".join(v)
        if v not in (None, ""):
            lines.append(f"- {label}: {v}")
    for m in answers.get("missed") or []:
        lines.append(f"- Ikke gjort: {m.get('title')} ({m.get('date') or 'uten dag'}) – {m.get('reason') or 'ingen grunn oppgitt'}")
    extra = ("\n\nDet er nå nok ukessjekker til en «hva har funket»-gjennomgang. Tilby den i én setning til slutt "
             "(ikke gjør den nå)." if review.due(today) else "")
    return CHECKIN_PROMPT.format(week_from=monday.isoformat(), week_to=(monday + timedelta(days=6)).isoformat(),
                                 answers="\n".join(lines) or "- (ingen svar fylt ut)") + extra


def _for_api(role: str, content):
    return images.to_api(content) if role == "user" and isinstance(content, list) else content


def run_agent(conv_id: int, text: str, show_user: bool = True) -> dict:
    """Som run_agent_stream, men venter til alt er ferdig (brukes av ukesbrevet)."""
    items = []
    for ev in run_agent_stream(conv_id, text, show_user):
        if ev["type"] == "assistant_done" and ev["text"]:
            items.append({"kind": "assistant", "text": ev["text"]})
        elif ev["type"] == "item":
            items.append(ev["item"])
    return {"conversation_id": conv_id, "items": items}


def joined_text(blocks) -> str:
    """Svarteksten: tekstbiter rett etter hverandre slås sammen (svar med kilder er delt i mange biter);
    det blir avsnittsskille bare der et verktøy eller søk lå imellom."""
    out, prev = "", None
    for b in blocks:
        if b.type == "text":
            if out and prev != "text":
                out += "\n\n"
            out += b.text
        if b.type != "thinking":
            prev = b.type
    return out.strip()


def run_agent_stream(conv_id: int, text: str, show_user: bool = True, image_files: list[str] = (),
                     note: str = ""):
    """Agent-løkka som en *generator*: den gir fra seg hendelser underveis, så appen
    kan vise teksten mens Claude skriver. Hendelsene er dicts med "type":

      start           samtalen er klar (conversation_id)
      delta           en bit tekst fra Claude
      assistant_done  ett svar er ferdig (endelig tekst; tom hvis bare verktøykall)
      item            et kort til appen (lagret økt, notis, ukeliste)
      done            hele turen er ferdig og lagret

    show_user=False brukes når appen selv "skriver" meldingen (f.eks. ukesbrevet),
    så den ikke vises som om du hadde skrevet den.
    """
    yield {"type": "start", "conversation_id": conv_id}
    rows = db.chat_messages(conv_id)
    messages = [{"role": r["role"], "content": _for_api(r["role"], json.loads(r["content_json"]))} for r in rows]

    now = datetime.now(TZ)
    user_content = []
    if not rows:  # første melding i samtalen: legg ved sammendraget (+ notater fra tidligere samtaler)
        user_content.append({"type": "text", "text": context_snapshot(now.date(), previous_summaries(conv_id))})
    if note:  # beskjed fra appen, f.eks. en økt brukeren førte selv i øktloggeren (vises ikke i chatten)
        user_content.append({"type": "text", "text": f"[Fra appen, ikke skrevet av brukeren] {note}"})
    # Bildene først, så teksten. I databasen lagres bare filnavnet (se images.py).
    user_content += [{"type": "app_image", "file": f} for f in image_files]
    user_content.append({"type": "text", "text": f"{timestamp(now)} {text or '(bilde)'}"})
    messages.append({"role": "user", "content": _for_api("user", user_content)})

    # Nye rader lagres først når hele turen er ferdig, så en feil midt i
    # ikke etterlater en halv samtale i databasen.
    user_item = {"kind": "user", "text": text, **({"images": list(image_files)} if image_files else {})}
    user_ui = json.dumps([user_item]) if show_user else None
    new_rows = [("user", json.dumps(user_content), user_ui)]
    usage = {"in": 0, "cache_write": 0, "cache_read": 0, "out": 0}

    for _ in range(MAX_STEPS):
        try:
            with ai.client().beta.messages.stream(
                model=ai.MODEL,
                max_tokens=16000,
                system=SYSTEM_PROMPT,
                tools=TOOL_DEFS,
                messages=messages,
                output_config={"effort": "medium"},
                # Sikkerhetsnett: hvis en gammel tankeblokk ikke passer med samtalen lenger,
                # dropper API-et den i stedet for å avvise hele forespørselen.
                thinking={"type": "adaptive", "block_binding": {"prefix_mismatch_behavior": "drop_block"}},
                # Prompt caching: gjentatte deler (system, verktøy, tidligere meldinger)
                # blir mye billigere fra andre kall og utover.
                cache_control={"type": "ephemeral"},
                # Hvis modellen skulle avslå, prøver API-et automatisk en annen modell.
                betas=["server-side-fallback-2026-07-01", "thinking-binding-controls-2026-08-01"],
                fallbacks="default",
            ) as stream:
                text_blocks, prev_block = 0, None
                for event in stream:
                    if event.type == "content_block_start":
                        kind = event.content_block.type
                        # Avsnittsskille når tekst kommer etter et verktøy/søk. Tekst rett etter tekst er
                        # samme avsnitt (svar med kilder deles i mange tekstbiter).
                        if kind == "text" and text_blocks and prev_block not in ("text", "thinking"):
                            yield {"type": "delta", "text": "\n\n"}
                        if kind == "text":
                            text_blocks += 1
                        if kind != "thinking":
                            prev_block = kind
                    elif event.type == "content_block_delta" and event.delta.type == "text_delta":
                        yield {"type": "delta", "text": event.delta.text}
                response = stream.get_final_message()
        except ValueError:
            # Verktøy-input som ikke engang er gyldig JSON (sjeldent med strømmet input)
            raise ai.AIError("Fikk et ufullstendig svar fra AI-en. Prøv igjen.")

        dropped = getattr(response, "input_transformations", None)
        if dropped:
            log.warning("API droppet tankeblokker: %s", dropped)
        usage["in"] += response.usage.input_tokens
        usage["cache_write"] += response.usage.cache_creation_input_tokens or 0
        usage["cache_read"] += response.usage.cache_read_input_tokens or 0
        usage["out"] += response.usage.output_tokens
        if response.stop_reason == "refusal":
            raise ai.AIError("Modellen avslo forespørselen.")

        content = [block.to_dict() for block in response.content]
        messages.append({"role": "assistant", "content": content})
        reply = joined_text(response.content)
        yield {"type": "assistant_done", "text": reply}
        ui = [{"kind": "assistant", "text": reply}] if reply else []
        new_rows.append(("assistant", json.dumps(content), json.dumps(ui) if ui else None))

        # Nettsøket kan sette svaret på pause midt i: send samtalen tilbake så den fortsetter
        if response.stop_reason == "pause_turn":
            continue
        # Kjør bare verktøy hvis svaret ble fullført (ikke kuttet av max_tokens)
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
        for ev in events:
            yield {"type": "item", "item": ev}
        messages.append({"role": "user", "content": results})
        new_rows.append(("user", json.dumps(results), json.dumps(events) if events else None))
    else:
        # Løkka gikk tom for steg. Avslutt med en assistent-melding så samtalen
        # fortsatt veksler bruker/assistent riktig neste gang.
        stop_text = "(Stoppet etter for mange steg. Prøv å dele opp forespørselen.)"
        new_rows.append(("assistant", json.dumps([{"type": "text", "text": stop_text}]),
                         json.dumps([{"kind": "assistant", "text": stop_text}])))
        yield {"type": "assistant_done", "text": stop_text}

    db.add_chat_messages(conv_id, new_rows)
    # Sonnet 5.5: $2/M inn, $2.5/M cache-skriving, $0.2/M cache-lesing, $10/M ut
    cost = (usage["in"] * 2 + usage["cache_write"] * 2.5 + usage["cache_read"] * 0.2 + usage["out"] * 10) / 1e6
    log.info("chat: inn %d, cache skrevet %d, cache lest %d, ut %d tokens ≈ $%.4f",
             usage["in"], usage["cache_write"], usage["cache_read"], usage["out"], cost)
    yield {"type": "done", "conversation_id": conv_id}
