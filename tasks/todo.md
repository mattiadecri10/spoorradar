# Spoorradar: plan

Status: alle fasen (0 tot en met 6) zijn gebouwd (15-11-2026). Open punten staan onderaan de review.
"Spoorradar" is een werktitel; de naam komt op één plek in de configuratie en is later te wijzigen.

## Doel

Een publieke website (Nederlands en Engels) die de vertraging van alle reizigerstreinen in Nederland live op een kaart toont en blijvend vastlegt. Het voorbeeld is radardetrenes.com; het doel is een betere site, geen kopie. De site draait eerst lokaal op de Mac; hosting volgt later.

## Keuzes (antwoorden van 15-11-2026)

| Vraag | Keuze | Gevolg voor het plan |
|---|---|---|
| Doel | Publieke site | Pagina's worden op de server opgebouwd zodat ze vindbaar zijn, met een methode- en bronnenpagina. |
| Hosting | Eerst lokaal op de Mac | Eén startcommando. Vastleggen gebeurt alleen zolang de Mac aan en wakker is; gaten worden gemarkeerd. De site is tot de hosting alleen op deze Mac te zien. Dockerfile en `fly.toml` staan klaar voor later. |
| Historie | Terugvullen vanaf 2019 | Het open archief van Rijden de Treinen wordt ingeladen. |
| Extra's | Stationspagina's, storingen, Engelse versie | Geen openbare API-documentatie en geen CSV-downloads in versie 1. |

## Wat beter wordt dan het voorbeeld

Bekeken op radardetrenes.com: de live kaart, het treindetail, een stationspagina, "Retrasos hoy", "Puntualidad", "Sobre" en de API-documentatie, plus een meting van laadtijd en structured data. De mobiele weergave kon ik niet controleren.

| Onderdeel | Voorbeeld | Spoorradar |
|---|---|---|
| Kleur op de kaart | Kleur toont de treinsoort; vertraging is een klein stipje en staat verder in de lijst | Kleur toont de vertraging; de treinsoort staat als tekst op de marker |
| Waar zit het probleem | Niet af te lezen van de kaart | Netwerkbeeld: spoorvakken gekleurd naar de actuele vertraging |
| Verversing | Posities circa elke 20 s | GPS elke 10 s, vloeiend geanimeerd |
| Terugkijken | Niet aanwezig | Tijdbalk om een dag af te spelen uit de vastgelegde data |
| Historie | Vanaf 16 maart 2026 | Vanaf 2019, met trend per maand en jaar |
| Meetmethode | Vertrekken; uitval is niet betrouwbaar beschikbaar | Aankomsten in seconden, uitval apart, vergeleken met ProRail |
| Reisadvies | Betrouwbaarheid per stedenpaar | Trajectcheck: betrouwbaarheid per vertrekuur en weekdag tussen twee stations |
| Kleurenblindheid | Groen, oranje en rood | Gevalideerde schaal op helderheid, altijd met tekst erbij |
| Laadtijd | Grootste element verscheen na 7,7 s (één meting, desktop) | Doel: binnen 2,5 s op mobiel |
| Legenda | Staat open over de kaart | Compact en inklapbaar |
| Materieel | Aparte catalogus | Treinsteltype en -nummer in het treindetail |
| Advertenties | Google AdSense | Geen advertenties of scripts van derden |

Wat het voorbeeld goed doet en ik overneem: eigen URL per trein en station, een uitlegpagina over de rekenmethode, een kalender per dag, structured data en een SSE-stream in plaats van polling.

## Ontwerp (uitkomst van de skills `ui-ux-pro-max` en `dataviz`)

- Stijl: vlak en datadicht. Geen decoratieve schaduwen of verlopen, compacte kaarten, sorteerbare tabellen met vaste kop.
- Kleur van de interface: blauw `#2563EB` als hoofdkleur en cyaan `#0891B2` als tweede kleur (palet "Public Transit" uit de skill). Oranje is gereserveerd voor vertraging en wordt nergens anders gebruikt.
- Lettertype: Fira Sans voor tekst en Fira Code voor treinnummers en tijden, zelf gehost. De automatische suggestie van de skill (Cinzel) paste niet en is verworpen.
- Iconen: SVG, geen emoji.
- Beweging: 150 tot 200 ms, en uit bij de systeeminstelling voor minder beweging.
- Indeling: op mobiel een schermvullende kaart met een uitschuifbaar paneel onderin; op desktop de lijst links, de kaart in het midden en het detail rechts.

Vertragingsschaal. De gangbare schaal groen-geel-oranje-rood is door de validator van `dataviz` gehaald en zakt: rood en groen liggen voor rood-groen-kleurenblinden op afstand 4,1, waar 8 het doel is. De vervanger is één oranje tint in drie helderheidsstappen, met grijsblauw voor op tijd.

| Klasse | Grens | Donker thema | Licht thema | Tweede kanaal |
|---|---|---|---|---|
| Op tijd | minder dan 3 min | `#536b85` | `#7b95b0` | kleine marker |
| Licht vertraagd | 3 tot 5 min | `#c16302` | `#f99549` | label, bijvoorbeeld "+3" |
| Vertraagd | 5 tot 10 min | `#f28832` | `#c16302` | label en grotere marker |
| Zwaar vertraagd | 10 min of meer | `#fec7a2` | `#7e3f02` | label en grootste marker |
| Uitval | rijdt niet | geen kleur | geen kleur | open ring met kruis |

- De oranje reeks slaagt voor alle vier de reekscontroles in beide thema's.
- Slechtste paar voor rood-groen-kleurenblinden: afstand 12,6 in het donkere thema en 14,7 in het lichte.
- De tinten zijn voorlopig. Tussen "licht vertraagd" en "vertraagd" meet het donkere thema 13,0 bij normaal zicht, waar 15 de ondergrens is; die stap wordt bij de bouw wijder gemaakt en opnieuw gevalideerd op de echte kaart.

Grafiekvormen (uit `dataviz`):

| Gegeven | Vorm |
|---|---|
| Kerncijfers (op tijd, uitval, gemiddelde vertraging) | Rij met cijfertegels, elk met verschil en trendlijntje |
| Trend per maand sinds 2019 | Lijngrafiek, één reeks; bij vergelijken één reeks uitgelicht en de rest grijs |
| Ranglijst vervoerder, treinserie, station | Gesorteerde horizontale balken in één kleur; boven de 15 rijen een tabel |
| Uur tegen weekdag | Heatmap in één kleur met de waarde in elke cel |
| Kalender per dag | Heatmap ten opzichte van het gemiddelde: twee kleuren met grijs midden |
| Verdeling van vertraging | Histogram met markering op 3, 5 en 10 minuten |

Elke grafiek krijgt een tabelweergave, een tooltip en een legenda bij twee of meer reeksen.

