"""Historie inladen uit het open treinarchief van Rijden de Treinen (CC BY 4.0).

Elk bestand is een gzip-CSV met één regel per stop. We lezen streamend en maken er dagcijfers
van per dimensie (totaal, vervoerder, treinsoort, treinserie, station, uur). Voor recente
maanden bewaren we ook het ritdetail per stop.

De meting is de aankomst. Het archief geeft vertraging in hele minuten; "minder dan 3 minuten"
is hier dus "hoogstens 2".
"""

from __future__ import annotations

import csv
import gzip
import io
import logging
import sqlite3
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from ..models import series_of
from ..store.db import SCHEMA

log = logging.getLogger(__name__)

MAX_DELAY_MIN = 480  # hogere waarden zijn meetfouten (bijvoorbeeld 1440 bij een datumwissel)


# Tellers per sleutel: gepland, uitval, <3, <5, >=10, som vertraging
_ZERO = (0, 0, 0, 0, 0, 0)


def is_bus(train_type: str) -> bool:
    return "bus" in train_type.lower()


def _epoch(text: str) -> int | None:
    if not text:
        return None
    try:
        return int(datetime.fromisoformat(text).timestamp())
    except ValueError:
        return None


class DayAggregator:
    """Verzamelt tellingen per (datum, dimensie, sleutel)."""

    def __init__(self) -> None:
        self.cells: dict[tuple[str, str, str], list[int]] = defaultdict(lambda: list(_ZERO))
        self.rows = 0
        self.skipped = 0

    def add_arrival(self, date: str, operator: str, train_type: str, series: str, station: str, hour: str,
                    cancelled: bool, delay_min: int) -> None:
        for dim, key in (("all", ""), ("operator", operator), ("type", train_type), ("series", series),
                         ("station", station), ("hour", hour)):
            cell = self.cells[(date, dim, key)]
            cell[0] += 1
            if cancelled:
                cell[1] += 1
                continue
            if delay_min < 3:
                cell[2] += 1
            if delay_min < 5:
                cell[3] += 1
            if delay_min >= 10:
                cell[4] += 1
            cell[5] += max(0, delay_min)

    def add_row(self, row: list[str]) -> bool:
        """Verwerkt één CSV-regel; geeft True als het een bruikbare geplande aankomst was."""
        self.rows += 1
        arrival = row[11]
        if not arrival:
            return False  # beginstation: geen aankomst
        train_type = row[2]
        if is_bus(train_type):
            self.skipped += 1
            return False
        cancelled = row[13] == "true" or row[5] == "true"
        delay = 0
        if not cancelled:
            try:
                delay = int(row[12] or 0)
            except ValueError:
                self.skipped += 1
                return False
            if delay > MAX_DELAY_MIN:
                self.skipped += 1
                return False
        number = row[4]
        series = str(series_of(int(number))) if number.isdigit() else number
        self.add_arrival(row[1], row[3], train_type, series, row[9], arrival[11:13], cancelled, delay)
        return True


def read_rows(path: Path):
    with gzip.open(path, "rb") as raw:
        reader = csv.reader(io.TextIOWrapper(raw, encoding="utf-8", newline=""))
        header = next(reader, None)
        if not header or header[0] != "Service:RDT-ID" or len(header) < 20:
            raise ValueError(f"onverwachte kolommen in {path.name}: {header}")
        yield from reader


class DetailWriter:
    """Schrijft ritten en stops van recente maanden weg, zonder live vastgelegde ritten te overschrijven."""

    def __init__(self, conn: sqlite3.Connection, since: str) -> None:
        self.conn = conn
        self.since = since
        self.current: str | None = None
        self.rows: list[list[str]] = []
        self.services = 0
        self.pending = 0

    def add(self, row: list[str]) -> None:
        if row[1] < self.since or is_bus(row[2]):
            return
        if row[0] != self.current:
            self.flush()
            self.current = row[0]
        self.rows.append(row)

    def flush(self) -> None:
        rows, self.rows = self.rows, []
        if len(rows) < 2 or not rows[0][4].isdigit():
            return
        first, last = rows[0], rows[-1]
        number = int(first[4])
        level = 2 if first[5] == "true" else (1 if first[6] == "true" else 0)
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO services (service_date, train_no, operator, type_name, series, origin, destination, "
            "first_dep, last_arr, cancelled, source) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'rdt')",
            (first[1], number, first[3], first[2], series_of(number), first[9], last[9],
             _epoch(first[14]), _epoch(last[11]), level),
        )
        if cur.rowcount == 0:
            return  # deze rit is al live vastgelegd (of het archief noemt hem twee keer)
        sid = cur.lastrowid
        stops = []
        for seq, r in enumerate(rows):
            arr, dep = _epoch(r[11]), _epoch(r[14])
            arr_delay = int(r[12]) * 60 if r[12].lstrip("-").isdigit() else None
            dep_delay = int(r[15]) * 60 if r[15].lstrip("-").isdigit() else None
            stops.append((sid, seq, r[9], arr, arr + arr_delay if arr is not None and arr_delay is not None else None,
                          arr_delay, int(r[13] == "true"), dep,
                          dep + dep_delay if dep is not None and dep_delay is not None else None, dep_delay,
                          int(r[16] == "true"), 0, r[18] or None, r[19] or None, r[18] or None, r[19] or None))
        self.conn.executemany("INSERT INTO stops VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", stops)
        self.services += 1
        self.pending += 1


