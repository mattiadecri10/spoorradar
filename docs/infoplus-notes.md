# InfoPlus / KV6 parser reference

Distilled from the official interface documents on `data.ndovloket.nl/docs/` and `bison.dova.nu`.
**NOT FOUND** means the documents do not answer the point. Nothing here is guessed.

Three kinds of statement are kept apart:

- **Doc**: stated in a document or schema annotation (cited).
- **Example**: seen in the example messages NS ships with the documents (not a rule).
- **Capture**: seen in `data/capture/capture-20261115-111243.jsonl.gz` (10 minutes, 9,674 messages). Not documentation; a short sample.

## Sources

| Key | Document | Location under `data.ndovloket.nl/docs/` |
|---|---|---|
| DVS | Publicatiedocument DVS voor NDOV 2.1, 30-08-2023 (20 p.) | `infoplus/DVS/` |
| DVS-old | DVS 1.8 (2016), 1.91 (2019), 1.97 (2022) | `infoplus/DVS/` |
| DAS | Publicatiedocument DAS voor NDOV 2.3, 12-01-2022 (14 p.); 2.2 (2019) | `infoplus/DAS/` |
| RIT | Publicatiedocument RITI voor NDOV 1.3, 10-01-2022 (25 p.) | `infoplus/RIT/` |
| RIT-XSD | `ri-cdm-rit-v5.xsd`, `ri-cdm-common-v5.xsd` (RIT-v5-wsdl-xsd.zip); v2.10/v2.5 XSDs | `infoplus/RIT/` |
| RIT-EX | `Voorbeeldberichten Push RitInfo.txt` (2018), v4 train and bus examples (2023), `NDOV_pull_berichten.zip` | `infoplus/RIT/` |
| DVS-XSD | `DVS/ri-cdm-dvs-new.xsd`, `DAS/ri-cdm-das-new.xsd`, `ri-cdm-common-new.xsd` in `WSDL-XSD NDOV.zip` | `infoplus/VI/` |
| TP | Publicatiedocument NDOV NS-Treinposities v1.3, 30-11-2016, status "CONCEPT" (12 p.), `TreinLocatie.xsd` | `infoplus/TreinLocatie/` |
| VI3-XSD | `ri-cdm-common-vi-v3.xsd`, `ri-cdm-vi-stb-v3.xsd`, `ri-cdm-vi-trb-v3.xsd`, example XMLs | `infoplus/VI/lab3/` |
| VI-PDF | Publicatiedocument PPV Verstoringsinformatie Push v3.1, 30-06-2020 (48 p.) | `infoplus/VI/` |
| KV6 | TMI8 KV6 v8.1.3.1, 08-01-2020 (current, bison.dova.nu); v8.1.2.0 (2015) | `bison/kv6/` holds v8.1.2.0 |
| IFF | Publicatiedocument IFF v1.5, 18-05-2022 | `iff/` |

Version caveats:

- The live feeds are `InfoPlusDVSInterface4`, `InfoPlusDASInterface4` (namespace `urn:ndov:cdm:trein:reisinformatie:data:4`), `InfoPlusRITInterface5` (`urn:ns:cdm:reisinformatie:data:rit:5`), `InfoPlusSTBInterface3` / `TRBInterface3` (`urn:ns:cdm:reisinformatie:data:vi:3`) (Capture).
- The folder has matching XSDs for RIT v5 and STB/TRB v3. The only DVS/DAS XSD is an older namespace version. Match on local element names.
- The only disruption PDF (VI-PDF) describes the predecessor of the v3 STB/TRB format. No PDF exists for v3.
- The only train-position document is from 2016. No document exists for `NStreinpositiesInterface5`.

---

## 1. DVS (departures per station)

Root `ReisInformatieProductDVS` → `RIPAdministratie`, `DynamischeVertrekStaat` (`RitId`, `RitDatum`, `RitStation`, `Trein`). One message is one train at one station. A newer message overwrites the older one (DVS §4.2 rule 002, p.13).

### 1.1 `TreinStatus`

| Value | Meaning | Source |
|---|---|---|
| 0 | Onbekend. No actual information yet for this train at this station. Most trains start with this. | DVS §4.3 rule 128a, p.15 |
| 1 | Nadert. Train is authorised to run to this station on this track; assume it is the next train to arrive. (DVS 1.97 worded it as: train has left the previous station.) | rule 128b, p.15 |
| 2 | Binnenkomst. Train has entered the station and is (almost) at the platform. Also given at the origin once the train has been physically renumbered. | rule 128c and footnote 21, p.15 |
| 3 | Deuren open. Not delivered. | rule 128d, p.15 |
| 4 | Deuren gesloten. Not delivered. | rule 128d, p.15 |
| 5 | Vertrokken. Consumer must delete the row. | rule 128e, p.15 |

Schema annotation gives the same six values (DVS-XSD `TreinStatusType`).
Capture: only 0, 1, 2, 5 occur; order 0 → 1 → 2 → 5; no message followed a status 5 for the same station and `RitId`.

