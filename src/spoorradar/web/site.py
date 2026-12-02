"""De inhoudspagina's: vertragingen nu, punctualiteit, stations, trajecten, treinseries, vervoerders, storingen.

Elke pagina bestaat in het Nederlands en Engels; de adressen staan in `urls.py`.
"""

from __future__ import annotations

import inspect
import json
import re
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response

from ..models import delay_class, series_of
from ..stats.queries import Agg
from . import charts, i18n, refund
from .fmt import Fmt
from .pages import _script_json, assets, env
from .urls import LANGS, operator_brand, operator_name, operator_slug, slugify, url
from .views import board_rows, hm, train_view

router = APIRouter()
TZ = ZoneInfo("Europe/Amsterdam")
INDEXED_ROUTES = 500    # zoveel trajecten mogen zoekmachines opnemen
FULL_DAY = 0.95         # meetdekking waarboven een zelf gemeten dag als volledig geldt


# --- hulpmiddelen ---------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Place:
    code: str
    name: str
    slug: str
    lat: float | None = None
    lon: float | None = None


class Directory:
    """Alle bekende stations met hun naam en adres."""

    def __init__(self, ctx) -> None:
        names: dict[str, str] = dict(ctx.stats.station_names())
        names.update({code: ref.name for code, ref in ctx.state.station_names.items()})
        names.update({code: st.name for code, st in ctx.tracks.stations.items()})
        self.by_code: dict[str, Place] = {}
        self.by_slug: dict[str, Place] = {}
        for code, name in sorted(names.items(), key=lambda item: (item[1], item[0])):
            slug = slugify(name) or code.lower()
            if slug in self.by_slug:
                slug = f"{slug}-{code.lower()}"
            st = ctx.tracks.stations.get(code)
            place = Place(code, name, slug, st.lat if st else None, st.lon if st else None)
            self.by_code[code] = place
            self.by_slug[slug] = place
        self.built = time.monotonic()

    def name(self, code: str | None) -> str:
        place = self.by_code.get(code or "")
        return place.name if place else (code or "")

    def find(self, text: str) -> Place | None:
        text = text.strip()
        key = slugify(text)
        return self.by_slug.get(key) or self.by_code.get(text.upper()) or next(
            (p for p in self.by_code.values() if slugify(p.name) == key), None)


def directory(ctx) -> Directory:
    current = getattr(ctx, "_directory", None)
    size = len(ctx.state.station_names) + len(ctx.tracks.stations)
    if current is None or time.monotonic() - current.built > 3600 or getattr(ctx, "_directory_size", -1) != size:
        current = Directory(ctx)
        ctx._directory = current
        ctx._directory_size = size
    return current


def _now(ctx) -> int:
    return int(ctx.clock.now())


def _today(ctx) -> date:
    return datetime.fromtimestamp(ctx.clock.now(), TZ).date()


def _window(ctx) -> tuple[str, str] | None:
    """De laatste 365 dagen waarover cijfers bestaan."""
    rng = ctx.stats.date_range()
    if rng is None:
        return None
    end = date.fromisoformat(rng[1])
    return (end - timedelta(days=364)).isoformat(), rng[1]


def _before(start: str, end: str) -> tuple[str, str]:
    """De even lange periode direct voor (start, end)."""
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    span = (b - a).days + 1
    return (a - timedelta(days=span)).isoformat(), (a - timedelta(days=1)).isoformat()


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days + 1


def _diff(a: float | None, b: float | None) -> float | None:
    return a - b if a is not None and b is not None else None


def render(request: Request, lang: str, template: str, *, name: str, parts: tuple = (), title: str, description: str,
           crumbs: list[tuple[str, str]] | None = None, graph: list[dict] | None = None, noindex: bool = False,
           status: int = 200, live: bool = False, **context) -> HTMLResponse:
    ctx = request.app.state.ctx
    base = ctx.settings.base_url
    other = "en" if lang == "nl" else "nl"

    def L(nl: str, en: str) -> str:
        return nl if lang == "nl" else en

    def u(page: str, *page_parts) -> str:
        return url(lang, page, *page_parts)

    trail = [(L("Kaart", "Map"), u("map")), *(crumbs or [])]
    nodes = [{
        "@type": "BreadcrumbList",
        "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": label, "item": base + href}
                            for i, (label, href) in enumerate(trail)],
    }, *(graph or [])]
    html = env.get_template(f"site/{template}").render(
        lang=lang, L=L, u=u, f=Fmt(lang), t=lambda key, **values: i18n.t(key, lang, **values),
        train_type=lambda value: i18n.train_type(value, lang),
        site_name=ctx.settings.site_name, adsense=ctx.settings.adsense_client, assets=assets(),
        nonce=request.state.nonce,
        title=title, description=description, crumbs=trail, noindex=noindex, active=name,
        canonical=base + url(lang, name, *parts),
        alternates={code: base + url(code, name, *parts) for code in LANGS},
        other_lang=other, other_url=url(other, name, *parts),
        jsonld=_script_json({"@context": "https://schema.org", "@graph": nodes}),
        heat_step=charts.heat_step, operator_name=operator_name, operator_slug=operator_slug, **context)
    # Altijd opnieuw opvragen: de pagina verwijst naar bestanden met een hash, die na een nieuwe versie verdwijnen.
    cache = "no-store" if live else "no-cache"
    return HTMLResponse(html, status_code=status, headers={"Cache-Control": cache})


def not_found(request: Request, lang: str, what: str = "") -> HTMLResponse:
    title = "Pagina niet gevonden" if lang == "nl" else "Page not found"
    return render(request, lang, "error.html", name="map", title=title, description=title, noindex=True, status=404,
                  what=what)


def both(name: str, suffix: str = ""):
    """Registreert een pagina onder het Nederlandse en het Engelse adres."""
    def decorate(fn):
        signature = inspect.signature(fn)
        params = [p for p in signature.parameters.values() if p.name != "lang"]
        for lang in LANGS:
            def handler(*, _lang=lang, **kwargs):
                return fn(lang=_lang, **kwargs)
            handler.__signature__ = signature.replace(parameters=params)
            handler.__name__ = f"{fn.__name__}_{lang}"
            router.add_api_route(url(lang, name) + suffix, handler, methods=["GET"], response_class=HTMLResponse,
                                 include_in_schema=False)
        return fn
    return decorate


def tiles(cur: Agg, prev: Agg | None, f: Fmt, L, versus: str, sparks: dict[str, list] | None = None) -> list[dict]:
    """Vier kerncijfers met het verschil ten opzichte van de vorige periode."""
    sparks = sparks or {}
    prev = prev if prev is not None and prev.planned else None

    def delta(now: float | None, before: float | None, higher_is_better: bool) -> dict | None:
        diff = _diff(now, before)
        if diff is None:
            return None
        return {"text": f"{f.pp(diff)} {versus}", "good": None if abs(diff) < 0.05 else (diff > 0) == higher_is_better}

    return [
        {"label": L("Op tijd (minder dan 3 min)", "On time (under 3 min)"), "value": f.pct(cur.p3),
         "delta": delta(cur.p3, prev.p3 if prev else None, True), "spark": charts.sparkline(sparks.get("p3", []))},
        {"label": L("Minder dan 5 min te laat", "Under 5 min late"), "value": f.pct(cur.p5),
         "delta": delta(cur.p5, prev.p5 if prev else None, True), "spark": charts.sparkline(sparks.get("p5", []))},
        {"label": L("Uitval", "Cancelled"), "value": f.pct(cur.p_cancelled),
         "delta": delta(cur.p_cancelled, prev.p_cancelled if prev else None, False),
         "spark": charts.sparkline(sparks.get("cancelled", []))},
        {"label": L("Gemiddelde vertraging", "Average delay"),
         "value": "–" if cur.avg_delay is None else f"{f.dec(cur.avg_delay)} min", "delta": None,
         "spark": charts.sparkline(sparks.get("delay", []))},
    ]


