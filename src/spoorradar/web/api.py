"""JSON-API en de SSE-stream voor de kaart."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from .views import TZ, train_route, train_view

router = APIRouter()
MAX_STREAM_CLIENTS = 2000


def _ctx(request: Request):
    return request.app.state.ctx


@router.get("/healthz")
def healthz() -> dict:
    return {"ok": True}


@router.get("/api/v1/trains")
def trains(request: Request) -> Response:
    hub = _ctx(request).hub
    if hub.version == 0:
        hub.refresh()
    return Response(hub.payload, media_type="application/json", headers={"Cache-Control": "no-store"})


@router.get("/api/v1/stream")
async def stream(request: Request) -> StreamingResponse:
    hub = _ctx(request).hub
    if hub.clients >= MAX_STREAM_CLIENTS:
        # Elke open kaart houdt een verbinding vast; boven de grens valt de kaart terug op opnieuw proberen.
        raise HTTPException(503, "te veel open verbindingen", headers={"Retry-After": "30"})
    return StreamingResponse(
        _ctx(request).hub.stream(), media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


def moment(ctx, date: str | None, m: int | None):
    """De toestand en het tijdstip voor een aanvraag: live, of een teruggekeken dag als `date` is gegeven."""
    if not date:
        return ctx.state, ctx.state.now()
    try:
        return ctx.replay.state(date), ctx.replay.moment(date, m or 0)
    except ValueError:
        raise HTTPException(400, "ongeldige datum") from None


@router.get("/api/v1/trains/{train_no}")
def train(train_no: int, request: Request, date: str | None = None, m: int | None = None) -> JSONResponse:
    ctx = _ctx(request)
    state, now = moment(ctx, date, m)
    svc = state.find(train_no, now)
    if svc is None:
        raise HTTPException(404, "trein niet gevonden")
    view = train_view(state, svc, now)
    view["route"] = train_route(state, svc)
    return JSONResponse(view, headers={"Cache-Control": "no-store"})


@router.get("/api/v1/replay")
def replay(request: Request, date: str, m: int = 0) -> JSONResponse:
    """Momentopname van een vastgelegde dag, `m` minuten na middernacht."""
    state, now = moment(_ctx(request), date, m)
    return JSONResponse(state.snapshot(now), headers={"Cache-Control": "public, max-age=3600"})


@router.get("/api/v1/replay/range")
def replay_range(request: Request) -> dict:
    ctx = _ctx(request)
    today = datetime.fromtimestamp(ctx.clock.now(), TZ).date().isoformat()
    found = ctx.store.day_range(today)
    return {"min": found[0] if found else None, "max": found[1] if found else None,
            "default": found[2] if found else None}


@router.get("/api/v1/segments")
def segments(request: Request) -> JSONResponse:
    """Het spoor tussen stations als (lon, lat)-punten, voor het netwerkbeeld."""
    tracks = _ctx(request).tracks
    body = {f"{a}|{b}": [[round(lon, 4), round(lat, 4)] for lon, lat in points]
            for (a, b), points in tracks._segments.items()}
    return JSONResponse(body, headers={"Cache-Control": "public, max-age=86400"})


@router.get("/api/v1/stations")
def stations(request: Request) -> JSONResponse:
    tracks = _ctx(request).tracks
    rows = [[s.code, s.name, round(s.lat, 5), round(s.lon, 5)] for s in tracks.stations.values()]
    rows.sort(key=lambda row: row[1])
    return JSONResponse({"cols": ["code", "name", "lat", "lon"], "stations": rows},
                        headers={"Cache-Control": "public, max-age=3600"})


@router.get("/api/v1/status")
def status(request: Request) -> dict:
    ctx = _ctx(request)
    stats = ctx.ingest.stats
    now = ctx.clock.now()
    return {
        "now": int(now),
        "mode": "opname" if ctx.settings.replay else ("live" if ctx.settings.ingest else "uit"),
        "services_in_memory": len(ctx.state.services),
        "gps_fixes": len(ctx.state.fixes),
        "stations_with_location": len(ctx.tracks.stations),
        "messages": dict(stats.totals),
        "seconds_since_last": {env: round(now - t, 1) for env, t in stats.last_seen.items()},
        "parse_errors": stats.errors,
        "stream_clients": ctx.hub.clients,
        "database": ctx.store.counts(),
    }
