"""Dagcijfers uit eigen metingen, de meetdekking per dag en de lijst met directe verbindingen."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from ..backfill.rdt import DayAggregator

TZ = ZoneInfo("Europe/Amsterdam")
MIN_TRAINS_PER_DAY = 10  # grens voor een eigen trajectpagina


def rollup_day(conn: sqlite3.Connection, day: str, now: int) -> int:
    """Berekent de dagcijfers van één dag uit de live vastgelegde ritten.

    Dagen die al uit het archief komen blijven ongemoeid. Geeft het aantal getelde aankomsten.
    """
    if conn.execute("SELECT 1 FROM agg_day WHERE service_date = ? AND source = 'rdt' LIMIT 1", (day,)).fetchone():
        return 0
    rows = conn.execute(
        "SELECT v.operator, v.type_name, v.train_no, s.station, s.arr_planned, "
        "s.arr_cancelled = 1 OR v.cancelled = 2, s.arr_delay "
        "FROM services v JOIN stops s ON s.service_id = v.id "
        "WHERE v.service_date = ? AND v.source = 'live' AND v.is_bus = 0 AND s.passing = 0 "
        "AND s.arr_planned IS NOT NULL AND s.arr_planned <= ? "
        "AND (s.arr_cancelled = 1 OR v.cancelled = 2 OR s.arr_delay IS NOT NULL)", (day, now)).fetchall()
    agg = DayAggregator()
    for operator, type_name, train_no, station, planned, cancelled, delay in rows:
        hour = datetime.fromtimestamp(planned, TZ).strftime("%H")
        agg.add_arrival(day, operator or "Onbekend", type_name or "Onbekend", str(train_no // 100 * 100), station, hour,
                        bool(cancelled), (delay or 0) / 60)
    coverage = _coverage(conn, day, now)
    with conn:
        conn.execute("DELETE FROM agg_day WHERE service_date = ? AND source = 'live'", (day,))
        conn.executemany(
            "INSERT INTO agg_day VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'live') ON CONFLICT DO NOTHING",
            ((d, dim, key, *cell[:5], round(cell[5])) for (d, dim, key), cell in agg.cells.items()))
        conn.execute("INSERT OR REPLACE INTO day_quality VALUES (?, ?)", (day, coverage))
    return len(rows)


def _coverage(conn: sqlite3.Connection, day: str, now: int) -> float:
    """Aandeel van de minuten van deze dag (tot nu) waarin berichten zijn ontvangen."""
    start = int(datetime.combine(date.fromisoformat(day), datetime.min.time(), TZ).timestamp())
    end = min(start + 86400, now)
    if end <= start:
        return 0.0
    got = conn.execute("SELECT COUNT(DISTINCT minute) FROM ingest_minutes WHERE minute >= ? AND minute < ?",
                       (start, end)).fetchone()[0]
    return min(1.0, got * 60 / (end - start))


def rollup_recent(conn: sqlite3.Connection, now: int) -> dict[str, int]:
    """Werkt vandaag en gisteren bij."""
    today = datetime.fromtimestamp(now, TZ).date()
    return {day: rollup_day(conn, day, now) for day in ((today - timedelta(days=1)).isoformat(), today.isoformat())}


def build_route_pairs(conn: sqlite3.Connection, today: str, days: int = 7) -> int:
    """Telt directe treinen per stationspaar over de laatste volledig vastgelegde dagen.

    Een dag telt als volledig als hij minstens 70% van de ritten van de drukste recente dag heeft;
    zo vertekenen dagen waarop de server maar even draaide het gemiddelde niet.
    """
    anchor = conn.execute("SELECT MAX(service_date) FROM services WHERE service_date < ?", (today,)).fetchone()[0]
    if anchor is None:
        return 0
    start = (date.fromisoformat(anchor) - timedelta(days=27)).isoformat()
    per_day = conn.execute(
        "SELECT service_date, COUNT(*) FROM services WHERE service_date BETWEEN ? AND ? AND is_bus = 0 "
        "GROUP BY 1 ORDER BY 1", (start, anchor)).fetchall()
    busiest = max(n for _, n in per_day)
    full = [d for d, n in per_day if n >= 0.7 * busiest][-days:]
    marks = ",".join("?" * len(full))
    with conn:
        conn.execute("DELETE FROM route_pairs")
        conn.execute(
            "INSERT INTO route_pairs SELECT d.station, s.station, COUNT(*) * 1.0 / ? "
            "FROM services v JOIN stops d ON d.service_id = v.id JOIN stops s ON s.service_id = v.id AND s.seq > d.seq "
            f"WHERE v.service_date IN ({marks}) AND v.is_bus = 0 AND v.cancelled < 2 "
            "AND d.dep_planned IS NOT NULL AND s.arr_planned IS NOT NULL AND d.passing = 0 AND s.passing = 0 "
            "AND d.station != s.station GROUP BY 1, 2 HAVING COUNT(*) >= ?",
            (len(full), *full, MIN_TRAINS_PER_DAY * len(full)))
    return conn.execute("SELECT COUNT(*) FROM route_pairs").fetchone()[0]
