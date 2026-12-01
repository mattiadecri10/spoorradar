# Lessen

## 2026-11-15: voorbeeldsite overtreffen en skills gebruiken vóór het plan

Aanleiding: na het eerste plan vroeg Mattia of ik het voorbeeld (radardetrenes.com) wel had bekeken, en gaf hij aan dat de site beter moest worden dan het voorbeeld en dat ik de skills in het systeem moest gebruiken.

Wat er misging: het eerste plan ging over databronnen en architectuur. Het liet niet zien wat ik op het voorbeeld had bekeken, benoemde geen zwakke plekken en gebruikte geen ontwerp- of SEO-skill.

Regels:
- Bij een voorbeeldsite: opschrijven welke pagina's zijn bekeken en per onderdeel wat het voorbeeld doet en wat beter kan. Het doel is beter dan het voorbeeld, niet gelijk.
- Bij websitewerk eerst de skills draaien en de uitkomst in het plan zetten: `ui-ux-pro-max` (ontwerp), `dataviz` (grafieken en kleurvalidatie), `marketing-skills:site-architecture` en `marketing-skills:programmatic-seo` (structuur en vindbaarheid).
- Uitkomsten van een skill controleren voordat ze in het plan komen. De automatische letterkeuze van `ui-ux-pro-max` paste hier niet; de kleurvalidator liet zien dat de standaard verkeerslichtschaal zakt.

## 15-11-2026: een veld uit de feed gebruiken zonder te weten wat het betekent

- Wat er misging: de verstoringsmarkers stonden op elk station waar de melding op het vertrekbord verschijnt (`publicatieStation`), niet waar de verstoring ligt. Station Holendrecht kreeg zo een uitroepteken voor werkzaamheden tussen Bodegraven en Alphen. Mattia zag het direct op de kaart.
- Waarom: ik nam het eerste `stationCode` uit het bericht en had de functie alleen met een zelfgemaakt testbericht gecontroleerd, niet met echte data.
- Regel: bij een nieuw veld uit de feed eerst de structuur van een echt bericht bekijken en nagaan wat het veld betekent. Een functie die op de kaart komt, controleer ik met echte data voordat ik hem als klaar meld; kan dat niet, dan zeg ik dat de plaatsing onbewezen is.


## Een limiet pas "opgelost" noemen na de limiet (01-12-2026)

- Wat er misging: ik meldde dat de creditcard bij Fly werkte omdat de server twee minuten na de start nog draaide. De grens ligt op vijf minuten; de server stopte daarna weer en stond ruim een half uur uit terwijl ik schreef dat de site draaide.
- Regel: bij een tijdgebonden limiet pas melden dat het werkt nadat ik voorbij die tijd opnieuw heb gekeken. Voor Fly: `fly logs --no-tail | grep -i trial` en `fly status` minstens zes minuten na de start.
- Regel: vóór elke melding "de site draait" de site zelf opvragen met een tijdslimiet, niet afgaan op een eerdere meting.
