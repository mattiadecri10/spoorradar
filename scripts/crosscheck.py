"""Vergelijkt de vertraging van rijdende treinen met een onafhankelijke bron (OVapi GTFS-realtime).

Gebruik, terwijl de server draait:  uv run python scripts/crosscheck.py
Per trein vergelijken we de aankomstvertraging op de eerstvolgende stop.
"""

from __future__ import annotations

import json
import random
import sys
import urllib.request

from google.transit import gtfs_realtime_pb2

FEED = "https://gtfs.ovapi.nl/nl/trainUpdates.pb"
BASE = "http://127.0.0.1:8010"
SAMPLE = 20


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "spoorradar/0.1 (lokale controle)"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def main() -> int:
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(fetch(FEED))
    # trip_id heeft de vorm "datum:soort:treinnummer"; het treinnummer is het laatste deel.
    reference: dict[int, dict[int, int]] = {}
    for entity in feed.entity:
        update = entity.trip_update
        number = update.trip.trip_id.rsplit(":", 1)[-1]
        if not number.isdigit():
            continue
        delays = {u.arrival.time: u.arrival.delay for u in update.stop_time_update if u.HasField("arrival") and u.arrival.time}
        if delays:
            reference[int(number)] = delays

    snapshot = json.loads(fetch(f"{BASE}/api/v1/trains"))
    running = [row[0] for row in snapshot["trains"] if row[0] in reference]
    random.seed(1)
    rows = []
    for number in random.sample(running, min(SAMPLE, len(running))):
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
