"""Tests voor de geometrie, op een kleine zelfgemaakte GTFS-zip (geen netwerk)."""

from __future__ import annotations

import itertools
import json
import zipfile
from pathlib import Path

import pytest

from spoorradar.geometry import build as build_mod
from spoorradar.geometry.tracks import Station, Tracks, distance_m

# Lijn A -> B -> C naar het oosten, dan C -> D naar het noorden. E heeft geen treinen.
A, B, C, D, E = (5.0, 52.0), (5.1, 52.0), (5.2, 52.0), (5.2, 52.1), (5.5, 52.3)
SHAPE_OUT = [A, (5.05, 52.0), B, (5.15, 52.0), C, (5.2, 52.05), D]
SHAPE_BACK = SHAPE_OUT[::-1]


def _cum(points):
    out = [0.0]
    for p, q in itertools.pairwise(points):
        out.append(out[-1] + distance_m(p, q))
    return out


def _csv(header: str, rows: list[tuple]) -> str:
    return header + "\n" + "\n".join(",".join(str(v) for v in row) for row in rows) + "\n"


def make_gtfs(path: Path, *, with_dist: bool = True) -> None:
    stops = []
    for i, (code, name, (lon, lat)) in enumerate(
        [("a", "Astad", A), ("b", "Bdorp", B), ("c", "Cveen", C), ("d", "Dburg", D), ("e", "Eind", E)]
    ):
        stops.append((f"stoparea:{i}", code, name, lat, lon, 1, "", ""))
        stops.append((f"p{code}1", "", name, lat, lon, 0, f"stoparea:{i}", f"IFF:{code}"))
        stops.append((f"p{code}2", "", name, lat, lon, 0, f"stoparea:{i}", f"IFF:{code}"))
        stops.append((f"bus{code}", "", f"[{name}] bushalte", lat + 0.001, lon, 0, f"stoparea:{i}", f"IFF:{code}"))
    stops.append(("halte9", "", "Bushalte", 52.5, 5.9, 0, "", ""))

    out, back = _cum(SHAPE_OUT), _cum(SHAPE_BACK)
    shapes = [("S1", i, p[1], p[0], round(d)) for i, (p, d) in enumerate(zip(SHAPE_OUT, out))]
    shapes += [("S2", i, p[1], p[0], round(d)) for i, (p, d) in enumerate(zip(SHAPE_BACK, back))]
    shapes += [("BUS", 0, 52.5, 5.9, 0), ("BUS", 1, 52.6, 5.9, 11000)]

    def calls(trip, stop_ids, dists):
        return [
            (trip, n * 2 + 1, s, f"10:{n * 10:02d}:00", f"10:{n * 10 + 1:02d}:00", round(d) if with_dist else "")
            for n, (s, d) in enumerate(zip(stop_ids, dists))
        ]

    stop_times = calls("stop1", ["pa1", "pb1", "pc1", "pd1"], [out[0], out[2], out[4], out[6]])
    stop_times += calls("stop2", ["pa2", "pb2", "pc2", "pd2"], [out[0], out[2], out[4], out[6]])
    stop_times += calls("ic1", ["pa1", "pc1", "pd1"], [out[0], out[4], out[6]])  # slaat B over
    stop_times += calls("terug1", ["pd1", "pc1", "pb1", "pa1"], [back[0], back[2], back[4], back[6]])
    stop_times += calls("bus1", ["halte9", "busa"], [0, 11000])

    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("feed_info.txt", _csv("feed_publisher_name,feed_start_date,feed_end_date,feed_version", [("Test", 20260101, 20260131, 7)]))
        zf.writestr("routes.txt", _csv("route_id,agency_id,route_type", [("R", "NS", 2), ("BUSR", "X", 3)]))
        zf.writestr(
            "trips.txt",
            _csv(
                "route_id,service_id,trip_id,shape_id",
                [("R", 1, "stop1", "S1"), ("R", 1, "stop2", "S1"), ("R", 1, "ic1", "S1"), ("R", 1, "terug1", "S2"), ("BUSR", 1, "bus1", "BUS")],
            ),
        )
        zf.writestr("calendar_dates.txt", _csv("service_id,date,exception_type", [(1, 20260101, 1), (1, 20260102, 1)]))
        zf.writestr("stops.txt", _csv("stop_id,stop_code,stop_name,stop_lat,stop_lon,location_type,parent_station,zone_id", stops))
        zf.writestr("stop_times.txt", _csv("trip_id,stop_sequence,stop_id,arrival_time,departure_time,shape_dist_traveled", stop_times))
        zf.writestr("shapes.txt", _csv("shape_id,shape_pt_sequence,shape_pt_lat,shape_pt_lon,shape_dist_traveled", shapes))


@pytest.fixture
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("test mag het netwerk niet op")

    monkeypatch.setattr(build_mod.urllib.request, "urlopen", refuse)


@pytest.fixture
def built(tmp_path, no_network):
    (tmp_path / "gtfs").mkdir()
    make_gtfs(tmp_path / "gtfs" / "gtfs-nl.zip")
    meta = build_mod.build(tmp_path)
    return tmp_path / "geometry", meta


