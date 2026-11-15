"""Bouwt stations en spoortracés uit de GTFS-feed van OVapi.

Stationscode: perronrijen in stops.txt hebben zone_id "IFF:<code>"; de bijbehorende stoparea-rij
(parent_station) heeft dezelfde code in stop_code. In hoofdletters is dat de code van InfoPlus.

Uitvoer in data/geometry: stations.json, segments.json en meta.json.
"""

from __future__ import annotations

import bisect
import csv
import io
import itertools
import json
import logging
import math
import shutil
import time
import urllib.request
import zipfile
from collections import defaultdict
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

from .tracks import Point, distance_m

log = logging.getLogger(__name__)

GTFS_URL = "https://gtfs.ovapi.nl/nl/gtfs-nl.zip"
USER_AGENT = "spoorradar/0.1 (lokale ontwikkeling)"
MAX_AGE_S = 7 * 86400
ZONE_PREFIX = "IFF:"
SIMPLIFY_M = 5.0
# Een tracé telt alleen als het bij beide stations begint en eindigt.
ENDPOINT_TOLERANCE_M = 1000.0
# Sneller dan dit (met een minuut speling) kan geen trein: dan klopt een stationslocatie niet.
MAX_SPEED_MS = 100.0
LICENSE_NOTE = (
    "Stations en dienstregeling: CC0-1.0 (OVapi). Spoorgeometrie: ODbL-1.0, © OpenStreetMap-bijdragers."
)

Shape = tuple[list[Point], list[float], bool]  # punten, afstand per punt, afstand komt uit de feed


def download(dest: Path, *, force: bool = False, url: str = GTFS_URL, user_agent: str = USER_AGENT) -> bool:
    """Haalt de GTFS-zip op; geeft False als het bestaande bestand jonger is dan 7 dagen."""
    if not force and dest.exists() and time.time() - dest.stat().st_mtime < MAX_AGE_S:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp, open(tmp, "wb") as fh:
            shutil.copyfileobj(resp, fh, 1 << 20)
            expected = resp.headers.get("Content-Length")
            # http.client meldt een afgebroken download niet zelf.
            if expected is not None and fh.tell() != int(expected):
                raise OSError(f"download afgebroken: {fh.tell()} van {expected} bytes")
        if not zipfile.is_zipfile(tmp):
            raise OSError(f"{url} leverde geen geldig zipbestand")
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)
    return True


def build(data_dir: Path, force_download: bool = False) -> dict:
    """Downloadt de feed zo nodig, bouwt de geometrie en geeft de meta terug."""
    gtfs_zip = data_dir / "gtfs" / "gtfs-nl.zip"
    if download(gtfs_zip, force=force_download):
        log.info("GTFS gedownload naar %s", gtfs_zip)
    return build_from_zip(gtfs_zip, data_dir / "geometry")


