# Spoorradar: ontwerpregels

Bron van waarheid voor het uiterlijk. De waarden staan als CSS-variabelen in `frontend/styles/tokens.css`; wijzig ze daar en hier tegelijk.

Herkomst: skill `ui-ux-pro-max` (stijl "Flat Design" plus "Data-Dense Dashboard", palet "Public Transit Guide", letterpaar "Dashboard Data") en skill `dataviz` (kleurtaken, validatie, grafiekvormen). De automatische lettersuggestie van `ui-ux-pro-max` (Cinzel) paste niet bij het product en is verworpen.

## Principes

1. Vertraging is het onderwerp. Oranje betekent vertraging en wordt nergens anders voor gebruikt.
2. Vlak en datadicht: geen decoratieve schaduwen of verlopen, compacte vlakken, veel informatie per scherm.
3. Nooit kleur alleen: elke status heeft ook tekst, vorm of grootte.
4. Donker thema is de standaard; licht is gelijkwaardig en apart gekozen, geen automatische omkering.
5. Mobiel eerst: 375, 768, 1024 en 1440 px.

## Kleur

| Rol | Donker | Licht |
|---|---|---|
| Pagina-achtergrond `--bg` | `#0b0f14` | `#f6f7f9` |
| Paneel `--surface-1` | `#111821` | `#ffffff` |
| Kaart of verhoogd vlak `--surface-2` | `#18212c` | `#f1f4f8` |
| Hover `--surface-3` | `#202b38` | `#e7ecf2` |
| Rand `--border` | `#26323f` | `#dde3ea` |
| Tekst `--text` | `#e8eef4` | `#0f172a` |
| Tekst secundair `--text-2` | `#a9b6c4` | `#475569` |
| Tekst gedempt `--text-3` | `#7a8a9b` | `#64748b` |
| Accent (links, actief) `--accent` | `#60a5fa` | `#2563eb` |
| Accent op vlak (knop) `--accent-strong` | `#2563eb` | `#2563eb` |
| Tweede accent `--accent-2` | `#22d3ee` | `#0891b2` |

### Vertragingsschaal

Eén oranje tint in drie helderheidsstappen, met grijsblauw voor op tijd. In het donkere thema is feller later; in het lichte thema is donkerder later.

| Klasse | Grens (aankomst) | Donker | Licht | Tweede kanaal |
|---|---|---|---|---|
| 0 op tijd | minder dan 3 min | `#536b85` | `#7b95b0` | kleine marker, geen label |
| 1 licht vertraagd | 3 tot 5 min | `#b45c03` | `#f99549` | label "+3" |
| 2 vertraagd | 5 tot 10 min | `#f68c36` | `#c16302` | label, grotere marker |
| 3 zwaar vertraagd | 10 min of meer | `#fec7a2` | `#7e3f02` | label, grootste marker |
| uitval | rijdt niet | geen kleur | geen kleur | open ring met kruis, doorgehaalde tekst |

Validatie met `dataviz/scripts/validate_palette.js` op 15-11-2026:
- Reeks donker (`--ordinal --mode dark --surface "#0d1117"`): alle vier de controles geslaagd.
- Reeks licht (`--ordinal --mode light --surface "#f6f7f9"`): alle vier geslaagd.
- Alle paren donker inclusief op tijd (`--pairs all`): afstand voor kleurenblinden minstens 15,1 (doel 8), bij normaal zicht minstens 17,0 (ondergrens 15).
- Alle paren licht: voor kleurenblinden minstens 14,7, bij normaal zicht minstens 16,2.
- Ter vergelijking: groen-geel-oranje-rood haalde 4,1 tussen rood en groen.

De controles "lightness band" en "chroma floor" zakken bij `--pairs all` met opzet: een reeks loopt per definitie door de helderheidsband, en op tijd is bewust grijs zodat vertraging opvalt. Na elke wijziging van deze tinten opnieuw valideren en daarna op de echte kaart bekijken.

Tekst op of naast een status draagt altijd de tekstkleur, nooit de statuskleur.

## Typografie

- Tekst: Fira Sans 400, 500 en 600. Cijfers in tabellen en tijden met `font-variant-numeric: tabular-nums`.
- Treinnummers, stationscodes en tijden in lijsten: Fira Code 500, ligaturen uit.
- Zelf gehost via `@fontsource`; geen verzoeken naar Google Fonts.
- Schaal: 12 (bijschrift), 13 (data), 14 (dichte tekst), 16 (lopende tekst), 20, 24, 32 px. Regelhoogte 1,5 voor lopende tekst, 1,3 voor data.

## Ruimte en vorm

- Stappen: 4, 8, 12, 16, 24, 32 px.
- Hoeken: 6 px voor bedieningselementen, 10 px voor panelen, volledig rond voor chips.
- Randen van 1 px in `--border`; geen schaduwen behalve één subtiele onder zwevende panelen op de kaart.
- Aanraakdoel minstens 44 bij 44 px, met minstens 8 px tussenruimte.

## Beweging

- Overgangen 150 tot 200 ms, `ease-out`.
- Treinen bewegen lineair tussen twee momentopnames.
- Bij `prefers-reduced-motion: reduce` geen overgangen en verspringen treinen per momentopname.

## Iconen

SVG in de stijl van Lucide (lijndikte 2). Geen emoji. Decoratieve iconen krijgen `aria-hidden="true"`; een knop met alleen een icoon krijgt een `aria-label`.

## Indeling

- Mobiel: schermvullende kaart met een paneel onderin dat drie standen heeft (tellers, lijst, detail).
- Vanaf 1024 px: lijst links (360 px), kaart in het midden, detail rechts (400 px) wanneer er iets is gekozen.
- Inhoudspagina's: één kolom tot 768 px, daarna een raster van 12 kolommen met maximaal 1200 px breedte.

## Toegankelijkheid

- Tekstcontrast minstens 4,5:1; grafische onderdelen minstens 3:1.
- Zichtbare focusring van 2 px in `--accent` op elk bedienbaar element.
- Alles met het toetsenbord: `/` zet de focus in het zoekveld, `Esc` sluit het detail.
- Tellers die live veranderen staan in één element met `role="status"`.
- Ruimte voor tellers en labels is gereserveerd zodat de pagina niet verspringt.

## Grafieken

| Gegeven | Vorm |
|---|---|
| Kerncijfers | Rij met cijfertegels, elk met verschil en trendlijntje |
| Trend per maand | Lijngrafiek, één reeks; bij vergelijken één reeks uitgelicht en de rest grijs |
| Ranglijst | Gesorteerde horizontale balken in één kleur; boven de 15 rijen een tabel |
| Uur tegen weekdag | Heatmap in één kleur met de waarde in elke cel |
| Kalender per dag | Heatmap ten opzichte van het gemiddelde: twee kleuren met grijs midden |
| Verdeling | Histogram met markering op 3, 5 en 10 minuten |

Elke grafiek heeft een tabelweergave, een tooltip en bij twee of meer reeksen een legenda. Nooit twee y-assen.

## Budget

- Grootste element zichtbaar binnen 2,5 s op mobiel; layoutverschuiving onder 0,1.
- Eigen JavaScript hoogstens 60 kB gecomprimeerd, zonder de kaartbibliotheek.
- Geen lettertypen, scripts of trackers van derden.
