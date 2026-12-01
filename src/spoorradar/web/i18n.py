"""Teksten in het Nederlands en Engels. Sleutels zonder vertaling vallen terug op het Nederlands."""

from __future__ import annotations

LANGS = ("nl", "en")

TEXTS: dict[str, dict[str, str]] = {
    "site.tagline": {"nl": "Treinvertragingen vandaag: live treinen op de kaart",
                     "en": "Train delays in the Netherlands today: live train map"},
    "site.description": {
        "nl": "Actuele treinvertragingen in Nederland: volg alle reizigerstreinen live op de kaart, met de vertraging "
              "van nu per trein en per station.",
        "en": "Current train delays in the Netherlands: follow every passenger train live on the map, with the delay "
              "right now per train and per station.",
    },
    "nav.map": {"nl": "Kaart", "en": "Map"},
    "nav.skip": {"nl": "Naar de inhoud", "en": "Skip to content"},
    "search.label": {"nl": "Zoek trein of station", "en": "Search train or station"},
    "search.trains": {"nl": "Treinen", "en": "Trains"},
    "search.stations": {"nl": "Stations", "en": "Stations"},
    "stats.trains": {"nl": "treinen", "en": "trains"},
    "stats.delayed": {"nl": "vertraagd", "en": "delayed"},
    "stats.cancelled": {"nl": "rijden niet", "en": "cancelled"},
    "stats.status": {"nl": "{n} treinen, {p}% vertraagd, {c} rijden niet", "en": "{n} trains, {p}% delayed, {c} cancelled"},
    "status.ontime": {"nl": "Op tijd", "en": "On time"},
    "status.cancelled": {"nl": "Rijdt niet", "en": "Cancelled"},
    "status.partial": {"nl": "Rijdt niet de hele route", "en": "Runs only part of the route"},
    "status.dropped": {"nl": "vervalt", "en": "cancelled"},
    "class.0": {"nl": "Op tijd", "en": "On time"},
    "class.1": {"nl": "Licht vertraagd", "en": "Slightly delayed"},
    "class.2": {"nl": "Vertraagd", "en": "Delayed"},
    "class.3": {"nl": "Zwaar vertraagd", "en": "Heavily delayed"},
    "class.0.range": {"nl": "minder dan 3 min", "en": "under 3 min"},
    "class.1.range": {"nl": "3 tot 5 min", "en": "3 to 5 min"},
    "class.2.range": {"nl": "5 tot 10 min", "en": "5 to 10 min"},
    "class.3.range": {"nl": "10 min of meer", "en": "10 min or more"},
    "legend.title": {"nl": "Legenda", "en": "Legend"},
    "legend.gps": {"nl": "Positie via GPS", "en": "Position from GPS"},
    "legend.est": {"nl": "Positie geschat langs het spoor", "en": "Position estimated along the track"},
    "legend.cancelled": {"nl": "Rijdt niet (alleen in de lijst)", "en": "Cancelled (in the list only)"},
    "legend.hint": {"nl": "Hoe feller oranje, hoe later.", "en": "The brighter the orange, the later the train."},
    "legend.hint.light": {"nl": "Hoe donkerder oranje, hoe later.", "en": "The darker the orange, the later the train."},
    "filter.title": {"nl": "Filters", "en": "Filters"},
    "filter.operator": {"nl": "Vervoerder", "en": "Operator"},
    "filter.delay": {"nl": "Vertraging", "en": "Delay"},
    "filter.all": {"nl": "Alles", "en": "All"},
    "filter.delayed": {"nl": "Vertraagd", "en": "Delayed"},
    "filter.heavy": {"nl": "Zwaar", "en": "Heavy"},
    "filter.cancelled": {"nl": "Rijdt niet", "en": "Cancelled"},
    "filter.clear": {"nl": "Filters wissen", "en": "Clear filters"},
    "list.title": {"nl": "Treinen", "en": "Trains"},
    "list.sort": {"nl": "Sorteren", "en": "Sort"},
    "list.sort.delay": {"nl": "Meeste vertraging", "en": "Most delayed"},
    "list.sort.number": {"nl": "Treinnummer", "en": "Train number"},
    "list.empty": {"nl": "Geen treinen gevonden.", "en": "No trains found."},
    "list.more": {"nl": "Toon meer", "en": "Show more"},
    "list.next": {"nl": "Volgende stop", "en": "Next stop"},
    "panel.close": {"nl": "Sluiten", "en": "Close"},
    "panel.loading": {"nl": "Laden…", "en": "Loading…"},
    "panel.error": {"nl": "Kon de gegevens niet laden.", "en": "Could not load the data."},
    "train.next": {"nl": "Volgende stop", "en": "Next stop"},
    "train.at": {"nl": "Staat op", "en": "At"},
    "train.arrived": {"nl": "Aangekomen in", "en": "Arrived at"},
    "train.platform": {"nl": "Spoor", "en": "Platform"},
    "train.platform.changed": {"nl": "gewijzigd", "en": "changed"},
    "train.material": {"nl": "Materieel", "en": "Rolling stock"},
    "train.unit": {"nl": "treinstel", "en": "unit"},
    "train.source.gps": {"nl": "GPS-positie", "en": "GPS position"},
    "train.source.est": {"nl": "Geschatte positie", "en": "Estimated position"},
    "train.route": {"nl": "Route", "en": "Route"},
    "train.notfound": {"nl": "Deze trein rijdt nu niet.", "en": "This train is not running at the moment."},
    "train.planned": {"nl": "gepland", "en": "scheduled"},
    "train.arr": {"nl": "aankomst", "en": "arrival"},
    "train.dep": {"nl": "vertrek", "en": "departure"},
    "station.departures": {"nl": "Vertrek", "en": "Departures"},
    "station.arrivals": {"nl": "Aankomst", "en": "Arrivals"},
    "station.none": {"nl": "Geen treinen in de komende twee uur.", "en": "No trains in the next two hours."},
    "station.to": {"nl": "naar", "en": "to"},
    "station.from": {"nl": "uit", "en": "from"},
    "station.notfound": {"nl": "Dit station is niet bekend.", "en": "This station is unknown."},
    "station.more": {"nl": "Cijfers en trajecten van dit station", "en": "Figures and routes for this station"},
    "train.more": {"nl": "Deze trein in de afgelopen dagen", "en": "This train over the past days"},
    "nav.delays": {"nl": "Vertragingen", "en": "Delays"},
    "nav.punctuality": {"nl": "Punctualiteit", "en": "Punctuality"},
    "nav.stations": {"nl": "Stations", "en": "Stations"},
    "nav.disruptions": {"nl": "Storingen", "en": "Disruptions"},
    "nav.main": {"nl": "Hoofdmenu", "en": "Main menu"},
    "map.network": {"nl": "Netwerkbeeld: spoorvakken gekleurd naar vertraging", "en": "Network view: track sections coloured by delay"},
    "map.replay": {"nl": "Een dag terugkijken", "en": "Replay a day"},
    "legend.network": {"nl": "Netwerkbeeld: lijn = gemiddelde vertraging op dat spoorvak", "en": "Network view: line = average delay on that section"},
    "legend.alert": {"nl": "Verstoring", "en": "Disruption"},
    "replay.title": {"nl": "Terugkijken", "en": "Replay"},
    "replay.date": {"nl": "Datum", "en": "Date"},
    "replay.time": {"nl": "Tijdstip", "en": "Time"},
    "replay.play": {"nl": "Afspelen", "en": "Play"},
    "replay.pause": {"nl": "Pauzeren", "en": "Pause"},
    "replay.live": {"nl": "Terug naar live", "en": "Back to live"},
    "replay.error": {"nl": "Deze dag is niet vastgelegd.", "en": "This day was not recorded."},
    "alert.title": {"nl": "Verstoring", "en": "Disruption"},
    "alert.severe": {"nl": "Ernstige verstoring", "en": "Major disruption"},
    "alert.gone": {"nl": "Deze verstoring is voorbij.", "en": "This disruption has ended."},
    "alert.series": {"nl": "Treinseries", "en": "Train series"},
    "alert.all": {"nl": "Alle verstoringen", "en": "All disruptions"},
    "theme.label": {"nl": "Thema", "en": "Theme"},
    "theme.system": {"nl": "Systeem", "en": "System"},
    "theme.light": {"nl": "Licht", "en": "Light"},
    "theme.dark": {"nl": "Donker", "en": "Dark"},
    "lang.switch": {"nl": "English", "en": "Nederlands"},
    "live.on": {"nl": "Live", "en": "Live"},
    "live.off": {"nl": "Verbinding verbroken, opnieuw verbinden…", "en": "Connection lost, reconnecting…"},
    "live.stale": {"nl": "Geen recente data van de feed", "en": "No recent data from the feed"},
    "map.label": {"nl": "Kaart met de posities van alle treinen", "en": "Map with the positions of all trains"},
    "map.zoomin": {"nl": "Inzoomen", "en": "Zoom in"},
    "map.zoomout": {"nl": "Uitzoomen", "en": "Zoom out"},
    "map.locate": {"nl": "Heel Nederland tonen", "en": "Show the whole country"},
    "footer.unofficial": {
        "nl": "Onofficiële site, niet verbonden aan NS, ProRail of een andere vervoerder.",
        "en": "Unofficial site, not affiliated with NS, ProRail or any other operator.",
    },
    "footer.sources": {
        "nl": "Data: NS InfoPlus via GOVI/NDOV, OVapi. Kaart: OpenFreeMap, © OpenStreetMap-bijdragers.",
        "en": "Data: NS InfoPlus via GOVI/NDOV, OVapi. Map: OpenFreeMap, © OpenStreetMap contributors.",
    },
    "sheet.handle": {"nl": "Paneel groter of kleiner maken", "en": "Resize the panel"},
}

TRAIN_TYPES_EN = {
    "Stoptrein": "Local train",
    "Sneltrein": "Regional express",
    "Intercity direct": "Intercity direct",
    "Nachttrein": "Night train",
}


def t(key: str, lang: str = "nl", **values) -> str:
    entry = TEXTS.get(key)
    if entry is None:
        return key
    text = entry.get(lang) or entry["nl"]
    return text.format(**values) if values else text


def client_texts(lang: str) -> dict[str, str]:
    """Alle teksten in één taal, voor de kaart-app in de browser."""
    return {key: entry.get(lang) or entry["nl"] for key, entry in TEXTS.items()}


def train_type(name: str | None, lang: str) -> str:
    if not name:
        return ""
    return TRAIN_TYPES_EN.get(name, name) if lang == "en" else name
