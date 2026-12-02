# Treinvertragingen.nl

Alle reizigerstreinen in Nederland live op de kaart, met de vertraging per trein en per station, en een blijvend archief van de punctualiteit sinds 2019. Live op [treinvertragingen.nl](https://treinvertragingen.nl).

Onofficieel en onafhankelijk: niet verbonden aan NS, ProRail of een andere vervoerder.

*English: every passenger train in the Netherlands live on a map, with a permanent record of delays and punctuality since 2019. The site is available in Dutch and English; code comments and notes are in Dutch.*

## Wat het doet

- **Live kaart**: elke trein op zijn plek, gekleurd naar vertraging, met vertrekborden per station.
- **Punctualiteit**: cijfers per jaar, maand en dag, per station, treinserie, traject en vervoerder.
- **Storingen**: de actuele verstoringen en werkzaamheden.
- **Tweetalig**: elke pagina in het Nederlands en het Engels, met sitemaps en gestructureerde gegevens.

Hoe de cijfers worden berekend staat op de pagina [Methode](https://treinvertragingen.nl/methode).

## Opbouw

| Onderdeel | Techniek |
|---|---|
| Server | Python, FastAPI, Jinja-sjablonen |
| Opslag | SQLite op de server zelf |
| Live gegevens | ZeroMQ-feed van NDOV (NS InfoPlus en KV6) |
| Kaart | TypeScript, MapLibre, gebouwd met esbuild |
| Hosting | Eén machine op Fly.io, Cloudflare ervoor |

De server luistert naar de feed, legt elke rit vast en serveert de website, alles in één proces. De code staat in `src/spoorradar`, de kaart-app in `frontend`.

## Lokaal draaien

Nodig: [uv](https://docs.astral.sh/uv/) en [pnpm](https://pnpm.io/).

```bash
pnpm install --frozen-lockfile
```

```bash
pnpm build
```

```bash
uv run spoorradar build-geometry
```

```bash
uv run spoorradar serve
```

De site staat daarna op http://127.0.0.1:8010. `./scripts/start.sh` doet deze stappen in één keer op een Mac.

De gratis feed staat **één verbinding per datastroom** toe. Start dus nooit een tweede server die luistert terwijl er al een draait. Zonder de feed draaien kan met `SPOORRADAR_INGEST=0`, of speel een opname af met `SPOORRADAR_REPLAY=<bestand>`.

### Commando's

| Commando | Doet |
|---|---|
| `spoorradar serve` | luisteren, vastleggen en de website |
| `spoorradar build-geometry` | sporen en stations bouwen uit GTFS |
| `spoorradar backfill` | het archief van Rijden de Treinen inlezen uit `data/rdt` |
| `spoorradar rollup` | dagcijfers en de lijst met trajecten bijwerken |
| `spoorradar capture` | echte feedberichten opnemen voor tests |

### Instellingen

| Variabele | Standaard | Betekenis |
|---|---|---|
| `SPOORRADAR_DATA_DIR` | `data` | map voor database en geometrie |
| `SPOORRADAR_HOST`, `SPOORRADAR_PORT` | `127.0.0.1`, `8010` | waar de server luistert |
| `SPOORRADAR_BASE_URL` | `http://127.0.0.1:8010` | publiek adres voor canonieke links en sitemaps |
| `SPOORRADAR_SITE_NAME` | `Treinvertragingen.nl` | naam in titels en kop |
| `SPOORRADAR_TRUST_PROXY` | uit | alleen aan achter een proxy die het bezoekersadres doorgeeft |
| `SPOORRADAR_INGEST` | aan | uit om zonder feed te draaien |
| `SPOORRADAR_ADSENSE_CLIENT` | leeg | uitgeverscode van Google AdSense (`ca-pub-...`); leeg betekent geen advertenties |
| `SPOORRADAR_REPLAY` | leeg | pad naar een opname om af te spelen |

## Testen

```bash
uv run pytest
```

```bash
pnpm test
```

```bash
uv run ruff check .
```

De tests gebruiken opgenomen berichten uit `tests/fixtures` en maken geen verbinding met de feed.

## Gegevens en licenties

De code valt onder de [MIT-licentie](LICENSE). De gegevens niet; die houden hun eigen voorwaarden:

- **Live gegevens**: NS InfoPlus en KV6 via GOVI/NDOV.
- **Historie**: het open treinarchief van [Rijden de Treinen](https://www.rijdendetreinen.nl/open-data), CC BY 4.0.
- **Kaart**: OpenFreeMap, © OpenStreetMap-bijdragers.

Wie de code zelf draait, moet zelf nagaan of zijn gebruik binnen de voorwaarden van deze bronnen past.

## Geen reisadvies

De gegevens kunnen achterlopen of onvolledig zijn. Gebruik voor je reis de reisplanner van je vervoerder.
