"""De live toestand: alle ritten van nu, hun stops, posities en verstoringen, in het geheugen."""

from __future__ import annotations

import bisect
import itertools
import time
from collections import Counter
from collections.abc import Callable

from ..ingest.infoplus import CANCEL_CHANGES, is_bus
from ..models import BoardMsg, DisruptionMsg, GpsFix, JourneyMsg, StationRef, delay_class
from .positions import LEAD_S, Located, PathFinder, TracksLike, locate
from .service import Service, Stop

KEEP_AFTER_END_S = 3 * 3600  # ritten blijven nog drie uur na aankomst in het geheugen
BOARD_AHEAD_S = 2 * 3600


class LiveState:
    def __init__(self, tracks: TracksLike, clock: Callable[[], float] = time.time) -> None:
        self.tracks = tracks
        self.paths = PathFinder(tracks)
        self.clock = clock
        self.services: dict[tuple[str, int], Service] = {}
        self.fixes: dict[int, GpsFix] = {}
        self.station_names: dict[str, StationRef] = {}
        self.disruptions: dict[str, DisruptionMsg] = {}
        self.disruption_scope: dict[str, dict[str, set]] = {}
        self._track_known: dict[tuple[str, str], bool] = {}
        self.counters: Counter[str] = Counter()

    def now(self) -> int:
        return int(self.clock())

    # --- berichten verwerken -------------------------------------------------

    def _service(self, service_date: str, train_no: int) -> Service:
        key = (service_date, train_no)
        svc = self.services.get(key)
        if svc is None:
            svc = self.services[key] = Service(service_date=service_date, train_no=train_no)
        return svc

    def _remember(self, station: StationRef | None) -> None:
        if station is not None and station.code not in self.station_names:
            self.station_names[station.code] = station

    def apply_journey(self, msg: JourneyMsg) -> Service:
        svc = self._service(msg.service_date, msg.train_no)
        old = {s.station: s for s in svc.stops}
        stops: list[Stop] = []
        for su in msg.stops:
            self._remember(su.station)
            dropped = su.stops_planned and not su.stops_actual
            stop = Stop(
                station=su.station.code, name=su.station.name,
                arr_planned=su.arr_planned, arr_actual=su.arr_actual, arr_delay=su.arr_delay,
                dep_planned=su.dep_planned, dep_actual=su.dep_actual, dep_delay=su.dep_delay,
                arr_cancelled=dropped, dep_cancelled=dropped,
                passing=not su.stops_planned and not su.stops_actual,
                arr_platform_planned=su.arr_platform_planned, arr_platform_actual=su.arr_platform_actual,
                dep_platform_planned=su.dep_platform_planned, dep_platform_actual=su.dep_platform_actual,
                ts_arr=msg.ts, ts_dep=msg.ts,
            )
            prev = old.get(stop.station)
            if prev is not None:
                stop.arr_status, stop.dep_status = prev.arr_status, prev.dep_status
                # Een vertrek- of aankomstbericht dat nieuwer is dan dit ritbericht blijft leidend.
                if prev.ts_arr > msg.ts:
                    stop.arr_actual, stop.arr_delay, stop.ts_arr = prev.arr_actual, prev.arr_delay, prev.ts_arr
                    stop.arr_platform_actual = prev.arr_platform_actual or stop.arr_platform_actual
                    stop.arr_cancelled = prev.arr_cancelled
                if prev.ts_dep > msg.ts:
                    stop.dep_actual, stop.dep_delay, stop.ts_dep = prev.dep_actual, prev.dep_delay, prev.ts_dep
                    stop.dep_platform_actual = prev.dep_platform_actual or stop.dep_platform_actual
                    stop.dep_cancelled = prev.dep_cancelled
            stops.append(stop)
        if stops:
            svc.stops = stops
            svc.has_journey = True
        svc.operator = msg.operator or svc.operator
        svc.type_code = msg.type_code or svc.type_code
        svc.type_name = msg.type_name or svc.type_name
        svc.is_bus = is_bus(svc.type_name, svc.type_code)
        material = next((su.material for su in msg.stops if su.material), None)
        if material:
            svc.material = material
        svc.updated = self.now()
        svc.dirty = True
        self.counters["journey"] += 1
        return svc

    def apply_board(self, msg: BoardMsg) -> Service | None:
        self._remember(msg.station)
        self._remember(msg.other_end)
        svc = self._service(msg.service_date, msg.train_no)
        stop = svc.stop_at(msg.station.code)
        if stop is None:
            if svc.has_journey:
                # Het ritbericht is leidend voor welke stations bij de rit horen.
                return None
            stop = Stop(station=msg.station.code, name=msg.station.name)
            keys = [s.t_in or 0 for s in svc.stops]
            svc.stops.insert(bisect.bisect(keys, msg.planned or msg.actual or 0), stop)
        cancelled = any(c in CANCEL_CHANGES for c in msg.changes)
        if msg.kind == "dep":
            if msg.ts < stop.ts_dep:
                return None
            stop.dep_planned = msg.planned if msg.planned is not None else stop.dep_planned
            stop.dep_actual = msg.actual if msg.actual is not None else stop.dep_actual
            stop.dep_delay = msg.delay if msg.delay is not None else stop.dep_delay
            stop.dep_platform_planned = msg.platform_planned or stop.dep_platform_planned
            stop.dep_platform_actual = msg.platform_actual or stop.dep_platform_actual
            stop.dep_status = msg.status
            stop.dep_cancelled = cancelled
            stop.ts_dep = msg.ts
            if msg.material and not svc.material:
                svc.material = msg.material
        else:
            if msg.ts < stop.ts_arr:
                return None
            stop.arr_planned = msg.planned if msg.planned is not None else stop.arr_planned
            stop.arr_actual = msg.actual if msg.actual is not None else stop.arr_actual
            stop.arr_delay = msg.delay if msg.delay is not None else stop.arr_delay
            stop.arr_platform_planned = msg.platform_planned or stop.arr_platform_planned
            stop.arr_platform_actual = msg.platform_actual or stop.arr_platform_actual
            stop.arr_status = msg.status
            stop.arr_cancelled = cancelled
            stop.ts_arr = msg.ts
        svc.operator = msg.operator or svc.operator
        svc.type_code = msg.type_code or svc.type_code
        svc.type_name = msg.type_name or svc.type_name
        svc.line = msg.line or svc.line
        svc.is_bus = is_bus(svc.type_name, svc.type_code)
        svc.updated = self.now()
        svc.dirty = True
        self.counters[msg.kind] += 1
        return svc

    def apply_fixes(self, fixes: list[GpsFix]) -> None:
        for fix in fixes:
            current = self.fixes.get(fix.train_no)
            if current is None or fix.ts >= current.ts:
                self.fixes[fix.train_no] = fix
        self.counters["fix"] += len(fixes)

    def apply_disruption(self, msg: DisruptionMsg) -> None:
        key = msg.dossier or msg.ident
        if (msg.publication_type or "").upper().startswith("EINDE"):
            self.disruptions.pop(key, None)
            self.disruption_scope.pop(key, None)
        else:
            # Eén dossier komt als reeks berichten per station en per treinserie; bewaar ze samen.
            previous = self.disruptions.get(key)
            if previous is not None:
                msg.raw = {**previous.raw, **msg.raw}
            scope = self.disruption_scope.setdefault(key, {"stations": set(), "section": [], "series": set()})
            # Markers komen op het spoor waar de beperking ligt; is dat onbekend, dan op het hele traject.
            scope["stations"].update(msg.core or msg.section)
            for code in msg.section or msg.core:
                if code not in scope["section"]:
                    scope["section"].append(code)
            if msg.raw.get("nummer", "").isdigit():
                scope["series"].add(int(msg.raw["nummer"]))
            self.disruptions[key] = msg
        self.counters["disruption"] += 1

    # --- opvragen ------------------------------------------------------------

    def kv6_candidates(self) -> set[int]:
        """Treinnummers van niet-NS-ritten die nu of bijna rijden; alleen daarvoor lezen we KV6."""
        now = self.now()
        out: set[int] = set()
        for svc in self.services.values():
            if svc.is_ns or svc.is_bus:
                continue
            window = svc.window()
            if window and window[0] - 900 <= now <= window[1] + 900:
                out.add(svc.train_no)
        return out

    def find(self, train_no: int, now: int | None = None) -> Service | None:
        """De rit met dit treinnummer die nu het meest relevant is."""
        now = self.now() if now is None else now
        best: tuple[int, Service] | None = None
        for (_, number), svc in self.services.items():
            if number != train_no:
                continue
            window = svc.window() or svc.planned_window()
            if window is None:
                distance = 10**9
            elif window[0] <= now <= window[1]:
                distance = 0
            else:
                distance = min(abs(now - window[0]), abs(now - window[1]))
            if best is None or distance < best[0]:
                best = (distance, svc)
        return best[1] if best else None

    def locate(self, svc: Service, now: int | None = None) -> Located | None:
        now = self.now() if now is None else now
        return locate(svc, now, self.paths, self.fixes.get(svc.train_no))

    def snapshot(self, now: int | None = None) -> dict:
        """Momentopname voor de kaart. Kolommen van `trains` staan in `cols`."""
        now = self.now() if now is None else now
        ops: list[str] = []
        op_index: dict[str, int] = {}
        trains: list[list] = []
        cancelled: list[list] = []
        classes = [0, 0, 0, 0]
        gps = 0
        net: dict[tuple[str, str], list[int]] = {}

        def op(name: str | None) -> int:
            name = name or "Onbekend"
            if name not in op_index:
                op_index[name] = len(ops)
                ops.append(name)
            return op_index[name]

        for svc in self.services.values():
            if svc.is_bus:
                continue
            origin, dest = svc.origin, svc.destination
            if origin is None or dest is None:
                continue
            level = svc.cancelled_level
            if level == 2:
                window = svc.planned_window()
                if window and window[0] - LEAD_S <= now <= window[1]:
                    cancelled.append([svc.train_no, svc.type_code or "", op(svc.operator), origin.station, dest.station, window[0]])
                continue
            loc = self.locate(svc, now)
            if loc is None:
                continue
            cls = delay_class(loc.delay)
            classes[cls] += 1
            for leg in self._legs(svc, loc):
                cell = net.setdefault(leg, [0, 0])
                cell[0] += max(0, loc.delay)
                cell[1] += 1
            gps += loc.source == "gps"
            trains.append([
                svc.train_no, svc.type_code or "", op(svc.operator),
                round(loc.lat, 5), round(loc.lon, 5),
                -1 if loc.bearing is None else round(loc.bearing),
                loc.delay, cls, 1 if loc.source == "gps" else 0,
                loc.next.station if loc.next else "", origin.station, dest.station, level,
            ])
        trains.sort(key=lambda row: row[0])
        return {
            "t": now,
            "cols": ["nr", "type", "op", "lat", "lon", "bearing", "delay", "cls", "gps", "next", "from", "to", "partial"],
            "ops": ops,
            "trains": trains,
            "cancelled": cancelled,
            "stats": {"total": len(trains), "classes": classes, "gps": gps, "cancelled": len(cancelled)},
            # Per spoorvak met treinen: de gemiddelde vertraging en het aantal treinen.
            "net": [[a, b, total // n, n] for (a, b), (total, n) in sorted(net.items())],
            "dis": self.disruption_list(now),
        }

    def _legs(self, svc: Service, loc: Located) -> list[tuple[str, str]]:
        """De spoorvakken tussen de vorige en de volgende stop van een trein, als ongericht paar."""
        if loc.prev is None or loc.next is None:
            return []
        stops = svc.stops
        try:
            i = next(n for n, s in enumerate(stops) if s is loc.prev)
            j = next(n for n, s in enumerate(stops) if s is loc.next)
        except StopIteration:
            return []
        codes = [s.station for s in stops[i:j + 1]]
        pairs = [(codes[0], codes[-1])] if self._has_track(codes[0], codes[-1]) else list(itertools.pairwise(codes))
        return [(a, b) if a < b else (b, a) for a, b in pairs if a != b and self._has_track(a, b)]

    def _has_track(self, a: str, b: str) -> bool:
        key = (a, b) if a < b else (b, a)
        known = self._track_known.get(key)
        if known is None:
            known = self.tracks.segment(a, b) is not None or self.tracks.segment(b, a) is not None
            self._track_known[key] = known
        return known

    def disruption_list(self, now: int | None = None, max_age_s: int = 3 * 3600) -> list[dict]:
        """Actuele verstoringen met de stations en treinseries die ze raken."""
        now = self.now() if now is None else now
        out = []
        for key, msg in self.disruptions.items():
            if msg.ts is not None and msg.ts < now - max_age_s:
                continue
            scope = self.disruption_scope.get(key, {"stations": set(), "section": [], "series": set()})
            raw = msg.raw
            out.append({
                "id": key, "title": raw.get("kop") or raw.get("dossierNaam") or key, "body": raw.get("body", ""),
                "kind": raw.get("verstoringType", ""), "severe": raw.get("verstoringType") == "ERNSTIGE_VERSTORING",
                "since": raw.get("beginTijdstip"), "until": raw.get("tijdstip"), "ts": msg.ts or 0,
                "stations": sorted(scope["stations"]), "section": list(scope["section"]),
                "series": sorted(scope["series"]),
            })
        out.sort(key=lambda item: (not item["severe"], -item["ts"]))
        return out

    def board(self, station: str, now: int | None = None, limit: int = 25) -> dict[str, list[tuple[Service, Stop]]]:
        now = self.now() if now is None else now
        deps: list[tuple[int, Service, Stop]] = []
        arrs: list[tuple[int, Service, Stop]] = []
        for svc in self.services.values():
            stop = svc.stop_at(station)
            if stop is None or stop.passing:
                continue
            if stop.dep_planned is not None and (stop.t_out or 0) >= now - 60 and stop.dep_planned <= now + BOARD_AHEAD_S:
                deps.append((stop.dep_planned, svc, stop))
            if stop.arr_planned is not None and (stop.t_in or 0) >= now - 60 and stop.arr_planned <= now + BOARD_AHEAD_S:
                arrs.append((stop.arr_planned, svc, stop))
        deps.sort(key=lambda row: (row[0], row[1].train_no))
        arrs.sort(key=lambda row: (row[0], row[1].train_no))
        return {"departures": [(s, st) for _, s, st in deps[:limit]], "arrivals": [(s, st) for _, s, st in arrs[:limit]]}

    # --- onderhoud -----------------------------------------------------------

    def take_dirty(self) -> list[Service]:
        dirty = [svc for svc in self.services.values() if svc.dirty and svc.stops]
        for svc in dirty:
            svc.dirty = False
        return dirty

    def prune(self, now: int | None = None) -> int:
        """Verwijder ritten die al lang klaar zijn en posities die verouderd zijn."""
        now = self.now() if now is None else now
        gone = []
        for key, svc in self.services.items():
            window = svc.window() or svc.planned_window()
            end = window[1] if window else svc.updated
            if end < now - KEEP_AFTER_END_S and not svc.dirty:
                gone.append(key)
        for key in gone:
            del self.services[key]
        # Een verstoring waarvan het eindbericht is gemist, verdwijnt na zes uur zonder nieuws.
        for key in [k for k, msg in self.disruptions.items() if msg.ts is not None and msg.ts < now - 6 * 3600]:
            del self.disruptions[key]
            self.disruption_scope.pop(key, None)
        for number in [n for n, fix in self.fixes.items() if fix.ts < now - 600]:
            del self.fixes[number]
        return len(gone)
