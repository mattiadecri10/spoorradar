"""Vastleggen in SQLite.

Eén schrijver (deze server), WAL-modus zodat lezen en schrijven elkaar niet blokkeren.
Tijden zijn epoch-seconden (UTC), vertragingen seconden.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import asdict
from pathlib import Path

from ..models import MaterialUnit
from ..state.service import Service, Stop

SCHEMA = """
CREATE TABLE IF NOT EXISTS services (
    id            INTEGER PRIMARY KEY,
    service_date  TEXT    NOT NULL,
    train_no      INTEGER NOT NULL,
    operator      TEXT,
    type_code     TEXT,
    type_name     TEXT,
    line          TEXT,
    series        INTEGER,
    origin        TEXT,
    destination   TEXT,
    first_dep     INTEGER,
    last_arr      INTEGER,
    cancelled     INTEGER NOT NULL DEFAULT 0,   -- 0 rijdt, 1 deels uitgevallen, 2 volledig uitgevallen
    is_bus        INTEGER NOT NULL DEFAULT 0,
    source        TEXT    NOT NULL DEFAULT 'live',
    material      TEXT,
    updated       INTEGER,
    UNIQUE (service_date, train_no)
);
CREATE INDEX IF NOT EXISTS services_last_arr ON services (last_arr);

CREATE TABLE IF NOT EXISTS stops (
    service_id            INTEGER NOT NULL REFERENCES services (id) ON DELETE CASCADE,
    seq                   INTEGER NOT NULL,
    station               TEXT    NOT NULL,
    arr_planned           INTEGER,
    arr_actual            INTEGER,
    arr_delay             INTEGER,
    arr_cancelled         INTEGER NOT NULL DEFAULT 0,
    dep_planned           INTEGER,
    dep_actual            INTEGER,
    dep_delay             INTEGER,
    dep_cancelled         INTEGER NOT NULL DEFAULT 0,
    passing               INTEGER NOT NULL DEFAULT 0,
    arr_platform_planned  TEXT,
    arr_platform_actual   TEXT,
    dep_platform_planned  TEXT,
    dep_platform_actual   TEXT,
    PRIMARY KEY (service_id, seq)
) WITHOUT ROWID;
-- Dekkende index: cijfers per station en per traject lezen alleen deze index, niet de tabel.
CREATE INDEX IF NOT EXISTS stops_cover ON stops (station, service_id, seq, arr_planned, arr_delay, arr_cancelled,
                                                 dep_planned, dep_cancelled, passing);
DROP INDEX IF EXISTS stops_station;

CREATE TABLE IF NOT EXISTS stations (
    code  TEXT PRIMARY KEY,
    name  TEXT NOT NULL,
    uic   TEXT
) WITHOUT ROWID;