Toegankelijkheid en snelheid:
- Informatie nooit met kleur alleen; tekstcontrast minstens 4,5:1; aanraakdoelen minstens 44 px; zichtbare focus; volledig met het toetsenbord te bedienen.
- Tellers melden zich aan schermlezers als één statusregel, bijvoorbeeld "412 treinen, 14% vertraagd".
- Ruimte voor tellers en badges is gereserveerd, zodat de pagina niet verspringt.
- Budget: grootste element binnen 2,5 s op mobiel, layoutverschuiving onder 0,1, eigen JavaScript hoogstens 60 kB gecomprimeerd (zonder de kaartbibliotheek), geen lettertypen of scripts van derden.
- De eerste momentopname van de treinen zit in de HTML, zodat de kaart niet op de stream hoeft te wachten.

## Sitestructuur en vindbaarheid (uitkomst van `site-architecture` en `programmatic-seo`)

```
Live kaart (/)
├── Vertragingen nu (/vertragingen)
├── Punctualiteit (/punctualiteit)
│   ├── Jaar (/punctualiteit/2026)
│   ├── Maand (/punctualiteit/2026-11)
│   └── Dag (/punctualiteit/2026-11-14)
├── Stations (/stations)
│   └── Station (/station/utrecht-centraal)
├── Trajectcheck (/traject)
│   └── Traject (/traject/amsterdam-centraal/utrecht-centraal)
├── Treinserie (/treinserie/2800)
├── Trein (/trein/2835)
├── Vervoerder (/vervoerder/arriva)
├── Storingen (/storingen)
└── Methode (/methode), Over (/over), Privacy (/privacy)
```

- Engels staat onder `/en/` met dezelfde opbouw (`/en/delays`, `/en/punctuality`, `/en/station/utrecht-centraal`). Elke pagina verwijst met `hreflang` naar de andere taal.
- Hoofdmenu, vijf items: Kaart, Vertragingen, Punctualiteit, Stations, Storingen. Daarnaast zoeken, taal en thema. De rest staat in de voettekst.
- Kruimelpad op elke pagina, gelijk aan het URL-pad.
- Onderlinge links: een station linkt naar zijn trajecten en treinseries, een treinserie naar zijn stations en vervoerder, een dag naar zijn maand en jaar. Geen pagina zonder inkomende link.

Welke pagina's zoekmachines mogen opnemen:

| Paginasoort | Aantal | Opnemen | Unieke inhoud |
|---|---|---|---|
| Station | circa 400 | ja | live bord, punctualiteit per uur, trend, trajecten vanaf dit station |
| Traject | circa 300 bij de start | ja, vanaf 10 directe treinen per dag | betrouwbaarheid per vertrekuur en weekdag |
| Treinserie | circa 300 | ja | punctualiteit, treinen die nu rijden |
| Vervoerder | circa 10 | ja | cijfers en trend per vervoerder |
| Jaar, maand, dag | circa 3.000 | ja, alleen dagen met volledige data | dagcijfers en de verstoringen van die dag |
| Treinnummer | circa 7.000 | nee | wel bereikbaar en deelbaar, maar te dun voor zoekmachines |

- Sitemaps per paginasoort.
- Structured data: `BreadcrumbList` overal, `WebSite` met zoekactie, `TrainStation` op stationspagina's, `Dataset` op de punctualiteitspagina's.
- Titels en introductiezinnen komen uit de data van die pagina, niet uit een sjabloon met alleen een andere naam.

## Databronnen (zelf getest op 15-11-2026)

| Bron | Levert | Licentie |
|---|---|---|
| GOVI/NDOV InfoPlus, ZeroMQ poort 7664 (`DVS`, `DAS`, `RIT`) | Per trein per stop: geplande en actuele tijd, vertraging in seconden, uitval, spoor, materieel. Alle vervoerders. Push, geen polling. | CC0 |
| Zelfde feed, `NStreinposities` | GPS van NS-treinen, elke 10 s | CC0 |
| GOVI/NDOV KV6, ZeroMQ poort 7658 | GPS van Arriva- en Keolis-treinen (ritnummer is het treinnummer) | CC0 |
| Zelfde feed, `STB` en `TRB` | Verstoringsberichten per station en treinserie | CC0 |
| OVapi GTFS (`gtfs-nl.zip`, 166,5 MB) | Spoortracé per treinnummer en stationslocaties | CC0; tracé ODbL (OpenStreetMap) |
| Rijden de Treinen, treinarchief | Alle ritten sinds 2019 per stop, vertraging in hele minuten, circa 22 miljoen regels per jaar | CC BY 4.0 |
| Rijden de Treinen, verstoringen | Verstoringen 2011 tot en met 2025 met oorzaak en duur, voor de dagpagina's | CC BY 4.0 |
| OVapi `trainUpdates.pb` | Onafhankelijke controle van vertragingen, elke 60 s | CC0 |
| OpenFreeMap | Kaartondergrond, geen sleutel nodig | bronvermelding |

Meetresultaten:
- In 75 s meeluisteren: 314 vertrek-, 329 aankomst- en 111 ritberichten, plus elke 10 s een positiebericht met 217 treinen.
- Vervoerders in de feed: NS, NS International, Arriva, RRReis, Blauwnet, R-net, DB, Eurobahn, VIAS, NMBS.
- Circa 6.400 geplande ritten per werkdag: NS 3.932, Arriva 965, RRReis 553, Blauwnet 415, R-net 265, overige circa 350.
- Tracé Rotterdam-Utrecht: 330 punten over 55,9 km.

Niet gebruikt: de NS API (sleutel nodig, voegt weinig toe) en GoTrain (GPL-3.0 en geschreven in Go).

## Architectuur

Eén proces op één machine:

```
GOVI/NDOV ZeroMQ -> ingest -> parsers -> live state (geheugen) -> API + SSE -> kaart en pagina's
                                             |
                                             +-> recorder -> SQLite -> rollups -> statistieken
```

- Backend: Python 3.12 met `uv`, FastAPI, pyzmq, lxml, SQLite in WAL-modus, Jinja-templates.
- Frontend: de pagina's zijn server-side HTML. De kaart is TypeScript met MapLibre GL, gebundeld met esbuild via `pnpm`. Het detailpaneel op de kaart en de treinpagina gebruiken hetzelfde template.
- Live naar de browser: een SSE-stream die elke 10 s een momentopname van alle treinen stuurt; de browser animeert daartussen.
- Eén proces is bewust: de gratis feed staat één verbinding per afnemer toe, en luisteraar, live state en API delen geheugen.

Mapindeling:

```
spoorradar/
  src/spoorradar/ingest/     ZeroMQ-client, parsers InfoPlus en KV6
  src/spoorradar/state/      live ritten, posities, stationsborden, verstoringen
  src/spoorradar/store/      SQLite-schema en recorder
  src/spoorradar/stats/      definities en rollups
  src/spoorradar/backfill/   inlezen archief Rijden de Treinen
  src/spoorradar/geometry/   tracés, spoorvakken en stations uit GTFS
  src/spoorradar/web/        API, pagina's, templates, vertalingen
  frontend/                  kaart-app (TypeScript) en stijlen
  design-system/spoorradar/  ontwerpregels en kleuren (MASTER.md)
  tests/                     pytest, met echte berichten als testmateriaal
  data/                      database en downloads (niet in git)
```

