"""Neemt echte feedberichten op, als testmateriaal en om af te spelen tijdens ontwikkeling.

Formaat: gzip met één JSON-regel per bericht: {"t": epoch, "env": envelope, "xml": inhoud}.
"""

from __future__ import annotations

import asyncio
import gzip
import json
import time
from collections import Counter
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

from .. import config
from .zmq_client import FeedSubscriber


async def capture(out: Path, seconds: float) -> Counter[str]:
    out.parent.mkdir(parents=True, exist_ok=True)
    counts: Counter[str] = Counter()
    deadline = time.time() + seconds
    subs = [
        FeedSubscriber(config.INFOPLUS_URL, config.INFOPLUS_TOPICS, name="infoplus"),
        FeedSubscriber(config.KV6_URL, config.KV6_TOPICS, name="kv6"),
    ]
    with gzip.open(out, "wt", encoding="utf-8") as fh:

        async def pump(sub: FeedSubscriber) -> None:
            async for env, data in sub.messages():
                fh.write(json.dumps({"t": round(time.time(), 3), "env": env, "xml": data.decode("utf-8", "replace")}))
                fh.write("\n")
                counts[env] += 1
                if time.time() >= deadline:
                    return

        tasks = [asyncio.create_task(pump(s)) for s in subs]
        try:
            await asyncio.wait(tasks, timeout=seconds + 5)
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    return counts


def read_capture(path: Path) -> Iterator[tuple[float, str, bytes]]:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            yield rec["t"], rec["env"], rec["xml"].encode("utf-8")


async def replay(path: Path, speed: float = 1.0) -> AsyncIterator[tuple[float, str, bytes]]:
    """Speelt een opname af met de oorspronkelijke tussenpozen (gedeeld door `speed`).

    Levert (oorspronkelijk tijdstip, envelope, inhoud). `speed` <= 0 speelt zonder wachten.
    """
    first_t: float | None = None
    start = time.monotonic()
    for t, env, data in read_capture(path):
        if first_t is None:
            first_t = t
        if speed > 0:
            wait = (t - first_t) / speed - (time.monotonic() - start)
            if wait > 0:
                await asyncio.sleep(wait)
        yield t, env, data