### 1.2 `WijzigingType` in DVS

DVS §3 table, p.11 (checked against the rendered page). X marks the level where the code occurs.

| Code | Meaning | Trein | TreinVleugel | MaterieelDeelDVS |
|---|---|---|---|---|
| 10 | Vertrekvertraging (departure delay) | X | | |
| 12 | Vertrektijdwijziging: the planned departure time itself was changed | X | | |
| 20 | Vertrekspoorwijziging (platform change) | X | X | |
| 22 | Vertrekspoorfixatie (DVM, dynamic platform allocation). Explicitly not a platform change (footnote 20, p.15) | X | | |
| 30 | Stopgedragwijziging (stopping pattern changed) | | X | |
| 31 | Extra (nieuw) vertrek: "Extra trein" | X | | |
| 32 | Vervallen vertrek: "Rijdt niet" / "Cancelled" | X | | |
| 33 | Omleiding van de rit (diverted) | | X | |
| 34 | Ritverkorting: "Rijdt niet verder dan X" | | X | X |
| 35 | Ritverlenging: "Rijdt verder naar X" | | X | X |
| 36 | Herkomstverkorting. Only together with 32, see 1.3 | X | | |
| 41 | Ritverlegging: "Let op, rijdt naar X" | | X | X |
| 50 | Bijgemengde geplande trein- en TVV-ritten: mixed in by PPV, no actual information | X | | |
| 51 | Bijgemengde geplande TVV-ritten: planned rail-replacement, no actual information | X | | |
| 52 | Actual (JITT, manual) mutation of a TVV journey | X | | |
| 80 | Onlogisch materieel bij Intercity (Intercity run with Sprinter stock) | X | | |
| 81 | Onlogisch materieel bij Sprinter | X | | |
| 82 | Materieel afgesloten (unit locked, not for passengers) | | | X |
| 83 | Materieel bijgeplaatst (unit added at this station) | | | X |
| 84 | Materieel afgetrapt (unit detached here: do not board it) | | | X |
| 85 | Materieel afgereden (detached unit has left; only with 84) | | | X |
| 40 | Legacy: "Huidige treinstatus verschilt van vorige treinstatus". Listed in DVS 1.8 and 1.91 only; absent from 1.95 onward | X | | |

Notes:

- Rule 139/140 (p.16): the same code in both wings means train level; a code in one wing applies to that wing.
- Capture: Trein 10, 20, 22, 31, 32, 50, 51; TreinVleugel 20, 30, 34; MaterieelDeelDVS 83, 84. All consistent with the table.
- Capture: code 10 is present exactly when `ExacteVertrekVertraging` ≥ 60 s (1,114 of 1,114); never below.

### 1.3 Cancelled departure

- **Doc**: `WijzigingType` 32 at `Trein` level, text "Rijdt niet" / "Cancelled" (DVS rule 132, p.16).
- **Doc**: with 32, the fields for 10, 20, `NietInstappen` and `AchterBlijvenAchtersteTreinDeel` are "not filled" (rule 165, p.17). Do not report a delay for a cancelled train (§2.3 points 9 and 11, p.8).
- **Doc**: 32 together with 36 means the train does run but starts at a later station; the departure at this station is still cancelled. Used only for international and special trains (footnote 16, p.11).
- **Doc**: a replacement train that takes over the slot is not flagged. `TreinNummer` becomes the replacement number (100000, 200000, 300000 series) while `RitId` stays the base number. Key on `RitId`, not `TreinNummer`. A cancelled replacement gets no 32; instead a new DVS arrives with `RitId` = `TreinNummer` (§4.3.5, p.19-20).
- **Doc**: partial cancellation seen from this station is 34 at wing level.
- **Capture**: cancelled rows have status 0, `ExacteVertrekVertraging` PT0S, both platform entries present, `NietInstappen` N (7 rows).

### 1.4 First message, last message, removal

- **Doc, first**: all trains departing within [70] minutes are selected; may widen to 140 minutes (DVS §2.2 point 3, p.6; §4.1, p.13). The revision note for 1.96 says the window went from 70 to 90 minutes (p.3). The body text was not updated.
- **Capture**: largest lead before planned departure is 90.0 minutes; new trains appear at 89-90 minutes.
- **Doc, removal**: there is no separate delete message. A message with `TreinStatus` 5 is the delete trigger (rule 003, p.13; rule 128e, p.15).
- **Doc, fallback**: if no status 5 arrives within 10 minutes after the computed actual departure, assign it yourself (rule 128e). Rows are wiped on status or on time (§2.2 point 13, p.7).
- **Doc**: a mixed-in journey (code 50/51) is wiped after its planned departure time has passed (§1.2, p.4).
- **Capture**: status 5 arrives 0-59 s after the actual departure time.
- Last message for a cancelled train: **NOT FOUND**.

### 1.5 `InfoStatus`, exact and damped delay