Posities:
1. Verse GPS (NS, Arriva, Keolis): die positie, gelabeld "GPS".
2. Geen verse GPS: schatting langs het tracé tussen vorige en volgende stop op basis van de actuele tijden, gelabeld "geschat".
3. Geen tracé bekend (extra trein, omleiding): rechte lijn tussen de stations.

## Definities

- Op tijd: aankomst minder dan 3 minuten te laat. Dit volgt de treinpunctualiteit van ProRail. Daarnaast wordt "minder dan 5 minuten" getoond.
- Zwaar vertraagd: aankomst 10 minuten of meer te laat.
- Uitval: geplande aankomsten die niet zijn gerealiseerd. Apart getoond, niet als vertraging.
- Betrouwbaarheid: op tijd gerealiseerde aankomsten gedeeld door geplande aankomsten, zodat uitval als niet op tijd telt.
- Vastgelegd wordt de laatst bekende waarde op het moment van aankomst of vertrek.
- Dagen met een gat in de ontvangst worden als onvolledig gemarkeerd.
- De cijfers zijn niet gelijk aan de reizigerspunctualiteit van NS; die is gebaseerd op in- en uitcheckgegevens.
- Het archief heeft hele minuten. "Minder dan 3 minuten" wordt daar "hoogstens 2". Het afrondingsverschil wordt gemeten op dagen die in beide bronnen zitten.

## Fasen

### Fase 0: fundament
- [x] Projectskelet: `pyproject.toml`, `package.json`, `.gitignore`, eigen git-repo zonder commits
- [x] `design-system/spoorradar/MASTER.md` met de ontwerpregels en kleuren hierboven; de kleuren opnieuw door de validator
- [x] InfoPlus-documentatie (DVS, DAS, RIT, TreinLocatie) doornemen voor statuscodes en wijzigingstypes
- [x] Opnamescript: 10 minuten echte berichten per envelope opslaan als testmateriaal, inclusief uitval en vertraging

### Fase 1: luisteren en vastleggen
- [x] ZeroMQ-client met opnieuw verbinden na 90 s stilte en een telling per minuut
- [x] Parsers voor DVS, DAS, RIT, NS-posities, KV6-posities en verstoringsberichten
- [x] Live state: ritten met stops, posities, stationsborden, verstoringen
- [x] Opslag in SQLite; een stop wordt definitief bij aankomst of vertrek
- Klaar als: na 30 minuten draaien staan de rijdende treinen in de database en wijken 20 steekproeftreinen hoogstens 1 minuut af van `trainUpdates.pb`.

### Fase 2: live kaart (eerste demo)
- [x] Download `gtfs-nl.zip` (166,5 MB) en bouw tracé per treinnummer, spoorvakken en stationslocaties
- [x] Positiebepaling volgens de drie stappen hierboven
- [x] API en SSE-stream; eerste momentopname in de HTML
- [x] Kaart: markers gekleurd naar vertraging met de treinsoort als tekst, compacte legenda, zoeken, filters op vervoerder en vertraging, treinlijst gesorteerd op vertraging, detailpaneel met stops en materieel
- [x] Mobiel paneel onderin, licht en donker thema, Nederlands en Engels
- Klaar als: de kaart op localhost bewegende treinen op het spoor toont, ook op telefoonbreedte. Ik laat screenshots zien en wacht op jouw reactie voordat ik verder ga.

### Fase 3: historie terugvullen
- [x] Download 17 bestanden van Rijden de Treinen (2019 tot en met 2025 per jaar, 2026 per maand tot en met oktober), samen circa 2,9 GB, naar `data/rdt/`, plus het bestand met verstoringen
- [x] Streamend inlezen naar dagcijfers per vervoerder, treinsoort, treinserie, station en uur
- [x] Ritdetail per stop alleen voor de laatste 13 maanden
- [x] Vervangende bussen en uitschieters (meer dan 8 uur vertraging) uitsluiten
- Klaar als: de jaarcijfers 2025 en 2026 binnen 2 procentpunt van het ProRail-dashboard liggen, of het verschil is verklaard.

### Fase 4: statistieken en pagina's
- [x] Rollups voor eigen metingen; vandaag elke 5 minuten bijgewerkt
- [x] Vertragingen nu: aandeel op tijd, vergelijking met normaal op dit uur, meest vertraagde treinen
- [x] Punctualiteit: kerncijfers, trend sinds 2019, ranglijsten, uur tegen weekdag, kalender, pagina per jaar, maand en dag
- [x] Stationspagina: live vertrek- en aankomstbord plus cijfers van dat station
- [x] Trajectcheck: betrouwbaarheid per vertrekuur en weekdag tussen twee stations
- [x] Treinserie-, vervoerder- en treinpagina
- [x] Storingen: actuele verstoringen als lijst
- [x] Methode en Over: definities, bronnen, licenties, verschil met officiële cijfers, melding dat de site onofficieel is
- [x] Engelse versie, sitemaps per paginasoort, structured data, `hreflang`
- Klaar als: alle paginasoorten op localhost werken in beide talen. Ik laat ze zien en wacht op jouw reactie.

### Fase 5: kaart verdiepen
- [x] Netwerkbeeld: spoorvakken gekleurd naar de actuele vertraging
- [x] Terugkijken: tijdbalk om een vastgelegde dag af te spelen
- [x] Verstoringen op de kaart

### Fase 6: kwaliteit en afronding
- [x] Snelheid meten met Lighthouse tegen het budget; toegankelijkheid met axe en een toetsenbordronde
- [x] SEO-controle, codereview en beveiligingsreview
- [x] Eén startcommando, previewconfiguratie en een statuspagina met meetdekking
- [x] `Dockerfile` en `fly.toml` klaarzetten zonder te deployen
- [x] Review-sectie hieronder invullen

## Skills per fase

| Fase | Skill | Waarvoor |
|---|---|---|
| 0 en 2 | `ui-ux-pro-max`, `dataviz` | ontwerpregels, kleuren valideren, controlelijst voor oplevering |
| 4 | `dataviz` | elke grafiek volgens de vaste procedure |
| 4 | `marketing-skills:programmatic-seo`, `marketing-skills:schema`, `marketing-skills:ai-seo` | paginasjablonen, structured data, vindbaarheid in AI-zoekmachines |
| 4 | `marketing-skills:copywriting` | teksten in het Nederlands en Engels |
| 6 | `marketing-skills:seo-audit`, `code-review`, `security-review` | eindcontrole |

## Verificatie

- `uv run pytest`: parsers op echte berichten, recorder, rollups, positieschatting.
- `pnpm test`: hulpfuncties van de kaart en de kleurvalidatie.
- Live: de server 30 minuten laten draaien en vergelijken met `trainUpdates.pb`.
- Kaart: in de browser controleren dat treinen op het spoor liggen, dat klikken het detailpaneel opent en dat een stationsbord overeenkomt met de vertrektijden van NS.
- Gat-test: het proces 5 minuten stoppen en controleren dat de dag als onvolledig wordt gemarkeerd.
- Historie: jaarcijfers vergelijken met het ProRail-dashboard (2026 tot nu toe: 89,8% binnen 3 minuten, 94,9% binnen 5 minuten, 4,0% uitval).
- Snelheid en toegankelijkheid: Lighthouse op mobiel tegen het budget, axe zonder fouten, alle functies met het toetsenbord.
- Vindbaarheid: structured data door de validator van schema.org, elke pagina met canonical en `hreflang`, geen pagina zonder inkomende link.

