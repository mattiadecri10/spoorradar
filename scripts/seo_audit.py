"""SEO-controle op een steekproef van pagina's, zonder de feed te gebruiken.

Gebruik: SPOORRADAR_INGEST=0 uv run python scripts/seo_audit.py
Controleert titel, beschrijving, H1, koppenvolgorde, canonical, hreflang (wederkerig), JSON-LD en interne links.
"""

from __future__ import annotations

import itertools
import json
import re
import sys
from collections import Counter

from fastapi.testclient import TestClient

from spoorradar.web.app import create_app

START = ["/", "/vertragingen", "/punctualiteit", "/punctualiteit/2025", "/punctualiteit/2026-10",
         "/punctualiteit/2026-10-30", "/stations", "/station/utrecht-centraal", "/station/zwolle", "/traject",
         "/traject/amsterdam-centraal/utrecht-centraal", "/treinserie/2800", "/vervoerder/arriva", "/storingen",
         "/methode", "/over", "/privacy"]


def attr(html: str, pattern: str) -> list[str]:
    return re.findall(pattern, html, flags=re.DOTALL)


def main() -> int:
    app = create_app()
    problems: list[str] = []
    titles: Counter[str] = Counter()
    descriptions: Counter[str] = Counter()
    links: set[str] = set()
    with TestClient(app) as client:
        base = app.state.ctx.settings.base_url
        pages = START + [p.replace("/", "/en/", 1) if p != "/" else "/en/" for p in ()]
        seen: dict[str, str] = {}
        queue = list(pages)
        while queue:
            path = queue.pop()
            if path in seen:
                continue
            response = client.get(path)
            if response.status_code != 200:
                problems.append(f"{path}: status {response.status_code}")
                continue
            html = seen[path] = response.text
            title = (attr(html, r"<title>(.*?)</title>") or [""])[0]
            desc = (attr(html, r'<meta name="description" content="(.*?)">') or [""])[0]
            titles[title] += 1
            descriptions[desc] += 1
            if not 25 <= len(title) <= 65:
                problems.append(f"{path}: titel {len(title)} tekens: {title}")
            if not 70 <= len(desc) <= 200:
                problems.append(f"{path}: beschrijving {len(desc)} tekens")
            h1 = attr(html, r"<h1[ >]")
            if len(h1) != 1 and path not in ("/", "/en/"):
                problems.append(f"{path}: {len(h1)} h1-koppen")
            levels = [int(n) for n in attr(html, r"<h([1-6])[ >]")]
            for a, b in itertools.pairwise(levels):
                if b > a + 1:
                    problems.append(f"{path}: kop springt van h{a} naar h{b}")
                    break
            canonical = (attr(html, r'<link rel="canonical" href="(.*?)">') or [""])[0]
            if canonical != base + path:
                problems.append(f"{path}: canonical is {canonical}")
            alternates = dict(attr(html, r'<link rel="alternate" hreflang="(.*?)" href="(.*?)">'))
            if set(alternates) != {"nl", "en", "x-default"}:
                problems.append(f"{path}: hreflang {sorted(alternates)}")
            elif canonical not in alternates.values():
                problems.append(f"{path}: canonical staat niet in de hreflang-set")
            else:
                other = alternates["en"] if alternates["nl"] == canonical else alternates["nl"]
                other_path = other.removeprefix(base)
                if other_path not in seen:
                    queue.append(other_path)
            for block in attr(html, r'<script type="application/ld\+json">(.*?)</script>'):
                try:
                    json.loads(block)
                except ValueError:
                    problems.append(f"{path}: JSON-LD is geen geldige JSON")
            if "application/ld+json" not in html:
                problems.append(f"{path}: geen JSON-LD")
            if 'content="noindex' in html:
                problems.append(f"{path}: noindex op een pagina uit de steekproef")
            links.update(href for href in attr(html, r'<a [^>]*href="(/[^"#?]*)') if not href.startswith("/static"))
        # Wederkerigheid: de andere taal moet terugwijzen.
        for path, html in seen.items():
            alternates = dict(attr(html, r'<link rel="alternate" hreflang="(.*?)" href="(.*?)">'))
            for lang in ("nl", "en"):
                target = alternates.get(lang, "").removeprefix(base)
                if target in seen and base + path not in dict(
                        attr(seen[target], r'<link rel="alternate" hreflang="(.*?)" href="(.*?)">')).values():
                    problems.append(f"{path}: {target} wijst niet terug")
        broken = []
        sample = sorted(links)[::max(1, len(links) // 250)]
        for href in sample:
            status = client.get(href, follow_redirects=True).status_code
            if status != 200:
                broken.append(f"{href}: {status}")
        problems += [f"kapotte link {item}" for item in broken]
    problems += [f"dubbele titel ({n}x): {t}" for t, n in titles.items() if n > 1]
    problems += [f"dubbele beschrijving ({n}x): {d[:60]}" for d, n in descriptions.items() if n > 1]
    print(f"{len(seen)} pagina's, {len(links)} unieke interne links, {len(sample)} gevolgd")
    for line in problems:
        print(" -", line)
    print("geen problemen" if not problems else f"{len(problems)} problemen")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
