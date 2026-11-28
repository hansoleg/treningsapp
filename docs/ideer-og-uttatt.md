# Ideer og ting som er tatt ut

En liste over funksjoner som har vært i appen og er tatt ut, og ideer som er vurdert men ikke laget, så de ikke
blir glemt. Commit-ID-en viser til endringen der noe ble tatt ut. Den gamle koden ligger der hvis noe skal
tilbake (`git show <id>`).

Lista oppdateres bare når noe eksplisitt bes lagt inn her.

## Tatt ut av appen

| Hva | Hvorfor | Når / commit |
|---|---|---|
| **Grader i grafene** («hardeste grad», gradgraf per klatretype) | Ruter logges i 8a.nu; graden passer dårlig når man prosjekterer. Treneren følger nivået i utøverprofilen i stedet. | `6e9df92` |
| **«I dag» som eget kort øverst i Gjøremål**, med Start-knapp | Likte bedre én liste; dagen i dag lyser i stedet svakt opp. | lagt inn `552ef90`/`1c1311d`, tatt ut `699b6b0` |
| **Oppvarming-knapper** («Oppvarming?») i dagboka og øktloggeren | For mye styr. Treneren avgjør selv om noe var oppvarming, og spør ved tvil (`set_warmup` finnes fortsatt). | lagt inn `1c1311d`, tatt ut `699b6b0` |
| **Hint «Hold inne på en økt for å flytte den»** i Gjøremål | Unødvendig; står i «Slik bruker du appen». | `9e87814` |
| **«Når som helst denne uka»** i Gjøremål | Lett å gå glipp av (må scrolle). Alle økter ligger nå på en dag; fleksible legges på mest sannsynlige dag. | `979ccdd` |
| **«Dag x av y»** på klatreturer | Unødvendig – bare stedsnavnet vises. | `6772181` |
| **«Største fall»** i falltreningsmålingen | Vanskelig å måle og litt rart. Fremgangen følges med trinn i profilen. | `1e6b2f2` |
| **Ny rekkefølge i Progresjon** (øvelsene før klatring/fingre) | Likte den gamle rekkefølgen bedre. | lagt inn `552ef90`, tilbake `fb4a1e0` |
| **«Totalt» i svart/grå** i aktivitetsboksen | Likte ikke svart; Totalt fikk grønt og klatring indigo. | `96396e9` |
| **No hangs-tid under Klatring** i aktivitetsboksen | Bare fingerbrett skal telle der. | lagt inn `749e20f`, tatt ut `287876f` |
| **Fingerbrett uten tid = 30 min** | Erstattet av anslag ut fra settene (10 min + 3 min per sett). | `749e20f` |
| **Knagger øverst i en økt** (løping · 30 min · RPE 4 …) | Så ikke polert ut. Erstattet av nøkkeltall som store tall. | `05199d3` |
| **Rolig/moderat/hard og RPE i lista i Logg** | Lista viser bare type og tid; RPE står inne på økta. | `7410543` (rolig/hard), RPE tatt ut av lista i neste commit |
| **Navnefelt på økta i øktloggeren** | Unødvendig; navnet settes når økta lagres. | `5cadc2b` |
| **«Siste 4 uker» på Fingre-kortet** | Det som skjer denne uka er det man kan gjøre noe med. | `36757f0` |
| **No hangs med mobilitet som 10 heng** | Skal være like mange heng (20); tar bare lengre tid. | `47c5a74` |

## Vurdert, ikke laget

| Idé | Status / hva som skal til |
|---|---|
| **Puls fra Helse eller AirPods** | Ikke mulig i en nettapp: Safari på iPhone gir ikke tilgang til Helse eller Bluetooth. Alternativer under. |
| ↳ Snittpuls skrevet inn etter mølleøkta | Enkelt: to felt (snitt/maks) på ferdig-skjermen; puls leses fra Trening-appen. Lite arbeid. |
| ↳ Pulsområde per del i mølleopplegget | Treneren kan sette f.eks. «terskel 165–172» per del; passer med feltet over. Lite arbeid. |
| ↳ Snarvei (Snarveier-appen) som sender puls etter økta | Henter snitt/maks fra Helse for økttiden og sender til appen. Krever sikker innlogging for snarveien. Middels. |
| ↳ Hente fra Strava | Krever Strava-innlogging; bare verdt det hvis Strava brukes aktivt. Middels. |
| ↳ Ekte iPhone-app (Capacitor) | Gir puls live, Helse og ingen linje over tastaturet. Krever Apple-utviklerkonto (~1 000 kr/år) og TestFlight. Stort. |
| **Fjerne linja over tastaturet** (piler og ✓) | Ikke mulig i en nettapp på iPhone; bare i en ekte app. |
| **Server som alltid står på** (Fly) | Raskere første åpning; ca. 20–25 kr/mnd. Venter – lagringen på telefonen gjør ventetiden kort nok foreløpig. |
| **Ukesbrev for flere brukere** | Sjekke at mandagsbrevet går riktig ut når det er flere brukere. Droppet foreløpig. |
| **Eget skadeforløp/rehab-modul, dagsform hver morgen, søvnsporing** | Bevisst ikke laget for å holde appen enkel; treneren tar det i chatten og lagrer i profilen. |
| **Pausetimer i øktloggeren** | Ikke ønsket. |
| **Sekunder per sett på fingerbrett** | Ikke ønsket (alltid 7 s); hengetid hentes fra forrige gang. |
| **Samme stil (nøkkeltall) i chatkortet som i Logg** | Tilbudt; ikke bestemt. |