- **Doc**: `InfoStatus` is `Gepland` or `Actueel` (DVS-XSD `infoStatus`). It appears on `VertrekTijd` (always both), `TreinEindBestemming`, `TreinVertrekSpoor` (0-4), `VerkorteRoute`, `StopStations`, wing and unit destinations.
- **Doc**: the planned reference is the last delivered logistic plan for times, the yearly plan for the rest (DVS §2.2 point 6, p.6). Code 12 says the planned time itself moved.
- **Doc**: `ExacteVertrekVertraging` is the difference between planned and actual, to the second (DVS-XSD `ExacteVertragingType`). Type `xsd:duration`, e.g. `PT1M26S`.
- **Doc**: `GedempteVertrekVertraging` is "the exact delay rounded to 5-minute precision" (DVS-XSD `GedempteVertragingType`). Exact rounding rule: **NOT FOUND**.
- **Doc**: both are mandatory in DVS and DAS (DVS-XSD), optional in RIT.
- **Doc**: the display value drops the seconds (rule 122, p.14).
- **Capture**: damped is the exact value rounded to the nearest 5 minutes: 149 s → PT0S, 150 s → PT5M, 446 s → PT5M, 455 s → PT10M, 748 s → PT10M, 754 s → PT15M.
- **Capture**: `VertrekTijd` Actueel minus Gepland equals the exact delay in 2,837 of 3,161 messages and differs in 324 (often minute-truncated). Use `ExacteVertrekVertraging` for statistics.
- Negative (early) durations: **NOT FOUND**. Capture has none.

### 1.6 `NietInstappen`, `RangeerBeweging`, `SpoorFase`

| Field | Meaning | Source |
|---|---|---|
| `NietInstappen` | J = alighting only at this stop. N = boarding only, or boarding and alighting. Absent when the train does not stop. Do not show J trains in a departure list. | DVS-XSD `NietInstappenType`; DVS §2.3 point 7, p.8; rule 130, p.15 |
| `RangeerBeweging` | Always N. Shunting movements are excluded by the subscription. | DVS footnote 12, p.10; rule 110, p.14; §1.2, p.4 |
| `SpoorFase` | Part of a platform track, one lowercase letter a-d, optional. Not filled for TVV. | DVS-XSD `SpoorFaseType`; DVS footnote 11, p.10 |

`TreinVertrekSpoor` may occur up to 4 times: planned and actual, times two tracks for DVM at Schiphol and Amsterdam Zuid (DAS footnote 5, p.8).

### 1.7 Rail-replacement buses (TVV) and `TreinSoort`

- **Doc**: TVV is not in InfoPlus; PPV mixes it in. Only TVV run by the rail operator itself, between stations (DVS §1.2 and §1.4, p.4-5).
- **Doc**: marked by code 50 and 51 (planned, no actual information) or 52 (manual mutation). Platform and phase are not filled.
- **Doc**: journey numbers 900000-999999, meaningless to passengers (DVS §1.4, p.5). RIT §1.5 (p.5) splits this: 900000-979999 fixed, 980000-999999 variable.
- **Doc**: `Wijziging/TVVOmschrijving` = "modality of the replacement transport" (DVS-XSD). Capture: never present.
- **Capture**: bus rows carry 50 and 51 and zero platform elements.
- List of `TreinSoort` codes: **NOT FOUND**. The schema refers to a "stamtabel TreinSoort" that is not published. RIT §3.2 point 6 (p.14) warns that carriers and train types outside the timetable tables can occur.
- **Doc, IFF only**: the timetable code list (IFF Bijlage 1, p.24) has `BUS` Stopbus i.p.v. trein, `NSS` Snelbus i.p.v. trein, `NSM` Metro i.p.v. trein, `NST` Tram i.p.v. trein, `IC`, `SPR`, `ST`, `S`, `ICE`, `EC`, `EST`, `THA`, `TGV`, `HSN`, `HSI`, `INT`, `NJ`, `EN`, `CNL`. These are IFF codes, not the InfoPlus table.
- **Capture**: live codes differ from IFF for buses. Seen: `SPR` Sprinter, `IC` Intercity, `ST` Stoptrein, `ICD` Intercity direct, `S` Sneltrein, `ICE`, `ECD` Eurocity Direct, `ECC` EuroCity, `EST` Eurostar, `NJ` Nightjet, `BST` Stopbus ipv trein, `BSN` and `BTS` Snelbus ipv trein, `STO` Toegankelijke bus.
- `TreinFormule`: 1 stoptrein, 2 sneltrein, 3 intercity, 4 international, 5 special (DVS-XSD, "for example").

---

## 2. DAS (arrivals per station): differences from DVS

Root `ReisInformatieProductDAS` → `DynamischeAankomstStaat` → `TreinAankomst`. Changes are in `WijzigingHerkomst`.

