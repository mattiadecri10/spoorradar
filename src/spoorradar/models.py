"""Gegevensstructuren voor feedberichten en de live toestand.

Tijden zijn epoch-seconden (UTC). Vertragingen zijn seconden. Stationscodes zijn hoofdletters.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Grenzen van de vertragingsklassen in seconden (aankomst): op tijd < 3 min, licht < 5, vertraagd < 10, zwaar.
DELAY_LIMITS = (180, 300, 600)


def delay_class(delay_s: int | None) -> int:
    """0 op tijd, 1 licht vertraagd, 2 vertraagd, 3 zwaar vertraagd."""
    if delay_s is None:
        return 0
    for cls, limit in enumerate(DELAY_LIMITS):
        if delay_s < limit:
            return cls
    return len(DELAY_LIMITS)


@dataclass(slots=True)
class StationRef:
    code: str
    name: str
    short: str | None = None
    uic: str | None = None
    kind: int | None = None


@dataclass(slots=True)
class MaterialUnit:
    kind: str | None = None  # bijvoorbeeld ICM, VIRM, SNG
    designation: str | None = None  # bijvoorbeeld "4" of "VI"
    number: str | None = None  # treinstelnummer
    length_cm: int | None = None


@dataclass(slots=True)
class StopUpdate:
    """Eén station uit een ritbericht (RIT)."""

    station: StationRef
    arr_planned: int | None = None
    arr_actual: int | None = None
    arr_delay: int | None = None
    dep_planned: int | None = None
    dep_actual: int | None = None
    dep_delay: int | None = None
    stops_planned: bool = True
    stops_actual: bool = True
    arr_platform_planned: str | None = None
    arr_platform_actual: str | None = None
    dep_platform_planned: str | None = None
    dep_platform_actual: str | None = None
    stop_type: str | None = None
    material: list[MaterialUnit] = field(default_factory=list)
    changes: list[int] = field(default_factory=list)


@dataclass(slots=True)
class JourneyMsg:
    ts: int
    service_date: str
    train_no: int
    type_code: str | None
    type_name: str | None
    operator: str | None
    stops: list[StopUpdate]
    changes: list[int] = field(default_factory=list)
    parts: int = 1


@dataclass(slots=True)
class BoardMsg:
    """Vertrek (DVS) of aankomst (DAS) van één trein op één station."""

    kind: str  # "dep" of "arr"
    ts: int
    service_date: str
    train_no: int
    station: StationRef
    type_code: str | None
    type_name: str | None
    operator: str | None
    line: str | None
    status: int | None
    planned: int | None
    actual: int | None
    delay: int | None
    platform_planned: str | None
    platform_actual: str | None
    other_end: StationRef | None  # bestemming bij vertrek, herkomst bij aankomst
    changes: list[int] = field(default_factory=list)
    material: list[MaterialUnit] = field(default_factory=list)


@dataclass(slots=True)
class GpsFix:
    train_no: int
    lat: float
    lon: float
    ts: int
    source: str  # "ns" of "kv6"
    speed_kmh: float | None = None
    unit: str | None = None
    owner: str | None = None  # KV6-dataownercode


@dataclass(slots=True)
class DisruptionMsg:
    """Verstoringsbericht voor een station (STB) of treinserie (TRB)."""

    kind: str  # "station" of "series"
    ident: str
    dossier: str | None
    publication_type: str | None
    ts: int | None
    valid_until: int | None
    subject: str | None  # stationscode of treinserie
    texts: dict[str, str] = field(default_factory=dict)
    raw: dict[str, str] = field(default_factory=dict)
    # Stations van het spoor waar de beperking ligt, en van het hele getroffen traject (in rijrichting).
    core: list[str] = field(default_factory=list)
    section: list[str] = field(default_factory=list)
