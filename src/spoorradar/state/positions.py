"""Waar is een trein nu?

Volgorde: verse GPS als die er is, anders een schatting langs het spoor tussen de vorige
en de volgende stop op basis van de actuele tijden. Het ritbericht noemt ook de stations
waar de trein doorheen rijdt zonder te stoppen; die gebruiken we om het juiste spoor te volgen.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from typing import Protocol

from ..models import GpsFix
from .service import Service, Stop

LEAD_S = 120  # toon een trein vanaf 2 minuten voor het eerste vertrek
TRAIL_S = 180  # en tot 3 minuten na aankomst op het eindpunt
GPS_FRESH_S = {"ns": 60, "kv6": 150}
KV6_MAX_OFFSET_M = 12_000  # een KV6-ritnummer kan ook een bus zijn; verder weg dan dit is het de trein niet


class TracksLike(Protocol):
    stations: dict

    def segment(self, a: str, b: str) -> list[tuple[float, float]] | None: ...
    def locate(self, a: str, b: str, fraction: float) -> tuple[float, float, float]: ...
    def route(self, codes: list[str]) -> list[tuple[float, float]]: ...


@dataclass(slots=True)
class Located:
    lat: float
    lon: float
    bearing: float | None
    phase: str  # "station" of "onderweg"
    prev: Stop | None
    next: Stop | None
    fraction: float
    source: str  # "gps" of "geschat"
    delay: int


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6_371_000 * math.asin(math.sqrt(h))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def point_along(line: list[tuple[float, float]], cum: list[float], fraction: float) -> tuple[float, float, float]:
    """(lat, lon, richting) op `fraction` van de lengte van een lijn van (lon, lat)-punten."""
    fraction = min(1.0, max(0.0, fraction))
    target = cum[-1] * fraction
    lo, hi = 0, len(cum) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if cum[mid] <= target:
            lo = mid
        else:
            hi = mid
    (lon1, lat1), (lon2, lat2) = line[lo], line[hi]
    span = cum[hi] - cum[lo]
    f = (target - cum[lo]) / span if span > 0 else 0.0
    return lat1 + (lat2 - lat1) * f, lon1 + (lon2 - lon1) * f, bearing_deg(lat1, lon1, lat2, lon2)


class PathFinder:
    """Vindt het spoor tussen twee stops, zo nodig via de tussenliggende doorkomststations."""

    def __init__(self, tracks: TracksLike) -> None:
        self.tracks = tracks
        self._cache: dict[tuple[str, ...], tuple[list[tuple[float, float]], list[float]] | None] = {}

    def point(self, codes: list[str], fraction: float) -> tuple[float, float, float]:
        """Raises KeyError als begin- of eindstation onbekend is."""
        a, b = codes[0], codes[-1]
        if len(codes) == 2 or self.tracks.segment(a, b) is not None:
            return self.tracks.locate(a, b, fraction)
        key = tuple(codes)
        if key not in self._cache:
            line = self.tracks.route(codes)
            if len(line) < 2:
                self._cache[key] = None
            else:
                cum = [0.0]
                for (lon1, lat1), (lon2, lat2) in itertools.pairwise(line):
                    cum.append(cum[-1] + haversine_m(lat1, lon1, lat2, lon2))
                self._cache[key] = (line, cum) if cum[-1] > 0 else None
            if len(self._cache) > 20_000:
                self._cache.clear()
        cached = self._cache[key]
        if cached is None:
            return self.tracks.locate(a, b, fraction)
        return point_along(cached[0], cached[1], fraction)


def _at(stop: Stop, nxt: Stop | None, tracks: TracksLike) -> Located | None:
    station = tracks.stations.get(stop.station)
    if station is None:
        return None
    delay = stop.dep_delay if stop.dep_delay is not None else (stop.arr_delay or 0)
    return Located(station.lat, station.lon, None, "station", stop, nxt, 0.0, "geschat", delay)


def schedule_position(svc: Service, now: int, paths: PathFinder) -> Located | None:
    tracks = paths.tracks
    run = [i for i, s in enumerate(svc.stops) if not s.cancelled and not s.passing and s.t_in is not None and s.t_out is not None]
    if len(run) < 2:
        return None
    stops = svc.stops
    start, end = stops[run[0]].t_out, stops[run[-1]].t_in
    if now < start - LEAD_S or now > end + TRAIL_S:
        return None
    if now < start:
        return _at(stops[run[0]], stops[run[1]], tracks)
    for ia, ib in itertools.pairwise(run):
        a, b = stops[ia], stops[ib]
        t_out, t_in = a.t_out, b.t_in
        if now < t_out:
            return _at(a, b, tracks)
        if now < t_in:
            span = t_in - t_out
            fraction = (now - t_out) / span if span > 0 else 1.0
            codes = [s.station for s in stops[ia:ib + 1]]
            try:
                lat, lon, bearing = paths.point(codes, fraction)
            except KeyError:
                return None
            delay = b.arr_delay if b.arr_delay is not None else (a.dep_delay or 0)
            return Located(lat, lon, bearing, "onderweg", a, b, fraction, "geschat", delay)
    return _at(stops[run[-1]], None, tracks)


def locate(svc: Service, now: int, paths: PathFinder, fix: GpsFix | None) -> Located | None:
    loc = schedule_position(svc, now, paths)
    if loc is None or fix is None:
        return loc
    age = now - fix.ts
    if age > GPS_FRESH_S.get(fix.source, 60) or age < -120:
        return loc
    if fix.source == "kv6" and haversine_m(fix.lat, fix.lon, loc.lat, loc.lon) > KV6_MAX_OFFSET_M:
        return loc
    loc.lat, loc.lon, loc.source = fix.lat, fix.lon, "gps"
    return loc
