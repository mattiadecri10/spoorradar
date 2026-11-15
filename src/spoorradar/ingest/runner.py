"""Koppelt de datastromen aan de live toestand en telt wat er binnenkomt."""

from __future__ import annotations

import logging
import time
from collections import Counter
from pathlib import Path

from .. import config
from ..state.live import LiveState
from . import infoplus
from .capture import replay
from .kv6 import parse_kv6
from .zmq_client import FeedSubscriber

log = logging.getLogger(__name__)


class Clock:
    """Wandklok, die bij het afspelen van een opname meeloopt met de tijd van de berichten."""

    def __init__(self) -> None:
        self.offset = 0.0

    def now(self) -> float:
        return time.time() + self.offset

    def sync_to(self, t: float) -> None:
        self.offset = t - time.time()


class IngestStats:
    def __init__(self) -> None:
        self.minutes: Counter[tuple[int, str]] = Counter()
        self.totals: Counter[str] = Counter()
        self.last_seen: dict[str, float] = {}
        self.errors = 0
        self.started = time.time()

    def record(self, envelope: str, t: float) -> None:
        self.minutes[(int(t // 60) * 60, envelope)] += 1
        self.totals[envelope] += 1
        self.last_seen[envelope] = t

    def take_finished(self, now: float) -> list[tuple[int, str, int]]:
        """Tellingen van afgesloten minuten, klaar om weg te schrijven."""
        current = int(now // 60) * 60
        done = [(minute, env, n) for (minute, env), n in self.minutes.items() if minute < current]
        for minute, env, _ in done:
            del self.minutes[(minute, env)]
        return done


class Ingest:
    def __init__(self, state: LiveState, clock: Clock, stats: IngestStats | None = None) -> None:
        self.state = state
        self.clock = clock
        self.stats = stats or IngestStats()
        self._kv6_wanted: set[int] = set()
        self._kv6_refreshed = 0.0

    def handle(self, envelope: str, data: bytes, t: float | None = None) -> None:
        self.stats.record(envelope, self.clock.now() if t is None else t)
        try:
            self._dispatch(envelope, data)
        except Exception:  # één kapot bericht mag de stroom niet stoppen
            self.stats.errors += 1
            if self.stats.errors <= 20 or self.stats.errors % 500 == 0:
                log.exception("bericht van %s niet verwerkt", envelope)

    def _dispatch(self, envelope: str, data: bytes) -> None:
        state = self.state
        if envelope == config.ENV_RIT:
            msg = infoplus.parse_journey(data)
            if msg is not None:
                state.apply_journey(msg)
        elif envelope == config.ENV_DVS:
            board = infoplus.parse_departure(data)
            if board is not None:
                state.apply_board(board)
        elif envelope == config.ENV_DAS:
            board = infoplus.parse_arrival(data)
            if board is not None:
                state.apply_board(board)
        elif envelope == config.ENV_POS:
            state.apply_fixes(infoplus.parse_positions(data))
        elif envelope in (config.ENV_STB, config.ENV_TRB):
            disruption = infoplus.parse_disruption(data)
            if disruption is not None:
                state.apply_disruption(disruption)
        elif envelope.endswith("/KV6posinfo"):
            now = self.clock.now()
            if now - self._kv6_refreshed > 30:
                self._kv6_wanted = state.kv6_candidates()
                self._kv6_refreshed = now
            state.apply_fixes(parse_kv6(data, wanted=self._kv6_wanted))

    async def run_infoplus(self) -> None:
        sub = FeedSubscriber(config.INFOPLUS_URL, config.INFOPLUS_TOPICS, name="infoplus")
        async for envelope, data in sub.messages():
            self.handle(envelope, data)

    async def run_kv6(self) -> None:
        sub = FeedSubscriber(config.KV6_URL, config.KV6_TOPICS, name="kv6")
        async for envelope, data in sub.messages():
            self.handle(envelope, data)

    async def run_replay(self, path: Path, speed: float = 1.0) -> None:
        log.info("opname afspelen: %s (snelheid %s)", path, speed)
        async for t, envelope, data in replay(path, speed):
            self.clock.sync_to(t)
            self.handle(envelope, data, t)
        log.info("opname afgespeeld")
