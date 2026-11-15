"""Vergelijkt de vertraging van rijdende treinen met een onafhankelijke bron (OVapi GTFS-realtime).

Gebruik, terwijl de server draait:  uv run python scripts/crosscheck.py
Per trein vergelijken we de aankomstvertraging op de eerstvolgende stop.
"""

from __future__ import annotations

import csv
import io
import json
import random
import sys
import urllib.request
import zipfile
from pathlib import Path

from google.transit import gtfs_realtime_pb2

FEED = "https://gtfs.ovapi.nl/nl/trainUpdates.pb"
BASE = "http://127.0.0.1:8010"
SAMPLE = 20
GTFS = Path(__file__).resolve().parents[1] / "data" / "gtfs" / "gtfs-nl.zip"


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "spoorradar/0.1 (lokale controle)"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def train_numbers() -> dict[str, str]:
    """trip_id -> treinnummer, uit trips.txt van de gedownloade dienstregeling (alleen treinen)."""
    found: dict[str, str] = {}
    with zipfile.ZipFile(GTFS) as archive, archive.open("trips.txt") as raw:
        for row in csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8")):
            if row["realtime_trip_id"].startswith("IFF:") and row["trip_short_name"].isdigit():
                found[row["trip_id"]] = row["trip_short_name"]
    return found


def main() -> int:
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(fetch(FEED))
    # De controlebron noemt een rit bij het trip_id uit de dienstregeling; daar hoort het treinnummer bij.
    numbers = train_numbers()
    reference: dict[int, dict[int, int]] = {}
    for entity in feed.entity:
        update = entity.trip_update
        trip_id = update.trip.trip_id
        number = numbers.get(trip_id) or trip_id.rsplit(":", 1)[-1]
        if not number.isdigit():
            continue
        delays = {u.arrival.time: u.arrival.delay for u in update.stop_time_update if u.HasField("arrival") and u.arrival.time}
        if delays:
            reference[int(number)] = delays

    snapshot = json.loads(fetch(f"{BASE}/api/v1/trains"))
    running = [row[0] for row in snapshot["trains"] if row[0] in reference]
    random.seed(1)
    rows = []
    # Niet elke trein heeft in beide bronnen een aankomsttijd voor dezelfde stop: ga door tot er genoeg zijn.
    random.shuffle(running)
    for number in running:
        if len(rows) >= SAMPLE:
            break
        detail = json.loads(fetch(f"{BASE}/api/v1/trains/{number}"))
        stop = detail.get("next")
        if not stop or stop.get("arr_actual") is None or stop.get("arr_delay") is None:
            continue
        # De controlebron geeft de verwachte aankomsttijd; zoek de stop met dezelfde tijd (binnen 90 s).
        nearest = min(reference[number], key=lambda t: abs(t - stop["arr_actual"]))
        if abs(nearest - stop["arr_actual"]) > 90:
            continue
        rows.append((number, stop["name"], stop["arr_delay"], reference[number][nearest]))

    worst = 0
    for number, name, ours, theirs in rows:
        diff = abs(ours - theirs)
        worst = max(worst, diff)
        print(f"{number:>7}  {name:<28} wij {ours:>5} s   controle {theirs:>5} s   verschil {diff:>4} s")
    print(f"\n{len(rows)} treinen vergeleken (van {len(running)} die in beide bronnen rijden); grootste verschil {worst} s")
    return 0 if rows and worst <= 60 else 1


if __name__ == "__main__":
    sys.exit(main())