def ranked(aggs: dict[str, Agg], label, href, minimum: int) -> list[dict]:
    """Rijen voor een ranglijst, beste punctualiteit eerst."""
    rows = [{"key": key, "label": label(key), "href": href(key), "agg": agg}
            for key, agg in aggs.items() if agg.planned >= minimum and agg.p3 is not None]
    rows.sort(key=lambda row: -row["agg"].p3)
    return rows


def heat_rows(grid: dict[tuple[int, int], Agg], minimum: int, reliability: bool = False) -> list[dict]:
    """Rijen (uren) en kolommen (weekdagen) voor een heatmap; uren zonder treinen vallen weg."""
    rows = []
    for hour in range(24):
        cells = []
        for weekday in range(7):
            agg = grid.get((weekday, hour))
            value = None
            if agg is not None and agg.planned >= minimum:
                value = agg.reliability if reliability else agg.p3
            cells.append({"value": value, "step": charts.heat_step(value), "n": agg.planned if agg else 0})
        if any(cell["value"] is not None for cell in cells):
            rows.append({"hour": hour, "cells": cells})
    return rows


def trend_chart(series: list[tuple[str, Agg]], f: Fmt, label: str) -> str:
    """Lijn van het aandeel op tijd per maand, met de jaren op de as."""
    points = [(f.month(ym), agg.p3) for ym, agg in series]
    ticks = [(i, ym[:4]) for i, (ym, _) in enumerate(series) if ym.endswith("-01")]
    return charts.line_chart(points, ticks, label, fmt=f.pct)


def series_label(number: int | str, catalog: dict[int, dict], places: Directory, lang: str) -> str:
    entry = catalog.get(int(number)) if str(number).isdigit() else None
    if entry is None:
        return str(number)
    kind = i18n.train_type(entry.get("type_name"), lang)
    return f"{number} {kind} {places.name(entry['origin'])} – {places.name(entry['destination'])}"


# --- vertragingen nu ------------------------------------------------------------


@both("delays")
def delays(request: Request, lang: str) -> HTMLResponse:
    ctx = request.app.state.ctx
    f = Fmt(lang)
    places = directory(ctx)
    if ctx.hub.version == 0:
        ctx.hub.refresh()
    snap = json.loads(ctx.hub.payload)
    cols = {name: i for i, name in enumerate(snap.get("cols", []))}
    trains = snap.get("trains", [])
    classes = snap.get("stats", {}).get("classes", [0, 0, 0, 0])
    total = len(trains)
    per_operator: dict[str, list[int]] = {}
    for row in trains:
        cell = per_operator.setdefault(snap["ops"][row[cols["op"]]], [0, 0, 0])
        cell[0] += 1
        cell[1] += row[cols["cls"]] == 0
        cell[2] += max(0, row[cols["delay"]])
    worst = sorted(trains, key=lambda row: -row[cols["delay"]])[:25]
    now = datetime.fromtimestamp(snap.get("t", _now(ctx)), TZ)
    window = _window(ctx)
    normal = None
    if window:
        normal = ctx.stats.hour_weekday(*window).get((now.weekday(), now.hour))
    share = 100 * classes[0] / total if total else None
    L = (lambda nl, en: nl) if lang == "nl" else (lambda nl, en: en)
    if total:
        description = L(
            f"Op dit moment rijden er {total} treinen in Nederland; {f.pct(share, 0)} heeft minder dan 3 minuten "
            f"vertraging en {classes[3]} treinen hebben 10 minuten of meer.",
            f"Right now {total} trains are running in the Netherlands; {f.pct(share, 0)} are less than 3 minutes late "
            f"and {classes[3]} trains are 10 minutes or more behind.")
    else:
        description = L("Actuele treinvertragingen in Nederland: aandeel op tijd, meest vertraagde treinen en cijfers "
                        "per vervoerder.", "Current train delays in the Netherlands: share on time, most delayed "
                        "trains and figures per operator.")
    return render(
        request, lang, "delays.html", name="delays", live=True,
        title=L("Actuele treinvertragingen: alle vertragingen van nu", "Train delays today: live overview"),
        description=description, crumbs=[(L("Vertragingen nu", "Delays now"), url(lang, "delays"))],
        total=total, classes=classes, share=share, cancelled=snap.get("cancelled", []), updated=now.strftime("%H:%M"),
        normal=normal, weekday=f.weekdays[now.weekday()], hour=now.hour, intro=description,
        worst=[{"nr": r[cols["nr"]], "type": r[cols["type"]], "operator": snap["ops"][r[cols["op"]]],
                "delay": r[cols["delay"]], "cls": r[cols["cls"]], "origin": places.name(r[cols["from"]]),
                "destination": places.name(r[cols["to"]]), "next": places.name(r[cols["next"]])}
               for r in worst if r[cols["delay"]] >= 180],
        operators=sorted(({"key": key, "n": n, "share": 100 * ok / n, "avg": late / n / 60}
                          for key, (n, ok, late) in per_operator.items()), key=lambda row: -row["n"]),
        cancelled_rows=[{"nr": r[0], "type": r[1], "operator": snap["ops"][r[2]], "origin": places.name(r[3]),
                         "destination": places.name(r[4]), "time": r[5]} for r in snap.get("cancelled", [])[:40]])


# --- punctualiteit --------------------------------------------------------------


def _period(period: str | None, ctx) -> tuple[str, str, str] | None:
    """(soort, begin, einde) van een periode uit het adres, of None als die ongeldig is."""
    if period is None:
        window = _window(ctx)
        return ("overview", *window) if window else None
    try:
        if re.fullmatch(r"\d{4}", period):
            return "year", f"{period}-01-01", f"{period}-12-31"
        if re.fullmatch(r"\d{4}-\d{2}", period):
            first = date.fromisoformat(f"{period}-01")
            last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
            return "month", first.isoformat(), last.isoformat()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", period):
            date.fromisoformat(period)
            return "day", period, period
    except ValueError:
        return None
    return None


def _calendar(days: dict[str, Agg], mean: float | None, months: list[str], quality: dict[str, float]) -> list[dict]:
    out = []
    for ym in months:
        cells = []
        for day in charts.month_grid(int(ym[:4]), int(ym[5:7])):
            if day is None:
                cells.append(None)
                continue
            iso = day.isoformat()
            agg = days.get(iso)
            p3 = agg.p3 if agg and agg.planned >= 200 else None
            cells.append({"date": iso, "day": day.day, "p3": p3, "step": charts.diverge_step(_diff(p3, mean)),
                          "partial": quality.get(iso, 1.0) < FULL_DAY})
        out.append({"month": ym, "cells": cells})
    return out