| Point | DAS | Source |
|---|---|---|
| `TreinStatus` | Only 0 (not yet called here), 2 (at the platform), 5 (departed) | DAS footnote 2, p.7; rule 127, p.13 |
| Window | 90 minutes (§2.2), 70 minutes (§4.1); the revision note says 90 | DAS p.2, p.5, p.11 |
| Removal | No delete message. Delete 30 minutes after actual arrival, or on status 5 | DAS §2.2 point 4, p.5; rule 003, p.11 |
| Buses | No TVV in DAS | DAS §1.2, p.3 |
| Not delivered | Trains where alighting is not allowed; stop lists; tips; facilities; rolling stock | DAS §1.2, p.3; §2.3, p.6 |
| Fields | `TreinHerkomst`, `AankomstTijd` (both statuses), `ExacteAankomstVertraging`, `GedempteAankomstVertraging`, `TreinAankomstSpoor` (0-4), `VerkorteRouteHerkomst` | DAS §3.1, p.7-9 |
| Display delay | Rounded to whole minutes | DAS rule 122, p.12 |

`WijzigingType` in DAS (DAS §3.1 table, p.9, checked against the rendered page):

| Code | Meaning |
|---|---|
| 11 | Aankomstvertraging (arrival delay) |
| 13 | Aankomsttijdwijziging: the planned arrival time itself was changed |
| 21 | Aankomstspoorwijziging |
| 23 | Aankomstspoorfixatie (DVM); not a platform change |
| 33 | Omgeleide trein |
| 36 | Herkomstverkorting: "Vandaag afkomstig uit X" |
| 37 | Herkomstverlenging |
| 38 | Extra aankomst: "Extra trein" |
| 39 | Vervallen stop: "Rijdt niet" (cancelled arrival) |
| 40 | Legacy, DAS 2.2 only: train status differs from previous |

- Cancelled arrival is code 39 (DAS rule 134, p.14).
- Known issue: at the end point of a replacement journey two DAS messages can exist, one cancelled and one arriving (DAS §3.2 point 1, p.10).
- Known issue: at Schiphol, DVM allocation for arrived trains is reported as a platform change (§3.2 point 7).
- **Capture**: codes 11, 21, 23, 30, 36, 38, 39. Code 30 is not in the DAS table. Status 5 arrives up to 9 minutes after the actual arrival time. `AankomstTijd` Actueel minus Gepland always equals the exact delay.

---

## 3. RIT (whole journey)

Root `ReisInformatieProductRitInfo` (`@TimeStamp`, `@Versie`) → `RIPAdministratie`, `RitInfo`.

### 3.1 Structure

| Level | Content | Source |
|---|---|---|
| `RitInfo` | `TreinNummer`, `TreinDatum`, `TreinSoort@Code`, `Vervoerder`, `Reisplanner` J/N, 1..n `LogischeRit`. Identify by `TreinDatum` + `TreinNummer` | RIT §5.1.2, p.22 |
| `LogischeRit` | The longest journey one planned unit makes, starting at the start of a logistic journey. `LogischeRitNummer` is a string | RIT §1.7, p.6; RIT-XSD |
| `LogischeRitDeel` | All or part of one logistic journey, with exactly one train number in `LogischeRitDeelNummer` | RIT §2.2, p.7 |
| `LogischeRitDeelStation` | Every station the train passes, including pass-throughs | RIT §2.2 footnote 2, p.7 |

- **Doc**: several `LogischeRitDeel` mean a through connection (doorgaande verbinding): the stock continues under another train number and passengers stay seated. Maximum three trains (RIT §1.7, §2.5, p.6-9).
- **Doc**: train 4741 Uitgeest-Amsterdam continuing as 7441 to Rhenen gives two messages. RitInfo 4741 holds parts 4741 and 7441. RitInfo 7441 holds part 7441 only (§2.5, p.8). The same part therefore arrives in two messages; de-duplicate on part number and date.
- **Example**: `LogischeRitNummer` is `6926_7826`; the junction station appears twice, as the last stop of the first part (arrival only) and the first stop of the second (departure only).
- **Doc**: `MaterieelDeelVolgendeLogischeRitDeel` gives the next train number, only at the junction station (RIT-XSD).
- **Doc**: a broken through connection shows the second part fully cancelled with code 34 (§2.5, p.9).
- **Doc**: splitting and combining: "the rarely used wing train is not worked out further and works the same way" (§2.5, p.8). `MaterieelWijzigingType` is `Combineren`, `Splitsen`, `Bijplaatsen`, `Aftrappen` (RIT-XSD). Meaning of several `LogischeRit` in one message beyond that: **NOT FOUND**.
- **Capture**: every message has one `LogischeRit`; 3 of 643 have two parts.

### 3.2 Stop-level fields

