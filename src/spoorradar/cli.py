"""Opdrachtregel: `spoorradar serve`, `spoorradar capture`, `spoorradar build-geometry`."""

from __future__ import annotations

import argparse
import asyncio
import logging
import time

from . import config


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="spoorradar")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("serve", help="start de server: luisteren, vastleggen en de website")

    p_cap = sub.add_parser("capture", help="neem echte feedberichten op")
    p_cap.add_argument("--seconds", type=float, default=600)
    p_cap.add_argument("--out", default=None)

    p_geo = sub.add_parser("build-geometry", help="download GTFS en bouw sporen en stations")
    p_geo.add_argument("--force-download", action="store_true")

    p_back = sub.add_parser("backfill", help="lees het archief van Rijden de Treinen in uit data/rdt")
    p_back.add_argument("--detail-since", default=None, help="bewaar ritdetail vanaf deze datum (JJJJ-MM-DD)")
    p_back.add_argument("--force", action="store_true")

    sub.add_parser("rollup", help="werk de dagcijfers uit eigen metingen en de lijst met trajecten bij")

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = config.load()

    if args.cmd == "serve":
        import uvicorn

        uvicorn.run("spoorradar.web.app:create_app", factory=True, host=settings.host, port=settings.port)
    elif args.cmd == "capture":
        from pathlib import Path

        from .ingest.capture import capture

        out = Path(args.out) if args.out else settings.capture_dir / f"capture-{time.strftime('%Y%m%d-%H%M%S')}.jsonl.gz"
        counts = asyncio.run(capture(out, args.seconds))
        print(f"opgeslagen in {out}")
        for env, n in counts.most_common():
            print(f"{n:7d}  {env}")
    elif args.cmd == "backfill":
        from .backfill.rdt import backfill, year_summary

        for result in backfill(settings.db_path, settings.data_dir / "rdt", args.detail_since, args.force):
            print(result)
        print("jaar, aankomsten, % < 3 min, % < 5 min, % uitval, dagen")
        for row in year_summary(settings.db_path):
            print(row)
    elif args.cmd == "rollup":
        from .stats.rollup import build_route_pairs, merge_replacement_series, rollup_recent
        from .store.db import Store

        store = Store(settings.db_path)
        now = int(time.time())
        print("vervangende treinen samengevoegd:", merge_replacement_series(store.conn))
        print("aankomsten per dag:", rollup_recent(store.conn, now))
        print("trajecten:", build_route_pairs(store.conn, time.strftime("%Y-%m-%d")))
        store.close()
    elif args.cmd == "build-geometry":
        from .geometry.build import build

        print(build(settings.data_dir, force_download=args.force_download))


if __name__ == "__main__":
    main()
