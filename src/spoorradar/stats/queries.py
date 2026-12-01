"""Cijfers voor de pagina's, gelezen uit de dagcijfers (`agg_day`) en het ritdetail (`stops`).

Eén eigen leesverbinding; de recorder schrijft via `Store`. Antwoorden worden kort bewaard,
omdat dezelfde pagina's steeds dezelfde vragen stellen.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections import defaultdict
from dataclasses import astuple, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from ..store.db import SCHEMA

TZ = ZoneInfo("Europe/Amsterdam")
DETAIL_DAYS = 400  # zoveel dagen ritdetail gebruiken station- en trajectpagina's

_SUMS = ("SUM(n_planned), SUM(n_cancelled), SUM(n_ontime3), SUM(n_ontime5), SUM(n_late10), SUM(sum_delay_min)")

# Een aankomst telt als uitval als de stop vervalt of de hele rit niet rijdt.
_CANCEL = "(s.arr_cancelled = 1 OR v.cancelled = 2)"
_STOP_SUMS = (
    f"COUNT(*), SUM({_CANCEL}), "
    f"SUM(NOT {_CANCEL} AND s.arr_delay < 180), SUM(NOT {_CANCEL} AND s.arr_delay < 300), "
    f"SUM(NOT {_CANCEL} AND s.arr_delay >= 600), "
    f"SUM(CASE WHEN NOT {_CANCEL} THEN MAX(s.arr_delay, 0) ELSE 0 END) / 60"
)


@dataclass(frozen=True, slots=True)
class Agg:
    """Tellingen over geplande aankomsten, met de afgeleide percentages."""

    planned: int = 0
    cancelled: int = 0
    ontime3: int = 0
    ontime5: int = 0
    late10: int = 0
    delay_min: int = 0

    @classmethod
    def of(cls, row) -> Agg:
        return cls(*(int(v or 0) for v in row))

    def __add__(self, other: Agg) -> Agg:
        return Agg(self.planned + other.planned, self.cancelled + other.cancelled, self.ontime3 + other.ontime3,
                   self.ontime5 + other.ontime5, self.late10 + other.late10, self.delay_min + other.delay_min)

    @property
    def realised(self) -> int:
        return self.planned - self.cancelled

    def _share(self, part: int, whole: int) -> float | None:
        return 100.0 * part / whole if whole > 0 else None

    @property
    def p3(self) -> float | None:
        """Aandeel gerealiseerde aankomsten met minder dan 3 minuten vertraging."""
        return self._share(self.ontime3, self.realised)

    @property
    def p5(self) -> float | None:
        return self._share(self.ontime5, self.realised)

    @property
    def p_late10(self) -> float | None:
        return self._share(self.late10, self.realised)

    @property
    def p_cancelled(self) -> float | None:
        return self._share(self.cancelled, self.planned)

    @property
    def reliability(self) -> float | None:
        """Op tijd gerealiseerd gedeeld door gepland: uitval telt als niet op tijd."""
        return self._share(self.ontime3, self.planned)

    @property
    def avg_delay(self) -> float | None:
        return self.delay_min / self.realised if self.realised > 0 else None

    @property
    def classes(self) -> list[int]:
        """Aantallen per vertragingsklasse: op tijd, 3 tot 5, 5 tot 10, 10 of meer."""
        return [self.ontime3, self.ontime5 - self.ontime3, self.realised - self.ontime5 - self.late10, self.late10]


def local_hour(hour_epoch: int) -> tuple[int, int]:
    """Weekdag (0 = maandag) en uur in Nederlandse tijd van een uur sinds 1970."""
    moment = datetime.fromtimestamp(hour_epoch * 3600, TZ)
    return moment.weekday(), moment.hour


def _station_view(body: dict) -> dict:
    return {"grid": {(wd, hour): Agg.of(counts) for wd, hour, *counts in body["grid"]},
            "series": {number: Agg.of(counts) for number, *counts in body["series"]}}


def _route_view(body: dict) -> dict:
    return {"grid": {(wd, hour): Agg.of(counts) for wd, hour, *counts in body["grid"]},
            "total": Agg.of(body["total"]), "days": body["days"], "travel_min": body["travel_min"]}


class Stats:
    def __init__(self, path: Path | str) -> None:
        self.path = str(path)
        self.conn = sqlite3.connect(self.path, check_same_thread=False, timeout=30)
        self.conn.executescript(SCHEMA)
        self.conn.execute("PRAGMA query_only = ON")
        self.lock = threading.Lock()
        self._cache: dict[tuple, tuple[float, object]] = {}
        self._counts: dict[str, int] | None = None
        self._counted = float("-inf")

    def close(self) -> None:
        with self.lock:
            self.conn.close()

    def _rows(self, sql: str, params: tuple = ()) -> list[tuple]:
        with self.lock:
            return self.conn.execute(sql, params).fetchall()

    def _cached(self, key: tuple, ttl: float, build):
        hit = self._cache.get(key)
        now = time.monotonic()
        if hit is not None and hit[0] > now:
            return hit[1]
        value = build()
        if len(self._cache) > 3000:
            self._cache.clear()
        self._cache[key] = (now + ttl, value)
        return value

    def clear_cache(self) -> None:
        self._cache.clear()

    # --- dagcijfers ----------------------------------------------------------

    def date_range(self) -> tuple[str, str] | None:
        def build():
            row = self._rows("SELECT MIN(service_date), MAX(service_date) FROM agg_day WHERE dim = 'all'")[0]
            return (row[0], row[1]) if row[0] else None
        return self._cached(("range",), 300, build)

    def total(self, dim: str, key: str, start: str, end: str) -> Agg:
        def build():
            row = self._rows(f"SELECT {_SUMS} FROM agg_day WHERE dim = ? AND key = ? AND service_date BETWEEN ? AND ?",
                             (dim, key, start, end))[0]
            return Agg.of(row)
        return self._cached(("total", dim, key, start, end), 300, build)

    def by_period(self, dim: str, key: str, unit: str, start: str = "0000", end: str = "9999") -> list[tuple[str, Agg]]:
        """Cijfers per jaar, maand of dag (`unit` is year, month of day), oplopend."""
        length = {"year": 4, "month": 7, "day": 10}[unit]

        def build():
            rows = self._rows(
                f"SELECT substr(service_date, 1, {length}) AS p, {_SUMS} FROM agg_day "
                "WHERE dim = ? AND key = ? AND service_date BETWEEN ? AND ? GROUP BY p ORDER BY p",
                (dim, key, start, end))
            return [(row[0], Agg.of(row[1:])) for row in rows]
        return self._cached(("period", dim, key, unit, start, end), 300, build)

    def ranking(self, dim: str, start: str, end: str) -> dict[str, Agg]:
        def build():
            rows = self._rows(
                f"SELECT key, {_SUMS} FROM agg_day WHERE service_date BETWEEN ? AND ? AND dim = ? GROUP BY key",
                (start, end, dim))
            return {row[0]: Agg.of(row[1:]) for row in rows}
        return self._cached(("ranking", dim, start, end), 3600, build)

    def hour_weekday(self, start: str, end: str) -> dict[tuple[int, int], Agg]:
        """Landelijke cijfers per weekdag en uur van de geplande aankomst."""
        def build():
            rows = self._rows(
                "SELECT service_date, key, n_planned, n_cancelled, n_ontime3, n_ontime5, n_late10, sum_delay_min "
                "FROM agg_day WHERE dim = 'hour' AND service_date BETWEEN ? AND ?", (start, end))
            grid: dict[tuple[int, int], Agg] = defaultdict(Agg)
            for day, hour, *counts in rows:
                if hour.isdigit() and int(hour) < 24:
                    cell = (date.fromisoformat(day).weekday(), int(hour))
                    grid[cell] = grid[cell] + Agg.of(counts)
            return dict(grid)
        return self._cached(("hourweek", start, end), 3600, build)

    def neighbours(self, day: str) -> tuple[str | None, str | None]:
        """De dichtstbijzijnde eerdere en latere dag waarvan cijfers bestaan."""
        row = self._rows(
            "SELECT (SELECT MAX(service_date) FROM agg_day WHERE dim = 'all' AND key = '' AND service_date < ?), "
            "(SELECT MIN(service_date) FROM agg_day WHERE dim = 'all' AND key = '' AND service_date > ?)", (day, day))[0]
        return row[0], row[1]

    def keys(self, dim: str) -> list[str]:
        return self._cached(("keys", dim), 3600, lambda: [row[0] for row in self._rows(
            "SELECT DISTINCT key FROM agg_day WHERE dim = ?", (dim,))])

    def quality(self, start: str, end: str) -> dict[str, float]:
        """Meetdekking van zelf gemeten dagen; dagen uit het archief staan er niet in."""
        return dict(self._rows("SELECT service_date, coverage FROM day_quality WHERE service_date BETWEEN ? AND ?",
                               (start, end)))

    # --- ritdetail -----------------------------------------------------------

    def detail_anchor(self, today: str) -> str | None:
        """Laatste dag waarvan ritdetail aanwezig is."""
        def build():
            return self._rows("SELECT MAX(service_date) FROM services WHERE service_date <= ?", (today,))[0][0]
        return self._cached(("anchor", today), 600, build)

    def station_detail(self, code: str, now: int) -> dict:
        """Uur-weekdagraster en treinseries van één station, uit het ritdetail."""
        return self._cached(("station", code), 3600, lambda: _station_view(
            self._stored("station", code) or self.compute_station(code, now)))

    def route(self, a: str, b: str, now: int) -> dict:
        """Directe treinen van a naar b: raster per weekdag en vertrekuur, en de geplande reistijd."""
        return self._cached(("route", a, b), 3600, lambda: _route_view(
            self._stored("route", f"{a}|{b}") or self.compute_route(a, b, now)))

    def _stored(self, kind: str, key: str) -> dict | None:
        """Vooraf berekend detail; de achtergrondtaak in de webserver houdt dit bij."""
        rows = self._rows("SELECT body FROM detail_cache WHERE kind = ? AND key = ?", (kind, key))
        return json.loads(rows[0][0]) if rows else None

    def compute_station(self, code: str, now: int) -> dict:
        """Rekent het stationsdetail uit over de laatste DETAIL_DAYS dagen; kost bij grote stations seconden."""
        rows = self._rows(
            f"SELECT s.arr_planned / 3600, v.series, {_STOP_SUMS} FROM stops s JOIN services v ON v.id = s.service_id "
            "WHERE s.station = ? AND s.arr_planned >= ? AND s.arr_planned < ? AND s.passing = 0 AND v.is_bus = 0 "
            f"AND ({_CANCEL} OR s.arr_delay IS NOT NULL) GROUP BY 1, 2", (code, now - DETAIL_DAYS * 86400, now))
        grid: dict[tuple[int, int], Agg] = defaultdict(Agg)
        series: dict[int, Agg] = defaultdict(Agg)
        for hour_epoch, number, *counts in rows:
            agg = Agg.of(counts)
            cell = local_hour(hour_epoch)
            grid[cell] = grid[cell] + agg
            if number is not None:
                series[number] = series[number] + agg
        return {"grid": [[*cell, *astuple(agg)] for cell, agg in grid.items()],
                "series": [[number, *astuple(agg)] for number, agg in series.items()]}

    def compute_route(self, a: str, b: str, now: int) -> dict:
        """Rekent het trajectdetail uit over de laatste DETAIL_DAYS dagen."""
        cancel = "(s.arr_cancelled = 1 OR d.dep_cancelled = 1 OR v.cancelled = 2)"
        sums = _STOP_SUMS.replace(_CANCEL, cancel)
        rows = self._rows(
            f"SELECT d.dep_planned / 3600, {sums}, SUM(s.arr_planned - d.dep_planned) "
            "FROM stops d JOIN stops s ON s.service_id = d.service_id AND s.station = ? AND s.seq > d.seq "
            "JOIN services v ON v.id = d.service_id "
            "WHERE d.station = ? AND d.dep_planned >= ? AND d.dep_planned < ? AND v.is_bus = 0 "
            f"AND s.arr_planned IS NOT NULL AND ({cancel} OR s.arr_delay IS NOT NULL) GROUP BY 1",
            (b, a, now - DETAIL_DAYS * 86400, now))
        grid: dict[tuple[int, int], Agg] = defaultdict(Agg)
        total, travel, days = Agg(), 0, set()
        for hour_epoch, *rest in rows:
            agg = Agg.of(rest[:6])
            cell = local_hour(hour_epoch)
            grid[cell] = grid[cell] + agg
            total = total + agg
            travel += rest[6] or 0
            days.add(hour_epoch * 3600 // 86400)
        return {"grid": [[*cell, *astuple(agg)] for cell, agg in grid.items()], "total": list(astuple(total)),
                "days": len(days), "travel_min": travel / total.planned / 60 if total.planned else None}

    def route_pairs(self) -> dict[str, list[tuple[str, float]]]:
        """Per vertrekstation de rechtstreeks bereikbare stations, drukste eerst."""
        def build():
            pairs: dict[str, list[tuple[str, float]]] = defaultdict(list)
            for a, b, per_day in self._rows("SELECT a, b, per_day FROM route_pairs ORDER BY per_day DESC"):
                pairs[a].append((b, per_day))
            return dict(pairs)
        return self._cached(("pairs",), 3600, build)

    def series_catalog(self, today: str) -> dict[int, dict]:
        """Per treinserie de vervoerder, treinsoort, gebruikelijke route en het aantal ritten per dag."""
        def build():
            anchor = self.detail_anchor(today)
            if anchor is None:
                return {}
            start = (date.fromisoformat(anchor) - timedelta(days=27)).isoformat()
            rows = self._rows(
                "SELECT series, operator, type_name, origin, destination, COUNT(*), COUNT(DISTINCT service_date) "
                "FROM services WHERE service_date BETWEEN ? AND ? AND is_bus = 0 AND series IS NOT NULL "
                "AND origin IS NOT NULL AND destination IS NOT NULL GROUP BY 1, 2, 3, 4, 5", (start, anchor))
            found: dict[int, dict] = {}
            for number, operator, type_name, origin, dest, n, days in rows:
                entry = found.setdefault(number, {"series": number, "n": 0, "days": 0, "best": 0})
                entry["n"] += n
                entry["days"] = max(entry["days"], days)
                if n > entry["best"]:
                    entry.update(best=n, operator=operator, type_name=type_name, origin=origin, destination=dest)
            for entry in found.values():
                entry["per_day"] = entry["n"] / max(1, entry["days"])
            return found
        return self._cached(("series", today), 3600, build)

    def series_stops(self, number: int, today: str) -> list[str]:
        """Stations van de langste recente rit in deze serie, in rijrichting."""
        def build():
            anchor = self.detail_anchor(today)
            if anchor is None:
                return []
            start = (date.fromisoformat(anchor) - timedelta(days=27)).isoformat()
            rows = self._rows(
                "SELECT v.id, COUNT(*) FROM services v JOIN stops s ON s.service_id = v.id "
                "WHERE v.series = ? AND v.service_date BETWEEN ? AND ? AND v.is_bus = 0 AND v.train_no % 2 = 1 "
                "GROUP BY v.id ORDER BY 2 DESC LIMIT 1", (number, start, anchor))
            if not rows:
                return []
            return [row[0] for row in self._rows(
                "SELECT station FROM stops WHERE service_id = ? AND passing = 0 ORDER BY seq", (rows[0][0],))]
        return self._cached(("seriesstops", number, today), 3600, build)

    def train_history(self, train_no: int, today: str, limit: int = 30) -> list[dict]:
        rows = self._rows(
            "SELECT v.service_date, v.cancelled, v.origin, v.destination, v.first_dep, v.type_name, v.operator, "
            "(SELECT s.arr_delay FROM stops s WHERE s.service_id = v.id AND s.arr_planned IS NOT NULL "
            " ORDER BY s.seq DESC LIMIT 1), "
            "(SELECT MAX(s.arr_delay) FROM stops s WHERE s.service_id = v.id) "
            "FROM services v WHERE v.train_no = ? AND v.service_date < ? ORDER BY v.service_date DESC LIMIT ?",
            (train_no, today, limit))
        return [{"date": d, "cancelled": c, "origin": o, "destination": dest, "first_dep": dep, "type_name": kind,
                 "operator": op, "final": final, "worst": worst}
                for d, c, o, dest, dep, kind, op, final, worst in rows]

    def regular_trains(self, today: str, minimum: int = 14) -> list[int]:
        """Treinnummers die in de laatste vier weken met ritdetail op minstens `minimum` dagen reden."""
        def build():
            anchor = self.detail_anchor(today)
            if anchor is None:
                return []
            start = (date.fromisoformat(anchor) - timedelta(days=27)).isoformat()
            return [row[0] for row in self._rows(
                "SELECT train_no FROM services WHERE service_date BETWEEN ? AND ? AND is_bus = 0 AND train_no < 100000 "
                "GROUP BY train_no HAVING COUNT(*) >= ? ORDER BY train_no", (start, anchor, minimum))]
        return self._cached(("regular", today, minimum), 3600, build)

    def day_trains(self, day: str, limit: int = 15) -> list[dict]:
        """De treinen met de grootste vertraging op een dag."""
        def build():
            rows = self._rows(
                "SELECT v.train_no, v.type_name, v.operator, v.origin, v.destination, MAX(s.arr_delay) "
                "FROM services v JOIN stops s ON s.service_id = v.id WHERE v.service_date = ? AND v.is_bus = 0 "
                "AND s.arr_cancelled = 0 GROUP BY v.id HAVING MAX(s.arr_delay) >= 600 ORDER BY 6 DESC LIMIT ?",
                (day, limit))
            return [{"nr": nr, "type_name": kind, "operator": op, "origin": o, "destination": d, "delay": delay}
                    for nr, kind, op, o, d, delay in rows]
        return self._cached(("daytrains", day, limit), 600, build)

    def counts(self) -> dict[str, int]:
        """Aantal ritten en stops: de laatst getelde stand, zodat geen bezoeker op het tellen wacht.

        Na een herstart komt de stand uit de database; alleen een lege database telt ter plekke.
        """
        return self._counts or self._stored("counts", "") or self.refresh_counts()

    def refresh_counts(self) -> dict[str, int]:
        """Telt opnieuw. Tellen over 24 miljoen rijen kost seconden tot een halve minuut op een koude
        schijf, dus dit gebeurt op de achtergrond en op een eigen verbinding die de pagina's niet ophoudt."""
        conn = sqlite3.connect(self.path, timeout=30)
        try:
            conn.execute("PRAGMA query_only = ON")
            counts = {table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                      for table in ("services", "stops")}
        finally:
            conn.close()
        self._counts = counts
        self._counted = time.monotonic()
        return counts

    def counts_age(self) -> float:
        """Seconden sinds de laatste telling."""
        return time.monotonic() - self._counted

    def station_names(self) -> dict[str, str]:
        return self._cached(("names",), 3600, lambda: dict(self._rows("SELECT code, name FROM stations")))
