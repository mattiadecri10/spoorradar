"""Zet een rit of station om naar wat een pagina of de API nodig heeft."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from ..models import delay_class
from ..state.live import LiveState
from ..state.service import Service, Stop

TZ = ZoneInfo("Europe/Amsterdam")


def hm(epoch: int | None) -> str:
    return datetime.fromtimestamp(epoch, TZ).strftime("%H:%M") if epoch is not None else ""


def delay_min(delay_s: int | None) -> int:
    """Hele minuten vertraging, naar beneden afgerond; nooit negatief."""
    return max(0, (delay_s or 0) // 60)


def _stop_view(stop: Stop, now: int) -> dict:
    t_in, t_out = stop.t_in, stop.t_out
    if stop.cancelled:
        phase = "dropped"
    elif t_out is not None and t_out < now:
        phase = "past"
    elif t_in is not None and t_in <= now:
        phase = "current"
    else:
        phase = "future"
    delay = stop.arr_delay if stop.arr_delay is not None else stop.dep_delay
    return {
        "code": stop.station, "name": stop.name, "phase": phase,
        "arr_planned": stop.arr_planned, "arr_actual": stop.arr_actual, "arr_delay": stop.arr_delay,
        "dep_planned": stop.dep_planned, "dep_actual": stop.dep_actual, "dep_delay": stop.dep_delay,
        "delay": delay, "cls": delay_class(delay), "cancelled": stop.cancelled,
        "platform": stop.platform, "platform_changed": stop.platform_changed,
    }


def train_view(state: LiveState, svc: Service, now: int) -> dict:
    loc = state.locate(svc, now)
    stops = [_stop_view(s, now) for s in svc.calls]
    upcoming = next((s for s in stops if s["phase"] == "future"), None)
    current = next((s for s in stops if s["phase"] == "current"), None)
    done = sum(1 for s in stops if s["phase"] in ("past", "current"))
    origin, dest = svc.origin, svc.destination
    if loc is not None:
        delay = loc.delay
    else:
        known = [s["delay"] for s in stops if s["delay"] is not None and s["phase"] in ("past", "current")]
        delay = known[-1] if known else 0
    level = svc.cancelled_level
    return {
        "nr": svc.train_no, "date": svc.service_date,
        "type": svc.type_code or "", "type_name": svc.type_name or "", "operator": svc.operator or "",
        "line": svc.line,
        "origin": {"code": origin.station, "name": origin.name, "time": origin.dep_planned} if origin else None,
        "destination": {"code": dest.station, "name": dest.name, "time": dest.arr_planned,
                        "expected": dest.arr_actual} if dest else None,
        "delay": delay, "cls": delay_class(delay), "cancelled": level,
        "active": loc is not None,
        "gps": bool(loc and loc.source == "gps"),
        "lat": loc.lat if loc else None, "lon": loc.lon if loc else None,
        "next": upcoming, "current": current,
        "progress": round(100 * done / len(stops)) if stops else 0,
        "stops": stops,
        "material": [{"kind": u.kind, "designation": u.designation, "number": u.number} for u in svc.material],
        "updated": svc.updated,
    }


def train_route(state: LiveState, svc: Service) -> dict:
    """Lijn en stations van de rit, voor op de kaart."""
    tracks = state.tracks
    codes = [s.station for s in svc.stops if not s.cancelled]
    line = tracks.route(codes) if len(codes) >= 2 else []
    stops = []
    for stop in svc.calls:
        station = tracks.stations.get(stop.station)
        if station is not None:
            stops.append({"code": stop.station, "name": stop.name, "lat": station.lat, "lon": station.lon,
                          "cancelled": stop.cancelled})
    return {"line": [[round(lon, 5), round(lat, 5)] for lon, lat in line], "stops": stops}


def board_rows(pairs: list[tuple[Service, Stop]], *, kind: str) -> list[dict]:
    rows = []
    for svc, stop in pairs:
        if svc.is_bus:
            continue
        end = svc.destination if kind == "dep" else svc.origin
        planned = stop.dep_planned if kind == "dep" else stop.arr_planned
        delay = stop.dep_delay if kind == "dep" else stop.arr_delay
        cancelled = stop.dep_cancelled if kind == "dep" else stop.arr_cancelled
        rows.append({
            "nr": svc.train_no, "type": svc.type_code or "", "type_name": svc.type_name or "",
            "operator": svc.operator or "", "planned": planned, "delay": delay, "cls": delay_class(delay),
            "cancelled": cancelled or svc.cancelled_level == 2,
            "end": end.name if end else "", "platform": stop.platform, "platform_changed": stop.platform_changed,
        })
    return rows
