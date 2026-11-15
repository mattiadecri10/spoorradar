"""Stations en spoortracés opvragen: waar is een trein tussen twee stations, en hoe loopt zijn route?

Coördinaten van lijnen zijn (lon, lat), zoals in GeoJSON. Stationscodes zijn de hoofdlettercodes
uit InfoPlus (UT, ASD, RTD).
"""

from __future__ import annotations

import bisect
import itertools
import json
import math
from dataclasses import dataclass
from pathlib import Path

EARTH_RADIUS_M = 6_371_008.8

Point = tuple[float, float]  # (lon, lat)


@dataclass(frozen=True, slots=True)
class Station:
    code: str
    name: str
    lat: float
    lon: float


def distance_m(a: Point, b: Point) -> float:
    """Afstand in meters tussen twee (lon, lat)-punten (haversine)."""
    lat1, lat2 = math.radians(a[1]), math.radians(b[1])
    dlon = math.radians(b[0] - a[0])
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))


def bearing_deg(a: Point, b: Point) -> float:
    """Koers van a naar b in graden: 0 is noord, 90 is oost; altijd in [0, 360)."""
    lat1, lat2 = math.radians(a[1]), math.radians(b[1])
    dlon = math.radians(b[0] - a[0])
    y = math.sin(dlon) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    deg = math.degrees(math.atan2(y, x)) % 360.0
    return deg if deg < 360.0 else 0.0


class Tracks:
    """Stations en het tracé tussen elk paar opeenvolgende stops."""

    stations: dict[str, Station]

    def __init__(self, stations: dict[str, Station], segments: dict[tuple[str, str], list[Point]]) -> None:
        self.stations = stations
        self._segments = segments
        # Per paar: de punten en de cumulatieve afstand tot elk punt, gevuld bij het eerste gebruik.
        self._measured: dict[tuple[str, str], tuple[list[Point], list[float]]] = {}

    @classmethod
    def load(cls, geometry_dir: Path) -> Tracks:
        """Leest stations.json en segments.json; FileNotFoundError als een van beide ontbreekt."""
        raw_stations = json.loads((geometry_dir / "stations.json").read_text(encoding="utf-8"))
        raw_segments = json.loads((geometry_dir / "segments.json").read_text(encoding="utf-8"))
        stations = {code: Station(code, s["name"], s["lat"], s["lon"]) for code, s in raw_stations.items()}
        segments: dict[tuple[str, str], list[Point]] = {}
        for key, points in raw_segments.items():
            a, _, b = key.partition("|")
            segments[a, b] = [(p[0], p[1]) for p in points]
        return cls(stations, segments)

    @classmethod
    def empty(cls) -> Tracks:
        """Zonder stations en tracés, voor als de geometrie nog niet is gebouwd."""
        return cls({}, {})

    def segment(self, a: str, b: str) -> list[Point] | None:
        """Het tracé van a naar b als (lon, lat)-punten, of None als dit paar onbekend is."""
        points = self._segments.get((a, b))
        return list(points) if points is not None else None

    def locate(self, a: str, b: str, fraction: float) -> tuple[float, float, float]:
        """(lat, lon, koers) op `fraction` (begrensd tot 0..1) van de afstand van a naar b.

        Zonder tracé geldt de rechte lijn tussen de stations. KeyError bij een onbekende stationscode.
        """
        measured = self._measured.get((a, b))
        if measured is None:
            measured = self._measure(a, b)
        points, cum = measured
        target = min(1.0, max(0.0, fraction)) * cum[-1]
        i = min(bisect.bisect_right(cum, target), len(points) - 1) - 1
        p, q = points[i], points[i + 1]
        span = cum[i + 1] - cum[i]
        t = (target - cum[i]) / span if span > 0 else 0.0
        return p[1] + (q[1] - p[1]) * t, p[0] + (q[0] - p[0]) * t, bearing_deg(p, q)

    def route(self, codes: list[str]) -> list[Point]:
        """Doorlopende (lon, lat)-lijn langs de stops; een rechte lijn waar het tracé ontbreekt.

        Onbekende stationscodes worden overgeslagen. Leeg bij minder dan twee bekende stations.
        """
        known: list[str] = []
        for code in codes:
            if code in self.stations and (not known or known[-1] != code):
                known.append(code)
        line: list[Point] = []
        for a, b in itertools.pairwise(known):
            for p in self._segments.get((a, b)) or self._straight(a, b):
                if not line or line[-1] != p:
                    line.append(p)
        return line

    def _straight(self, a: str, b: str) -> list[Point]:
        sa, sb = self.stations[a], self.stations[b]
        return [(sa.lon, sa.lat), (sb.lon, sb.lat)]

    def _measure(self, a: str, b: str) -> tuple[list[Point], list[float]]:
        # Stations eerst opzoeken: een onbekende code geeft KeyError, ook als er een tracé zou zijn.
        straight = self._straight(a, b)
        raw = self._segments.get((a, b)) or []
        points = [p for i, p in enumerate(raw) if i == 0 or p != raw[i - 1]]
        if len(points) < 2:
            points = straight
        cum = [0.0]
        for p, q in itertools.pairwise(points):
            cum.append(cum[-1] + distance_m(p, q))
        self._measured[a, b] = points, cum
        return points, cum