| Field | Meaning | Source |
|---|---|---|
| `Stopt` | J/N, absent or present twice (`Gepland`, `Actueel`) | RIT-XSD `StoptType` |
| `StationnementType` | U alighting only, I boarding only, D pass-through, N not for passengers (added in schema 3.0), " " boarding and alighting. Enumerated values are U, I, D, X, N; the annotation does not name X | RIT-XSD v5 `StationnementTypeType` |
| `AankomstTijd`, `VertrekTijd` | 0-2 each, with `InfoStatus` | RIT §4.1, p.18-19 |
| `ExacteAankomstVertraging`, `ExacteVertrekVertraging` | Optional, to the second | RIT-XSD |
| `GedempteAankomstVertraging`, `GedempteVertrekVertraging` | Optional, rounded to 5 minutes | RIT-XSD |
| `TreinAankomstSpoor`, `TreinVertrekSpoor` | 0-4 each, `SpoorNummer` + optional `SpoorFase`, with `InfoStatus` | RIT §4.1 |
| `NietInstappen` | As in DVS; show such a stop as unusable | RIT §3.3 point 10, p.16 |
| `TreinRangeertVolledigAf` | Whole train is shunted away; last station only | RIT-XSD |

- **Example and Capture**: X is the ordinary stop (`Stopt` J). D rows have `Stopt` N and no times.
- **Doc**: in schema v2 a not-for-passengers stop was sent as D (RIT §6 point 4, p.25).
- **Doc**: a delay is projected onto later stops minus 8% running-time slack; dwell above 2 minutes counts as recoverable (§5.1.3, p.23). Future-stop delays are forecasts.
- **Doc**: the display delay is the exact delay rounded down to whole minutes (§5.1.1, p.22).
- **Doc**: 22 and 23 are DVM fixations, explicitly not platform changes (§5.1.4, p.23).
- **Capture**: I on first stops, U on last stops. The exact-delay element is present whenever Actueel differs from Gepland (also below 60 s) and absent when equal. The damped element is present only from PT5M (≥ 150 s).

### 3.3 `WijzigingType` in RIT

RIT §5.1.3 table, p.22 (checked against the rendered page).

| Code | Meaning | LogischeRit | LogischeRitDeel | Station |
|---|---|---|---|---|
| 10 | Vertrekvertraging | | | X |
| 11 | Aankomstvertraging | | | X |
| 12 | Vertrektijdwijziging (planned time changed) | | | X |
| 13 | Aankomsttijdwijziging (planned time changed) | | | X |
| 20 | Vertrekspoorwijziging | | | X |
| 21 | Aankomstspoorwijziging | | | X |
| 22 | Vertrekspoorfixatie (DVM) | | | X |
| 23 | Aankomstspoorfixatie (DVM) | | | X |
| 24 | Extra trein | X | X | |
| 25 | Vervallen trein (whole train or part cancelled) | X | X | |
| 30 | Stopgedragwijziging | X | X | |
| 31 | Extra vertrek | | | X |
| 32 | Vervallen vertrek | | | X |
| 33 | Omgeleide trein (at least one cancelled stop) | X | X | |
| 34 | Ingekorte bestemming | X | X | |
| 35 | Verlengde bestemming | X | X | |
| 36 | Herkomstverkorting | X | X | |
| 37 | Herkomstverlenging | X | X | |
| 38 | Extra aankomst | | | X |
| 39 | Vervallen aankomst | | | X |
| 41 | Verlegde bestemming | X | X | |
| 42 | Verlegde herkomst | X | X | |
| 43 | Extra doorkomst (extra pass-through) | | | X |
| 44 | Vervallen doorkomst (cancelled pass-through) | | | X |
| 50 | Niet actuele logische rit (no actual information) | X | | |
| 51 | TreinVervangendVervoer (bus replaces train) | X | | |
| 80 | Onlogisch materieel Intercity | X | | |
| 81 | Onlogisch materieel Sprinter | X | | |

- 83 and 84 are DVS-only (unit level). RIT expresses the same with `MaterieelWijziging`.
- A platform change at a through stop gives both 20 and 21 (§5.1.4, p.23).
- The prose in §5.1.3 (p.23) says 35 extends at the start and 37 at the end. That contradicts the table; the table names are used here.
- 24, 31 and 38 are never generated for TVV (footnote 8, p.12).
- Known defects (§6, p.25): `WijzigingStation` missing with 41; 43, 38, 31 sometimes missing on diversions.
- **Capture**: Station 10, 11, 12, 13, 20-23, 31, 32, 38, 39, 44; LogischeRit 30, 34, 36, 50, 51; LogischeRitDeel 30, 34, 36.

### 3.4 Cancellation in RIT

- **Doc, full**: code 25 at `LogischeRit` and `LogischeRitDeel`. Delay and actual values are not filled; `Stopt` becomes N at station level (RIT §3.2 point 13, p.15; §5.1.3, p.23).
- **Doc, partial**: 32 and 39 per stop, 44 per pass-through. Stops can be dropped at the front, the back or the middle (§5.1.3, p.23). 34 and 36 mark the shortened end.
- **Doc**: there is no "removed journey" type (§5.1.3, p.23).
- **Doc**: cancelling one train of a through connection does not affect the other (§2.5, p.9).
- **Doc, replacement trains**: 6-digit numbers in 100000-199999, 300000-399999 (actual) and 200000-299999, 690000-699999, 700000-749999 (planned). If code 24 is absent, strip the first digit and following zeros (for 69xxxx strip "69") to get the base train and overlay it. If 24 is present, treat it as an extra train (§2.8, p.10).
- **Capture**: a cancelled stop has `Stopt` Gepland J / Actueel N, times with `InfoStatus="Gepland"` only, no delay elements; `StationnementType` unchanged. Where a train starts further along, the first served stop has 39 on arrival and `Stopt` Actueel J. No code 25 in the sample.

