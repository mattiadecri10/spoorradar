"""Bescherming en meting aan de voordeur: een aanvraaglimiet per bezoeker en een telling van paginaweergaven.

Beide werken zonder cookies. De limiet onthoudt een IP-adres alleen kort in het geheugen;
de telling bewaart geen adres, alleen het aantal weergaven per dag en paginasoort.
"""

from __future__ import annotations

import re
import time
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Amsterdam")
BOTS = re.compile(r"bot|crawl|spider|slurp|lighthouse|headless|curl|python|wget|monitor|preview", re.IGNORECASE)


class RateLimiter:
    """Emmer met tokens per adres: `rate` aanvragen per seconde, met ruimte voor een piek van `burst`."""

    def __init__(self, rate: float = 15.0, burst: float = 120.0) -> None:
        self.rate = rate
        self.burst = burst
        self._buckets: dict[str, tuple[float, float]] = {}

    def allow(self, key: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        tokens, seen = self._buckets.get(key, (self.burst, now))
        tokens = min(self.burst, tokens + (now - seen) * self.rate)
        allowed = tokens >= 1.0
        self._buckets[key] = (tokens - 1.0 if allowed else tokens, now)
        if len(self._buckets) > 20_000:
            # Adressen die weer een volle emmer zouden hebben hoeven we niet te onthouden.
            cutoff = now - self.burst / self.rate
            self._buckets = {k: v for k, v in self._buckets.items() if v[1] >= cutoff}
        return allowed


def client_ip(headers, peer: str | None, trust_proxy: bool) -> str:
    """Het adres van de bezoeker. Achter een proxy staat dat in een kop; die vertrouwen we alleen als dat is ingesteld."""
    if trust_proxy:
        forwarded = headers.get("fly-client-ip") or headers.get("x-forwarded-for", "").split(",")[0].strip()
        if forwarded:
            return forwarded
    return peer or "onbekend"


def page_kind(path: str) -> str | None:
    """De paginasoort voor de telling, of None voor adressen die geen pagina zijn."""
    parts = [p for p in path.split("/") if p]
    lang = "nl"
    if parts and parts[0] == "en":
        lang, parts = "en", parts[1:]
    first = parts[0] if parts else "kaart"
    if first in ("static", "api", "partials", "sitemaps", "healthz", "status") or "." in first:
        return None
    return f"{lang}:{first}"


class Visits:
    """Telt paginaweergaven per dag en paginasoort; zoekmachines en hulpprogramma's tellen niet mee."""

    def __init__(self) -> None:
        self.pending: Counter[tuple[str, str]] = Counter()

    def record(self, path: str, user_agent: str, now: float) -> None:
        kind = page_kind(path)
        if kind is None or not user_agent or BOTS.search(user_agent):
            return
        self.pending[(datetime.fromtimestamp(now, TZ).date().isoformat(), kind)] += 1

    def take(self) -> list[tuple[str, str, int]]:
        rows = [(day, kind, n) for (day, kind), n in self.pending.items()]
        self.pending.clear()
        return rows


class HeadAsGet:
    """Beantwoordt HEAD als GET zonder inhoud; zoekmachines en uptime-controles gebruiken HEAD."""

    def __init__(self, app, skip: tuple[str, ...] = ()) -> None:
        self.app = app
        self.skip = skip

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or scope["method"] != "HEAD" or scope["path"] in self.skip:
            await self.app(scope, receive, send)
            return

        async def bodiless(message) -> None:
            if message["type"] == "http.response.body":
                message = {**message, "body": b""}
            await send(message)

        await self.app({**scope, "method": "GET", "head": True}, receive, bodiless)