def load_file(conn: sqlite3.Connection, path: Path, detail_since: str | None = None) -> dict:
    """Leest één archiefbestand in. Opnieuw inlezen vervangt de dagcijfers van dat bestand."""
    started = time.time()
    agg = DayAggregator()
    detail = DetailWriter(conn, detail_since) if detail_since else None
    # Lezen en tellen gebeurt in het geheugen; schrijven in korte transacties, zodat de
    # draaiende server tussendoor kan blijven vastleggen.
    for row in read_rows(path):
        agg.add_row(row)
        if detail is not None:
            detail.add(row)
            if detail.pending >= 2000:
                conn.commit()
                detail.pending = 0
    if detail is not None:
        detail.flush()
    conn.commit()
    with conn:
        conn.executemany(
            "INSERT INTO agg_day VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'rdt') "
            "ON CONFLICT (service_date, dim, key) DO UPDATE SET n_planned = excluded.n_planned, "
            "n_cancelled = excluded.n_cancelled, n_ontime3 = excluded.n_ontime3, n_ontime5 = excluded.n_ontime5, "
            "n_late10 = excluded.n_late10, sum_delay_min = excluded.sum_delay_min, source = excluded.source",
            ((date, dim, key, *cell) for (date, dim, key), cell in agg.cells.items()),
        )
        dates = sorted({date for date, _, _ in agg.cells})
        if dates:
            # Het archief is volledig: eigen metingen en de meetdekking van deze dagen vervallen.
            conn.execute("DELETE FROM agg_day WHERE source = 'live' AND service_date BETWEEN ? AND ?",
                         (dates[0], dates[-1]))
            conn.execute("DELETE FROM day_quality WHERE service_date BETWEEN ? AND ?", (dates[0], dates[-1]))
        conn.execute("INSERT OR REPLACE INTO backfill_files VALUES (?, ?, ?, ?)",
                     (path.name, agg.rows, agg.skipped, int(time.time())))
    return {"file": path.name, "rows": agg.rows, "skipped": agg.skipped, "cells": len(agg.cells),
            "detail_services": detail.services if detail else 0, "seconds": round(time.time() - started, 1)}


def backfill(db_path: Path, rdt_dir: Path, detail_since: str | None = None, force: bool = False) -> list[dict]:
    conn = sqlite3.connect(db_path, timeout=120)
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.executescript(SCHEMA)
    done = {name for (name,) in conn.execute("SELECT name FROM backfill_files")}
    results = []
    for path in sorted(rdt_dir.glob("services-*.csv.gz")):
        if path.name in done and not force:
            continue
        result = load_file(conn, path, detail_since)
        log.info("ingelezen: %s", result)
        results.append(result)
    conn.close()
    return results


def year_summary(db_path: Path) -> list[tuple]:
    """Jaarcijfers over alle aankomsten, voor de vergelijking met officiële cijfers."""
    conn = sqlite3.connect(db_path, timeout=60)
    rows = conn.execute(
        "SELECT substr(service_date, 1, 4) AS year, SUM(n_planned), "
        "ROUND(100.0 * SUM(n_ontime3) / (SUM(n_planned) - SUM(n_cancelled)), 1), "
        "ROUND(100.0 * SUM(n_ontime5) / (SUM(n_planned) - SUM(n_cancelled)), 1), "
        "ROUND(100.0 * SUM(n_cancelled) / SUM(n_planned), 1), COUNT(DISTINCT service_date) "
        "FROM agg_day WHERE dim = 'all' GROUP BY year ORDER BY year"
    ).fetchall()
    conn.close()
    return rows