@both("punctuality")
@both("punctuality", "/{period}")
def punctuality(request: Request, lang: str, period: str | None = None) -> HTMLResponse:
    ctx = request.app.state.ctx
    stats = ctx.stats
    f = Fmt(lang)
    places = directory(ctx)
    L = (lambda nl, en: nl) if lang == "nl" else (lambda nl, en: en)
    found = _period(period, ctx)
    if found is None:
        if period is None:
            return render(request, lang, "empty.html", name="punctuality",
                          title=L("Punctualiteit van treinen in Nederland", "Train punctuality in the Netherlands"),
                          description=L("Er zijn nog geen cijfers vastgelegd.", "No figures have been recorded yet."),
                          crumbs=[(L("Punctualiteit", "Punctuality"), url(lang, "punctuality"))], noindex=True)
        return not_found(request, lang, period)
    kind, start, end = found
    cur = stats.total("all", "", start, end)
    if cur.planned == 0:
        return not_found(request, lang, period or "")
    rng = stats.date_range()
    last = min(end, rng[1])
    n_days = _days(start, last)
    catalog = stats.series_catalog(_today(ctx).isoformat())
    quality = stats.quality(start, end)

    # Vergelijking met de periode ervoor: vorig jaar, vorige maand, of dezelfde weekdag een week eerder.
    if kind == "year":
        prev_start, prev_end = f"{int(period) - 1}-01-01", f"{int(period) - 1}-12-31"
        versus = L(f"t.o.v. {int(period) - 1}", f"vs {int(period) - 1}")
    elif kind == "month":
        prev_end = (date.fromisoformat(start) - timedelta(days=1)).isoformat()
        prev_start = prev_end[:8] + "01"
        versus = L(f"t.o.v. {f.month(prev_end[:7])}", f"vs {f.month(prev_end[:7])}")
    elif kind == "day":
        prev_start = prev_end = (date.fromisoformat(start) - timedelta(days=7)).isoformat()
        versus = L("t.o.v. een week eerder", "vs a week earlier")
    else:
        prev_start, prev_end = _before(start, end)
        versus = L("t.o.v. het jaar ervoor", "vs the year before")
    prev = stats.total("all", "", prev_start, prev_end)

    name = f.period(period) if period else L("de laatste 12 maanden", "the last 12 months")
    if kind == "day":
        name = f.day(period, weekday=True)
    in_period = {"overview": L("In de laatste 12 maanden", "Over the last 12 months"),
                 "year": L(f"In {period}", f"In {period}"), "month": L(f"In {name}", f"In {name}"),
                 "day": L(f"Op {name}", f"On {name}")}[kind]
    intro = L(
        f"{in_period} kwam {f.pct(cur.p3)} van de treinen in Nederland met minder dan 3 minuten vertraging aan. "
        f"Van de geplande aankomsten viel {f.pct(cur.p_cancelled)} uit. "
        f"Dit is gemeten over {f.big(cur.planned)} aankomsten van alle vervoerders.",
        f"{in_period}, {f.pct(cur.p3)} of trains in the Netherlands arrived less than 3 minutes late. "
        f"{f.pct(cur.p_cancelled)} of scheduled arrivals were cancelled. "
        f"This is measured over {f.big(cur.planned)} arrivals across all operators.")
    change = _diff(cur.p3, prev.p3) if prev.planned else None
    if change is not None:
        word = L("hoger" if change > 0 else "lager", "higher" if change > 0 else "lower")
        intro += L(f" De punctualiteit ligt {f.dec(abs(change))} procentpunt {word} {versus.replace('t.o.v.', 'dan')}.",
                   f" Punctuality is {f.dec(abs(change))} percentage points {word} {versus.replace('vs', 'than')}.")
    title = {
        "overview": L("Punctualiteit treinen Nederland sinds 2019",
                      "Train punctuality in the Netherlands: figures since 2019"),
        "year": L(f"Punctualiteit treinen {period}: {f.pct(cur.p3)} op tijd",
                  f"Train punctuality {period}: {f.pct(cur.p3)} on time"),
        "month": L(f"Punctualiteit treinen {name}: {f.pct(cur.p3)} op tijd",
                   f"Train punctuality {name}: {f.pct(cur.p3)} on time"),
        "day": L(f"Treinvertragingen {f.day(period) if kind == "day" else name}: {f.pct(cur.p3)} op tijd",
                 f"Train delays {f.day(period) if kind == "day" else name}: {f.pct(cur.p3)} on time"),
    }[kind]

    crumbs = [(L("Punctualiteit", "Punctuality"), url(lang, "punctuality"))]
    if kind != "overview":
        crumbs.append((period[:4], url(lang, "punctuality", period[:4])))
    if kind in ("month", "day"):
        crumbs.append((f.month(period[:7]), url(lang, "punctuality", period[:7])))
    if kind == "day":
        crumbs.append((f.day(period, year=False), url(lang, "punctuality", period)))

    context: dict = {"kind": kind, "period": period, "period_name": name, "cur": cur, "intro": intro, "versus": versus}
    chart = table = None
    sparks: dict[str, list] = {}
    if kind == "overview":
        months = stats.by_period("all", "", "month")
        chart = trend_chart(months, f, L("Aandeel treinen op tijd per maand", "Share of trains on time per month"))
        recent = months[-24:]
        sparks = {"p3": [a.p3 for _, a in recent], "p5": [a.p5 for _, a in recent],
                  "cancelled": [a.p_cancelled for _, a in recent], "delay": [a.avg_delay for _, a in recent]}
        context["years"] = list(reversed(stats.by_period("all", "", "year")))
        context["trend_table"] = [(ym, agg) for ym, agg in reversed(months[-24:])]
    elif kind == "year":
        months = stats.by_period("all", "", "month", start, end)
        points = [(f.month(ym), agg.p3) for ym, agg in months]
        chart = charts.line_chart(points, [(i, f.month(ym, short=True)[:3]) for i, (ym, _) in enumerate(months)],
                                  L("Aandeel treinen op tijd per maand", "Share on time per month"), fmt=f.pct)
        table = [{"label": f.month(ym), "href": url(lang, "punctuality", ym), "agg": agg} for ym, agg in months]
        days = dict(stats.by_period("all", "", "day", start, end))
        context["calendar"] = _calendar(days, cur.p3, [ym for ym, _ in months], quality)
    elif kind == "month":
        day_rows = stats.by_period("all", "", "day", start, end)
        points = [(f.day(d, year=False), agg.p3) for d, agg in day_rows]
        chart = charts.line_chart(points, [(i, str(int(d[8:]))) for i, (d, _) in enumerate(day_rows) if int(d[8:]) % 5 == 1],
                                  L("Aandeel treinen op tijd per dag", "Share on time per day"), fmt=f.pct)
        table = [{"label": f.day(d, weekday=True, year=False), "href": url(lang, "punctuality", d), "agg": agg,
                  "partial": quality.get(d, 1.0) < FULL_DAY} for d, agg in day_rows]
        context["calendar"] = _calendar(dict(day_rows), cur.p3, [period], quality)
    else:
        hours = stats.ranking("hour", start, end)
        table = [{"label": f"{int(h):02d}:00", "href": None, "agg": hours[h]} for h in sorted(hours) if h.isdigit()]
        context["trains"] = [{**row, "origin": places.name(row["origin"]), "destination": places.name(row["destination"])}
                             for row in stats.day_trains(start)]
        context["coverage"] = quality.get(start)
        context["prev_day"], context["next_day"] = stats.neighbours(start)

    operators = ranked(by_brand(stats.ranking("operator", start, end)), operator_name,
                       lambda key: url(lang, "operator", operator_slug(key)), max(20, n_days * 5))
    station_aggs = stats.ranking("station", start, end)
    stations = ranked({k: v for k, v in station_aggs.items() if k in places.by_code}, places.name,
                      lambda key: url(lang, "station", places.by_code[key].slug), n_days * 30)
    series = ranked(stats.ranking("series", start, end), lambda key: series_label(key, catalog, places, lang),
                    lambda key: url(lang, "series", key), n_days * 12)
    if kind != "day":
        context["heat"] = heat_rows(stats.hour_weekday(start, end), max(200, n_days * 20))
    graph = [{
        "@type": "Dataset",
        "name": title,
        "description": intro,
        "url": ctx.settings.base_url + url(lang, "punctuality", *( [period] if period else [])),
        "temporalCoverage": f"{start}/{last}",
        "spatialCoverage": {"@type": "Country", "name": "Netherlands"},
        "isAccessibleForFree": True,
        "license": "https://creativecommons.org/licenses/by/4.0/",
        "creator": {"@type": "Organization", "name": ctx.settings.site_name, "url": ctx.settings.base_url + "/"},
        "isBasedOn": ["https://www.rijdendetreinen.nl/open-data", "https://ndovloket.nl/"],
        "variableMeasured": [
            {"@type": "PropertyValue", "name": "Share of arrivals less than 3 minutes late", "unitText": "percent",
             "value": round(cur.p3, 1)},
            {"@type": "PropertyValue", "name": "Share of scheduled arrivals cancelled", "unitText": "percent",
             "value": round(cur.p_cancelled, 1)},
        ],
    }]
    incomplete = kind == "day" and quality.get(start, 1.0) < FULL_DAY
    return render(
        request, lang, "punctuality.html", name="punctuality", parts=(period,) if period else (), title=title,
        description=intro.split(". ")[0] + ". " + intro.split(". ")[1] + ".", crumbs=crumbs, graph=graph,
        noindex=incomplete, tiles=tiles(cur, prev, f, L, versus, sparks), chart=chart, table=table,
        operators=operators, best_stations=stations[:10], worst_stations=stations[-10:][::-1] if len(stations) > 20 else [],
        best_series=series[:10], worst_series=series[-10:][::-1] if len(series) > 20 else [],
        start=start, end=last, incomplete=incomplete, **context)


