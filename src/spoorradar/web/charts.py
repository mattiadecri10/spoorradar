"""Grafieken als SVG en rasters, opgebouwd op de server.

Kleuren komen uit CSS-variabelen, zodat licht en donker elk hun eigen gevalideerde tinten gebruiken.
Elke waarde heeft een `data-tip` voor de tooltip en staat ook in een tabel op de pagina.
"""

from __future__ import annotations

import calendar
import math
from datetime import date

from markupsafe import Markup, escape

W, H = 640, 240
LEFT, RIGHT, TOP, BOTTOM = 40, 16, 12, 26

# Grenzen voor het aandeel te laat (3 minuten of meer), in procenten.
HEAT_STEPS = (5, 10, 15, 25)
# Grenzen voor het verschil met het gemiddelde, in procentpunten.
DIVERGE_STEPS = (-5, -1.5, 1.5, 5)


def heat_step(p3: float | None) -> int | None:
    """Stap 0 (weinig te laat) tot 4 (veel te laat) voor de heatmap."""
    if p3 is None:
        return None
    late = 100 - p3
    return sum(late >= edge for edge in HEAT_STEPS)


def diverge_step(diff: float | None) -> int | None:
    """Stap -2 (veel slechter dan gemiddeld) tot 2 (veel beter)."""
    if diff is None:
        return None
    return sum(diff >= edge for edge in DIVERGE_STEPS) - 2


def _domain(values: list[float]) -> tuple[float, float]:
    lo, hi = min(values), max(values)
    lo = math.floor(lo / 5) * 5
    hi = min(100.0, math.ceil(hi / 5) * 5) if hi <= 100 else math.ceil(hi / 5) * 5
    if hi - lo < 5:
        lo = max(0.0, hi - 5)
    return lo, hi


def line_chart(points: list[tuple[str, float | None]], ticks: list[tuple[int, str]], label: str, unit: str = "%",
               fmt=str) -> Markup:
    """Lijngrafiek met één reeks. `points` is (tooltiptekst, waarde); `ticks` is (index, astekst)."""
    values = [v for _, v in points if v is not None]
    if len(values) < 2:
        return Markup("")
    lo, hi = _domain(values)
    plot_w, plot_h = W - LEFT - RIGHT, H - TOP - BOTTOM
    step = plot_w / max(1, len(points) - 1)

    def x(i: int) -> float:
        return LEFT + i * step

    def y(v: float) -> float:
        return TOP + plot_h * (1 - (v - lo) / (hi - lo))

    out = [f'<svg class="chart" viewBox="0 0 {W} {H}" role="img" aria-label="{escape(label)}">']
    # Lijnen op veelvouden van 5 waar dat past, anders vier gelijke stappen.
    lines = int((hi - lo) / 5) if (hi - lo) % 5 == 0 and (hi - lo) / 5 <= 6 else 4
    for n in range(lines + 1):
        value = lo + (hi - lo) * n / lines
        out.append(f'<line class="grid" x1="{LEFT}" x2="{W - RIGHT}" y1="{y(value):.1f}" y2="{y(value):.1f}"/>')
        out.append(f'<text class="axis" x="{LEFT - 6}" y="{y(value) + 4:.1f}" text-anchor="end">{value:g}{unit}</text>')
    for index, text in ticks:
        out.append(f'<text class="axis" x="{x(index):.1f}" y="{H - 8}" text-anchor="middle">{escape(text)}</text>')
    path, pen = [], False
    for i, (_, value) in enumerate(points):
        if value is None:
            pen = False
            continue
        path.append(f'{"L" if pen else "M"}{x(i):.1f} {y(value):.1f}')
        pen = True
    out.append(f'<path class="line" d="{" ".join(path)}"/>')
    for i, (tip, value) in enumerate(points):
        if value is None:
            continue
        out.append(
            f'<g class="pt" data-tip="{escape(tip)}: {escape(fmt(value))}">'
            f'<rect x="{x(i) - step / 2:.1f}" y="{TOP}" width="{step:.1f}" height="{plot_h}"/>'
            f'<line x1="{x(i):.1f}" x2="{x(i):.1f}" y1="{TOP}" y2="{TOP + plot_h}"/>'
            f'<circle cx="{x(i):.1f}" cy="{y(value):.1f}" r="4"/></g>')
    out.append("</svg>")
    return Markup("".join(out))


def sparkline(values: list[float | None]) -> Markup:
    known = [v for v in values if v is not None]
    if len(known) < 2:
        return Markup("")
    lo, hi = min(known), max(known)
    span = (hi - lo) or 1
    w, h = 96, 28
    step = (w - 6) / max(1, len(values) - 1)
    coords = [(3 + i * step, 3 + (h - 6) * (1 - (v - lo) / span)) for i, v in enumerate(values) if v is not None]
    points = " ".join(f"{cx:.1f},{cy:.1f}" for cx, cy in coords)
    cx, cy = coords[-1]
    return Markup(f'<svg class="spark" viewBox="0 0 {w} {h}" width="{w}" height="{h}" aria-hidden="true">'
                  f'<polyline points="{points}"/><circle cx="{cx:.1f}" cy="{cy:.1f}" r="2.5"/></svg>')


def month_grid(year: int, month: int) -> list[date | None]:
    """Dagen van een maand met lege plekken ervoor, zodat de eerste kolom maandag is."""
    first_weekday, days = calendar.monthrange(year, month)
    return [None] * first_weekday + [date(year, month, d) for d in range(1, days + 1)]
