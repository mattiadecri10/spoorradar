"""Inlezen van het archief van Rijden de Treinen, op een klein nagemaakt bestand in het echte formaat."""

from __future__ import annotations

import gzip
import sqlite3

import pytest

from spoorradar.backfill.rdt import backfill, year_summary

HEADER = ("Service:RDT-ID,Service:Date,Service:Type,Service:Company,Service:Train number,Service:Completely cancelled,"
          "Service:Partly cancelled,Service:Maximum delay,Stop:RDT-ID,Stop:Station code,Stop:Station name,"
          "Stop:Arrival time,Stop:Arrival delay,Stop:Arrival cancelled,Stop:Departure time,Stop:Departure delay,"
          "Stop:Departure cancelled,Stop:Platform change,Stop:Planned platform,Stop:Actual platform")


def row(sid, number, station, arr, arr_delay="", arr_cancelled="", dep="", kind="Intercity", company="NS", full="false"):
    arr_time = f"2026-10-01T{arr}:00+02:00" if arr else ""
    dep_time = f"2026-10-01T{dep}:00+02:00" if dep else ""
    return (f"{sid},2026-10-01,{kind},{company},{number},{full},false,0,1,{station},{station},{arr_time},{arr_delay},"
            f"{arr_cancelled},{dep_time},{'0' if dep else ''},{'false' if dep else ''},false,1,1")


ROWS = [
    row(1, 2835, "RTD", "", dep="10:00"),
    row(1, 2835, "GD", "10:20", "2", "false", dep="10:21"),      # op tijd (< 3)
    row(1, 2835, "UT", "10:40", "4", "false"),                   # < 5 maar niet < 3
    row(2, 5512, "UT", "", dep="11:00", kind="Sprinter"),
    row(2, 5512, "AMF", "11:15", "12", "false", kind="Sprinter"),  # zwaar
    row(3, 900, "ASD", "", dep="12:00", full="true"),
    row(3, 900, "UT", "12:30", "", "true", full="true"),         # uitval
    row(4, 30900, "AH", "", dep="13:00", kind="Stopbus ipv trein", company="Arriva"),
    row(4, 30900, "DTC", "13:30", "0", "false", kind="Stopbus ipv trein", company="Arriva"),  # bus: telt niet
    row(5, 20236, "ES", "", dep="23:00", company="DB"),
    row(5, 20236, "MUNST", "23:50", "1440", "false", company="DB"),  # uitschieter: telt niet
]


@pytest.fixture()
def loaded(tmp_path):
    rdt = tmp_path / "rdt"
    rdt.mkdir()
    with gzip.open(rdt / "services-2026-10.csv.gz", "wt", encoding="utf-8") as fh:
        fh.write("\n".join([HEADER, *ROWS]) + "\n")
    db = tmp_path / "t.sqlite"
    results = backfill(db, rdt, detail_since="2026-01-01")
    return db, rdt, results


def cell(db, dim, key):
    conn = sqlite3.connect(db)
    out = conn.execute("SELECT n_planned, n_cancelled, n_ontime3, n_ontime5, n_late10, sum_delay_min FROM agg_day "
                       "WHERE service_date = '2026-10-01' AND dim = ? AND key = ?", (dim, key)).fetchone()
    conn.close()
    return out


def test_totals_follow_the_definitions(loaded):
    db, _, results = loaded
    assert results[0]["rows"] == len(ROWS) and results[0]["skipped"] == 2  # de bus en de uitschieter
    assert cell(db, "all", "") == (4, 1, 1, 2, 1, 18)


def test_dimensions(loaded):
    db, _, _ = loaded
    assert cell(db, "station", "UT") == (2, 1, 0, 1, 0, 4)
    assert cell(db, "operator", "NS") == (4, 1, 1, 2, 1, 18)
    assert cell(db, "type", "Sprinter") == (1, 0, 0, 0, 1, 12)
    assert cell(db, "series", "2800") == (2, 0, 1, 2, 0, 6)
    assert cell(db, "hour", "10") == (2, 0, 1, 2, 0, 6)
    assert cell(db, "operator", "Arriva") is None and cell(db, "operator", "DB") is None


def test_detail_and_idempotence(loaded):
    db, rdt, _ = loaded
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT COUNT(*) FROM services WHERE source = 'rdt'").fetchone()[0] == 4  # zonder de bus
    stop = conn.execute("SELECT arr_delay, arr_actual - arr_planned FROM stops s JOIN services v ON v.id = s.service_id "
                        "WHERE v.train_no = 2835 AND s.station = 'UT'").fetchone()
    assert stop == (240, 240)
    conn.close()
    assert backfill(db, rdt, detail_since="2026-01-01") == []  # al ingelezen
    backfill(db, rdt, detail_since="2026-01-01", force=True)
    assert cell(db, "all", "") == (4, 1, 1, 2, 1, 18)
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT COUNT(*) FROM services").fetchone()[0] == 4
    conn.close()


def test_year_summary(loaded):
    db, _, _ = loaded
    assert year_summary(db) == [("2026", 4, 33.3, 66.7, 25.0, 1)]