# --- stations -------------------------------------------------------------------


@both("stations")
def stations(request: Request, lang: str) -> HTMLResponse:
    ctx = request.app.state.ctx
    places = directory(ctx)
    L = (lambda nl, en: nl) if lang == "nl" else (lambda nl, en: en)
    window = _window(ctx)
    aggs = ctx.stats.ranking("station", *window) if window else {}
    n_days = _days(*window) if window else 1
    rows = [{"place": place, "agg": aggs.get(place.code), "per_day": aggs[place.code].planned / n_days if place.code in aggs else None}
            for place in places.by_code.values()]
    rows = [row for row in rows if row["agg"] is not None or row["place"].lat is not None]
    rows.sort(key=lambda row: row["place"].name)
    with_data = sum(1 for row in rows if row["agg"])
    description = L(
        f"Alle {len(rows)} treinstations met hun punctualiteit over de laatste 12 maanden: aandeel aankomsten op tijd, "
        "uitval en het aantal treinen per dag.",
        f"All {len(rows)} railway stations with their punctuality over the last 12 months: share of arrivals on time, "
        "cancellations and trains per day.")
    return render(request, lang, "stations.html", name="stations",
                  title=L("Treinstations in Nederland: punctualiteit per station", "Railway stations: punctuality per station"),
                  description=description, crumbs=[(L("Stations", "Stations"), url(lang, "stations"))],
                  rows=rows, with_data=with_data, intro=description)


@both("station", "/{slug}")
def station(request: Request, lang: str, slug: str) -> Response:
    ctx = request.app.state.ctx
    stats = ctx.stats
    f = Fmt(lang)
    places = directory(ctx)
    L = (lambda nl, en: nl) if lang == "nl" else (lambda nl, en: en)
    place = places.by_slug.get(slug)
    if place is None:
        other = places.find(slug)
        if other is None:
            return not_found(request, lang, slug)
        return RedirectResponse(url(lang, "station", other.slug), status_code=301)
    now = _now(ctx)
    window = _window(ctx)
    cur = prev = national = Agg()
    months: list[tuple[str, Agg]] = []
    if window:
        cur = stats.total("station", place.code, *window)
        prev = stats.total("station", place.code, *_before(*window))
        national = stats.total("all", "", *window)
        months = stats.by_period("station", place.code, "month")
    detail = stats.station_detail(place.code, now)
    catalog = stats.series_catalog(_today(ctx).isoformat())
    series = sorted(detail["series"].items(), key=lambda item: -item[1].planned)[:12]
    routes = [(places.by_code[b], per_day) for b, per_day in stats.route_pairs().get(place.code, []) if b in places.by_code][:14]
    board = ctx.state.board(place.code)
    per_day = cur.planned / _days(*window) if window and cur.planned else None
    if cur.planned:
        gap = _diff(cur.p3, national.p3)
        compare = ""
        if gap is not None:
            compare = L(f" Dat is {f.dec(abs(gap))} procentpunt {'boven' if gap >= 0 else 'onder'} het landelijke cijfer van {f.pct(national.p3)}.",
                        f" That is {f.dec(abs(gap))} percentage points {'above' if gap >= 0 else 'below'} the national figure of {f.pct(national.p3)}.")
        intro = L(
            f"Op station {place.name} kwam in de laatste 12 maanden {f.pct(cur.p3)} van de treinen met minder dan "
            f"3 minuten vertraging aan en viel {f.pct(cur.p_cancelled)} van de geplande aankomsten uit.{compare} "
            f"Er komen gemiddeld {f.num(per_day)} treinen per dag aan.",
            f"At {place.name} station, {f.pct(cur.p3)} of trains arrived less than 3 minutes late over the last 12 months "
            f"and {f.pct(cur.p_cancelled)} of scheduled arrivals were cancelled.{compare} "
            f"On average {f.num(per_day)} trains arrive per day.")
    else:
        intro = L(f"Actuele vertrek- en aankomsttijden van station {place.name}. Van dit station zijn nog geen "
                  "punctualiteitscijfers vastgelegd.",
                  f"Live departures and arrivals at {place.name} station. No punctuality figures have been recorded "
                  "for this station yet.")
    node = {"@type": "TrainStation", "name": place.name, "identifier": place.code,
            "url": ctx.settings.base_url + url(lang, "station", place.slug)}
    if place.lat is not None:
        node["geo"] = {"@type": "GeoCoordinates", "latitude": round(place.lat, 5), "longitude": round(place.lon, 5)}
    return render(
        request, lang, "station.html", name="station", parts=(place.slug,), live=True,
        title=L(f"Station {place.name}: actuele vertrektijden en vertraging",
                f"{place.name} station: departures and delays"),
        description=intro.split(". ")[0] + ".", graph=[node],
        crumbs=[(L("Stations", "Stations"), url(lang, "stations")), (place.name, url(lang, "station", place.slug))],
        place=place, intro=intro, cur=cur, noindex=not cur.planned,
        tiles=tiles(cur, prev, f, L, L("t.o.v. het jaar ervoor", "vs the year before")) if cur.planned else [],
        chart=trend_chart(months, f, L(f"Aandeel treinen op tijd op {place.name} per maand",
                                       f"Share of trains on time at {place.name} per month")) if len(months) > 2 else "",
        heat=heat_rows(detail["grid"], 30),
        series=[{"number": n, "label": series_label(n, catalog, places, lang), "agg": agg} for n, agg in series],
        routes=routes, station_name=place.name, code=place.code, bare=True,
        departures=board_rows(board["departures"], kind="dep"), arrivals=board_rows(board["arrivals"], kind="arr"))


# --- trajecten ------------------------------------------------------------------


def _indexed_routes(stats) -> set[tuple[str, str]]:
    """De drukste trajecten; alleen die mogen zoekmachines opnemen."""
    def build() -> set[tuple[str, str]]:
        pairs = [(per_day, a, b) for a, targets in stats.route_pairs().items() for b, per_day in targets]
        pairs.sort(reverse=True)
        return {(a, b) for _, a, b in pairs[:INDEXED_ROUTES]}
    return stats._cached(("indexed-routes",), 3600, build)


@both("route")
def routes(request: Request, lang: str, van: str = "", naar: str = "") -> Response:
    ctx = request.app.state.ctx
    places = directory(ctx)
    L = (lambda nl, en: nl) if lang == "nl" else (lambda nl, en: en)
    error = ""
    if van or naar:
        a, b = places.find(van), places.find(naar)
        if a and b and a != b:
            return RedirectResponse(url(lang, "route", a.slug, b.slug), status_code=303)
        error = L("Kies twee verschillende stations uit de lijst.", "Pick two different stations from the list.")
    pairs = [(per_day, a, b) for a, targets in ctx.stats.route_pairs().items() for b, per_day in targets
             if a in places.by_code and b in places.by_code]
    pairs.sort(reverse=True)
    description = L(
        "Hoe betrouwbaar is de trein tussen twee stations? De trajectcheck toont per vertrekuur en weekdag hoe vaak "
        "directe treinen op tijd aankomen en hoe vaak ze uitvallen.",
        "How reliable is the train between two stations? The route check shows, per departure hour and weekday, how "
        "often direct trains arrive on time and how often they are cancelled.")
    return render(request, lang, "routes.html", name="route",
                  title=L("Trajectcheck: hoe betrouwbaar is jouw trein?",
                          "Route check: how reliable is your train?"),
                  description=description, crumbs=[(L("Trajectcheck", "Route check"), url(lang, "route"))],
                  intro=description, error=error, van=van, naar=naar,
                  names=sorted(p.name for p in places.by_code.values() if p.code in ctx.stats.route_pairs()),
                  top=[(places.by_code[a], places.by_code[b], per_day) for per_day, a, b in pairs[:80]])


