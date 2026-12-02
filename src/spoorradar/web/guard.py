"""Bescherming en meting aan de voordeur: een aanvraaglimiet per bezoeker en een telling van paginaweergaven.

Beide werken zonder cookies. De limiet onthoudt een IP-adres alleen kort in het geheugen;
de telling bewaart geen adres, alleen het aantal weergaven per dag en paginasoort.
"""

from __future__ import annotations

import ipaddress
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


# De adresreeksen van Cloudflare (https://www.cloudflare.com/ips/, stand 01-12-2026).
CLOUDFLARE_NETWORKS = tuple(ipaddress.ip_network(net) for net in (
    "173.245.48.0/20", "103.21.244.0/22", "103.22.200.0/22", "103.31.4.0/22", "141.101.64.0/18",
    "108.162.192.0/18", "190.93.240.0/20", "188.114.96.0/20", "197.234.240.0/22", "198.41.128.0/17",
    "162.158.0.0/15", "104.16.0.0/13", "104.24.0.0/14", "172.64.0.0/13", "131.0.72.0/22",
    "2400:cb00::/32", "2606:4700::/32", "2803:f800::/32", "2405:b500::/32", "2405:8100::/32",
    "2a06:98c0::/29", "2c0f:f248::/32",
))


def _from_cloudflare(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return any(ip in net for net in CLOUDFLARE_NETWORKS)


def client_ip(headers, peer: str | None, trust_proxy: bool) -> str:
    """Het adres van de bezoeker. Achter een proxy staat dat in een kop; die vertrouwen we alleen als dat is ingesteld.

    Komt de aanvraag via Cloudflare, dan is het adres dat Fly ziet dat van Cloudflare en staat de bezoeker in
    `cf-connecting-ip`. Die kop telt alleen als de afzender echt Cloudflare is; anders kan iedereen hem zelf zetten.
    """
    if trust_proxy:
        forwarded = headers.get("fly-client-ip") or headers.get("x-forwarded-for", "").split(",")[0].strip()
        visitor = headers.get("cf-connecting-ip", "").strip()
        if visitor and _from_cloudflare(forwarded):
            return visitor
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


def content_security_policy(nonce: str, ads: bool) -> str:
    """Wat een pagina mag laden. Zonder advertenties alleen eigen bestanden en de kaarttegels.

    Advertenties van Google komen van wisselende adressen en in kaders. Dan vertrouwen we scripts op de
    eenmalige code van deze pagina (`strict-dynamic`): het advertentiescript mag zijn eigen scripts laden,
    maar een ingevoegd script zonder die code niet.
    """
    if ads:
        sources = (
            f"script-src 'nonce-{nonce}' 'strict-dynamic' 'unsafe-inline' https:; "
            "img-src 'self' data: blob: https:; connect-src 'self' https:; frame-src https:; "
        )
    else:
        sources = (
            f"script-src 'self' 'nonce-{nonce}'; "
            "img-src 'self' data: blob: https://tiles.openfreemap.org; "
            "connect-src 'self' https://tiles.openfreemap.org; "
        )
    return (
        "default-src 'self'; " + sources + "style-src 'self' 'unsafe-inline'; "
        "worker-src 'self' blob:; font-src 'self'; object-src 'none'; form-action 'self'; "
        "frame-ancestors 'none'; base-uri 'self'"
    )