### 3.5 Do passed stops stay?

- **Doc**: only complete journey messages are sent; every change resends the whole message with all changes applied (RIT §2.1, p.7; §3.2 points 2 and 8, p.14).
- **Example**: messages created at 09:28Z contain stops from 07:09Z onward with actual times and exact delays.
- **Capture**: yes. 4,381 past arrival and departure times differ from plan and carry delay elements.
- An explicit sentence that realised times are frozen, or a per-stop "passed" flag: **NOT FOUND**. Compare the stop time with `@TimeStamp`.

### 3.6 Timing and administration

| Item | Statement | Source |
|---|---|---|
| First message | 3 days (72 h) before planned departure at the first station; configurable (48 h was used once) | RIT §3.2 point 4, p.14; §2.3, p.8 |
| Later messages | When the X0 plan is processed (changed trains only), when the actual traffic plan is fetched 21 h before the day, then on every change | RIT §2.3, p.7 |
| Last message | **NOT FOUND** | |
| `GeldigTot` | Time until which the message may be considered current. "Standard 30 minutes after the actual arrival at the final station" | RIT §4.1, p.17 |
| `ReisInformatieTijdstip` | Planned departure at the first station (planned departure for DVS, planned arrival for DAS) | RIT-XSD `ReisInformatieTijdstipType` |
| `@TimeStamp` | Creation time. Use it to order messages; arrival order is not guaranteed | RIT §3.2 point 13, p.15 |
| `TreinDatum` | Date of the first planned departure, with the day boundary at 02:00 | RIT §5.1.1, p.22 |
| Buses | RIT carries planned TVV only, not actual | RIT §1.4, p.5 |

- **Example**: the 2018 and 2023 example files show `GeldigTot` at 15 minutes after the last actual arrival, and the 2018 files show `ReisInformatieTijdstip` equal to the creation time.
- **Capture**: `GeldigTot` is 30 minutes after the last actual arrival in 634 of 643; `ReisInformatieTijdstip` equals the first planned departure in 616 of 643; the largest lead is 72.0 h.

---

## 4. Train positions (`ArrayOfTreinLocation`)

Only TP (2016) exists. Everything below is from that document.

| Question | Answer | Source |
|---|---|---|
| `Snelheid` | km/h | TP §4.2, p.8 |
| `Richting` | Direction of movement in degrees 0-360, 0 = north, from GPS. Unreliable below 10 km/h; can jump on Sprinter units | TP §4.2, p.8; §3.2 point 8, p.6 |
| `Bron` | Integer: 1 = OBIS, 2 = OBU2, "not relevant". Values GNSS, GNSS1, GNSS2, NTT: **NOT FOUND** | TP §4.2, p.7 |
| Update frequency | Push every 10 s with all positions, not deltas. Units also report every 10 s, so worst case 20 s old | TP §2.1, p.5; §3.2 points 1-2, p.6 |
| Several `TreinMaterieelDelen` | One per rolling-stock unit, each with its own GPS. `Materieelvolgnummer` counts from the operated cab and can change during the journey | TP §4.2, p.7 |
| Which unit to use | **NOT FOUND** | |
| Coordinates | `Longitude`, `Latitude` in WGS84 | TP §4.2, p.7 |
| Envelope name `NStreinpositiesInterface5` | **NOT FOUND** | |

Further doc points:

- Only units currently running a passenger journey are included. 0,0,0 positions are filtered (TP §3.2 points 3 and 6, p.6).
- A position can be a day or several days old (TP §3.2 point 7, p.6). Check `GpsDatumTijd` (UTC).
- Composition comes from planning, not observation, so a unit's position can be wrong (same point).
- `Rijrichting` and `Orientatie`: advised not to use (TP §3.2 point 8).
- `Fix` 1 with empty coordinates happens in under 1% of cases (TP §4.2, p.7).
- IC Direct, Thalys, DD-AR and DDM had no GPS in 2016 (TP §2.1, p.5).

Capture: 60 messages in 600 s; 232-246 trains each; 1, 2 or 3 units per train with different positions; `Materieelvolgnummer` 0, 1, 2; `Bron` GNSS1 80%, GNSS 19%, GNSS2, NTT; speed median 67, 99th percentile 143, maximum 208 (fits km/h); `Fix`, `Berichttype`, `Rijrichting`, `Orientatie`, `BronId`, `GeneratieTijd` empty; GPS age median 9 s, 99th percentile 1.8 days, maximum 20 days.

---

## 5. STB and TRB (v3)