@both("route", "/{a}/{b}")
def route(request: Request, lang: str, a: str, b: str) -> Response:
    ctx = request.app.state.ctx
    f = Fmt(lang)
    places = directory(ctx)
    L = (lambda nl, en: nl) if lang == "nl" else (lambda nl, en: en)
    origin, dest = places.by_slug.get(a), places.by_slug.get(b)
    if origin is None or dest is None or origin == dest:
        return not_found(request, lang, f"{a} – {b}")
    # Alleen bekende directe verbindingen: zo kan niemand de server voor elk denkbaar stationspaar laten rekenen.
    if not any(code == dest.code for code, _ in ctx.stats.route_pairs().get(origin.code, [])):
        return not_found(request, lang, f"{origin.name} – {dest.name}")
    now = _now(ctx)
    data = ctx.stats.route(origin.code, dest.code, now)
    total: Agg = data["total"]
    if total.planned < 20:
        return not_found(request, lang, f"{origin.name} – {dest.name}")
    per_day = total.planned / max(1, data["days"])
    by_hour: dict[int, Agg] = {}
    for (_, hour), agg in data["grid"].items():
        by_hour[hour] = by_hour.get(hour, Agg()) + agg
    hours = [{"hour": h, "agg": by_hour[h], "per_day": by_hour[h].planned / max(1, data["days"])}
             for h in sorted(by_hour) if by_hour[h].planned >= 30]
    # Advies alleen over uren met een normaal aanbod, niet over de enkele nachttrein.
    busy = [row for row in hours if row["per_day"] >= 0.4 * max(r["per_day"] for r in hours)]
    best = max(busy, key=lambda row: row["agg"].reliability, default=None)
    worst = min(busy, key=lambda row: row["agg"].reliability, default=None)
    intro = L(
        f"Tussen {origin.name} en {dest.name} rijden gemiddeld {f.num(per_day)} directe treinen per dag. "
        f"In de laatste 13 maanden kwam {f.pct(total.p3)} van de gereden treinen met minder dan 3 minuten vertraging "
        f"aan in {dest.name} en viel {f.pct(total.p_cancelled)} uit. De geplande reistijd is gemiddeld "
        f"{f.num(data['travel_min'])} minuten.",
        f"On average {f.num(per_day)} direct trains a day run from {origin.name} to {dest.name}. "
        f"Over the last 13 months, {f.pct(total.p3)} of the trains that ran arrived at {dest.name} less than 3 minutes "
        f"late and {f.pct(total.p_cancelled)} were cancelled. The scheduled journey takes "
        f"{f.num(data['travel_min'])} minutes on average.")
    advice = ""
    if best and worst and best is not worst:
        advice = L(
            f"Het betrouwbaarst is een vertrek rond {best['hour']:02d}:00 ({f.pct(best['agg'].reliability)} rijdt en is "
            f"op tijd); het minst betrouwbaar is {worst['hour']:02d}:00 ({f.pct(worst['agg'].reliability)}).",
            f"The most reliable departure is around {best['hour']:02d}:00 ({f.pct(best['agg'].reliability)} run and "
            f"arrive on time); the least reliable is {worst['hour']:02d}:00 ({f.pct(worst['agg'].reliability)}).")
    indexed = (origin.code, dest.code) in _indexed_routes(ctx.stats)
    return render(
        request, lang, "route.html", name="route", parts=(origin.slug, dest.slug), noindex=not indexed,
        title=L(f"Trein {origin.name} – {dest.name}: vertraging per uur",
                f"Train {origin.name} – {dest.name}: delays by hour"),
        description=L(
            f"Directe treinen {origin.name} – {dest.name}: {f.pct(total.p3)} kwam op tijd aan en "
            f"{f.pct(total.p_cancelled)} viel uit. Betrouwbaarheid per vertrekuur en weekdag.",
            f"Direct trains {origin.name} – {dest.name}: {f.pct(total.p3)} arrived on time and "
            f"{f.pct(total.p_cancelled)} were cancelled. Reliability by departure hour and weekday."),
        crumbs=[(L("Trajectcheck", "Route check"), url(lang, "route")),
                (f"{origin.name} – {dest.name}", url(lang, "route", origin.slug, dest.slug))],
        origin=origin, dest=dest, intro=intro, advice=advice, total=total, per_day=per_day, hours=hours,
        travel=data["travel_min"], heat=heat_rows(data["grid"], 12, reliability=True),
        tiles=tiles(total, None, f, L, ""))


# --- treinseries, vervoerders, treinen ------------------------------------------