## Wat jij moet regelen

- Om te starten: niets.
- Voor doorlopend vastleggen: de Mac aan en wakker laten.
- Vóór een publieke lancering:
  - gratis aanmelden bij GOVI en de gebruikersovereenkomst tekenen (https://govi.nu/aanmelden/);
  - een naam en domein kiezen;
  - hosting kiezen (Fly.io, naar schatting 5 tot 10 euro per maand).

## Risico's en grenzen

- De omvang is gegroeid door de verbeteringen. Daarom staan er twee tussenstops in: na de kaart (fase 2) en na de pagina's (fase 4). Fase 5 kan na een eerste publieke versie komen als het uitloopt.
- Goederentreinen zitten in geen enkele open feed; de site gaat over reizigerstreinen.
- De gratis feed is fair use met één verbinding per datastroom. Tijdens het draaien van de server start ik geen tweede luisteraar; tests gebruiken opgenomen berichten.
- Rond 13 december 2026 wisselt de dienstregeling. Het tracébestand wordt daarom wekelijks ververst.
- Gaten door een slapende Mac kunnen later op minuutniveau worden aangevuld uit het maandarchief van Rijden de Treinen.
- Niet geverifieerd: de mobiele weergave van het voorbeeld, de voorwaarden van de NS API (niet nodig), de exacte kosten van Fly en hoe het archief minuten afrondt. De laadtijd van het voorbeeld is één meting.

## Review

### Fase 0 tot en met 2 (15-11-2026)

Gebouwd en gecontroleerd:
- De server luistert live mee, legt vast in SQLite en herstelt na een herstart de lopende ritten uit de database.
- 34 Python-tests en 10 frontend-tests slagen; typecontrole en ruff zijn schoon. De tests draaien op echte berichten uit een opname van 10 minuten (7.000 berichten, 0 parsefouten).
- De kaart toont bewegende treinen in de vertragingskleuren, met lijst, zoeken, filters, treindetail met route en materieel, stationsbord, licht en donker, Nederlands en Engels, en op telefoonbreedte een paneel onderin.
- Eigen JavaScript is 19,9 kB ongecomprimeerd (budget 60 kB gecomprimeerd).

Afwijkingen van het plan:
- Geen clusters. Nederland past met alle treinen als losse stippen op het scherm, en clusters zouden juist de vertraging verbergen.
- GPS versus geschat staat in het treindetail, niet op de marker: doorzichtigheid zou botsen met de helderheid die de vertraging aangeeft.
- De vergelijking met `trainUpdates.pb` is nog niet af: het script koppelde 6 treinen in plaats van 20. Die 6 weken hoogstens 56 s af. De koppeling op treinnummer moet beter.

Nog open uit deze fasen:
- De betekenis van de wijzigingscodes uit `docs/infoplus-notes.md` is nog niet volledig verwerkt (vervangende treinen met een zescijferig nummer tellen nu als eigen rit; uitval volgt uit `Stopt` en code 32).
- Verstoringsberichten worden ontvangen en bewaard in het geheugen, maar nog niet getoond.
- Op mobiel ligt het midden van de kaart deels onder het paneel.
- Lighthouse en axe zijn nog niet gedraaid (fase 6).
- De statuscode-kleur van de eerste verfbeurt volgt het systeemthema pas nadat het script is geladen.


### Fase 3 (15-11-2026)

- 17 bestanden van Rijden de Treinen ingelezen: 189 miljoen regels in ruim 8 minuten, 3,9 miljoen regels overgeslagen (vervangende bussen en uitschieters boven 8 uur).
- 1,96 miljoen dagcijfers vanaf 1-1-2019 en ritdetail per stop vanaf 1-10-2025 (2,4 miljoen ritten, 23,8 miljoen stops). De database is 2,0 GB.
- Jaarcijfers over alle aankomsten (minder dan 3 min, minder dan 5 min, uitval): 2019 93,6 / 97,0 / 2,5; 2020 94,9 / 97,6 / 7,9; 2021 94,7 / 97,4 / 3,8; 2022 92,7 / 96,3 / 6,2; 2023 89,3 / 94,6 / 5,6; 2024 88,9 / 94,3 / 4,5; 2025 90,5 / 95,2 / 5,7; 2026 tot en met oktober 90,6 / 95,1 / 6,3.
- Vergelijking met ProRail 2026 tot nu toe (89,8 / 94,9 / 4,0): punctualiteit wijkt 0,8 en 0,2 procentpunt af, binnen de afgesproken 2. Uitval ligt 2,3 punt hoger. Vermoedelijke oorzaak, niet geverifieerd: het archief telt ook vooraf geplande uitval bij werkzaamheden mee, en ProRail meet op een selectie van stations.
- Het cijfer voor 2025 is niet tegen ProRail gelegd; daarvan had ik geen jaarwaarde.
- Onderweg hersteld: de recorder markeert ritten opnieuw als een schrijfactie mislukt, en het inlezen schrijft in korte transacties zodat de draaiende server kan blijven vastleggen.
- De app stopt de previewserver na ongeveer een half uur; doorlopend vastleggen vraagt een eigen terminalvenster.

### Fase 4 (15-11-2026)

Gebouwd en gecontroleerd:
- Paginasoorten in het Nederlands en Engels: Vertragingen nu, Punctualiteit (overzicht, jaar, maand, dag), Stations, Station, Trajectcheck, Traject, Treinserie, Vervoerder, Trein, Storingen, Methode, Over, Privacy, Zoeken en een 404-pagina.
- Statistieklaag (`stats/queries.py`) op de dagcijfers en het ritdetail, met een korte cache. Dagcijfers uit eigen metingen worden elke 5 minuten bijgewerkt (`stats/rollup.py`); een dag met minder dan 95% ontvangst geldt als onvolledig.
- Grafieken zonder bibliotheek: lijngrafiek en trendlijntjes als SVG van de server, ranglijsten als tabel met balk, heatmap per uur en weekdag, kalender ten opzichte van het gemiddelde, verdeling over de vier vertragingsklassen. Elke grafiek heeft tooltips en de cijfers staan ook als tabel of in de cel.
- Vindbaarheid: canonieke link en `hreflang` op elke pagina, kruimelpad met `BreadcrumbList`, `Dataset` op de punctualiteitspagina's, `TrainStation` op stations, `WebSite` met zoekactie op de kaart, zes sitemaps, `robots.txt` en `llms.txt`. Treinpagina's, onvolledige dagen en trajecten buiten de drukste 500 staan op noindex.
- 48 Python-tests en 10 frontend-tests slagen; ruff en de typecontrole zijn schoon. In de browser bekeken: punctualiteit (overzicht, jaar, maand), station, traject, vertragingen nu, storingen, de kaart met het nieuwe menu, en de maandpagina op telefoonbreedte.
- Twee dekkende indexen maken station- en trajectcijfers snel (0,2 tot 0,7 s bij de eerste aanvraag, daarna uit de cache). De database is daardoor 2,7 GB.

Afwijkingen van het plan:
- Er zijn 10.372 stationsparen met minstens 10 directe treinen per dag, veel meer dan de geschatte 300. Alle paren hebben een pagina; alleen de drukste 500 staan in de sitemap.
- Het histogram van de vertraging is een verdeling over vier klassen geworden, omdat de dagcijfers alleen de grenzen 3, 5 en 10 minuten bewaren.
- Het bestand met verstoringen van Rijden de Treinen is niet gedownload. Dagpagina's tonen daarom de meest vertraagde treinen en geen verstoringen van die dag.
- Storingen komen in het Nederlands uit de feed, ook op de Engelse pagina.

Nog open of niet gecontroleerd:
- De heatmap in het lichte thema is niet in de browser bekeken (de schermafbeelding mislukte); de kalender wel.
- De ranglijst per vervoerder bevat oude namen uit het archief naast de huidige (bijvoorbeeld "Blauwnet" en "Blauwnet (Arriva)").
- 1 tot en met 14 november 2026 ontbreken: het archief van november verschijnt in december en de server draaide toen nog niet.
- Tijdens het testen stonden er geen verstoringen in de feed; de storingenpagina is alleen met een testbericht gecontroleerd.
- Structured data is niet door de validator van schema.org gehaald (fase 6).

### Fase 5 (15-11-2026)

Gebouwd en gecontroleerd:
- Netwerkbeeld: een knop op de kaart kleurt elk spoorvak met treinen naar de gemiddelde vertraging van die treinen. De server rekent dit mee in elke momentopname (224 spoorvakken bij 323 treinen); de kaart haalt het tracé één keer op.
- Terugkijken: een tijdbalk met datum, schuif en afspeelknop toont elke vastgelegde dag vanaf 1 oktober 2025. Posities zijn geschat langs het spoor uit de vastgelegde tijden. Treindetail, route en stationsbord volgen het gekozen moment. Een stap kost de server ongeveer 40 ms.
- Verstoringen: stations die door een verstoring worden geraakt krijgen een ring met uitroepteken; een klik opent de melding in het detailpaneel.
- De server comprimeert nu antwoorden (gzip); de SSE-stream blijft ongecomprimeerd.
- 50 Python-tests en 12 frontend-tests slagen; ruff en de typecontrole zijn schoon. In de browser bekeken: netwerkbeeld live, terugkijken op 31 oktober 2026 met afspelen, treindetail tijdens terugkijken en terug naar live.

Nog open of niet gecontroleerd:
- De verstoringsmarkers zijn alleen met tests gecontroleerd; tijdens het bekijken stonden er geen verstoringen in de feed.
- Terugkijken en netwerkbeeld zijn niet op telefoonbreedte bekeken.
- Bij terugkijken van vandaag ontbreken de uren waarin de server niet draaide.
- Dagen uit het archief hebben vertraging in hele minuten en geen doorkomststations; de geschatte positie is daar grover dan bij zelf gemeten dagen.

### Fase 6 (15-11-2026)

Gemeten met Lighthouse (mobiel, gesimuleerd traag toestel, tegen de lokale server):

| Pagina | Snelheid | Toegankelijkheid | Best practices | SEO | Grootste element |
|---|---|---|---|---|---|
| Kaart | 84 | 100 | 100 | 100 | 4,5 s |
| Punctualiteit | 100 | 100 | 100 | 100 | 0,9 s |
| Station Utrecht Centraal | 100 | 100 | 100 | 100 | 0,8 s |
| Status | 98 | 100 | 100 | 66 (bewust noindex) | 0,9 s |

- Het budget van 2,5 s is gehaald op de inhoudspagina's en niet op de kaart (4,5 s). De tijd zit in het opstarten van MapLibre; de eigen code kost 43 ms. De eerste tekst staat er na 1,1 s.
- Opgelost na de eerste meting: taalknop had een afwijkend label, badges hadden te weinig contrast (4,05), er was geen favicon, bestanden met een hash kregen geen lange cache, en de eerste aanvraag van een overzichtspagina duurde 2 s (nu voorverwarmd).
- SEO-controle (`scripts/seo_audit.py`, skill `seo-audit`): 34 pagina's en 271 interne links gecontroleerd op titel, beschrijving, één H1, koppenvolgorde, canonical, wederkerige `hreflang` en geldige JSON-LD. Geen kapotte links. Titels zijn ingekort; over blijven de treinseriepagina's met lange stationsnamen (68 tekens). De sitemaps hebben nu ook `x-default`.
- Beveiliging, met de hand nagelopen: alle SQL gebruikt parameters, templates escapen automatisch (getest met tekst uit de feed), redirects gaan alleen naar eigen adressen, CSP is aangevuld met `object-src` en `form-action`, HSTS staat aan zodra het adres https is, en terugkijken weigert dagen buiten de vastgelegde periode en leest via een eigen databaseverbinding zodat het de recorder niet ophoudt.
- Nieuw: statuspagina (`/status`), startscript (`scripts/start.sh`, houdt de Mac wakker met `caffeinate`), `Dockerfile`, `.dockerignore` en `fly.toml` (één machine, stopt nooit automatisch, volume voor de database).
- 51 Python-tests en 12 frontend-tests slagen; ruff en de typecontrole zijn schoon.

Niet gedaan of niet gecontroleerd:
- De skills `security-review` en `code-review` konden niet draaien: ze vergelijken met een commit en deze repo heeft er geen. De beveiligingscontrole is daarom handwerk; een codereview door een tweede paar ogen is er niet geweest.
- De `Dockerfile` is niet gebouwd (Docker staat niet op deze Mac) en `fly.toml` is niet gevalideerd (niet ingelogd bij Fly).
- axe is niet apart gedraaid; de toegankelijkheidsscore komt uit Lighthouse, dat dezelfde regels gebruikt. Een ronde met alleen het toetsenbord is niet gedaan.
- Structured data is alleen op geldige JSON gecontroleerd, niet met de validator van schema.org of de Rich Results Test (die hebben een publiek adres nodig).
- Zonder limiet op het aantal aanvragen kan iemand de server belasten door snel veel verschillende dagen terug te kijken; regel dat bij publieke hosting met een limiet of cache ervoor.

Open punten uit eerdere fasen:
- De vergelijking met `trainUpdates.pb` op 20 treinen (nu 6 gekoppeld, hoogstens 56 s verschil).
- Het uitvalverschil met ProRail (6,3% tegen 4,0%) is niet verklaard.
- Vervangende treinen met een zescijferig nummer tellen als eigen rit.
- Op mobiel ligt het midden van de kaart deels onder het paneel.
- Oude vervoerdersnamen uit het archief staan naast de huidige in de ranglijst.
- 1 tot en met 14 november 2026 ontbreken tot het maandarchief verschijnt.

### Codereview na de eerste commit (15-11-2026)

- Eerste commit gemaakt: `6a4f94f`.
- De skill `code-review` (niveau medium, op `src/spoorradar`) gaf 10 bevindingen; alle 10 zijn opgelost:
  - de lijst met trajecten rekende altijd met 7 dagen, ook als er minder volledige dagen waren (zou de lijst bij een volgende run bijna leegmaken); telt nu alleen volledig vastgelegde dagen en ververst elke maandag;
  - het inlezen van het archief liet eigen metingen en de meetdekking van dezelfde dagen staan;
  - de vorige/volgende-links op een dagpagina wezen naar dagen zonder data (404);
  - terugkijken las bij elke stap de hele rittenindex;
  - "vandaag" werd op twee plekken uit de tijdzone van de server afgeleid in plaats van de Nederlandse;
  - verstoringen zonder eindbericht bleven in het geheugen;
  - de as van de lijngrafiek had geen ronde stappen;
  - de storingenpagina en de kaart bouwden de lijst met verstoringen elk apart op;
  - de drukste trajecten werden bij elke aanvraag opnieuw gesorteerd.
- 52 Python-tests en 12 frontend-tests slagen. De fixes staan nog niet in een commit.
- De skill `security-review` vergelijkt met `origin/HEAD` en heeft dus een remote nodig; die is er niet. De handmatige beveiligingscontrole uit fase 6 blijft de enige.

### Verstoringsmarkers hersteld (15-11-2026)

- Melding van Mattia: een uitroepteken bij Holendrecht dat daar niet hoorde.
- Oorzaak: de marker stond op het station waarvoor de melding is gepubliceerd. De plaats van de verstoring staat in het bericht onder `baanvakBeperkingen`: `beperkingen/stations` is het spoor met de beperking, `trajecten/stations` het hele getroffen traject.
- Nu: markers op het spoor met de beperking, en het paneel toont het traject in rijrichting. Voor "Bodegraven - Alphen" zijn dat 2 markers (was 29 stations). Gecontroleerd met 13 echte verstoringen uit de feed en een test op het opgenomen bericht.
- Niet gereproduceerd: het lange laden en het vraagteken na de klik. De melding kwam bij mij in 2 ms terug en de server gaf geen fouten.
- 52 Python-tests slagen. Deze wijziging en de fixes uit de codereview zijn nog niet gecommit.
- Vervolg na Mattia's antwoord dat het vraagteken in het paneel stond: het vraagteken was het vakje voor een onbekende treinsoort; dat vakje vervalt nu als de soort onbekend is. Een klik op het uitroepteken kon ook de trein of het station eronder openen: de marker staat nu rechtsboven het station en alleen een klik op het uitroepteken zelf opent de verstoring. In de browser gecontroleerd bij Bodegraven (marker opent de melding, het station ernaast opent het stationsbord). Het lange laden is niet gereproduceerd.

### Beveiliging en open punten (15-11-2026, avond)

- Tweede commit `8a306f3`; privé-repo op GitHub: https://github.com/mattiadecri10/spoorradar.
- De skill `security-review` bekijkt alleen wijzigingen die nog niet op `origin` staan. Na de push was dat verschil leeg, dus de skill had niets te beoordelen. In plaats daarvan is de code die invoer van buiten verwerkt met de hand doorgelopen. Aangepast:
  - een bericht uit de feed wordt uitgepakt met een bovengrens van 8 MB; een te groot bericht wordt overgeslagen in plaats van het geheugen te vullen;
  - de live stream weigert boven 2.000 open verbindingen (503 met Retry-After);
  - een trajectpagina bestaat alleen voor bekende directe verbindingen (minstens 10 treinen per dag), zodat niemand de server voor elk stationspaar kan laten rekenen;
  - de Dockerfile gebruikt een vaste versie van uv in plaats van `latest`.
- Nagelopen en in orde bevonden: de XML-parser lost geen entiteiten op en gaat niet het netwerk op, alle tekst uit de feed wordt in templates en in de kaart-app ge-escaped, JSON in de pagina kan geen script-tag sluiten, redirects gaan alleen naar eigen adressen.
- Mobiel: een gekozen trein of station komt nu boven het paneel te staan in plaats van eronder. Netwerkbeeld en terugkijken zijn op telefoonbreedte bekeken; de tijdbalk past.
- Vergelijking met `trainUpdates.pb`: het script koppelt nu via het treinnummer uit de dienstregeling en gaat door tot er 20 treinen zijn. De laatste geslaagde run (met de oude koppeling) vergeleek 13 treinen met hoogstens 41 s verschil. De nieuwe versie is niet gedraaid: de bron gaf drie keer "429 Too Many Requests". Opnieuw proberen met `uv run python scripts/crosscheck.py`, hooguit eens per paar minuten.
- 53 Python-tests en 12 frontend-tests slagen.

Blijft open:
- Het uitvalverschil met ProRail (6,3% tegen 4,0%).
- Vervangende treinen met een zescijferig nummer tellen als eigen rit.
- Oude vervoerdersnamen uit het archief naast de huidige.
- Geen limiet op het aantal aanvragen per bezoeker; regel dat bij hosting.
- Dockerfile niet gebouwd, `fly.toml` niet gevalideerd, toetsenbordronde niet gedaan, structured data niet door een externe validator.

### Open punten afgewerkt en vervolgplan (15-11-2026, laat)

Gedaan:
- Aanvraaglimiet per bezoeker (15 per seconde, piek 120; statische bestanden en `/healthz` vallen erbuiten). Achter een proxy leest hij het adres uit de kop, alleen als `SPOORRADAR_TRUST_PROXY=1` staat.
- Paginaweergaven worden geteld per dag en paginasoort, zonder cookie en zonder IP-adres; zichtbaar op `/status`. Zoekmachines tellen niet mee.
- Automatische tests op GitHub (`.github/workflows/ci.yml`): ruff, pytest, typecontrole, vitest en de bouw van de kaart-app. Nog niet gedraaid; dat gebeurt bij de eerste push.
- Vergelijking met `trainUpdates.pb`: 20 treinen vergeleken van de 335 die in beide bronnen reden. 19 weken hoogstens 55 s af, één 86 s (trein 6671). De afspraak was hoogstens 60 s; de controlebron ververst één keer per minuut, wat zo'n uitschieter kan verklaren, maar dat is niet aangetoond.
- Uitvalverschil met ProRail: grotendeels verklaard. Het officiële cijfer was 2,4% in 2019 en in 2020; onze cijfers zijn 2,5% en 7,9%. In een gewoon jaar komen ze dus overeen; in een jaar met een aangepaste dienstregeling tellen wij treinen mee die vooraf zijn geschrapt en het officiële cijfer niet. De methodepagina is hierop aangepast. De exacte definitie van ProRail voor 2026 heb ik niet gevonden.
- Toetsenbordronde: alle 91 bedienbare onderdelen van de kaartpagina hebben een naam, de focusring is zichtbaar bij tabben, Enter opent het treindetail en Escape sluit het.
- 54 Python-tests en 12 frontend-tests slagen.

Blijft open:
- Vervangende treinen met een zescijferig nummer tellen als eigen rit; oude vervoerdersnamen staan naast de huidige.
- Dockerfile niet gebouwd, `fly.toml` niet gevalideerd, structured data niet door een externe validator.

Vervolg, in deze volgorde:
1. Vóór livegang: aanmelden bij GOVI en de voorwaarden lezen op commercieel gebruik; naam en domein kiezen; hosting kiezen en de Docker-build daar testen; back-up van de database regelen.
2. Livegang: database op de server opbouwen met `spoorradar backfill` in plaats van 2,7 GB te uploaden; sitemap aanmelden bij Google en Bing; structured data valideren.
3. Eerste drie maanden: bezoek per paginasoort volgen op `/status`; pas daarna kiezen voor advertenties, affiliate of een betaalde dienst.
4. Productideeën: melding bij vertraging van je vaste trein, herinnering voor geld terug bij vertraging, openbare API en CSV, insluitbare widget voor stations, jaarlijks punctualiteitsrapport voor de pers.

### Verbeterpunten (15-11-2026, avond)

- Vervangende treinen: een zescijferig nummer telt nu mee bij de serie van de trein die hij vervangt (301765 hoort bij trein 1765, serie 1700). Gecontroleerd op oktober 2026: alle 2.631 ritten in de reeks 30xxxx hadden dezelfde dag een basistrein met dezelfde route. De bestaande cijfers zijn samengevoegd (61.170 dagcijfers verplaatst). Reeksen die de documentatie niet noemt (90xxxx tot 92xxxx) blijven staan.
- Niet opgelost bij vervangende treinen: de vervallen stops van de basistrein tellen nog als uitval, ook als de vervangende trein ze rijdt. Dat verhoogt ons uitvalcijfer; hoeveel is niet gemeten.
- Vervoerders: varianten van één merk delen nu één pagina en één regel in de ranglijst (Blauwnet, R-net, RRReis), zodat de reeks sinds 2019 doorloopt. Foutieve sleutels uit het archief (cijfers, een punt) vallen weg.
- Treinpagina's: eigen cijfers over de laatste 30 dagen (op tijd op het eindpunt, gemiddelde en grootste vertraging, uitval) en een inleiding met route en vertrektijd. Vindbaar vanaf 14 dagen geschiedenis; er is een sitemap voor treinen die in vier weken minstens 14 keer reden.
- Kaartpagina: Lighthouse-snelheid van 83 naar 100, grootste element van 4,7 s naar 1,1 s. De oorzaak was de bronvermelding van de kaart, die pas verscheen als de kaartbibliotheek klaar was; die staat nu vast in de pagina. De kaart zelf tekent op een trage telefoon nog steeds pas na enkele seconden; lijst en tellers staan er direct.
- 57 Python-tests en 12 frontend-tests slagen. Nog niet gecommit.


## Controle vóór publicatie (17-11-2026)

Getest: 59 pytest, 12 vitest, ruff, typecheck, build; drie crawls van samen ruim 700 pagina's uit alle sitemaps plus 450 interne links.

Opgelost:
- Dag-, maand- en jaarpagina's deden koud 4 tot 6 s: ranglijsten lazen alle rijen van een dimensie. Index `agg_day_period (dim, service_date)` toegevoegd; nu 0,01 tot 0,7 s.
- Seriepagina's van series die het laatste jaar niet reden gaven 404 terwijl oude dagpagina's ernaar linken; ze tonen nu hun historie (noindex).
- HEAD-verzoeken gaven 405; nu 200 zonder inhoud (`HeadAsGet`), de SSE-stream uitgezonderd.
- Kaartpagina had geen h1; verborgen h1 toegevoegd.
- Statuspagina en `replay/range` deden koud 3 s en hielden daarbij de schrijfvergrendeling vast; tellingen lopen nu via de leesverbinding (1 uur onthouden, vooraf gevuld) en de dagreeks komt direct uit de index.

- Station- en trajectpagina's deden bij het eerste bezoek 1 tot 4 s, omdat ze 400 dagen ritdetail doorrekenden. Dat detail wordt nu vooraf berekend en opgeslagen (`detail_cache`); een achtergrondtaak (`_warmer`, eigen leesverbinding) ververst stations dagelijks en trajecten wekelijks. Stations 0,01 tot 0,3 s. De eerste vulling van ruim 10.000 trajecten duurt ongeveer anderhalf uur; tot een traject aan de beurt is rekent de pagina zoals voorheen.

## Hosting en naam (30-11-2026)

Besluit van Mattia: domein treinvertragingen.nl (spoorradar.nl is van iemand anders). Hosting op Fly.io met de database op de server zelf, Cloudflare (gratis) ervoor. Vercel, Supabase en Resend niet: de verzamelaar moet altijd aan staan en de site verstuurt geen e-mail. Doel op termijn: Google AdSense.

- [x] Sitenaam en adres in `fly.toml` en `config.py`; titel van de kaartpagina met het zoekwoord vooraan
- [ ] Mattia: domein registreren, `fly auth login`, GOVI-voorwaarden lezen (commercieel gebruik)
- [ ] App en volume aanmaken, deployen, historie op de server opbouwen, feed controleren
- [ ] Domein en Cloudflare koppelen (www naar hoofddomein), HTTPS controleren
- [ ] Sitemaps aanmelden bij Google en Bing, structured data valideren
- [ ] Later: toestemmingsmelding, advertentieplekken, ads.txt en privacypagina voor AdSense

## Live gezet (01-12-2026)

- [x] Fly-app `treinvertragingen` en schijf `spoorradar_data` (10 GB, ams) aangemaakt; één machine, 1 GB.
- [x] Container voor het eerst gebouwd. Twee startfouten opgelost: schijf werd als root gekoppeld (startscript `scripts/docker-entrypoint.sh`), en `uv run` wilde een cachemap aanmaken (server start nu rechtstreeks uit `.venv`).
- [x] Database (2,5 GB) en geometrie van de laptop naar de server gezet; controlesom gelijk.
- [x] Tellingen worden bewaard in `detail_cache` en hooguit eens per uur op de achtergrond ververst; statuspagina direct na herstart van 37 s naar 0,1 s.
- [x] Fly-certificaten aangevraagd voor treinvertragingen.nl en www.
- [x] Cloudflare-zone (gratis) aangemaakt met A 66.241.124.175 en AAAA 2a09:8280:1::233:5871:0 voor @ en www, zonder proxy. Bot Preference Sync uit, zodat onze robots.txt ongewijzigd blijft.
- [x] Nameservers bij TransIP gezet op dax.ns.cloudflare.com en raquel.ns.cloudflare.com (01-12, doorvoeren duurt circa een uur).
- [x] Nameservers actief (01-12, 23:20). Certificaten kwamen pas nadat ook `_acme-challenge` (CNAME) en `_fly-ownership` (TXT) voor @ en www in Cloudflare stonden. Site bereikbaar op https://treinvertragingen.nl en www.
- [x] Cloudflare-proxy aan op A en AAAA van @ en www (02-12). Vooraf opgelost: de aanvraaglimiet leest achter Cloudflare `cf-connecting-ip`, alleen als de afzender een Cloudflare-adres is.
- [x] Cloudflare-regel: www stuurt met 301 door naar het hoofddomein, met behoud van de zoekreeks.
- [ ] Versleuteling: Full (Strict) gekozen en opgeslagen, maar het overzicht toont "Full"; nog nakijken.
- [ ] Sitemaps aanmelden bij Google en Bing; gestructureerde data extern valideren.
- [ ] Routedetails vullen zich op de server (duur niet gemeten).

## Zoektermen (01-12-2026)

Bron: Google-zoeksuggesties voor Nederland (volgorde, geen zoekvolumes). Echte volumes vragen een betaalde bron; de OpenSEO-skills (every-app/seo-party-skills) werken alleen met een gekoppeld OpenSEO-account.

| Groep | Zoektermen | Pagina |
|---|---|---|
| Vandaag en nu | treinvertragingen vandaag, actuele treinvertragingen, ns vertraging vandaag, ns vertragingen nu | kaart, vertragingen nu |
| Storingen | treinstoringen vandaag, ns storingen (en werkzaamheden, actueel), treinstoring + stad | storingen |
| Live volgen | live treinen volgen, live treinen kaart, treinradar, waar is mijn trein | kaart |
| Station | actuele vertrektijden + station, vertraging trein + stad | stationspagina's |
| Traject | vertraging trein zwolle emmen, trein vertraging amsterdam utrecht | trajectpagina's |
| Cijfers | punctualiteit ns 2025, stiptheid ns | punctualiteit, vervoerders |
| Geld terug | ns vertraging geld terug, vergoeding, claimen, compensatie | nog geen pagina |

- [x] Titels, koppen en beschrijving van kaart, vertragingen nu, storingen, stations en vervoerders aangepast.
- [ ] Pagina "Geld terug bij treinvertraging" (grootste groep zonder pagina; regels per vervoerder eerst verifiëren).
- [ ] Overslaan: "treinvertraging nl betrouwbaar/reviews/trustpilot" (zoekt een ander bedrijf), NMBS/België/Duitsland, vluchten.

## Domein live (01-12-2026, 23:45)

- [x] Cloudflare-zone (gratis) met A 66.241.124.175 en AAAA 2a09:8280:1::233:5871:0 voor @ en www, zonder proxy; Bot Preference Sync uit. Nameservers bij TransIP op dax en raquel.ns.cloudflare.com, actief sinds 23:20.
- [x] Fly-certificaten uitgegeven om 23:45 (Let's Encrypt, tot 01-03-2027). Site bereikbaar op https://treinvertragingen.nl en www; http stuurt door naar https; canonical wijst naar het hoofddomein.
- [x] Fly stopte de machine tot 23:04 elke 5 minuten (proefaccount); na het toevoegen van een kaart draait hij door.
- [ ] Vóór de Cloudflare-proxy aan mag: `client_ip` in `web/guard.py` leest `fly-client-ip`; achter Cloudflare is dat een Cloudflare-adres en zou de aanvraaglimiet alle bezoekers samen afknijpen. Eerst `cf-connecting-ip` vertrouwen als de aanvraag aantoonbaar van Cloudflare komt. Daarna `_acme-challenge`-CNAME's en `_fly-ownership`-TXT zetten (waarden: `fly certs setup <host>`), anders verlengt Fly het certificaat niet.
- [ ] Koude stations- en trajectpagina's doen er op de server 1 tot 10 s over tot de achtergrondtaak ze heeft voorberekend (Amsterdam Centraal koud 9,6 s, daarna 1,0 s).
- [x] 02-12: Cloudflare-versleuteling van "Full" naar "Full (strict)" gezet; www stuurt met 301 door naar het hoofddomein, met pad en zoekdeel behouden. Via Cloudflare getest.

## Pagina geld terug bij treinvertraging (02-12-2026)

- [x] `/geld-terug-bij-treinvertraging` en `/en/train-delay-refund`: regels van NS, Arriva, Keolis/Blauwnet/RRReis, Qbuzz en Breng, internationale regels, klachtenroute, veelgestelde vragen met FAQPage-gegevens. In de voet van elke pagina en in de sitemap.
- Bronnen: alleen de sites van de vervoerders, Rijksoverheid en Verordening (EU) 2021/782, gelezen op 02-12-2026. Vaste gegevens en de controledatum staan in `web/refund.py`.
- Bewust weggelaten omdat het niet te bevestigen was: percentages van Keolis/RRReis en Breng, Arriva buiten Groningen en Gelderland, minimumbedrag bij Arriva en Qbuzz, of NS uitkeert bij een staking van eigen personeel.
- [ ] Elk halfjaar de regels opnieuw nalopen en `CHECKED` bijwerken.

## Google Search Console (02-12-2026)

- [x] Domeinproperty `treinvertragingen.nl` toegevoegd en geverifieerd via een TXT-regel in Cloudflare (`google-site-verification=...`; laten staan, anders vervalt de verificatie).
- [x] `https://treinvertragingen.nl/sitemap.xml` ingediend.
- [ ] Over een paar dagen in Search Console nakijken: sitemapstatus "Geslaagd", aantal ontdekte pagina's, en het rapport Pagina's voor wat wel en niet is geïndexeerd.
- Bing Webmaster Tools overgeslagen op 02-12 (keuze van de eigenaar; vraagt een eigen account). Bing vindt de sitemap via `robots.txt`.

## Repo openbaar (02-12-2026)

- [x] https://github.com/mattiadecri10/spoorradar staat op openbaar. Vooraf de hele geschiedenis gescand: geen sleutels, wachtwoorden of kaartnummers.
- [x] README en MIT-licentie toegevoegd (02-12). De licentie dekt de code, niet de gegevens van NDOV, Rijden de Treinen en OpenStreetMap.

## Google AdSense voorbereid (02-12-2026)

- [x] Instelling `SPOORRADAR_ADSENSE_CLIENT`. Leeg (zoals nu live): geen advertenties, geen script van Google, privacytekst ongewijzigd. Gevuld: advertentiescript op elke pagina, `/ads.txt`, ruimer beveiligingsbeleid (`strict-dynamic`) en eerlijke teksten op de privacy- en over-pagina.
- [x] Lokaal met een proefcode getest in de browser: kaart, stationspagina, privacypagina en ads.txt werken zonder fouten in de console. Echte advertenties zijn niet getest; dat kan pas met een goedgekeurd account.
- [ ] Eigenaar: AdSense-account aanmaken, site `treinvertragingen.nl` toevoegen, uitgeverscode doorgeven.
- [ ] Eigenaar: in AdSense onder Privacy en berichten het Europese toestemmingsbericht aanzetten (verplicht voor bezoekers uit de EER). De privacypagina belooft dat venster.
- [ ] Eigenaar: GOVI/NDOV-voorwaarden lezen op commercieel gebruik vóór de advertenties aan gaan.
- [ ] Daarna: `fly secrets set SPOORRADAR_ADSENSE_CLIENT=ca-pub-...` of in `fly.toml`, deployen, en op de live site controleren op consolefouten en het toestemmingsvenster.
