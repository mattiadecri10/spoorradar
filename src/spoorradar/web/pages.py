"""HTML-pagina's: de kaartpagina en de fragmenten voor het detailpaneel."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import i18n
from .api import moment
from .urls import url
from .views import board_rows, delay_min, hm, train_view

router = APIRouter()

WEB_DIR = Path(__file__).parent
MANIFEST = WEB_DIR / "static" / "dist" / "manifest.json"

env = Environment(loader=FileSystemLoader(WEB_DIR / "templates"), autoescape=select_autoescape(["html"]),
                  trim_blocks=True, lstrip_blocks=True)
env.filters["hm"] = hm
env.filters["delay_min"] = delay_min

_manifest_cache: tuple[float, dict] | None = None


def assets() -> dict[str, str]:
    """Paden van de gebouwde kaart-app; opnieuw gelezen zodra `pnpm build` ze vervangt."""
    global _manifest_cache
    try:
        mtime = MANIFEST.stat().st_mtime
    except FileNotFoundError:
        return {}
    if _manifest_cache is None or _manifest_cache[0] != mtime:
        raw = json.loads(MANIFEST.read_text(encoding="utf-8"))
        _manifest_cache = (mtime, {key: f"/static/{value}" for key, value in raw.items()})
    return _manifest_cache[1]


def _lang(value: str | None) -> str:
    return value if value in i18n.LANGS else "nl"


def _render(name: str, lang: str, status: int = 200, **context) -> HTMLResponse:
    def t(key: str, **values) -> str:
        return i18n.t(key, lang, **values)

    html = env.get_template(name).render(lang=lang, t=t, train_type=lambda n: i18n.train_type(n, lang), **context)
    return HTMLResponse(html, status_code=status, headers={"Cache-Control": "no-store"})


def _script_json(value: dict) -> str:
    """JSON dat veilig in een <script>-blok kan staan."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def _map_page(request: Request, lang: str) -> HTMLResponse:
    ctx = request.app.state.ctx
    files = assets()
    if ctx.hub.version == 0:
        ctx.hub.refresh()
    config = {
        "lang": lang,
        "texts": i18n.client_texts(lang),
        "maplibre": files.get("maplibre", ""),
        "initial": json.loads(ctx.hub.payload),
    }
    # Namen van de stations in de eerste treinlijst, zodat die meteen compleet op het scherm staat
    # en niet opnieuw wordt getekend zodra de volledige stationslijst binnen is.
    snap = config["initial"]
    codes = {code for row in snap.get("trains", []) for code in row[9:12]} | {
        code for row in snap.get("cancelled", []) for code in row[3:5]}
    names = {}
    for code in codes:
        station = ctx.tracks.stations.get(code) or ctx.state.station_names.get(code)
        if station is not None:
            names[code] = station.name
    config["names"] = names
    return _render("map.html", lang, site_name=ctx.settings.site_name, adsense=ctx.settings.adsense_client, assets=files, config_json=_script_json(config),
                   nonce=request.state.nonce, other_lang_url="/en/" if lang == "nl" else "/",
                   path="/" if lang == "nl" else "/en/", base_url=ctx.settings.base_url,
                   u=lambda name, *parts: url(lang, name, *parts))


@router.get("/", response_class=HTMLResponse)
def home(request: Request) -> HTMLResponse:
    return _map_page(request, "nl")


@router.get("/en/", response_class=HTMLResponse)
def home_en(request: Request) -> HTMLResponse:
    return _map_page(request, "en")


@router.get("/partials/train/{train_no}", response_class=HTMLResponse)
def train_partial(train_no: int, request: Request, lang: str = "nl", bare: bool = False, date: str | None = None,
                  m: int | None = None) -> HTMLResponse:
    ctx = request.app.state.ctx
    lang = _lang(lang)
    state, now = moment(ctx, date, m)
    svc = state.find(train_no, now)
    if svc is None or not svc.stops:
        return _render("partials/train.html", lang, status=404, train=None, nr=train_no)
    return _render("partials/train.html", lang, train=train_view(state, svc, now), nr=train_no, bare=bare)


@router.get("/partials/station/{code}", response_class=HTMLResponse)
def station_partial(code: str, request: Request, lang: str = "nl", bare: bool = False, date: str | None = None,
                    m: int | None = None) -> HTMLResponse:
    ctx = request.app.state.ctx
    lang = _lang(lang)
    code = code.upper()
    station = ctx.tracks.stations.get(code)
    known = ctx.state.station_names.get(code)
    name = station.name if station else (known.name if known else None)
    if name is None:
        return _render("partials/station.html", lang, status=404, station_name=None, code=code)
    state, now = moment(ctx, date, m)
    board = state.board(code, now)
    return _render("partials/station.html", lang, station_name=name, code=code, bare=bare,
                   departures=board_rows(board["departures"], kind="dep"),
                   arrivals=board_rows(board["arrivals"], kind="arr"))


@router.get("/partials/disruption/{ident}", response_class=HTMLResponse)
def disruption_partial(ident: str, request: Request, lang: str = "nl") -> HTMLResponse:
    ctx = request.app.state.ctx
    lang = _lang(lang)
    item = next((d for d in ctx.state.disruption_list() if d["id"] == ident), None)
    if item is not None:
        names = ctx.tracks.stations
        item = {**item, "stations": [(code, names[code].name) for code in item["section"] if code in names]}
    return _render("partials/disruption.html", lang, status=200 if item else 404, item=item)