-- Aantal ontvangen berichten per minuut en envelope: de basis voor de meetdekking.
CREATE TABLE IF NOT EXISTS ingest_minutes (
    minute    INTEGER NOT NULL,
    envelope  TEXT    NOT NULL,
    n         INTEGER NOT NULL,
    PRIMARY KEY (minute, envelope)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS agg_day (
    service_date   TEXT    NOT NULL,
    dim            TEXT    NOT NULL,   -- all, operator, type, series, station, hour
    key            TEXT    NOT NULL,
    n_planned      INTEGER NOT NULL,   -- geplande aankomsten
    n_cancelled    INTEGER NOT NULL,   -- daarvan niet gerealiseerd
    n_ontime3      INTEGER NOT NULL,   -- gerealiseerd en minder dan 3 minuten te laat
    n_ontime5      INTEGER NOT NULL,   -- gerealiseerd en minder dan 5 minuten te laat
    n_late10       INTEGER NOT NULL,   -- gerealiseerd en 10 minuten of meer te laat
    sum_delay_min  INTEGER NOT NULL,   -- som van de vertraging van gerealiseerde aankomsten
    source         TEXT    NOT NULL,   -- rdt of live
    PRIMARY KEY (service_date, dim, key)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS agg_day_dim ON agg_day (dim, key, service_date);
-- Voor ranglijsten over een periode: alle sleutels van één dimensie binnen een datumbereik.
CREATE INDEX IF NOT EXISTS agg_day_period ON agg_day (dim, service_date);

CREATE TABLE IF NOT EXISTS backfill_files (
    name      TEXT PRIMARY KEY,
    rows      INTEGER NOT NULL,
    skipped   INTEGER NOT NULL,
    loaded_at INTEGER NOT NULL
) WITHOUT ROWID;

CREATE INDEX IF NOT EXISTS services_train ON services (train_no, service_date);
CREATE INDEX IF NOT EXISTS services_series ON services (series, service_date);
-- Klein en dekkend: de cijfers per station zoeken per stop alleen deze velden van de rit op.
CREATE INDEX IF NOT EXISTS services_cover ON services (id, is_bus, cancelled, series);

-- Directe verbindingen tussen twee stations, met het gemiddelde aantal treinen per dag.
CREATE TABLE IF NOT EXISTS route_pairs (
    a        TEXT NOT NULL,
    b        TEXT NOT NULL,
    per_day  REAL NOT NULL,
    PRIMARY KEY (a, b)
) WITHOUT ROWID;

-- Paginaweergaven per dag en paginasoort (taal:soort), zonder adres of cookie.
CREATE TABLE IF NOT EXISTS pageviews (
    day   TEXT    NOT NULL,
    page  TEXT    NOT NULL,
    n     INTEGER NOT NULL,
    PRIMARY KEY (day, page)
) WITHOUT ROWID;

-- Vooraf berekend detail voor station- en trajectpagina's (JSON), bijgehouden door een achtergrondtaak.
CREATE TABLE IF NOT EXISTS detail_cache (
    kind   TEXT    NOT NULL,   -- station of route
    key    TEXT    NOT NULL,   -- stationscode, of van|naar
    built  INTEGER NOT NULL,
    body   TEXT    NOT NULL,
    PRIMARY KEY (kind, key)
) WITHOUT ROWID;

-- Aandeel van de dag waarin de feed is ontvangen (alleen voor zelf gemeten dagen).
CREATE TABLE IF NOT EXISTS day_quality (
    service_date  TEXT PRIMARY KEY,
    coverage      REAL NOT NULL
) WITHOUT ROWID;
"""

_SERVICE_SQL = """
INSERT INTO services (service_date, train_no, operator, type_code, type_name, line, series, origin, destination,
                      first_dep, last_arr, cancelled, is_bus, material, updated)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (service_date, train_no) DO UPDATE SET
    operator = excluded.operator, type_code = excluded.type_code, type_name = excluded.type_name,
    line = excluded.line, series = excluded.series, origin = excluded.origin, destination = excluded.destination,
    first_dep = excluded.first_dep, last_arr = excluded.last_arr, cancelled = excluded.cancelled,
    is_bus = excluded.is_bus, material = excluded.material, updated = excluded.updated
RETURNING id
"""

# Het archief kent alleen de naam van de treinsoort; dit is de afkorting voor op de kaart.
TYPE_CODES = {"Intercity": "IC", "Sprinter": "SPR", "Stoptrein": "ST", "Sneltrein": "S", "Intercity direct": "ICD",
              "ICE": "ICE", "Eurostar": "EST", "EuroCity": "EC", "Eurocity Direct": "ECD", "Nightjet": "NJ",
              "Nachttrein": "NT", "European Sleeper": "ES"}

_STOP_SQL = "INSERT INTO stops VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"


class Store:
    def __init__(self, path: Path | str) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path), check_same_thread=False, timeout=60)
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute("PRAGMA synchronous = NORMAL")
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        self.lock = threading.Lock()

    def close(self) -> None:
        with self.lock:
            self.conn.close()

    def save_services(self, services: list[Service]) -> int:
        if not services:
            return 0
        with self.lock, self.conn:
            cur = self.conn.cursor()
            names: dict[str, str] = {}
            for svc in services:
                origin, dest = svc.origin, svc.destination
                window = svc.planned_window()
                cur.execute(_SERVICE_SQL, (
                    svc.service_date, svc.train_no, svc.operator, svc.type_code, svc.type_name, svc.line, svc.series,
                    origin.station if origin else None, dest.station if dest else None,
                    window[0] if window else None, window[1] if window else None,
                    svc.cancelled_level, int(svc.is_bus),
                    json.dumps([asdict(u) for u in svc.material]) if svc.material else None, svc.updated,
                ))
                svc.db_id = cur.fetchone()[0]
                cur.execute("DELETE FROM stops WHERE service_id = ?", (svc.db_id,))
                cur.executemany(_STOP_SQL, [
                    (svc.db_id, seq, s.station, s.arr_planned, s.arr_actual, s.arr_delay, int(s.arr_cancelled),
                     s.dep_planned, s.dep_actual, s.dep_delay, int(s.dep_cancelled), int(s.passing),
                     s.arr_platform_planned, s.arr_platform_actual, s.dep_platform_planned, s.dep_platform_actual)
                    for seq, s in enumerate(svc.stops)
                ])
                for s in svc.stops:
                    names[s.station] = s.name
            cur.executemany(
                "INSERT INTO stations (code, name) VALUES (?, ?) ON CONFLICT (code) DO UPDATE SET name = excluded.name",
                list(names.items()),
            )
        return len(services)

    def save_ingest(self, rows: list[tuple[int, str, int]]) -> None:
        if not rows:
            return
        with self.lock, self.conn:
            self.conn.executemany(
                "INSERT INTO ingest_minutes (minute, envelope, n) VALUES (?, ?, ?) "
                "ON CONFLICT (minute, envelope) DO UPDATE SET n = n + excluded.n",
                rows,
            )

    def save_visits(self, rows: list[tuple[str, str, int]]) -> None:
        if not rows:
            return
        with self.lock, self.conn:
            self.conn.executemany(
                "INSERT INTO pageviews (day, page, n) VALUES (?, ?, ?) "
                "ON CONFLICT (day, page) DO UPDATE SET n = n + excluded.n", rows)

    def visits(self, since: str) -> list[tuple[str, str, int]]:
        with self.lock:
            return self.conn.execute("SELECT day, page, n FROM pageviews WHERE day >= ? ORDER BY day DESC, n DESC",
                                     (since,)).fetchall()

    def save_detail(self, kind: str, key: str, built: int, body: str) -> None:
        with self.lock, self.conn:
            self.conn.execute("INSERT OR REPLACE INTO detail_cache VALUES (?, ?, ?, ?)", (kind, key, built, body))

    def detail_built(self) -> dict[tuple[str, str], int]:
        """Wanneer elk vooraf berekend detail voor het laatst is gemaakt."""
        with self.lock:
            return {(kind, key): built for kind, key, built in
                    self.conn.execute("SELECT kind, key, built FROM detail_cache")}

    def load_recent(self, since: int) -> list[Service]:
        """Ritten die na `since` eindigen, om de live toestand na een herstart te herstellen."""
        return self._load("last_arr >= ? AND source = 'live'", (since,))

    def load_days(self, days: list[str]) -> list[Service]:
        """Alle ritten van de gegeven dagen, live vastgelegd of uit het archief, om een dag terug te kijken."""
        marks = ",".join("?" * len(days))
        return self._load(f"service_date IN ({marks}) AND is_bus = 0", tuple(days))

    def day_range(self, today: str) -> tuple[str, str, str] | None:
        """Eerste en laatste dag met ritten, en de laatste hele dag (die van vóór vandaag)."""
        with self.lock:
            # Drie losse vragen: zo pakt SQLite elk uiteinde direct uit de index in plaats van alle ritten te lezen.
            row = self.conn.execute(
                "SELECT (SELECT MIN(service_date) FROM services WHERE service_date <= ?), "
                "(SELECT MAX(service_date) FROM services WHERE service_date <= ?), "
                "(SELECT MAX(service_date) FROM services WHERE service_date < ?)", (today, today, today)).fetchone()
        return (row[0], row[1], row[2] or row[1]) if row and row[0] else None

    def _load(self, where: str, params: tuple) -> list[Service]:
        with self.lock:
            names = dict(self.conn.execute("SELECT code, name FROM stations"))
            rows = self.conn.execute(
                "SELECT id, service_date, train_no, operator, type_code, type_name, line, is_bus, material, updated "
                f"FROM services WHERE {where}", params,
            ).fetchall()
            services: dict[int, Service] = {}
            for sid, date, number, operator, code, name, line, bus, material, updated in rows:
                units = [MaterialUnit(**u) for u in json.loads(material)] if material else []
                services[sid] = Service(service_date=date, train_no=number, operator=operator,
                                        type_code=code or TYPE_CODES.get(name or ""),
                                        type_name=name, line=line, is_bus=bool(bus), material=units,
                                        has_journey=True, updated=updated or 0, dirty=False, db_id=sid)
            ids = list(services)
            for start in range(0, len(ids), 900):
                chunk = ids[start:start + 900]
                marks = ",".join("?" * len(chunk))
                for row in self.conn.execute(f"SELECT * FROM stops WHERE service_id IN ({marks}) ORDER BY service_id, seq",
                                             chunk):
                    (sid, _seq, station, ap, aa, ad, ac, dp, da, dd, dc, passing, app, apa, dpp, dpa) = row
                    services[sid].stops.append(Stop(
                        station=station, name=names.get(station, station),
                        arr_planned=ap, arr_actual=aa, arr_delay=ad, arr_cancelled=bool(ac),
                        dep_planned=dp, dep_actual=da, dep_delay=dd, dep_cancelled=bool(dc), passing=bool(passing),
                        arr_platform_planned=app, arr_platform_actual=apa, dep_platform_planned=dpp, dep_platform_actual=dpa,
                    ))
        return list(services.values())

    def counts(self) -> dict[str, int]:
        """Aantal ritten en stops. Tellen over 24 miljoen rijen kost seconden, dus hooguit eens per tien minuten."""
        cached = getattr(self, "_counts", None)
        if cached is not None and cached[0] > time.monotonic():
            return cached[1]
        with self.lock:
            value = {
                "services": self.conn.execute("SELECT COUNT(*) FROM services").fetchone()[0],
                "stops": self.conn.execute("SELECT COUNT(*) FROM stops").fetchone()[0],
            }
        self._counts = (time.monotonic() + 600, value)
        return value
