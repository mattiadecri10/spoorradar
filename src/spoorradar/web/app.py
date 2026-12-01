"""De server: luisteren naar de feed, vastleggen, en de website en API aanbieden in één proces."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import secrets
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware

from .. import config
from ..geometry.tracks import Tracks
from ..ingest.runner import Clock, Ingest
from ..state.live import LiveState
from ..stats.queries import Stats
from ..stats.rollup import build_route_pairs, rollup_recent
from ..store.db import Store
from .guard import HeadAsGet, RateLimiter, Visits, client_ip
from .replay import Replay

log = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"
SNAPSHOT_INTERVAL_S = 10.0
FLUSH_INTERVAL_S = 30.0
ROLLUP_INTERVAL_S = 300.0
TZ = ZoneInfo("Europe/Amsterdam")


class Hub:
    """Bouwt elke paar seconden een momentopname en stuurt die naar alle open SSE-verbindingen."""

    def __init__(self, state: LiveState, interval: float = SNAPSHOT_INTERVAL_S) -> None:
        self.state = state
        self.interval = interval
        self.payload = b"{}"
        self.version = 0
        self.clients = 0
        self._changed = asyncio.Condition()

    def refresh(self) -> None:
        self.payload = json.dumps(self.state.snapshot(), separators=(",", ":")).encode()
        self.version += 1

    async def run(self) -> None:
        while True:
            self.refresh()
            async with self._changed:
                self._changed.notify_all()
            await asyncio.sleep(self.interval)

    async def stream(self):
        self.clients += 1
        try:
            sent = -1
            yield b"retry: 3000\n\n"
            while True:
                if sent != self.version:
                    sent = self.version
                    yield b"event: fleet\ndata: " + self.payload + b"\n\n"
                try:
                    async with self._changed:
                        await asyncio.wait_for(self._changed.wait(), timeout=15)
                except TimeoutError:
                    yield b": keepalive\n\n"
        finally:
            self.clients -= 1


@dataclass
class Context:
    settings: config.Settings
    clock: Clock
    tracks: Tracks
    state: LiveState
    store: Store
    stats: Stats
    replay: Replay
    ingest: Ingest
    hub: Hub
    visits: Visits = field(default_factory=Visits)
    limiter: RateLimiter = field(default_factory=RateLimiter)
    pairs_built: date | None = None


async def _recorder(ctx: Context) -> None:
    """Schrijft gewijzigde ritten en de berichttellingen periodiek weg."""
    while True:
        await asyncio.sleep(FLUSH_INTERVAL_S)
        try:
            await _flush(ctx)
            await asyncio.to_thread(ctx.store.save_visits, ctx.visits.take())
            ctx.state.prune()
        except Exception:
            log.exception("wegschrijven mislukt")


async def _flush(ctx: Context) -> None:
    dirty = ctx.state.take_dirty()
    counts = ctx.ingest.stats.take_finished(ctx.clock.now())
    if dirty or counts:
        try:
            await asyncio.to_thread(_write, ctx.store, dirty, counts)
        except Exception:
            # Niet weggeschreven: opnieuw markeren, zodat de volgende ronde het nog eens probeert.
            for svc in dirty:
                svc.dirty = True
            for minute, envelope, n in counts:
                ctx.ingest.stats.minutes[(minute, envelope)] += n
            raise


async def _roller(ctx: Context) -> None:
    """Werkt elke vijf minuten de dagcijfers van vandaag en gisteren bij uit de eigen metingen."""
    await asyncio.sleep(5)
    while True:
        try:
            await asyncio.to_thread(_rollup, ctx)
        except Exception:
            log.exception("dagcijfers bijwerken mislukt")
        await asyncio.sleep(ROLLUP_INTERVAL_S)


def _prewarm(ctx: Context) -> None:
    """Vult de cache voor de zwaarste vragen van de overzichtspagina's, zodat de eerste bezoeker niet wacht."""
    rng = ctx.stats.date_range()
    if rng is None:
        return
    end = date.fromisoformat(rng[1])
    start = (end - timedelta(days=364)).isoformat()
    for dim in ("station", "series", "operator"):
        ctx.stats.ranking(dim, start, rng[1])
    ctx.stats.hour_weekday(start, rng[1])
    ctx.stats.by_period("all", "", "month")
    ctx.stats.route_pairs()
    if ctx.stats.counts_age() > COUNTS_MAX_AGE_S:
        counts = ctx.stats.refresh_counts()
        ctx.store.save_detail("counts", "", int(ctx.clock.now()), json.dumps(counts))


COUNTS_MAX_AGE_S = 3600
WARM_MIN_PAUSE_S = 0.2
WARM_REST_FACTOR = 3.0
DETAIL_MAX_AGE = {"station": 86400, "route": 7 * 86400}


def _stale_details(ctx: Context, stats: Stats) -> list[tuple[str, str]]:
    """Stations en trajecten waarvan het vooraf berekende detail ontbreekt of te oud is; ontbrekende eerst."""
    now = int(ctx.clock.now())
    built = ctx.store.detail_built()
    wanted = [("station", code) for code in sorted(stats.keys("station"))]
    pairs = [(per_day, a, b) for a, targets in stats.route_pairs().items() for b, per_day in targets]
    wanted += [("route", f"{a}|{b}") for _, a, b in sorted(pairs, reverse=True)]
    stale = [item for item in wanted if built.get(item, 0) < now - DETAIL_MAX_AGE[item[0]]]
    return sorted(stale, key=lambda item: item in built)


