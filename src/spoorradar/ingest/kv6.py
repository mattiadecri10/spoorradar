"""KV6-posities (BISON) van regionale vervoerders.

KV6 is de positiestroom voor bussen en trams. Arriva en Keolis leveren hun treinen in
dezelfde stroom: het `journeynumber` is dan het treinnummer. Posities staan in
Rijksdriehoekscoördinaten (rd-x, rd-y) en worden hier omgerekend naar WGS84.
"""

from __future__ import annotations

from ..models import GpsFix
from .infoplus import _int, epoch, parse_xml

POSITION_TYPES = ("ONROUTE", "ARRIVAL", "DEPARTURE", "ONSTOP")


def rd_to_wgs84(x: float, y: float) -> tuple[float, float]:
    """Benadering (Schreutelkamp en Strang van Hees), nauwkeurig tot enkele meters binnen Nederland."""
    dx = (x - 155000.0) * 1e-5
    dy = (y - 463000.0) * 1e-5
    lat = (3235.65389 * dy - 32.58297 * dx**2 - 0.24750 * dy**2 - 0.84978 * dx**2 * dy - 0.06550 * dy**3
           - 0.01709 * dx**2 * dy**2 - 0.00738 * dx + 0.00530 * dx**4 - 0.00039 * dx**2 * dy**3
           + 0.00033 * dx**4 * dy - 0.00012 * dx * dy)
    lon = (5260.52916 * dx + 105.94684 * dx * dy + 2.45656 * dx * dy**2 - 0.81885 * dx**3
           + 0.05594 * dx * dy**3 - 0.05607 * dx**3 * dy + 0.01199 * dy - 0.00256 * dx**3 * dy**2
           + 0.00128 * dx * dy**4 + 0.00022 * dy**2 - 0.00022 * dx**2 + 0.00026 * dx**5)
    return 52.15517440 + lat / 3600.0, 5.38720621 + lon / 3600.0


def parse_kv6(data: bytes, *, wanted: set[int] | None = None) -> list[GpsFix]:
    """Posities uit één KV6-bericht. Met `wanted` alleen ritnummers die een actieve trein kunnen zijn."""
    if wanted is not None and not wanted:
        return []
    root = parse_xml(data)
    fixes: list[GpsFix] = []
    for el in root.iter(*POSITION_TYPES):
        journey = _int(el.findtext("journeynumber"))
        if journey is None or (wanted is not None and journey not in wanted):
            continue
        x, y = _int(el.findtext("rd-x")), _int(el.findtext("rd-y"))
        if x is None or y is None or x <= 0 or y <= 0:
            continue
        ts = epoch(el.findtext("timestamp"))
        if ts is None:
            continue
        lat, lon = rd_to_wgs84(x, y)
        fixes.append(GpsFix(train_no=journey, lat=lat, lon=lon, ts=ts, source="kv6",
                            unit=el.findtext("vehiclenumber"), owner=el.findtext("dataownercode")))
    return fixes
