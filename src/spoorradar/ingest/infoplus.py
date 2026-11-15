"""Parsers voor de InfoPlus-berichten van NS (via GOVI/NDOV).

- DVS: vertrek van één trein op één station.
- DAS: aankomst van één trein op één station.
- RIT: de hele rit met alle stations.
- Treinposities: GPS van alle NS-treinen in één bericht.
- STB en TRB: verstoringsberichten.

De berichten zijn XML met wisselende namespaces; die halen we eraf zodat we op elementnaam kunnen zoeken.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

from lxml import etree

from ..models import BoardMsg, DisruptionMsg, GpsFix, JourneyMsg, MaterialUnit, StationRef, StopUpdate

_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, remove_comments=True, remove_pis=True)
_DURATION = re.compile(r"^(-)?P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)(?:\.\d+)?S)?)?$")

# WijzigingType-codes die betekenen dat de trein (of dit station) vervalt. Bron: docs/infoplus-notes.md.
CANCEL_CHANGES = frozenset({32})
BUS_TYPE_MARKERS = ("bus",)


def parse_xml(data: bytes) -> etree._Element:
    root = etree.fromstring(data, _PARSER)
    for el in root.iter():
        tag = el.tag
        if isinstance(tag, str) and tag.startswith("{"):
            el.tag = tag.rpartition("}")[2]
    return root


def epoch(text: str | None) -> int | None:
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.strip())
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return int(dt.timestamp())


def duration_s(text: str | None) -> int | None:
    """ISO-8601-duur naar seconden, bijvoorbeeld PT1M26S -> 86."""
    if not text:
        return None
    m = _DURATION.match(text.strip())
    if not m:
        return None
    sign, days, hours, minutes, seconds = m.groups()
    total = int(days or 0) * 86400 + int(hours or 0) * 3600 + int(minutes or 0) * 60 + int(seconds or 0)
    return -total if sign else total


def _int(text: str | None) -> int | None:
    try:
        return int(text) if text is not None and text.strip() != "" else None
    except ValueError:
        return None


def _float(text: str | None) -> float | None:
    try:
        return float(text) if text is not None and text.strip() != "" else None
    except ValueError:
        return None


def _find(root: etree._Element, name: str) -> etree._Element | None:
    if root.tag == name:
        return root
    return next(root.iter(name), None)


def _pair(parent: etree._Element, name: str) -> tuple[etree._Element | None, etree._Element | None]:
    """(gepland, actueel) voor een element dat met InfoStatus twee keer voorkomt."""
    planned = actual = None
    for el in parent.findall(name):
        status = el.get("InfoStatus")
        if status == "Gepland":
            planned = el
        elif status == "Actueel":
            actual = el
        elif planned is None:
            planned = el
    return planned, actual if actual is not None else planned


def _text(el: etree._Element | None) -> str | None:
    if el is None or el.text is None:
        return None
    return el.text.strip() or None


def _station(el: etree._Element | None) -> StationRef | None:
    if el is None:
        return None
    code = (el.findtext("StationCode") or "").strip().upper()
    if not code:
        return None
    name = el.findtext("LangeNaam") or el.findtext("MiddelNaam") or el.findtext("KorteNaam") or code
    return StationRef(code=code, name=name.strip(), short=_text(el.find("KorteNaam")), uic=_text(el.find("UICCode")),
                      kind=_int(el.findtext("Type")))


def _platform(el: etree._Element | None) -> str | None:
    if el is None:
        return None
    number = (el.findtext("SpoorNummer") or "").strip()
    if not number:
        return None
    return number + (el.findtext("SpoorFase") or "").strip()


def _changes(parent: etree._Element) -> list[int]:
    out: list[int] = []
    for el in parent.iter("WijzigingType"):
        value = _int(el.text)
        if value is not None and value not in out:
            out.append(value)
    return out


def _unit_number(el: etree._Element) -> str | None:
    ident = _text(el.find("MaterieelDeelID"))
    if ident:
        return ident.lstrip("0") or ident
    raw = _text(el.find("MaterieelNummer"))
    if raw:
        parts = raw.split("-")
        core = parts[1] if len(parts) == 3 else raw
        return core.lstrip("0") or core
    return None


def _material(parent: etree._Element) -> list[MaterialUnit]:
    units: list[MaterialUnit] = []
    for el in list(parent.findall("MaterieelDeel")) + list(parent.findall("MaterieelDeelDVS")):
        units.append(MaterialUnit(
            kind=_text(el.find("MaterieelDeelSoort")) or _text(el.find("MaterieelSoort")),
            designation=_text(el.find("MaterieelDeelAanduiding")) or _text(el.find("MaterieelAanduiding")),
            number=_unit_number(el),
            length_cm=_int(el.findtext("MaterieelDeelLengte")) or _int(el.findtext("MaterieelLengte")),
        ))
    return units


def _journey_stop(el: etree._Element) -> StopUpdate | None:
    station = _station(el.find("Station"))
    if station is None:
        return None
    arr_p, arr_a = _pair(el, "AankomstTijd")
    dep_p, dep_a = _pair(el, "VertrekTijd")
    stopt_p, stopt_a = _pair(el, "Stopt")
    aplat_p, aplat_a = _pair(el, "TreinAankomstSpoor")
    dplat_p, dplat_a = _pair(el, "TreinVertrekSpoor")
    stops_planned = (_text(stopt_p) or "J") == "J"
    stops_actual = (_text(stopt_a) or ("J" if stops_planned else "N")) == "J"
    return StopUpdate(
        station=station,
        arr_planned=epoch(_text(arr_p)), arr_actual=epoch(_text(arr_a)),
        arr_delay=duration_s(el.findtext("ExacteAankomstVertraging")),
        dep_planned=epoch(_text(dep_p)), dep_actual=epoch(_text(dep_a)),
        dep_delay=duration_s(el.findtext("ExacteVertrekVertraging")),
        stops_planned=stops_planned, stops_actual=stops_actual,
        arr_platform_planned=_platform(aplat_p), arr_platform_actual=_platform(aplat_a),
        dep_platform_planned=_platform(dplat_p), dep_platform_actual=_platform(dplat_a),
        stop_type=_text(el.find("StationnementType")),
        material=_material(el),
        changes=[c for c in (_int(w.findtext("WijzigingType")) for w in el.findall("Wijziging")) if c is not None],
    )


def parse_journey(data: bytes) -> JourneyMsg | None:
    root = parse_xml(data)
    product = _find(root, "ReisInformatieProductRitInfo")
    info = _find(root, "RitInfo")
    if product is None or info is None:
        return None
    train_no = _int(info.findtext("TreinNummer"))
    service_date = (info.findtext("TreinDatum") or "").strip()
    if train_no is None or not service_date:
        return None
    parts = list(info.iter("LogischeRitDeel"))
    # Een rit kan uit meerdere delen bestaan (vleugeltreinen). Het deel met het eigen
    # treinnummer is de rit zelf; anders nemen we het langste deel.
    main = next((p for p in parts if (p.findtext("LogischeRitDeelNummer") or "").strip() == str(train_no)), None)
    if main is None and parts:
        main = max(parts, key=lambda p: len(p.findall("LogischeRitDeelStation")))
    stops: list[StopUpdate] = []
    if main is not None:
        for el in main.findall("LogischeRitDeelStation"):
            stop = _journey_stop(el)
            if stop is not None:
                stops.append(stop)
    kind = info.find("TreinSoort")
    train_changes = [c for c in (_int(w.findtext("WijzigingType")) for w in info.findall("Wijziging")) if c is not None]
    if main is not None:
        train_changes += [c for c in (_int(w.findtext("WijzigingType")) for w in main.findall("Wijziging"))
                          if c is not None and c not in train_changes]
    return JourneyMsg(
        ts=epoch(product.get("TimeStamp")) or 0,
        service_date=service_date,
        train_no=train_no,
        type_code=kind.get("Code") if kind is not None else None,
        type_name=_text(kind),
        operator=_text(info.find("Vervoerder")),
        stops=stops,
        changes=train_changes,
        parts=len(parts),
    )


def _board(data: bytes, *, kind: str) -> BoardMsg | None:
    root = parse_xml(data)
    if kind == "dep":
        product, state, train_tag = "ReisInformatieProductDVS", "DynamischeVertrekStaat", "Trein"
        time_tag, delay_tag, plat_tag, end_tag = "VertrekTijd", "ExacteVertrekVertraging", "TreinVertrekSpoor", "TreinEindBestemming"
    else:
        product, state, train_tag = "ReisInformatieProductDAS", "DynamischeAankomstStaat", "TreinAankomst"
        time_tag, delay_tag, plat_tag, end_tag = "AankomstTijd", "ExacteAankomstVertraging", "TreinAankomstSpoor", "TreinHerkomst"
    prod = _find(root, product)
    st = _find(root, state)
    if prod is None or st is None:
        return None
    train = st.find(train_tag)
    station = _station(st.find("RitStation"))
    if train is None or station is None:
        return None
    train_no = _int(train.findtext("TreinNummer"))
    service_date = (st.findtext("RitDatum") or "").strip()
    if train_no is None or not service_date:
        return None
    planned, actual = _pair(train, time_tag)
    plat_p, plat_a = _pair(train, plat_tag)
    _, end_actual = _pair(train, end_tag)
    type_el = train.find("TreinSoort")
    material: list[MaterialUnit] = []
    for wing in train.findall("TreinVleugel"):
        material += _material(wing)
    return BoardMsg(
        kind=kind,
        ts=epoch(prod.get("TimeStamp")) or 0,
        service_date=service_date,
        train_no=train_no,
        station=station,
        type_code=type_el.get("Code") if type_el is not None else None,
        type_name=_text(type_el),
        operator=_text(train.find("Vervoerder")),
        line=_text(train.find("LijnNummer")),
        status=_int(train.findtext("TreinStatus")),
        planned=epoch(_text(planned)),
        actual=epoch(_text(actual)),
        delay=duration_s(train.findtext(delay_tag)),
        platform_planned=_platform(plat_p),
        platform_actual=_platform(plat_a),
        other_end=_station(end_actual),
        changes=_changes(train),
        material=material,
    )


def parse_departure(data: bytes) -> BoardMsg | None:
    return _board(data, kind="dep")


def parse_arrival(data: bytes) -> BoardMsg | None:
    return _board(data, kind="arr")


def parse_positions(data: bytes) -> list[GpsFix]:
    """Eén fix per trein: het materieeldeel met de meest recente geldige GPS-tijd."""
    root = parse_xml(data)
    fixes: list[GpsFix] = []
    for loc in root.iter("TreinLocation"):
        train_no = _int(loc.findtext("TreinNummer"))
        if train_no is None:
            continue
        best: GpsFix | None = None
        for unit in loc.findall("TreinMaterieelDelen"):
            lat, lon = _float(unit.findtext("Latitude")), _float(unit.findtext("Longitude"))
            ts = epoch(unit.findtext("GpsDatumTijd"))
            if lat is None or lon is None or ts is None or not (45.0 < lat < 56.0 and 0.0 < lon < 12.0):
                continue
            if best is None or ts > best.ts:
                best = GpsFix(train_no=train_no, lat=lat, lon=lon, ts=ts, source="ns",
                              speed_kmh=_float(unit.findtext("Snelheid")), unit=_text(unit.find("MaterieelDeelNummer")))
        if best is not None:
            fixes.append(best)
    return fixes


def parse_disruption(data: bytes) -> DisruptionMsg | None:
    root = parse_xml(data)
    body = _find(root, "VerstoringStationBericht")
    kind = "station"
    if body is None:
        body = _find(root, "VerstoringTreinserieBericht")
        kind = "series"
    if body is None:
        return None
    raw: dict[str, str] = {}
    for el in body.iter():
        if len(el) == 0 and el.text and el.text.strip():
            raw.setdefault(el.tag, el.text.strip())
    ident = raw.get("publicatieId") or ""
    if not ident:
        return None
    # Waar de verstoring ligt staat onder baanvakBeperkingen. Het station waarvoor het bericht is
    # gepubliceerd (publicatieStation) zegt alleen op welk vertrekbord de melding verschijnt.
    core: list[str] = []
    section: list[str] = []
    for el in body.iter("stationCode"):
        group = el.getparent().getparent() if el.getparent() is not None else None
        if group is None or el.getparent().tag != "stations" or not el.text:
            continue
        outer = group.getparent()
        if outer is None or outer.tag != "baanvakBeperkingen":
            continue
        target = core if group.tag == "beperkingen" else section if group.tag == "trajecten" else None
        code = el.text.strip().upper()
        if target is not None and code not in target:
            target.append(code)
    return DisruptionMsg(core=core, section=section,
        kind=kind, ident=ident, dossier=raw.get("dossierNummer"), publication_type=raw.get("publicatieType"),
        ts=epoch(raw.get("publicatieTijdstip")), valid_until=epoch(raw.get("publicatieGeldigheidTijdstip")),
        subject=None, raw=raw,
    )


def is_bus(type_name: str | None, type_code: str | None = None) -> bool:
    name = (type_name or "").lower()
    return any(marker in name for marker in BUS_TYPE_MARKERS)