Roots `VerstoringStationBericht` (unique on dossier number + sequence number + station) and `VerstoringTreinserieBericht` (unique on dossier number + sequence number + train series). Source for this section is VI3-XSD unless stated. Free-text equivalents are `VrijeTekstStationBericht` and `VrijeTekstTreinserieBericht` with the same header.

| Field | Meaning |
|---|---|
| `publicatieId` | Unique message id, e.g. `6025618-1-BD` (Example) |
| `publicatieTijdstip` | Message valid from |
| `publicatieGeldigheidTijdstip` | Message valid until |
| `publicatieType` | `START_PUBLICATIE` first of a series, `UPDATE_PUBLICATIE` intermediate, `EINDE_PUBLICATIE` last |
| `publicatieVolgnummer` | Sequence number within the series |
| `dossierNummer`, `dossierNaam` | Dossier shared by all national, station and train messages of one disruption (VI-PDF §3.2 point 5, p.13) |
| `registratieTijdstip` | Time of the last change in the dossier |
| `publicatieStation` (STB) | `stationCode`, `uicCode`, optional `evaCode`, `type`, optional `geoLocatie`, `presentatie` |
| `publicatieTreinserie` (TRB) | `nummer`, `richting` EVEN/ONEVEN (parity of the train numbers), `bereik/vanNummer`-`totNummer`, `vervoerder`, `treinSoort`, `treinFormule`, `routes` (stations with `stop` true/false) |
| `verstoringType` | `ERNSTIGE_VERSTORING` or `GEPLANDE_WIJZIGING` |
| `ernstigeVerstoringEigenschappenVerzameling` | `verstoringFase`, optional `spoorwebId`, `beginTijdstip`, `prognose` (code, optional `tijdstip` when known) |
| `geplandeWijzigingEigenschappenVerzameling` | `periode/beginTijdstip`, `periode/eindTijdstip` |
| `impact` | Code 1 (delay) to 5 (strategic point hit) plus text |
| `oorzaak` | Cause: `code` plus text. Examples: `DEF017` defecte trein, `POL003` hulpdiensten, `WKZ069` werkzaamheden. Code list: **NOT FOUND** |
| `baanvakBeperkingen` 1..n | `vanStation`, optional `totStation`, `richting` HEEN/BEIDE, `gevolgenTreindienst` (code + text), optional `extraReistijd`, `trajecten`, `beperkingen` (ordered station codes, one per direction) |
| `treinMaatregelen`, `alternatiefVervoerMaatregelen` | Timetable measures and replacement transport, 0..n |
| `stations` (TRB) 0..n | Stop the series is heading to, with texts and detour advice |
| `aantalReizenPerDag`, `omreisAdviezenPerBestemming`, `omreisAdviezenPerRoute` | Station impact (STB top level, TRB per station). The count is a weighting factor, not real passengers (VI-PDF §5.3, p.32) |
| `situatiePresentatie`, `locatiePresentatie`, `geheleTekst`, `omroepTekst` | Edited texts |

`verstoringFase` (VI3-XSD; VI-PDF §2.2, p.9):

| Value | Meaning |
|---|---|
| 1A | Situation unclear, first warning |
| 1B | Situation clear, first prognosis |
| 2 | Train measures chosen |
| 3 | Replacement transport in place |
| 4 | Service restarting |
| 5 | Service restored |

A disruption can skip phases or go back (VI-PDF §2.2, p.9).

Text and language:

- `geheleTekst/tekstenPerTaal`: `taalCode`, then `kort`, `middel`, `lang`, each with `kop` and `body`.
- `omroepTekst` and every `presentatie`: `taalCode`, `kort`, `middel`, `lang` as strings.
- `taalCode` is nl, en, de or fr.
- Text elements hold Dutch local time; data elements hold UTC (VI-PDF §3.2 point 15, p.14).
- Capture: STB carries nl, en, de, fr; TRB carries nl only.

Validity and lifecycle:

- Message validity is `publicatieTijdstip` to `publicatieGeldigheidTijdstip`. Disruption period is `beginTijdstip` plus `prognose/tijdstip`, or `periode`.
- Example and Capture: in an `EINDE_PUBLICATIE` both publication timestamps are equal.
- Whether `EINDE_PUBLICATIE` ends the dossier or only this station's or series' publication: **NOT FOUND**. Capture: one dossier sent `EINDE_PUBLICATIE` for some stations while updates continued for others.
- Background from VI-PDF (older format): reach is recomputed every 15 minutes (§2.2, p.8); station and train messages for planned changes are sent only once the change is current (p.9); detour advice exists only for serious disruptions, in phases 1B-3 (p.9).
- Station `type` in v3 is an enum, see section 6.

---

## 6. Station `Type`

DVS §3, p.9; same list in DAS §3.1, p.7 and the schema `TypeType`. v3 disruption messages use the enum name.

