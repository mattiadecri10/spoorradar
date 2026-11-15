"""Parsers en live toestand, getest op echte berichten uit de feed (tests/fixtures/messages.jsonl.gz)."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from spoorradar import config
from spoorradar.geometry.tracks import Station, Tracks
from spoorradar.ingest import infoplus as ip
from spoorradar.ingest.kv6 import parse_kv6, rd_to_wgs84
from spoorradar.ingest.runner import Clock, Ingest
from spoorradar.models import delay_class
from spoorradar.state.live import LiveState
from spoorradar.state.positions import PathFinder, point_along, schedule_position
from spoorradar.state.service import Service, Stop
from spoorradar.store.db import Store

FIXTURES = Path(__file__).parent / "fixtures" / "messages.jsonl.gz"


@pytest.fixture(scope="module")
def msg() -> dict[str, dict]:
    with gzip.open(FIXTURES, "rt") as fh:
        return {rec["name"]: rec for rec in map(json.loads, fh)}


def xml(msg, name: str) -> bytes:
    return msg[name]["xml"].encode()


def test_duration_and_time():
    assert ip.duration_s("PT1M26S") == 86
    assert ip.duration_s("PT0S") == 0
    assert ip.duration_s("PT2H3M") == 7380
    assert ip.duration_s("-PT30S") == -30
    assert ip.duration_s("onzin") is None
    assert ip.epoch("2026-11-15T09:11:00.000Z") == ip.epoch("2026-11-15T10:11:00+01:00")


def test_delay_classes():
    assert [delay_class(s) for s in (None, 0, 179, 180, 299, 300, 599, 600, 3600)] == [0, 0, 0, 1, 1, 2, 2, 3, 3]


def test_departure_and_arrival_of_same_train(msg):
    dep = ip.parse_departure(xml(msg, "dvs_departed_late"))
    arr = ip.parse_arrival(xml(msg, "das_late"))
    assert (dep.train_no, dep.station.code, dep.operator, dep.status) == (31323, "EDC", "RRReis K", 5)
    assert dep.delay == 82 and dep.planned == 1794737460 and dep.platform_actual == "1"
    assert (arr.train_no, arr.station.code, arr.delay) == (31323, "EDC", 82)
    assert arr.actual - arr.planned == 82


def test_cancelled_departure_and_bus(msg):
    cancelled = ip.parse_departure(xml(msg, "dvs_cancelled"))
    assert 32 in cancelled.changes and cancelled.train_no == 4834
    bus = ip.parse_departure(xml(msg, "dvs_bus"))
    assert ip.is_bus(bus.type_name)


def test_journey_with_dropped_stop(msg):
    journey = ip.parse_journey(xml(msg, "rit_dropped"))
    assert (journey.train_no, journey.operator, journey.type_code) == (4330, "NS", "SPR")
    dropped = [s.station.code for s in journey.stops if s.stops_planned and not s.stops_actual]
    assert "LLS" in dropped
    passing = [s for s in journey.stops if not s.stops_planned and not s.stops_actual]
    assert all(s.arr_planned is None for s in passing)


def test_journey_delays_in_seconds(msg):
    journey = ip.parse_journey(xml(msg, "rit_delayed"))
    calls = {s.station.code: s for s in journey.stops if s.stops_planned}
    assert calls["TB"].arr_delay == 243 and calls["EHV"].dep_delay == 300


def test_through_train_keeps_own_part(msg):
    journey = ip.parse_journey(xml(msg, "rit_two_parts"))
    assert journey.parts == 2
    root = ip.parse_xml(xml(msg, "rit_two_parts"))
    own = next(p for p in root.iter("LogischeRitDeel") if p.findtext("LogischeRitDeelNummer") == str(journey.train_no))
    assert len(journey.stops) == len(own.findall("LogischeRitDeelStation"))


def test_positions_and_kv6(msg):
    fixes = ip.parse_positions(xml(msg, "positions"))
    assert len(fixes) > 100
    assert all(50 < f.lat < 54 and 3 < f.lon < 8 and f.source == "ns" for f in fixes)
    assert len({f.train_no for f in fixes}) == len(fixes)
    kv6 = parse_kv6(xml(msg, "kv6_arr"))
    assert kv6 and all(50 < f.lat < 54 and f.source == "kv6" for f in kv6)
    assert parse_kv6(xml(msg, "kv6_arr"), wanted=set()) == []


def test_rd_conversion():
    lat, lon = rd_to_wgs84(155000, 463000)  # Onze Lieve Vrouwetoren, Amersfoort
    assert abs(lat - 52.1552) < 0.0005 and abs(lon - 5.3872) < 0.0005


def test_disruptions(msg):
    assert ip.parse_disruption(xml(msg, "stb")).kind == "station"
    assert ip.parse_disruption(xml(msg, "trb")).kind == "series"
    station = ip.parse_disruption(xml(msg, "stb"))
    # De wisselstoring ligt tussen Zuidhorn en Grijpskerk; het hele traject Groningen - Leeuwarden is geraakt.
    assert station.core == ["ZH", "GK"] and station.section[1] == "GN" and station.section[-1] == "LW"
    assert station.raw["stationCode"] == "MTH" and "MTH" not in station.section   # alleen het bord waar het op staat


def _tracks() -> Tracks:
    tracks = Tracks.empty()
    tracks.stations.update({
        "A": Station("A", "Alfa", 52.0, 5.0), "B": Station("B", "Bravo", 52.0, 5.2), "C": Station("C", "Charlie", 52.0, 5.4),
    })
    return tracks


def _service() -> Service:
    return Service("2026-11-15", 1234, operator="Arriva", type_code="ST", stops=[
        Stop("A", "Alfa", dep_planned=1000, dep_actual=1000, dep_delay=0),
        Stop("B", "Bravo", arr_planned=1600, arr_actual=1900, arr_delay=300, dep_planned=1660, dep_actual=1960, dep_delay=300),
        Stop("C", "Charlie", arr_planned=2400, arr_actual=2700, arr_delay=300),
    ])


def test_schedule_position_between_and_at_stops():
    paths = PathFinder(_tracks())
    svc = _service()
    assert schedule_position(svc, 500, paths) is None  # nog niet vertrokken
    halfway = schedule_position(svc, 1450, paths)
    assert halfway.phase == "onderweg" and abs(halfway.lon - 5.1) < 0.01 and halfway.delay == 300
    assert 80 < halfway.bearing < 100
    waiting = schedule_position(svc, 1930, paths)
    assert waiting.phase == "station" and waiting.prev.station == "B"
    assert schedule_position(svc, 2700 + 600, paths) is None  # allang aangekomen


def test_cancelled_stop_is_skipped_for_position():
    paths = PathFinder(_tracks())
    svc = _service()
    svc.stops[1].arr_cancelled = svc.stops[1].dep_cancelled = True
    loc = schedule_position(svc, 1850, paths)
    assert loc.phase == "onderweg" and loc.next.station == "C"
    assert svc.cancelled_level == 1


def test_point_along():
    line = [(5.0, 52.0), (5.1, 52.0), (5.1, 52.1)]
    cum = [0.0, 6850.0, 6850.0 + 11120.0]
    lat, lon, _ = point_along(line, cum, 0.0)
    assert (lat, lon) == (52.0, 5.0)
    lat, lon, bearing = point_along(line, cum, 1.0)
    assert (round(lat, 3), round(lon, 3)) == (52.1, 5.1) and bearing < 5


def test_state_snapshot_and_store_roundtrip(msg, tmp_path):
    clock = Clock()
    state = LiveState(_tracks(), clock.now)
    ingest = Ingest(state, clock)
    for name in ("rit_dropped", "rit_delayed", "rit_arriva", "dvs_departed_late", "das_late", "positions", "stb"):
        clock.sync_to(msg[name]["t"])
        ingest.handle(msg[name]["env"], xml(msg, name), msg[name]["t"])
    assert ingest.stats.errors == 0
    svc = state.find(4330)
    assert svc is not None and svc.cancelled_level == 1 and svc.operator == "NS"
    assert state.find(31323).stop_at("EDC").dep_delay == 82
    snapshot = state.snapshot()
    assert snapshot["cols"][0] == "nr" and isinstance(snapshot["trains"], list)

    store = Store(tmp_path / "t.sqlite")
    dirty = state.take_dirty()
    assert store.save_services(dirty) == len(dirty) > 0
    assert state.take_dirty() == []
    again = {s.key: s for s in store.load_recent(0)}
    restored = again[svc.key]
    assert [s.station for s in restored.stops] == [s.station for s in svc.stops]
    assert restored.cancelled_level == 1
    store.save_services(dirty)  # nogmaals opslaan mag geen dubbele regels geven
    assert store.counts()["services"] == len(dirty)
    store.close()


def test_newer_board_message_survives_older_journey(msg):
    clock = Clock()
    state = LiveState(_tracks(), clock.now)
    journey = ip.parse_journey(xml(msg, "rit_delayed"))
    state.apply_journey(journey)
    stop = state.find(journey.train_no).stop_at("TB")
    stop.arr_delay, stop.ts_arr = 999, journey.ts + 60
    state.apply_journey(journey)
    assert state.find(journey.train_no).stop_at("TB").arr_delay == 999


def test_envelopes_are_distinct():
    assert len(set(config.INFOPLUS_TOPICS)) == len(config.INFOPLUS_TOPICS)


def test_inflate_has_an_upper_bound():
    import gzip

    from spoorradar.ingest import zmq_client

    assert zmq_client._inflate(gzip.compress(b"<a/>")) == b"<a/>"
    assert zmq_client._inflate(b"<a/>") == b"<a/>"
    bomb = gzip.compress(b"0" * (zmq_client.MAX_MESSAGE_BYTES + 1))
    with pytest.raises(ValueError):
        zmq_client._inflate(bomb)


def test_replacement_trains_map_to_their_base_train():
    from spoorradar.models import base_train, series_of

    assert base_train(2835) == 2835 and series_of(2835) == 2800
    assert base_train(301765) == 1765 and series_of(301765) == 1700     # vervangt trein 1765
    assert base_train(703014) == 3014 and base_train(318942) == 18942
    assert base_train(690536) == 536 and base_train(920001) == 920001   # onbekende reeks blijft zoals hij is
