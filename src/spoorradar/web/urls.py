"""Adressen van de pagina's in het Nederlands en Engels."""

from __future__ import annotations

import re
import unicodedata

# naam -> (Nederlands pad, Engels pad)
ROUTES: dict[str, tuple[str, str]] = {
    "map": ("/", "/en/"),
    "delays": ("/vertragingen", "/en/delays"),
    "punctuality": ("/punctualiteit", "/en/punctuality"),
    "stations": ("/stations", "/en/stations"),
    "station": ("/station", "/en/station"),
    "route": ("/traject", "/en/route"),
    "series": ("/treinserie", "/en/series"),
    "train": ("/trein", "/en/train"),
    "operator": ("/vervoerder", "/en/operator"),
    "disruptions": ("/storingen", "/en/disruptions"),
    "refund": ("/geld-terug-bij-treinvertraging", "/en/train-delay-refund"),
    "method": ("/methode", "/en/method"),
    "about": ("/over", "/en/about"),
    "privacy": ("/privacy", "/en/privacy"),
    "search": ("/zoek", "/en/search"),
    "status": ("/status", "/en/status"),
}
LANGS = ("nl", "en")


def url(lang: str, name: str, *parts) -> str:
    base = ROUTES[name][LANGS.index(lang)]
    if not parts:
        return base
    return base.rstrip("/") + "".join(f"/{part}" for part in parts)


def slugify(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")


# De feed en het archief korten vervoerders af; dit zijn de namen voor de lezer.
OPERATOR_NAMES = {
    "NS Int": "NS International",
    "RRReis A": "RRReis (Arriva)",
    "RRReis K": "RRReis (Keolis)",
    "Blauwnet A": "Blauwnet (Arriva)",
    "Blauwnet K": "Blauwnet (Keolis)",
    "R-net Qb": "R-net (Qbuzz)",
    "R-net NS": "R-net (NS)",
    "Deutsche B": "Deutsche Bahn",
    "Eu Sleeper": "European Sleeper",
}


# Eén merk kan door meer vervoerders worden gereden, en het archief gebruikte vóór december 2025 alleen
# de merknaam. Voor de cijfers tellen we de varianten bij elkaar, zodat de reeks sinds 2019 doorloopt.
OPERATOR_BRANDS = {
    "Blauwnet A": "Blauwnet",
    "Blauwnet K": "Blauwnet",
    "R-net Qb": "R-net",
    "R-net NS": "R-net",
    "RRReis A": "RRReis",
    "RRReis K": "RRReis",
}


def operator_brand(key: str) -> str:
    return OPERATOR_BRANDS.get(key, key)


def operator_name(key: str) -> str:
    return OPERATOR_NAMES.get(key, key)


def operator_slug(key: str) -> str:
    """Adres van de vervoerderspagina; varianten van één merk delen een pagina."""
    return slugify(operator_name(operator_brand(key)))