| Value | Meaning | v3 enum |
|---|---|---|
| 0 | Stoptrein station, not a junction | `STOPTREIN` |
| 1 | Stoptrein station, junction | `STOPTREIN_KNOOPPUNT` |
| 2 | Sneltrein station, not a junction | `SNELTREIN` |
| 3 | Sneltrein station, junction | `SNELTREIN_KNOOPPUNT` |
| 4 | Intercity station, not a junction | `INTERCITY` |
| 5 | Intercity station, junction | `INTERCITY_KNOOPPUNT` |
| 6 | Mega station (Amsterdam C, Rotterdam C, Den Haag C, Utrecht C, Eindhoven C, Schiphol Airport) | `MEGA` |
| 7 | Optional station (e.g. Heerenveen IJsstadion) | `FACULTATIEF` |

---

## 7. Time conventions

- InfoPlus times are UTC ("zulu") with a zone indicator, type `xsd:dateTime`. Add 1 or 2 hours for Dutch local time (DVS rule 102, p.13; RIT §5.1.1, p.22; RIT-XSD `ReisInformatieTijdstipType`; VI-PDF §3.2 point 15, p.14).
- Delays are `xsd:duration` (ISO 8601), e.g. `PT1M26S`, `PT0S`, `PT5M`.
- `RitDatum` and `TreinDatum` are `xsd:date`; the day boundary is 02:00 (RIT §5.1.1).
- Train positions: `GpsDatumTijd` in UTC; `GeneratieTijd` a Unix timestamp in UTC (TP §4.2, p.7).
- KV6: `timestamp` is ISO 8601 with offset, e.g. `2009-04-17T08:36:50+02`; `operatingday` is `YYYY-MM-DD`; plain times may run to 31:59:59 (KV6 §2.1, p.13).
- Capture: all InfoPlus timestamps end in Z. 8,225 of 49,245 KV6 timestamps have no offset.

---

## 8. KV6

KV6 v8.1.3.1, §2.3.2, p.15-22. Page numbers are the same in v8.1.2.0.

| Message | Meaning | `punctuality` | `rd-x`, `rd-y` |
|---|---|---|---|
| DELAY | Expected delay of a journey with no vehicle linked yet. Sent before planned departure, repeated every 60 s until INIT | Expected deviation at the start point; use only when ≥ 0 | Not present |
| INIT | Vehicle linked to the journey; journey becomes actual | Not present | Not present |
| ARRIVAL | Vehicle arrived at a stop | Deviation from planned arrival at this stop | Optional; absent if unknown |
| ONSTOP | Vehicle standing at a stop longer than 60 s; repeated every 60 s | Deviation from planned departure at this stop | Optional; absent if unknown |
| DEPARTURE | Vehicle left or passed a stop | Deviation from planned departure at this stop | Optional; absent if unknown |
| ONROUTE | Vehicle on the planned route; sent every 60 s | Deviation relative to the next timing point | Mandatory; -1 if unknown |
| OFFROUTE | Vehicle on an unknown route | Not present | Mandatory; -1 if unknown |
| END | Vehicle unlinked from the journey | Not present | Not present |
| ONPATH | Reserved, not used | | |

- `punctuality`: integer seconds, up to 4 digits; early < 0, late > 0, on time = 0.
- `rd-x`, `rd-y`: Rijksdriehoek coordinates in metres (§3.4, p.26). If either is unknown, mandatory fields are both -1 and optional fields are both left out (Tabel 17; rule 16, p.24).
- At least one message per 60 s once a vehicle is linked (rule 12 and Tabel 16, p.24).
- Journey key: `dataownercode`, `lineplanningnumber`, `operatingday`, `journeynumber`, `reinforcementnumber` (0 = scheduled journey, > 0 = reinforcement).
- Tabel 15 (p.23) marks ARRIVAL as carrying no punctuality, but Tabel 7 lists it as mandatory.
- An END can mean passed or partly cancelled; the spec leaves that to the integrator (§2.3.3, p.22-23).
- Capture: all eight types occur. `punctuality` ranges from -3600 to 3497. `rd-x` = -1 also occurs in ARRIVAL, DEPARTURE and ONSTOP (230 messages), which the spec says should be omitted. An undocumented `omloopnumber` field appears for one operator.

---

## NOT FOUND, collected

1. Published list of `TreinSoort` codes, including the bus codes.
2. Exact rounding rule of `Gedempte…Vertraging` (only "rounded to 5 minutes").
3. Whether delay durations can be negative.
4. Last DVS message for a cancelled train; last RIT message for a journey.
5. A per-stop "passed" indicator, or an explicit statement that realised times are frozen in RIT.
6. Meaning of several `LogischeRit` elements in one message beyond the short wing-train remark.
7. Meaning of `StationnementType` X in the schema annotation.
8. `Bron` values GNSS, GNSS1, GNSS2, NTT; which unit to use; the envelope `NStreinpositiesInterface5`; any document newer than 2016.
9. A publication document for v3 STB/TRB; the `oorzaak` and `gevolgenTreindienst` code lists; whether `EINDE_PUBLICATIE` closes the dossier.
10. `WijzigingType` 30 in DAS (occurs live, absent from the DAS table).