def build_from_zip(gtfs_zip: Path, out_dir: Path) -> dict:
    started = time.time()
    with zipfile.ZipFile(gtfs_zip) as zf:
        names = set(zf.namelist())
        rail_routes = {r["route_id"] for r in _dicts(zf, "routes.txt") if r["route_type"] == "2"}
        trips = {  # trip_id -> (shape_id, service_id)
            r["trip_id"]: (r.get("shape_id", ""), r["service_id"])
            for r in _dicts(zf, "trips.txt")
            if r["route_id"] in rail_routes
        }
        days = _service_days(zf, names)
        stops = {r["stop_id"]: r for r in _dicts(zf, "stops.txt") if r.get("zone_id", "").startswith(ZONE_PREFIX) or r.get("location_type") == "1"}
        calls = _read_stop_times(zf, trips)
        shapes = _read_shapes(zf, {shape_id for shape_id, _ in trips.values() if shape_id}) if "shapes.txt" in names else {}
        feed = next(_dicts(zf, "feed_info.txt"), {}) if "feed_info.txt" in names else {}

    def code_of(stop_id: str) -> str | None:
        row = stops.get(stop_id)
        return row["zone_id"][len(ZONE_PREFIX):].upper() if row and row.get("zone_id", "").startswith(ZONE_PREFIX) else None

    # Patronen: per (shape, reeks stationscodes) één keer verwerken, gewogen naar rijdagen.
    patterns: dict[tuple[str, tuple[str | None, ...]], list] = {}
    for trip_id, rows in calls.items():
        shape_id, service_id = trips[trip_id]
        rows.sort()
        seq = []
        for _, stop_id, dist, arr, dep in rows:
            code = code_of(stop_id)
            if seq and code is not None and seq[-1][0] == code:
                continue  # twee perrons van hetzelfde station achter elkaar
            seq.append((code, stop_id, dist, arr, dep))
        key = (shape_id, tuple(s[0] for s in seq))
        entry = patterns.setdefault(key, [seq, 0])
        entry[1] += days.get(service_id, 1) if days is not None else 1

    # Plek van elke stop op zijn shape, en per station waar treinen op het spoor stoppen.
    on_track: dict[str, list[tuple[Point, int]]] = defaultdict(list)
    used: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    candidates: dict[tuple[str, str], dict[tuple[str, float, float], int]] = defaultdict(lambda: defaultdict(int))
    runtime: dict[tuple[str, str], float] = {}
    projected = 0
    for (shape_id, _), (seq, weight) in patterns.items():
        shape = shapes.get(shape_id)
        positions: list[float | None] = [None] * len(seq)
        if shape is not None:
            dists = [s[2] for s in seq]
            if shape[2] and all(d is not None for d in dists) and all(a <= b for a, b in itertools.pairwise(dists)):
                positions = dists
            else:
                projected += 1
                positions = _project(shape, [_stop_point(stops.get(s[1])) for s in seq])
        for (code, stop_id, _, _, _), pos in zip(seq, positions):
            if code is None:
                continue
            used[code][stop_id] += weight
            if pos is not None:
                on_track[code].append((_at(shape, pos), weight))
        for i in range(len(seq) - 1):
            a, b = seq[i][0], seq[i + 1][0]
            if a is None or b is None:
                continue
            pair = (a, b)
            if seq[i][4] is not None and seq[i + 1][3] is not None:
                runtime[pair] = max(runtime.get(pair, 0.0), seq[i + 1][3] - seq[i][4])
            pa, pb = positions[i], positions[i + 1]
            if pa is not None and pb is not None and pb > pa:
                candidates[pair][shape_id, pa, pb] += weight
            else:
                candidates.setdefault(pair, defaultdict(int))  # het paar bestaat, ook zonder bruikbaar tracé

    stations, no_coords = _stations(stops, used, on_track)
    implausible = _implausible_stations(stations, runtime)
    for code in implausible:
        del stations[code]

    segments: dict[str, list[list[float]]] = {}
    missing: list[str] = []
    for (a, b), options in sorted(candidates.items()):
        if a not in stations or b not in stations:
            missing.append(f"{a}|{b}")
            continue
        loc_a, loc_b = stations[a], stations[b]
        # Meeste rijdagen eerst; bij gelijke stand het kortste tracé.
        for (shape_id, pa, pb), _ in sorted(options.items(), key=lambda kv: (-kv[1], kv[0][2] - kv[0][1], kv[0])):
            line = _slice(shapes[shape_id], pa, pb)
            if distance_m(line[0], loc_a) <= ENDPOINT_TOLERANCE_M and distance_m(line[-1], loc_b) <= ENDPOINT_TOLERANCE_M:
                line = _simplify(_rounded(line), SIMPLIFY_M)
                if len(line) >= 2:
                    segments[f"{a}|{b}"] = [list(p) for p in line]
                    break
        else:
            missing.append(f"{a}|{b}")

    station_names = {code: _name(stops, code, used.get(code)) for code in stations}
    out_stations = {
        code: {"name": station_names[code], "lat": round(p[1], 5), "lon": round(p[0], 5)} for code, p in sorted(stations.items())
    }
    meta = {
        "feed": {k: feed.get(k, "") for k in ("feed_publisher_name", "feed_version", "feed_start_date", "feed_end_date")},
        "source": GTFS_URL,
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "build_seconds": round(time.time() - started, 1),
        "license": LICENSE_NOTE,
        "counts": {
            "rail_routes": len(rail_routes),
            "rail_trips": len(trips),
            "rail_shapes": len(shapes),
            "patterns": len(patterns),
            "patterns_projected": projected,
            "stations": len(out_stations),
            "stations_served": sum(1 for c in out_stations if c in used),
            "segments": len(segments),
            "segment_points": sum(len(v) for v in segments.values()),
            "pairs_without_geometry": len(missing),
        },
        "stations_without_coordinates": sorted(no_coords),
        "stations_implausible": sorted(implausible),
        "pairs_without_geometry": missing,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    _write_json(out_dir / "stations.json", out_stations)
    _write_json(out_dir / "segments.json", segments)
    _write_json(out_dir / "meta.json", meta, indent=1)
    return meta


# --- lezen ---------------------------------------------------------------------------------


def _reader(zf: zipfile.ZipFile, name: str) -> tuple[dict[str, int], Iterator[list[str]]]:
    reader = csv.reader(io.TextIOWrapper(zf.open(name), encoding="utf-8-sig", newline=""))
    header = next(reader, [])
    return {col.strip(): i for i, col in enumerate(header)}, reader


def _dicts(zf: zipfile.ZipFile, name: str) -> Iterator[dict[str, str]]:
    cols, reader = _reader(zf, name)
    for row in reader:
        yield {col: row[i] for col, i in cols.items() if i < len(row)}


def _service_days(zf: zipfile.ZipFile, names: set[str]) -> dict[str, int] | None:
    """Rijdagen per service. Alleen als calendar_dates.txt de enige kalender is, zoals bij OVapi."""
    if "calendar.txt" in names or "calendar_dates.txt" not in names:
        return None
    days: dict[str, int] = defaultdict(int)
    for row in _dicts(zf, "calendar_dates.txt"):
        if row.get("exception_type") == "1":
            days[row["service_id"]] += 1
    return days


def _seconds(value: str) -> float | None:
    try:
        h, m, s = value.split(":")
        return int(h) * 3600 + int(m) * 60 + int(s)
    except ValueError:
        return None


def _float(value: str) -> float | None:
    try:
        return float(value)
    except ValueError:
        return None


def _read_stop_times(zf: zipfile.ZipFile, trips: dict[str, tuple[str, str]]) -> dict[str, list[tuple]]:
    """Streamt stop_times.txt en houdt alleen treinritten over: (volgnummer, stop, afstand, aankomst, vertrek)."""
    cols, reader = _reader(zf, "stop_times.txt")
    i_trip, i_seq, i_stop = cols["trip_id"], cols["stop_sequence"], cols["stop_id"]
    i_dist, i_arr, i_dep = cols.get("shape_dist_traveled"), cols.get("arrival_time"), cols.get("departure_time")
    calls: dict[str, list[tuple]] = defaultdict(list)
    for row in reader:
        if row[i_trip] in trips:
            calls[row[i_trip]].append((
                int(row[i_seq]),
                row[i_stop],
                _float(row[i_dist]) if i_dist is not None else None,
                _seconds(row[i_arr]) if i_arr is not None else None,
                _seconds(row[i_dep]) if i_dep is not None else None,
            ))
    return calls


def _read_shapes(zf: zipfile.ZipFile, wanted: set[str]) -> dict[str, Shape]:
    cols, reader = _reader(zf, "shapes.txt")
    i_id, i_seq, i_lat, i_lon = cols["shape_id"], cols["shape_pt_sequence"], cols["shape_pt_lat"], cols["shape_pt_lon"]
    i_dist = cols.get("shape_dist_traveled")
    raw: dict[str, list[tuple]] = defaultdict(list)
    for row in reader:
        if row[i_id] in wanted:
            raw[row[i_id]].append((int(row[i_seq]), float(row[i_lon]), float(row[i_lat]), _float(row[i_dist]) if i_dist is not None else None))
    shapes: dict[str, Shape] = {}
    for shape_id, rows in raw.items():
        rows.sort()
        points = [(r[1], r[2]) for r in rows]
        dists = [r[3] for r in rows]
        own = all(d is not None for d in dists) and all(a <= b for a, b in itertools.pairwise(dists))
        if not own:
            dists = [0.0]
            for p, q in itertools.pairwise(points):
                dists.append(dists[-1] + distance_m(p, q))
        if len(points) >= 2:
            shapes[shape_id] = (points, dists, own)
    return shapes


# --- meetkunde -----------------------------------------------------------------------------


def _stop_point(row: dict[str, str] | None) -> Point | None:
    """(lon, lat) van een stopsrij; None als die ontbreekt of op (0, 0) staat."""
    if row is None:
        return None
    lat, lon = _float(row.get("stop_lat", "")), _float(row.get("stop_lon", ""))
    if lat is None or lon is None or (lat == 0 and lon == 0):
        return None
    return lon, lat


def _at(shape: Shape, pos: float) -> Point:
    points, dists, _ = shape
    i = min(max(bisect.bisect_right(dists, pos) - 1, 0), len(points) - 2)
    span = dists[i + 1] - dists[i]
    t = min(1.0, max(0.0, (pos - dists[i]) / span)) if span > 0 else 0.0
    p, q = points[i], points[i + 1]
    return p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t


def _slice(shape: Shape, start: float, end: float) -> list[Point]:
    points, dists, _ = shape
    lo, hi = bisect.bisect_right(dists, start), bisect.bisect_left(dists, end)
    return [_at(shape, start), *points[lo:hi], _at(shape, end)]


def _xy(p: Point, lat0: float) -> tuple[float, float]:
    k = math.radians(1) * 6_371_008.8
    return p[0] * k * math.cos(math.radians(lat0)), p[1] * k


def _project(shape: Shape, stops: list[Point | None]) -> list[float | None]:
    """Afstand langs de shape per stop, oplopend; voor feeds zonder bruikbare shape_dist_traveled."""
    points, dists, _ = shape
    out: list[float | None] = []
    start = 0  # zoek vanaf het lijnstuk van de vorige stop, zodat de volgorde klopt
    floor = dists[0]
    for stop in stops:
        if stop is None:
            out.append(None)
            continue
        sx, sy = _xy(stop, stop[1])
        found: list[tuple[float, float, int]] = []  # (afstand tot de stop, plek op de shape, lijnstuk)
        for i in range(start, len(points) - 1):
            ax, ay = _xy(points[i], stop[1])
            bx, by = _xy(points[i + 1], stop[1])
            dx, dy = bx - ax, by - ay
            t = ((sx - ax) * dx + (sy - ay) * dy) / (dx * dx + dy * dy) if dx or dy else 0.0
            t = min(1.0, max(0.0, t))
            pos = dists[i] + (dists[i + 1] - dists[i]) * t
            if pos >= floor:
                found.append((math.hypot(sx - ax - dx * t, sy - ay - dy * t), pos, i))
        if not found:
            out.append(None)
            continue
        nearest = min(f[0] for f in found)
        # De eerste passage die vrijwel even dichtbij is: een shape kan twee keer langs een station komen.
        _, floor, start = next(f for f in found if f[0] <= nearest + 25.0)
        out.append(floor)
    return out


def _rounded(line: list[Point]) -> list[Point]:
    out: list[Point] = []
    for lon, lat in line:
        p = (round(lon, 5), round(lat, 5))
        if not out or out[-1] != p:
            out.append(p)
    return out


def _simplify(line: list[Point], tolerance_m: float) -> list[Point]:
    """Douglas-Peucker, met afstanden in meters."""
    if len(line) < 3:
        return line
    lat0 = line[0][1]
    xy = [_xy(p, lat0) for p in line]
    keep = [False] * len(line)
    keep[0] = keep[-1] = True
    stack = [(0, len(line) - 1)]
    while stack:
        first, last = stack.pop()
        (ax, ay), (bx, by) = xy[first], xy[last]
        dx, dy = bx - ax, by - ay
        norm = dx * dx + dy * dy
        worst, index = 0.0, -1
        for i in range(first + 1, last):
            px, py = xy[i]
            t = min(1.0, max(0.0, ((px - ax) * dx + (py - ay) * dy) / norm)) if norm else 0.0
            d = math.hypot(px - ax - dx * t, py - ay - dy * t)
            if d > worst:
                worst, index = d, i
        if worst > tolerance_m:
            keep[index] = True
            stack += [(first, index), (index, last)]
    return [p for p, k in zip(line, keep) if k]


# --- stations ------------------------------------------------------------------------------


def _median(values: list[tuple[float, int]]) -> float:
    values.sort()
    half = sum(w for _, w in values) / 2
    seen = 0
    for value, weight in values:
        seen += weight
        if seen >= half:
            return value
    return values[-1][0]


def _mean(points: list[tuple[Point, int]]) -> Point:
    total = sum(w for _, w in points)
    return sum(p[0] * w for p, w in points) / total, sum(p[1] * w for p, w in points) / total


def _stations(stops: dict[str, dict[str, str]], used: dict, on_track: dict) -> tuple[dict[str, Point], list[str]]:
    """Eén locatie per stationscode, uit stops.txt.

    De feed geeft tot drie locaties: de perrons waar treinen stoppen, de stoparea en alle haltes van
    het station. Ze kloppen niet altijd; we nemen de locatie die het dichtst ligt bij waar de treinen
    volgens de shapes stoppen. Zonder treinen: de stoparea, anders de haltes.
    """
    children: dict[str, list[Point]] = defaultdict(list)
    areas: dict[str, Point] = {}
    zones: set[str] = set()
    for row in stops.values():
        point = _stop_point(row)
        if row.get("zone_id", "").startswith(ZONE_PREFIX):
            code = row["zone_id"][len(ZONE_PREFIX):].upper()
            zones.add(code)
            if point:
                children[code].append(point)
            area = _stop_point(stops.get(row.get("parent_station", "")))
            if area:
                areas.setdefault(code, area)
    stations: dict[str, Point] = {}
    no_coords: list[str] = []
    for code in zones:
        options: list[Point] = []
        platforms = [(p, w) for stop_id, w in used.get(code, {}).items() if (p := _stop_point(stops.get(stop_id)))]
        if platforms:
            options.append(_mean(platforms))
        if code in areas:
            options.append(areas[code])
        if children[code]:
            options.append(_mean([(p, 1) for p in children[code]]))
        if not options:
            no_coords.append(code)
            continue
        track = on_track.get(code)
        if track:
            ref = (_median([(p[0], w) for p, w in track]), _median([(p[1], w) for p, w in track]))
            stations[code] = min(options, key=lambda p: distance_m(p, ref))
        else:
            stations[code] = options[0]
    return stations, no_coords


def _implausible_stations(stations: dict[str, Point], runtime: dict[tuple[str, str], float]) -> set[str]:
    """Stations die volgens de dienstregeling vanaf geen enkel buurstation haalbaar zijn."""
    verdicts: dict[str, list[bool]] = defaultdict(list)
    for (a, b), seconds in runtime.items():
        if a in stations and b in stations:
            ok = distance_m(stations[a], stations[b]) / (seconds + 60.0) <= MAX_SPEED_MS
            verdicts[a].append(ok)
            verdicts[b].append(ok)
    return {code for code, oks in verdicts.items() if not any(oks)}


def _name(stops: dict[str, dict[str, str]], code: str, used: dict[str, int] | None) -> str:
    """Naam van het meest gebruikte perron, anders van de stoparea of een halte."""
    if used:
        return stops[max(used, key=lambda s: (used[s], s))]["stop_name"]
    rows = [r for r in stops.values() if r.get("zone_id", "").upper() == ZONE_PREFIX + code]
    for row in rows:
        parent = stops.get(row.get("parent_station", ""))
        if parent:
            return parent["stop_name"]
    return rows[0]["stop_name"]


def _write_json(path: Path, data: object, indent: int | None = None) -> None:
    tmp = path.with_name(path.name + ".tmp")
    separators = (",", ":") if indent is None else None
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=indent, separators=separators), encoding="utf-8")
    tmp.replace(path)


if __name__ == "__main__":
    from .. import config

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    print(json.dumps(build(config.load().data_dir)["counts"], indent=1))
