"""ZeroMQ-abonnement op een GOVI/NDOV-datastroom.

De feed is publish/subscribe: elk bericht heeft een envelope (onderwerp) en een
gzip-gecomprimeerde XML-inhoud. Valt de verbinding stil, dan merkt ZeroMQ dat niet
altijd zelf; daarom verbinden we opnieuw na een periode zonder berichten.
"""

from __future__ import annotations

import asyncio
import logging
import zlib
from collections.abc import AsyncIterator

import zmq
import zmq.asyncio

log = logging.getLogger(__name__)


class FeedSubscriber:
    def __init__(self, url: str, topics: list[str], *, name: str, silence_timeout: float = 90.0) -> None:
        self.url = url
        self.topics = topics
        self.name = name
        self.silence_timeout = silence_timeout
        self.reconnects = 0

    async def messages(self) -> AsyncIterator[tuple[str, bytes]]:
        """Levert (envelope, uitgepakte inhoud) en blijft dat doen over herverbindingen heen."""
        ctx = zmq.asyncio.Context.instance()
        backoff = 1.0
        while True:
            sock = ctx.socket(zmq.SUB)
            sock.setsockopt(zmq.LINGER, 0)
            sock.setsockopt(zmq.RCVHWM, 20000)
            sock.setsockopt(zmq.TCP_KEEPALIVE, 1)
            sock.setsockopt(zmq.TCP_KEEPALIVE_IDLE, 60)
            for topic in self.topics:
                sock.setsockopt(zmq.SUBSCRIBE, topic.encode("ascii"))
            sock.connect(self.url)
            log.info("%s: verbonden met %s", self.name, self.url)
            try:
                while True:
                    if not await sock.poll(timeout=int(self.silence_timeout * 1000)):
                        log.warning("%s: %.0f s stil, opnieuw verbinden", self.name, self.silence_timeout)
                        break
                    parts = await sock.recv_multipart()
                    backoff = 1.0
                    envelope = parts[0].decode("ascii", "replace")
                    try:
                        body = _inflate(parts[-1])
                    except ValueError:
                        log.warning("te groot bericht op %s overgeslagen", envelope)
                        continue
                    yield envelope, body
            finally:
                sock.close(0)
            self.reconnects += 1
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30.0)


MAX_MESSAGE_BYTES = 8 * 1024 * 1024  # een bericht is hooguit enkele honderden kB; meer is geen echt bericht


def _inflate(payload: bytes) -> bytes:
    """Pakt een gzip-bericht uit, met een bovengrens zodat een kwaadaardig bericht het geheugen niet vult."""
    if payload[:2] != b"\x1f\x8b":
        return payload
    try:
        unpacker = zlib.decompressobj(wbits=31)
        data = unpacker.decompress(payload, MAX_MESSAGE_BYTES)
    except zlib.error:
        return payload
    if unpacker.unconsumed_tail:
        raise ValueError("bericht is uitgepakt groter dan de bovengrens")
    return data