def _build_detail(ctx: Context, stats: Stats, kind: str, key: str) -> None:
    now = int(ctx.clock.now())
    body = stats.compute_station(key, now) if kind == "station" else stats.compute_route(*key.split("|"), now)
    ctx.store.save_detail(kind, key, now, json.dumps(body, separators=(",", ":")))


async def _warmer(ctx: Context) -> None:
    """Rekent het detail van station- en trajectpagina's vooraf uit, zodat bezoekers er niet op wachten.

    Eigen leesverbinding, zodat een zware berekening de pagina's niet ophoudt.
    """
    await asyncio.sleep(30)
    stats = Stats(ctx.settings.db_path)
    try:
        while True:
            todo = await asyncio.to_thread(_stale_details, ctx, stats)
            for kind, key in todo:
                started = time.monotonic()
                try:
                    await asyncio.to_thread(_build_detail, ctx, stats, kind, key)
                except Exception:
                    log.exception("detail %s %s mislukt", kind, key)
                # Rust naar verhouding: op een kleine server mag het voorrekenen de bezoekers niet verdringen.
                await asyncio.sleep(max(WARM_MIN_PAUSE_S, (time.monotonic() - started) * WARM_REST_FACTOR))
            if todo:
                log.info("detail vooraf berekend voor %d pagina's", len(todo))
            stats.clear_cache()
            await asyncio.sleep(600)
    finally:
        stats.close()


def _rollup(ctx: Context) -> None:
    now = int(ctx.clock.now())
    with ctx.store.lock:
        rollup_recent(ctx.store.conn, now)
        today = datetime.fromtimestamp(now, TZ).date()
        empty = ctx.store.conn.execute("SELECT 1 FROM route_pairs LIMIT 1").fetchone() is None
        # De lijst met directe verbindingen: bij de eerste start en daarna elke maandag opnieuw.
        if empty or (today.weekday() == 0 and ctx.pairs_built != today):
            build_route_pairs(ctx.store.conn, today.isoformat())
            ctx.pairs_built = today
    _prewarm(ctx)


def _write(store: Store, dirty, counts) -> None:
    store.save_services(dirty)
    store.save_ingest(counts)


def create_app(settings: config.Settings | None = None) -> FastAPI:
    settings = settings or config.load()
    clock = Clock()
    try:
        tracks = Tracks.load(settings.geometry_dir)
    except FileNotFoundError:
        log.warning("geen spoorgeometrie in %s; draai eerst `spoorradar build-geometry`", settings.geometry_dir)
        tracks = Tracks.empty()
    state = LiveState(tracks, clock.now)
    store = Store(settings.db_path)
    ingest = Ingest(state, clock)
    ctx = Context(settings, clock, tracks, state, store, Stats(settings.db_path), Replay(Store(settings.db_path), tracks), ingest, Hub(state))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if not settings.replay:
            for svc in store.load_recent(int(clock.now()) - 3600):
                state.services[svc.key] = svc
        tasks: list[asyncio.Task] = []
        if settings.replay:
            tasks.append(asyncio.create_task(ingest.run_replay(settings.replay, settings.replay_speed)))
        elif settings.ingest:
            tasks.append(asyncio.create_task(ingest.run_infoplus()))
            tasks.append(asyncio.create_task(ingest.run_kv6()))
        tasks.append(asyncio.create_task(ctx.hub.run()))
        tasks.append(asyncio.create_task(_recorder(ctx)))
        if not settings.replay:
            tasks.append(asyncio.create_task(_roller(ctx)))
            tasks.append(asyncio.create_task(_warmer(ctx)))
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            with contextlib.suppress(Exception):
                await _flush(ctx)
            ctx.stats.close()
            ctx.replay.store.close()
            store.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.ctx = ctx
    app.add_middleware(GZipMiddleware, minimum_size=2000)
    app.add_middleware(HeadAsGet, skip=("/api/v1/stream",))

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        request.state.nonce = secrets.token_urlsafe(16)
        path = request.url.path
        peer = request.client.host if request.client else None
        if not path.startswith("/static/") and path != "/healthz" and not ctx.limiter.allow(
                client_ip(request.headers, peer, settings.trust_proxy)):
            return PlainTextResponse("Te veel aanvragen; probeer het zo opnieuw.", status_code=429,
                                     headers={"Retry-After": "2"})
        response = await call_next(request)
        if request.method == "GET" and not request.scope.get("head") and response.status_code == 200 and response.headers.get(
                "content-type", "").startswith("text/html"):
            ctx.visits.record(path, request.headers.get("user-agent", ""), clock.now())
        if path.startswith(("/static/dist/", "/static/vendor/")):
            # Bestandsnamen bevatten een hash of versie, dus ze mogen onbeperkt bewaard worden.
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), camera=(), microphone=()")
        if settings.base_url.startswith("https://"):
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        if response.headers.get("content-type", "").startswith("text/html"):
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; "
                f"script-src 'self' 'nonce-{request.state.nonce}'; "
                "style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data: blob: https://tiles.openfreemap.org; "
                "connect-src 'self' https://tiles.openfreemap.org; "
                "worker-src 'self' blob:; font-src 'self'; object-src 'none'; form-action 'self'; "
                "frame-ancestors 'none'; base-uri 'self'",
            )
        return response

    from . import api, pages, site

    app.include_router(api.router)
    app.include_router(pages.router)
    app.include_router(site.router)
    @app.get("/favicon.ico", include_in_schema=False)
    def favicon() -> FileResponse:
        return FileResponse(STATIC_DIR / "favicon.svg", media_type="image/svg+xml",
                            headers={"Cache-Control": "public, max-age=86400"})

    app.mount("/static", StaticFiles(directory=STATIC_DIR, check_dir=False), name="static")
    return app