def test_pairs_include_skipping_train(built):
    geometry_dir, meta = built
    segments = json.loads((geometry_dir / "segments.json").read_text())
    assert set(segments) == {"A|B", "B|C", "C|D", "A|C", "D|C", "C|B", "B|A"}
    assert meta["counts"]["segments"] == 7
    assert meta["counts"]["rail_trips"] == 4
    assert meta["counts"]["patterns"] == 3
    assert meta["feed"]["feed_version"] == "7"
    assert "ODbL" in meta["license"]


def test_stations_one_per_code(built):
    geometry_dir, _ = built
    stations = json.loads((geometry_dir / "stations.json").read_text())
    assert set(stations) == {"A", "B", "C", "D", "E"}
    assert stations["B"] == {"name": "Bdorp", "lat": 52.0, "lon": 5.1}


def test_slicing_by_distance(built):
    tracks = Tracks.load(built[0])
    assert tracks.segment("B", "C") == [B, C]  # rechte lijn, tussenpunt weg vereenvoudigd
    assert tracks.segment("C", "D") == [C, D]
    assert tracks.segment("A", "C") == [A, C]
    assert tracks.segment("A", "D") is None


def test_both_directions(built):
    tracks = Tracks.load(built[0])
    assert tracks.segment("C", "B") == [C, B]
    assert tracks.segment("D", "C") == tracks.segment("C", "D")[::-1]


def test_projection_without_distances(tmp_path, no_network):
    make_gtfs(tmp_path / "g.zip", with_dist=False)
    meta = build_mod.build_from_zip(tmp_path / "g.zip", tmp_path / "out")
    assert meta["counts"]["patterns_projected"] == 3
    tracks = Tracks.load(tmp_path / "out")
    assert tracks.segment("B", "C") == [B, C]
    assert tracks.segment("D", "C") == [D, C]
    assert tracks.segment("A", "C") == [A, C]


def test_locate_start_middle_end(built):
    tracks = Tracks.load(built[0])
    assert tracks.locate("A", "B", 0)[:2] == pytest.approx((52.0, 5.0))
    assert tracks.locate("A", "B", 1)[:2] == pytest.approx((52.0, 5.1))
    assert tracks.locate("A", "B", 0.5)[:2] == pytest.approx((52.0, 5.05))
    assert tracks.locate("A", "B", -3) == tracks.locate("A", "B", 0)
    assert tracks.locate("A", "B", 7) == tracks.locate("A", "B", 1)


def test_bearing(built):
    tracks = Tracks.load(built[0])
    assert tracks.locate("A", "B", 0.5)[2] == pytest.approx(90, abs=0.5)
    assert tracks.locate("B", "A", 0.5)[2] == pytest.approx(270, abs=0.5)
    assert tracks.locate("C", "D", 0.5)[2] == pytest.approx(0, abs=0.5)
    assert tracks.locate("D", "C", 1)[2] == pytest.approx(180, abs=0.5)


def test_locate_follows_the_bend():
    tracks = Tracks({c: Station(c, c, p[1], p[0]) for c, p in {"A": A, "D": D}.items()}, {("A", "D"): [A, C, D]})
    lat, lon, bearing = tracks.locate("A", "D", 0.9)
    assert lon == pytest.approx(5.2) and 52.0 < lat < 52.1
    assert bearing == pytest.approx(0, abs=0.5)


def test_straight_line_fallback(built):
    tracks = Tracks.load(built[0])
    lat, lon, bearing = tracks.locate("A", "E", 0.5)
    assert (lat, lon) == pytest.approx((52.15, 5.25))
    assert 0 < bearing < 90
    assert tracks.route(["A", "B", "E"]) == [A, B, E]


def test_route(built):
    tracks = Tracks.load(built[0])
    assert tracks.route(["A", "B", "C", "D"]) == [A, B, C, D]
    assert tracks.route(["A", "XX", "C", "D"]) == [A, C, D]
    assert tracks.route(["A"]) == []


def test_unknown_station(built):
    tracks = Tracks.load(built[0])
    with pytest.raises(KeyError):
        tracks.locate("A", "XX", 0.5)
    assert tracks.segment("A", "XX") is None


def test_empty_and_missing(tmp_path):
    empty = Tracks.empty()
    assert empty.stations == {} and empty.segment("A", "B") is None and empty.route(["A", "B"]) == []
    with pytest.raises(FileNotFoundError):
        Tracks.load(tmp_path / "bestaat-niet")


def test_download_skips_recent_file(tmp_path, no_network):
    dest = tmp_path / "gtfs-nl.zip"
    make_gtfs(dest)
    assert build_mod.download(dest) is False


def test_download_fetches_and_identifies_itself(tmp_path, monkeypatch):
    source = tmp_path / "bron.zip"
    make_gtfs(source)
    seen = {}
    real = build_mod.urllib.request.urlopen

    def fake(req, timeout=None):
        seen["ua"] = req.get_header("User-agent")
        return real(source.as_uri())

    monkeypatch.setattr(build_mod.urllib.request, "urlopen", fake)
    dest = tmp_path / "gtfs" / "gtfs-nl.zip"
    assert build_mod.download(dest, force=True) is True
    assert seen["ua"] == build_mod.USER_AGENT
    assert dest.read_bytes() == source.read_bytes()