@both("series", "/{number}")
def series(request: Request, lang: str, number: int) -> Response:
    ctx = request.app.state.ctx
    stats = ctx.stats
    f = Fmt(lang)
    places = directory(ctx)
    L = (lambda nl, en: nl) if lang == "nl" else (lambda nl, en: en)
    if number % 100:
        return RedirectResponse(url(lang, "series", number // 100 * 100), status_code=301)
    window = _window(ctx)
    cur = stats.total("series", str(number), *window) if window else Agg()
    catalog = stats.series_catalog(_today(ctx).isoformat())
    entry = catalog.get(number)
    months = stats.by_period("series", str(number), "month")
    if not months and entry is None:
        return not_found(request, lang, str(number))
    prev = stats.total("series", str(number), *_before(*window)) if window else Agg()
    label = series_label(number, catalog, places, lang)
    short = f"{number} {places.name(entry['origin'])} – {places.name(entry['destination'])}" if entry else str(number)
    if ctx.hub.version == 0:
        ctx.hub.refresh()
    snap = json.loads(ctx.hub.payload)
    cols = {name: i for i, name in enumerate(snap.get("cols", []))}
    running = [{"nr": r[cols["nr"]], "delay": r[cols["delay"]], "cls": r[cols["cls"]], "next": places.name(r[cols["next"]]),
                "destination": places.name(r[cols["to"]])}
               for r in snap.get("trains", []) if series_of(r[cols["nr"]]) == number]
    stops = [places.by_code[c] for c in stats.series_stops(number, _today(ctx).isoformat()) if c in places.by_code]
    if cur.planned:
        intro = L(
            f"Treinen in de serie {number} kwamen in de laatste 12 maanden bij {f.pct(cur.p3)} van hun stops met minder "
            f"dan 3 minuten vertraging aan; {f.pct(cur.p_cancelled)} van de geplande aankomsten viel uit.",
            f"Trains in series {number} arrived less than 3 minutes late at {f.pct(cur.p3)} of their stops over the last "
            f"12 months; {f.pct(cur.p_cancelled)} of scheduled arrivals were cancelled.")
    elif months:
        intro = L(f"Treinserie {number} reed in de laatste 12 maanden niet; de laatste cijfers zijn van {f.month(months[-1][0])}.",
                  f"Train series {number} did not run in the last 12 months; the latest figures are from {f.month(months[-1][0])}.")
    else:
        intro = L(f"Van treinserie {number} zijn nog geen punctualiteitscijfers vastgelegd.",
                  f"No punctuality figures have been recorded for train series {number} yet.")
    if entry:
        intro = L(
            f"Treinserie {number} is de {i18n.train_type(entry['type_name'], lang)} van {operator_name(entry['operator'])} "
            f"tussen {places.name(entry['origin'])} en {places.name(entry['destination'])}, met ongeveer "
            f"{f.num(entry['per_day'])} ritten per dag. ",
            f"Train series {number} is the {operator_name(entry['operator'])} {i18n.train_type(entry['type_name'], lang)} "
            f"between {places.name(entry['origin'])} and {places.name(entry['destination'])}, with about "
            f"{f.num(entry['per_day'])} services a day. ") + intro
    return render(
        request, lang, "series.html", name="series", parts=(number,), live=True, noindex=not cur.planned,
        title=L(f"Treinserie {short}: punctualiteit", f"Train series {short}: punctuality"),
        description=intro.split(". ")[0] + ".",
        crumbs=[(L("Punctualiteit", "Punctuality"), url(lang, "punctuality")),
                (L(f"Treinserie {number}", f"Series {number}"), url(lang, "series", number))],
        number=number, label=label, entry=entry, intro=intro, cur=cur, running=running, stops=stops,
        tiles=tiles(cur, prev, f, L, L("t.o.v. het jaar ervoor", "vs the year before")) if cur.planned else [],
        chart=trend_chart(months, f, L(f"Aandeel op tijd van treinserie {number} per maand",
                                       f"Share on time for series {number} per month")) if len(months) > 2 else "")


def by_brand(aggs: dict[str, Agg]) -> dict[str, Agg]:
    """Cijfers per vervoerder, met de varianten van één merk bij elkaar geteld; foutieve sleutels vallen weg."""
    merged: dict[str, Agg] = {}
    for key, agg in aggs.items():
        if key.isdigit() or len(key) < 2:
            continue
        brand = operator_brand(key)
        merged[brand] = merged.get(brand, Agg()) + agg
    return merged


def _brand_total(stats, brand: str, start: str, end: str) -> Agg:
    total = Agg()
    for key in stats.keys("operator"):
        if operator_brand(key) == brand:
            total = total + stats.total("operator", key, start, end)
    return total


def _brand_months(stats, brand: str) -> list[tuple[str, Agg]]:
    months: dict[str, Agg] = {}
    for key in stats.keys("operator"):
        if operator_brand(key) == brand:
            for ym, agg in stats.by_period("operator", key, "month"):
                months[ym] = months.get(ym, Agg()) + agg
    return sorted(months.items())


def _operators(stats) -> dict[str, str]:
    """Adres -> naam in de data, voor alle vervoerders met cijfers."""
    return {operator_slug(key): operator_brand(key) for key in stats.keys("operator")
            if not key.isdigit() and len(key) >= 2}


@both("operator", "/{slug}")
def operator(request: Request, lang: str, slug: str) -> Response:
    ctx = request.app.state.ctx
    stats = ctx.stats
    f = Fmt(lang)
    places = directory(ctx)
    L = (lambda nl, en: nl) if lang == "nl" else (lambda nl, en: en)
    key = _operators(stats).get(slug)
    window = _window(ctx)
    if key is None or window is None:
        return not_found(request, lang, slug)
    name = operator_name(key)
    cur = _brand_total(stats, key, *window)
    prev = _brand_total(stats, key, *_before(*window))
    national = stats.total("all", "", *window)
    months = _brand_months(stats, key)
    catalog = stats.series_catalog(_today(ctx).isoformat())
    series_aggs = stats.ranking("series", *window)
    rows = [{"number": n, "label": series_label(n, catalog, places, lang), "agg": series_aggs.get(str(n)),
             "per_day": entry["per_day"]} for n, entry in sorted(catalog.items())
            if operator_brand(entry.get("operator") or "") == key]
    share = 100 * cur.planned / national.planned if national.planned else None
    if cur.planned:
        intro = L(
            f"Treinen van {name} kwamen in de laatste 12 maanden bij {f.pct(cur.p3)} van de aankomsten met minder dan "
            f"3 minuten vertraging aan (landelijk {f.pct(national.p3)}). {f.pct(cur.p_cancelled)} van de geplande "
            f"aankomsten viel uit. {name} rijdt {f.pct(share)} van alle gemeten aankomsten.",
            f"{name} trains arrived less than 3 minutes late at {f.pct(cur.p3)} of arrivals over the last 12 months "
            f"(national figure {f.pct(national.p3)}). {f.pct(cur.p_cancelled)} of scheduled arrivals were cancelled. "
            f"{name} runs {f.pct(share)} of all measured arrivals.")
    else:
        intro = L(f"Van {name} zijn in de laatste 12 maanden geen aankomsten gemeten.",
                  f"No arrivals were measured for {name} over the last 12 months.")
    return render(
        request, lang, "operator.html", name="operator", parts=(slug,), noindex=not cur.planned,
        title=L(f"Punctualiteit {name}: stiptheid en vertragingen", f"{name} punctuality: on-time figures and delays"),
        description=intro.split(". ")[0] + ".",
        crumbs=[(L("Punctualiteit", "Punctuality"), url(lang, "punctuality")), (name, url(lang, "operator", slug))],
        op_name=name, intro=intro, cur=cur, rows=rows,
        tiles=tiles(cur, prev, f, L, L("t.o.v. het jaar ervoor", "vs the year before")) if cur.planned else [],
        chart=trend_chart(months, f, L(f"Aandeel op tijd van {name} per maand", f"Share on time for {name} per month"))
        if len(months) > 2 else "")


@both("train", "/{number}")
def train(request: Request, lang: str, number: int) -> Response:
    ctx = request.app.state.ctx
    places = directory(ctx)
    L = (lambda nl, en: nl) if lang == "nl" else (lambda nl, en: en)
    svc = ctx.state.find(number)
    view = train_view(ctx.state, svc, ctx.state.now()) if svc is not None and svc.stops else None
    history = [{**row, "origin": places.name(row["origin"]), "destination": places.name(row["destination"]),
                "cls": delay_class(row["final"])} for row in ctx.stats.train_history(number, _today(ctx).isoformat())]
    if view is None and not history:
        return not_found(request, lang, str(number))
    series_no = series_of(number)
    Fmt(lang)
    ran = [row for row in history if row["cancelled"] != 2 and row["final"] is not None]
    summary = None
    intro = ""
    name = L(f"Trein {number}", f"Train {number}")
    if history:
        latest = history[0]
        route = f"{latest['origin']} – {latest['destination']}"
        name = f"{name} {route}"
        on_time = sum(1 for row in ran if row["final"] < 180)
        cancelled = sum(1 for row in history if row["cancelled"] == 2)
        summary = {"days": len(history), "ran": len(ran), "on_time": 100 * on_time / len(ran) if ran else None,
                   "avg": sum(max(0, row["final"]) for row in ran) / len(ran) / 60 if ran else None,
                   "cancelled": cancelled, "worst": max((row["final"] for row in ran), default=None)}
        kind = i18n.train_type(latest["type_name"], lang) or L("trein", "train")
        leaves = f" {L('om', 'at')} {hm(latest['first_dep'])}" if latest["first_dep"] else ""
        intro = L(
            f"Trein {number} is een {kind} van {operator_name(latest['operator'] or '')} en vertrekt{leaves} uit "
            f"{latest['origin']} naar {latest['destination']}. ",
            f"Train {number} is a {operator_name(latest['operator'] or '')} {kind} that leaves {latest['origin']}"
            f"{leaves} for {latest['destination']}. ")
        if ran:
            intro += L(
                f"Op de laatste {len(history)} dagen dat hij reed, kwam hij {on_time} keer met minder dan 3 minuten "
                f"vertraging op zijn eindpunt aan en viel hij {cancelled} keer uit.",
                f"On the last {len(history)} days it was scheduled, it reached its final stop less than 3 minutes "
                f"late {on_time} times and was cancelled {cancelled} times.")
        elif cancelled:
            intro += L(f"Op alle {cancelled} dagen waarop hij de laatste tijd was gepland, viel hij uit.",
                       f"It was cancelled on all {cancelled} days it was recently scheduled.")
    description = intro or L(f"Trein {number}: waar de trein nu rijdt en de vertraging per stop.",
                             f"Train {number}: where it is now and the delay at each stop.")
    return render(
        request, lang, "train.html", name="train", parts=(number,), live=True,
        # Vindbaar zodra er genoeg geschiedenis is om de pagina eigen inhoud te geven.
        noindex=len(history) < 14 or number >= 100_000,
        title=L(f"{name}: vertraging", f"{name}: delays"), description=description,
        crumbs=[(L(f"Treinserie {series_no}", f"Series {series_no}"), url(lang, "series", series_no)),
                (L(f"Trein {number}", f"Train {number}"), url(lang, "train", number))],
        number=number, nr=number, train=view, history=history, series_no=series_no, bare=True, intro=intro,
        summary=summary)


# --- storingen, zoeken, tekstpagina's -------------------------------------------

_KINDS = {
    "ERNSTIGE_VERSTORING": ("Ernstige verstoring", "Major disruption"),
    "VERSTORING": ("Verstoring", "Disruption"),
    "WERKZAAMHEDEN": ("Werkzaamheden", "Engineering work"),
    "LOGISTIEKE_BEPERKING": ("Beperking", "Restriction"),
}


def _clock(text: str | None) -> str:
    try:
        return datetime.fromisoformat(text or "").astimezone(TZ).strftime("%H:%M")
    except ValueError:
        return ""


@both("disruptions")
def disruptions(request: Request, lang: str) -> HTMLResponse:
    ctx = request.app.state.ctx
    places = directory(ctx)
    L = (lambda nl, en: nl) if lang == "nl" else (lambda nl, en: en)
    now = _now(ctx)
    items = []
    for item in ctx.state.disruption_list(now):
        kind = _KINDS.get(item["kind"], ("Verstoring", "Disruption"))
        items.append({
            **item, "kind": kind[LANGS.index(lang)], "since": _clock(item["since"]), "until": _clock(item["until"]),
"stations": [places.by_code[c] for c in item["section"] if c in places.by_code],
        })
    description = L(
        f"Er {'is' if len(items) == 1 else 'zijn'} op dit moment {len(items)} "
        f"{'verstoring' if len(items) == 1 else 'verstoringen'} op het Nederlandse spoor gemeld.",
        f"There {'is' if len(items) == 1 else 'are'} currently {len(items)} reported "
        f"{'disruption' if len(items) == 1 else 'disruptions'} on the Dutch rail network.")
    meta = description + L(" Per verstoring: de getroffen stations en treinseries en de verwachte eindtijd.",
                           " Per disruption: the affected stations and train series and the expected end time.")
    return render(request, lang, "disruptions.html", name="disruptions", live=True,
                  title=L("Treinstoringen vandaag: storingen en werkzaamheden",
                          "Train disruptions today: incidents and works"),
                  description=meta, crumbs=[(L("Storingen", "Disruptions"), url(lang, "disruptions"))],
                  items=items, intro=description, updated=datetime.fromtimestamp(now, TZ).strftime("%H:%M"))


@both("search")
def search(request: Request, lang: str, q: str = "") -> Response:
    ctx = request.app.state.ctx
    places = directory(ctx)
    L = (lambda nl, en: nl) if lang == "nl" else (lambda nl, en: en)
    q = q.strip()[:60]
    if q.isdigit():
        return RedirectResponse(url(lang, "train", int(q)), status_code=303)
    exact = places.find(q) if q else None
    if exact is not None:
        return RedirectResponse(url(lang, "station", exact.slug), status_code=303)
    needle = slugify(q)
    hits = [p for p in places.by_code.values() if needle and needle in p.slug][:40]
    if len(hits) == 1:
        return RedirectResponse(url(lang, "station", hits[0].slug), status_code=303)
    return render(request, lang, "search.html", name="search", noindex=True,
                  title=L("Zoeken", "Search"), description=L("Zoek een trein of station.", "Search for a train or station."),
                  crumbs=[(L("Zoeken", "Search"), url(lang, "search"))], q=q, hits=hits)


def _visits(ctx, today: date) -> dict:
    """Paginaweergaven van de laatste 14 dagen: per dag, en per paginasoort over de hele periode."""
    rows = ctx.store.visits((today - timedelta(days=13)).isoformat())
    per_day: dict[str, int] = {}
    per_page: dict[str, int] = {}
    for day, page, n in rows:
        per_day[day] = per_day.get(day, 0) + n
        per_page[page] = per_page.get(page, 0) + n
    return {"days": sorted(per_day.items(), reverse=True),
            "pages": sorted(per_page.items(), key=lambda item: -item[1])[:15], "total": sum(per_day.values())}


@both("status")
def status(request: Request, lang: str) -> HTMLResponse:
    """Technische status: komt de feed binnen en hoe volledig zijn de laatste dagen gemeten?"""
    ctx = request.app.state.ctx
    L = (lambda nl, en: nl) if lang == "nl" else (lambda nl, en: en)
    now = ctx.clock.now()
    feed = ctx.ingest.stats
    streams = [{"name": env.rsplit("/", 1)[-1], "count": feed.totals.get(env, 0), "age": round(now - seen)}
               for env, seen in sorted(feed.last_seen.items())]
    today = _today(ctx)
    quality = ctx.stats.quality((today - timedelta(days=13)).isoformat(), today.isoformat())
    days = [(d, quality.get(d)) for d in ((today - timedelta(days=n)).isoformat() for n in range(14))]
    mode = "replay" if ctx.settings.replay else ("live" if ctx.settings.ingest else "off")
    healthy = mode == "live" and any(stream["age"] < 120 for stream in streams)
    return render(request, lang, "status.html", name="status", noindex=True, live=True,
                  title=L("Status van de metingen", "Measurement status"),
                  description=L("Of de live feed binnenkomt en hoe volledig de laatste dagen zijn gemeten.",
                                "Whether the live feed is coming in and how completely the last days were measured."),
                  crumbs=[("Status", url(lang, "status"))], streams=streams, days=days, mode=mode, healthy=healthy,
                  errors=feed.errors, in_memory=len(ctx.state.services), clients=ctx.hub.clients,
                  counts=ctx.stats.counts(), rng=ctx.stats.date_range(), full_day=FULL_DAY,
                  visits=_visits(ctx, today))


def _text_page(name: str, title: tuple[str, str], description: tuple[str, str],
               with_ads: tuple[tuple[str, str], tuple[str, str]] | None = None):
    """Een vaste tekstpagina. `with_ads` geeft de titel en beschrijving voor als er advertenties aan staan."""
    plain = (title, description)

    @both(name)
    def page(request: Request, lang: str) -> HTMLResponse:
        ctx = request.app.state.ctx
        i = LANGS.index(lang)
        title, description = with_ads if with_ads and ctx.settings.adsense_client else plain
        rng = ctx.stats.date_range()
        window = _window(ctx)
        return render(request, lang, f"{name}.html", name=name, title=title[i], description=description[i],
                      crumbs=[(title[i].split(":")[0], url(lang, name))], rng=rng,
                      national=ctx.stats.total("all", "", *window) if window else Agg(),
                      years=ctx.stats.by_period("all", "", "year") if rng else [])
    return page


@both("refund")
def refund_page(request: Request, lang: str) -> HTMLResponse:
    ctx = request.app.state.ctx

    def L(nl: str, en: str) -> str:
        return nl if lang == "nl" else en

    window = _window(ctx)
    return render(
        request, lang, "refund.html", name="refund",
        title=L("Geld terug bij treinvertraging: regels per vervoerder", "Train delay refund in the Netherlands"),
        description=L(
            "Vanaf 30 minuten vertraging krijg je bij NS de helft van de ritprijs terug, vanaf 60 minuten alles. "
            "De regels, termijnen en uitzonderingen van NS, Arriva, Keolis, Qbuzz en Breng op een rij.",
            "From a 30-minute delay NS refunds half the fare, from 60 minutes the full fare. The rules, deadlines "
            "and exclusions of NS, Arriva, Keolis, Qbuzz and Breng in one place."),
        crumbs=[(L("Geld terug bij vertraging", "Delay refund"), url(lang, "refund"))],
        graph=[refund.faq_node(lang)], faq=refund.FAQ[lang], amounts=refund.NS_AMOUNTS[lang], checked=refund.CHECKED,
        national=ctx.stats.total("all", "", *window) if window else Agg())


_text_page("method", ("Methode: zo meten we treinvertragingen", "Method: how we measure train delays"),
           (("Definities, bronnen en rekenregels achter de cijfers: wat op tijd is, hoe uitval telt en waarom de "
            "cijfers afwijken van die van NS en ProRail."),
            ("Definitions, sources and calculation rules behind the figures: what counts as on time, how cancellations "
            "are counted and why the figures differ from those of NS and ProRail.")))
_text_page("about", ("Over deze site", "About this site"),
           (("Een onofficiële, onafhankelijke site die de vertraging van alle reizigerstreinen in Nederland live toont "
            "en vastlegt."), ("An unofficial, independent site that shows and records the delay of every passenger "
            "train in the Netherlands.")))
_text_page("privacy", ("Privacy: geen cookies, geen tracking", "Privacy: no cookies, no tracking"),
           ("Deze site plaatst geen cookies, toont geen advertenties en laadt geen scripts van derden.",
            "This site sets no cookies, shows no ads and loads no third-party scripts."),
           with_ads=(("Privacy: advertenties en cookies", "Privacy: ads and cookies"),
                     (("Deze site toont advertenties van Google AdSense. Welke cookies daarbij horen, wat je kunt "
                      "weigeren en wat de site zelf bijhoudt."),
                      ("This site shows ads from Google AdSense. Which cookies come with them, what you can refuse "
                      "and what the site itself records."))))


# --- robots, sitemaps, llms.txt -------------------------------------------------


def _sitemap(base: str, entries: list[tuple[str, tuple]]) -> Response:
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">']
    for name, parts in entries:
        links = f'<xhtml:link rel="alternate" hreflang="x-default" href="{base}{url("nl", name, *parts)}"/>' + "".join(f'<xhtml:link rel="alternate" hreflang="{code}" href="{base}{url(code, name, *parts)}"/>'
                        for code in LANGS)
        out.extend(f"<url><loc>{base}{url(code, name, *parts)}</loc>{links}</url>" for code in LANGS)
    out.append("</urlset>")
    return Response("\n".join(out), media_type="application/xml", headers={"Cache-Control": "public, max-age=3600"})


SITEMAPS = ("pages", "stations", "routes", "series", "operators", "trains", "periods")


@router.get("/sitemap.xml", include_in_schema=False)
def sitemap_index(request: Request) -> Response:
    base = request.app.state.ctx.settings.base_url
    body = "".join(f"<sitemap><loc>{base}/sitemaps/{name}.xml</loc></sitemap>" for name in SITEMAPS)
    return Response(f'<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                    f"{body}</sitemapindex>", media_type="application/xml")


@router.get("/sitemaps/{name}.xml", include_in_schema=False)
def sitemap(name: str, request: Request) -> Response:
    ctx = request.app.state.ctx
    stats = ctx.stats
    places = directory(ctx)
    window = _window(ctx)
    entries: list[tuple[str, tuple]] = []
    if name == "pages":
        entries = [(page, ()) for page in ("map", "delays", "punctuality", "stations", "route", "disruptions", "refund", "method", "about")]
    elif name == "stations" and window:
        aggs = stats.ranking("station", *window)
        entries = [("station", (p.slug,)) for p in places.by_code.values() if p.code in aggs and aggs[p.code].planned]
    elif name == "routes":
        entries = [("route", (places.by_code[a].slug, places.by_code[b].slug)) for a, b in sorted(_indexed_routes(stats))
                   if a in places.by_code and b in places.by_code]
    elif name == "series" and window:
        entries = [("series", (key,)) for key, agg in sorted(stats.ranking("series", *window).items())
                   if key.isdigit() and agg.planned >= 365]
    elif name == "operators" and window:
        aggs = by_brand(stats.ranking("operator", *window))
        entries = [("operator", (operator_slug(key),)) for key in sorted(aggs) if aggs[key].planned]
    elif name == "trains":
        entries = [("train", (number,)) for number in stats.regular_trains(_today(ctx).isoformat())]
    elif name == "periods":
        days = stats.by_period("all", "", "day")
        quality = stats.quality("0000", "9999")
        full = [d for d, agg in days if agg.planned and quality.get(d, 1.0) >= FULL_DAY]
        entries = [("punctuality", (p,)) for p in sorted({d[:4] for d in full} | {d[:7] for d in full} | set(full))]
    elif name not in SITEMAPS:
        return Response("not found", status_code=404)
    return _sitemap(ctx.settings.base_url, entries)


@router.get("/robots.txt", include_in_schema=False)
def robots(request: Request) -> PlainTextResponse:
    base = request.app.state.ctx.settings.base_url
    return PlainTextResponse(f"User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /partials/\n\nSitemap: {base}/sitemap.xml\n")


@router.get("/ads.txt", include_in_schema=False)
def ads_txt(request: Request) -> PlainTextResponse:
    """Verklaart welke partij advertenties op deze site mag verkopen; alleen als er advertenties aan staan."""
    client = request.app.state.ctx.settings.adsense_client
    if not client:
        raise HTTPException(status_code=404)
    return PlainTextResponse(f"google.com, {client.removeprefix('ca-')}, DIRECT, f08c47fec0942fa0\n")


@router.get("/llms.txt", include_in_schema=False)
def llms(request: Request) -> PlainTextResponse:
    ctx = request.app.state.ctx
    base = ctx.settings.base_url
    f = Fmt("en")
    window = _window(ctx)
    figures = ""
    if window:
        cur = ctx.stats.total("all", "", *window)
        figures = (f"\nOver the 365 days up to {window[1]}, {f.pct(cur.p3)} of arrivals were less than 3 minutes late, "
                   f"{f.pct(cur.p5)} less than 5 minutes late, and {f.pct(cur.p_cancelled)} of scheduled arrivals were "
                   f"cancelled ({f.big(cur.planned)} arrivals).\n")
    return PlainTextResponse(f"""# {ctx.settings.site_name}

> Unofficial, independent site that shows the live delay of every passenger train in the Netherlands on a map and
> records it. Punctuality statistics go back to 1 January 2019. Available in Dutch and English.
{figures}
## Definitions

- On time: a train arrives at a stop less than 3 minutes late (the ProRail definition of train punctuality). The share under 5 minutes is shown as well.
- Cancelled: a scheduled arrival that did not take place. Reported separately, never as a delay.
- Reliability: arrivals on time divided by scheduled arrivals, so a cancellation counts as not on time.
- These figures are not the NS passenger punctuality, which is based on check-in and check-out data.

## Sources

- Live data: NS InfoPlus via the GOVI/NDOV open data feed (CC0).
- History 2019 to last month: Rijden de Treinen open train archive (CC BY 4.0), delays in whole minutes.

## Pages

- [Live map]({base}/en/): position and delay of every train
- [Delays now]({base}{url("en", "delays")}): current share on time and most delayed trains
- [Punctuality]({base}{url("en", "punctuality")}): figures per year, month and day since 2019, per operator, station and train series
- [Stations]({base}{url("en", "stations")}): live board and punctuality per station
- [Route check]({base}{url("en", "route")}): reliability between two stations by departure hour and weekday
- [Disruptions]({base}{url("en", "disruptions")}): current incidents
- [Method]({base}{url("en", "method")}): definitions, sources and differences with official figures
""")
