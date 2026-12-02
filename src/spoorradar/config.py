"""Instellingen, uit omgevingsvariabelen met verstandige standaardwaarden."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

INFOPLUS_URL = "tcp://pubsub.besteffort.ndovloket.nl:7664"
KV6_URL = "tcp://pubsub.besteffort.ndovloket.nl:7658"

ENV_DVS = "/RIG/InfoPlusDVSInterface4"
ENV_DAS = "/RIG/InfoPlusDASInterface4"
ENV_RIT = "/RIG/InfoPlusRITInterface5"
ENV_POS = "/RIG/NStreinpositiesInterface5"
ENV_STB = "/RIG/InfoPlusSTBInterface3"
ENV_TRB = "/RIG/InfoPlusTRBInterface3"

INFOPLUS_TOPICS = [ENV_DVS, ENV_DAS, ENV_RIT, ENV_POS, ENV_STB, ENV_TRB]
# KV6 is de bus- en tramstroom; regionale treinen van deze vervoerders zitten er ook in.
KV6_TOPICS = ["/ARR/KV6posinfo", "/KEOLIS/KV6posinfo", "/QBUZZ/KV6posinfo", "/CXX/KV6posinfo"]


ADSENSE_CLIENT = re.compile(r"ca-pub-\d{10,20}")


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    host: str
    port: int
    site_name: str
    base_url: str
    ingest: bool
    replay: Path | None
    replay_speed: float
    trust_proxy: bool = False
    # De uitgeverscode van Google AdSense (ca-pub-...); leeg betekent: geen advertenties.
    adsense_client: str = ""

    @property
    def db_path(self) -> Path:
        return self.data_dir / "spoorradar.sqlite"

    @property
    def geometry_dir(self) -> Path:
        return self.data_dir / "geometry"

    @property
    def capture_dir(self) -> Path:
        return self.data_dir / "capture"


def _flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on", "aan"}


def _adsense_client() -> str:
    raw = os.environ.get("SPOORRADAR_ADSENSE_CLIENT", "").strip()
    if raw and not ADSENSE_CLIENT.fullmatch(raw):
        raise ValueError("SPOORRADAR_ADSENSE_CLIENT moet de vorm ca-pub-<cijfers> hebben")
    return raw


def load() -> Settings:
    replay = os.environ.get("SPOORRADAR_REPLAY")
    return Settings(
        data_dir=Path(os.environ.get("SPOORRADAR_DATA_DIR", PROJECT_ROOT / "data")),
        host=os.environ.get("SPOORRADAR_HOST", "127.0.0.1"),
        port=int(os.environ.get("SPOORRADAR_PORT", "8010")),
        site_name=os.environ.get("SPOORRADAR_SITE_NAME", "Treinvertragingen.nl"),
        # Het publieke adres, voor canonieke links en sitemaps.
        base_url=os.environ.get("SPOORRADAR_BASE_URL", "http://127.0.0.1:8010").rstrip("/"),
        # Eén verbinding per datastroom is de fair-use-grens van de feed: zet dit uit
        # voor tests en voor een tweede lokale instantie.
        # Alleen aanzetten achter een proxy die het adres van de bezoeker doorgeeft (Fly, Cloudflare).
        trust_proxy=_flag("SPOORRADAR_TRUST_PROXY", False),
        adsense_client=_adsense_client(),
        ingest=_flag("SPOORRADAR_INGEST", True) and not replay,
        replay=Path(replay) if replay else None,
        replay_speed=float(os.environ.get("SPOORRADAR_REPLAY_SPEED", "1")),
    )
