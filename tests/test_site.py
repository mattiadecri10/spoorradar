"""De inhoudspagina's, op een kleine database met dagcijfers en ritdetail."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from spoorradar import config
from spoorradar.stats.queries import Agg
from spoorradar.stats.rollup import build_route_pairs, rollup_day
from spoorradar.store.db import Store
from spoorradar.web import charts
from spoorradar.web.app import create_app
from spoorradar.web.fmt import Fmt
from spoorradar.web.urls import operator_slug, slugify, url

TZ = ZoneInfo("Europe/Amsterdam")
STATIONS = {"RTD": "Rotterdam Centraal", "GD": "Gouda", "UT": "Utrecht Centraal"}


def _seed(path, today: date) -> None:
    """Twintig dagen met elk twaalf ritten Rotterdam - Gouda - Utrecht, waarvan één te laat en één uitgevallen."""
    store = Store(path)
    conn = store.conn
    conn.executemany("INSERT INTO stations (code, name) VALUES (?, ?)", STATIONS.items())
    for back in range(1, 21):
        day = today - timedelta(days=back)
        midnight = int(datetime(day.year, day.month, day.day, tzinfo=TZ).timestamp())
        for n in range(12):
            dep = midnight + (7 + n) * 3600
            late = 600 if n == 0 else 0
            cancelled = 2 if n == 1 else 0
            cur = conn.execute(
                "INSERT INTO services (service_date, train_no, operator, type_name, series, origin, destination, "
                "first_dep, last_arr, cancelled, source) VALUES (?, ?, 'NS', 'Intercity', 2800, 'RTD', 'UT', ?, ?, ?, 'live')",
                (day.isoformat(), 2801 + 2 * n, dep, dep + 2400, cancelled))
            sid = cur.lastrowid
            rows = [(sid, 0, "RTD", None, None, None, 0, dep, dep, 0, 0),
                    (sid, 1, "GD", dep + 1200, dep + 1200 + late, late, 0, dep + 1260, dep + 1260 + late, late, 0),
                    (sid, 2, "UT", dep + 2400, dep + 2400 + late, late, 0, None, None, None, 0)]
            conn.executemany("INSERT INTO stops (service_id, seq, station, arr_planned, arr_actual, arr_delay, "
                             "arr_cancelled, dep_planned, dep_actual, dep_delay, dep_cancelled) "
                             "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        conn.commit()
        rollup_day(conn, day.isoformat(), midnight + 2 * 86400)
    conn.execute("UPDATE day_quality SET coverage = 1")
    conn.commit()
    build_route_pairs(conn, today.isoformat())
    store.close()


def _client(tmp_path, **changes):
    settings = replace(config.load(), data_dir=tmp_path, ingest=False, replay=None, base_url="https://example.test",
                       **{"adsense_client": "", **changes})
    _seed(settings.db_path, date.today())
    geometry = tmp_path / "geometry"
    geometry.mkdir()
    coords = {"RTD": (51.925, 4.469), "GD": (52.017, 4.704), "UT": (52.089, 5.110)}
    (geometry / "stations.json").write_text(json.dumps(
        {code: {"name": STATIONS[code], "lat": lat, "lon": lon} for code, (lat, lon) in coords.items()}))
    (geometry / "segments.json").write_text(json.dumps({
        "RTD|GD": [[4.469, 51.925], [4.704, 52.017]], "GD|UT": [[4.704, 52.017], [5.110, 52.089]]}))
    app = create_app(settings)
    with TestClient(app) as test_client:
        test_client.app_ctx = app.state.ctx
        yield test_client


@pytest.fixture()
def client(tmp_path):
    yield from _client(tmp_path)


@pytest.fixture()
def ads_client(tmp_path):
    yield from _client(tmp_path, adsense_client="ca-pub-1234567890123456")


def test_agg_definitions():
    agg = Agg(planned=10, cancelled=2, ontime3=6, ontime5=7, late10=1, delay_min=16)
    assert agg.realised == 8 and agg.p3 == 75.0 and agg.p_cancelled == 20.0
    assert agg.reliability == 60.0 and agg.avg_delay == 2.0 and agg.classes == [6, 1, 0, 1]
    assert Agg().p3 is None


def test_rollup_counts_arrivals(tmp_path):
    path = tmp_path / "spoorradar.sqlite"
    _seed(path, date.today())
    day = (date.today() - timedelta(days=3)).isoformat()
    conn = sqlite3.connect(path)
    row = conn.execute("SELECT n_planned, n_cancelled, n_ontime3, n_late10, source FROM agg_day "
                       "WHERE service_date = ? AND dim = 'all'", (day,)).fetchone()
    assert row == (24, 2, 20, 2, "live")   # twee aankomsten per rit; één rit valt uit, één is 10 minuten te laat
    assert conn.execute("SELECT per_day FROM route_pairs WHERE a = 'RTD' AND b = 'UT'").fetchone()[0] >= 10
    conn.close()


def test_formatting_and_urls():
    assert Fmt("nl").pct(90.55) == "90,5%" or Fmt("nl").pct(90.55) == "90,6%"
    assert Fmt("nl").num(12345.4) == "12.345" and Fmt("en").num(12345.4) == "12,345"
    assert Fmt("nl").day("2026-10-30", weekday=True) == "vrijdag 30 oktober 2026"
    assert url("nl", "station", "gouda") == "/station/gouda" and url("en", "route", "a", "b") == "/en/route/a/b"
    assert slugify("'s-Hertogenbosch") == "s-hertogenbosch" and operator_slug("R-net Qb") == "r-net"
    assert charts.heat_step(96) == 0 and charts.heat_step(70) == 4 and charts.diverge_step(-6) == -2


@pytest.mark.parametrize("lang", ["nl", "en"])
def test_all_page_kinds_render(client, lang):
    day = (date.today() - timedelta(days=3)).isoformat()
    paths = [url(lang, "delays"), url(lang, "punctuality"), url(lang, "punctuality", day[:4]),
             url(lang, "punctuality", day[:7]), url(lang, "punctuality", day), url(lang, "stations"),
             url(lang, "station", "utrecht-centraal"), url(lang, "route"),
             url(lang, "route", "rotterdam-centraal", "utrecht-centraal"), url(lang, "series", 2800),
             url(lang, "operator", "ns"), url(lang, "train", 2801), url(lang, "disruptions"), url(lang, "method"),
             url(lang, "about"), url(lang, "privacy"), url(lang, "refund")]
    for path in paths:
        page = client.get(path)
        assert page.status_code == 200, path
        assert f'<html lang="{lang}">' in page.text and "application/ld+json" in page.text, path
        assert f'<link rel="canonical" href="https://example.test{path}">' in page.text, path
        assert 'hreflang="nl"' in page.text and 'hreflang="en"' in page.text, path


def test_figures_on_pages(client):
    station = client.get("/station/utrecht-centraal").text
    assert "90,9%" in station and '"@type":"TrainStation"' in station   # 10 van de 11 gereden treinen op tijd
    route = client.get("/traject/rotterdam-centraal/utrecht-centraal").text
    assert "83,3%" in route                                              # 10 van de 12 geplande treinen
    overview = client.get("/punctualiteit").text
    assert '"@type":"Dataset"' in overview and '"@type":"BreadcrumbList"' in overview


def test_redirects_and_not_found(client):
    assert client.get("/station/UT", follow_redirects=False).headers["location"] == "/station/utrecht-centraal"
    assert client.get("/zoek?q=2801", follow_redirects=False).headers["location"] == "/trein/2801"
    assert client.get("/zoek?q=gouda", follow_redirects=False).headers["location"] == "/station/gouda"
    assert client.get("/traject?van=Gouda&naar=Utrecht+Centraal", follow_redirects=False).headers["location"] == \
        "/traject/gouda/utrecht-centraal"
    for path in ["/punctualiteit/1999", "/punctualiteit/2026-13", "/station/bestaat-niet", "/vervoerder/onbekend",
                 "/traject/gouda/gouda", "/trein/99999"]:
        page = client.get(path)
        assert page.status_code == 404 and "noindex" in page.text, path


def test_train_page_is_noindex(client):
    assert 'content="noindex' not in client.get("/trein/2801").text   # twintig dagen geschiedenis: vindbaar
    assert 'content="noindex' not in client.get("/station/utrecht-centraal").text


def test_sitemaps_robots_and_llms(client):
    index = client.get("/sitemap.xml").text
    assert "https://example.test/sitemaps/stations.xml" in index
    assert "https://example.test/station/utrecht-centraal" in client.get("/sitemaps/stations.xml").text
    assert "https://example.test/en/route/rotterdam-centraal/utrecht-centraal" in client.get("/sitemaps/routes.xml").text
    periods = client.get("/sitemaps/periods.xml").text
    assert f"/punctualiteit/{(date.today() - timedelta(days=3)).isoformat()}" in periods
    assert client.get("/sitemaps/onzin.xml").status_code == 404
    assert "Sitemap: https://example.test/sitemap.xml" in client.get("/robots.txt").text
    assert "less than 3 minutes late" in client.get("/llms.txt").text


def test_disruptions_are_listed(client):
    from spoorradar.models import DisruptionMsg

    state = client.app_ctx.state
    state.apply_disruption(DisruptionMsg(
        kind="station", ident="1-1-GD", dossier="1", publication_type="UPDATE_PUBLICATIE", ts=state.now(),
        valid_until=None, subject=None,
        core=["GD"], section=["RTD", "GD", "UT"],
        raw={"kop": "Rotterdam - Utrecht", "body": "Geen treinen <tot> 12:00.", "stationCode": "ZL", "nummer": "2800",
             "verstoringType": "ERNSTIGE_VERSTORING"}))
    page = client.get("/storingen").text
    assert "Rotterdam - Utrecht" in page and "Geen treinen &lt;tot&gt; 12:00." in page and "/treinserie/2800" in page
    assert "Major disruption" in client.get("/en/disruptions").text


def test_replay_shows_a_recorded_day(client):
    day = (date.today() - timedelta(days=3)).isoformat()
    snap = client.get(f"/api/v1/replay?date={day}&m=450").json()   # 07:30: de eerste trein rijdt met 10 minuten vertraging
    cols = snap["cols"]
    trains = [dict(zip(cols, row, strict=True)) for row in snap["trains"]]
    assert [t["nr"] for t in trains] == [2801] and trains[0]["delay"] == 600 and trains[0]["cls"] == 3
    assert trains[0]["type"] == "IC"                               # afgeleid van de naam van de treinsoort
    assert snap["net"] == [["GD", "UT", 600, 1]] or snap["net"] == [["GD", "RTD", 600, 1]]
    assert client.get(f"/api/v1/replay?date={day}&m=180").json()["trains"] == []
    assert client.get("/api/v1/replay?date=onzin").status_code == 400
    assert client.get("/api/v1/replay/range").json()["max"] == (date.today() - timedelta(days=1)).isoformat()
    partial = client.get(f"/partials/train/2801?date={day}&m=450")
    assert partial.status_code == 200 and "+10 min" in partial.text
    route = client.get(f"/api/v1/trains/2801?date={day}&m=450").json()["route"]
    assert len(route["line"]) == 3 and len(route["stops"]) == 3


def test_segments_and_disruption_partial(client):
    segments = client.get("/api/v1/segments").json()
    assert segments["RTD|GD"][0] == [4.469, 51.925]
    from spoorradar.models import DisruptionMsg

    state = client.app_ctx.state
    state.apply_disruption(DisruptionMsg(
        kind="station", ident="7-1-GD", dossier="7", publication_type="UPDATE_PUBLICATIE", ts=state.now(),
        valid_until=None, subject=None, core=["GD"], section=["GD", "UT"],
        raw={"kop": "Gouda - Utrecht", "body": "Minder treinen.", "stationCode": "RTD"}))
    listed = state.snapshot()["dis"]
    # De marker komt op het spoor met de beperking, niet op het station waar de melding op het bord staat.
    assert listed[0]["id"] == "7" and listed[0]["stations"] == ["GD"] and listed[0]["section"] == ["GD", "UT"]
    partial = client.get("/partials/disruption/7?lang=en")
    assert partial.status_code == 200 and "Gouda - Utrecht" in partial.text and 'data-station="GD"' in partial.text
    assert client.get("/partials/disruption/onbekend").status_code == 404


def test_status_page_and_security_headers(client):
    page = client.get("/status")
    assert page.status_code == 200 and "noindex" in page.text and "Meetdekking" in page.text
    assert "Coverage of the last 14 days" in client.get("/en/status").text
    headers = page.headers
    assert "object-src 'none'" in headers["content-security-policy"] and headers["x-content-type-options"] == "nosniff"
    assert headers["strict-transport-security"].startswith("max-age")   # het testadres is https
    assert client.get("/favicon.ico").headers["content-type"] == "image/svg+xml"
    day = (date.today() - timedelta(days=400)).isoformat()
    assert client.get(f"/api/v1/replay?date={day}").status_code == 400   # buiten de vastgelegde periode


def test_day_pager_skips_days_without_data(client):
    conn = sqlite3.connect(client.app_ctx.settings.db_path)
    gap = (date.today() - timedelta(days=5)).isoformat()
    conn.execute("DELETE FROM agg_day WHERE service_date = ?", (gap,))
    conn.commit()
    conn.close()
    client.app_ctx.stats.clear_cache()
    page = client.get(f"/punctualiteit/{(date.today() - timedelta(days=4)).isoformat()}").text
    assert f"/punctualiteit/{(date.today() - timedelta(days=6)).isoformat()}" in page   # de dag vóór het gat
    assert f'href="/punctualiteit/{gap}" rel="prev"' not in page
    assert client.get(f"/punctualiteit/{gap}").status_code == 404


def test_rate_limit_and_visit_counter(client):
    from spoorradar.web.guard import RateLimiter, Visits, client_ip, page_kind

    limiter = RateLimiter(rate=1, burst=3)
    assert [limiter.allow("a", now=0.0) for _ in range(4)] == [True, True, True, False]
    assert limiter.allow("a", now=2.0) and limiter.allow("b", now=0.0)        # tokens komen terug; ander adres staat los
    assert client_ip({"fly-client-ip": "1.2.3.4"}, "10.0.0.1", trust_proxy=True) == "1.2.3.4"
    assert client_ip({"fly-client-ip": "1.2.3.4"}, "10.0.0.1", trust_proxy=False) == "10.0.0.1"   # kop niet vertrouwd
    assert page_kind("/") == "nl:kaart" and page_kind("/en/station/gouda") == "en:station"
    assert page_kind("/api/v1/trains") is None and page_kind("/robots.txt") is None
    visits = Visits()
    visits.record("/station/gouda", "Mozilla/5.0", 0)
    visits.record("/station/gouda", "Googlebot/2.1", 0)                       # zoekmachine telt niet
    assert [row[1:] for row in visits.take()] == [("nl:station", 1)] and visits.take() == []

    ctx = client.app_ctx
    ctx.limiter.burst, ctx.limiter.rate = 5, 0.001
    ctx.limiter._buckets.clear()
    codes = [client.get("/methode", headers={"user-agent": "Mozilla/5.0"}).status_code for _ in range(7)]
    assert codes[:5] == [200] * 5 and codes[-1] == 429
    assert client.get("/healthz").status_code == 200                           # de gezondheidscheck valt buiten de limiet
    ctx.limiter.burst, ctx.limiter.rate = 120, 15
    ctx.limiter._buckets.clear()
    ctx.store.save_visits(ctx.visits.take())
    assert ("nl:methode", 5) in [row[1:] for row in ctx.store.visits("2000-01-01")]
    assert "paginaweergaven" in client.get("/status").text


def test_operator_variants_share_one_brand_page(client):
    from spoorradar.web.site import by_brand
    from spoorradar.web.urls import operator_brand

    assert operator_slug("Blauwnet A") == operator_slug("Blauwnet K") == operator_slug("Blauwnet") == "blauwnet"
    assert operator_brand("RRReis K") == "RRReis" and operator_brand("NS") == "NS"
    merged = by_brand({"Blauwnet A": Agg(10, 0, 9, 9, 0, 3), "Blauwnet": Agg(20, 2, 15, 16, 1, 9), "63": Agg(5), ".": Agg(1)})
    assert set(merged) == {"Blauwnet"} and merged["Blauwnet"].planned == 30 and merged["Blauwnet"].ontime3 == 24


def test_train_page_has_its_own_figures(client):
    page = client.get("/trein/2801").text          # deze trein was elke dag 10 minuten te laat
    assert "Rotterdam Centraal – Utrecht Centraal" in page and "0 keer met minder dan 3 minuten" in page
    assert "+10 min" in page and "0 van 20" in page
    cancelled = client.get("/trein/2803").text     # deze trein viel elke dag uit
    assert "Op alle 20 dagen" in cancelled
    assert "/trein/2801</loc>" in client.get("/sitemaps/trains.xml").text


def test_head_requests_answer_like_get_without_body(client):
    response = client.head("/punctualiteit")
    assert response.status_code == 200
    assert response.content == b""
    assert client.head("/bestaat-niet").status_code == 404


def test_map_page_has_one_heading(client):
    assert client.get("/").text.count("<h1") == 1


def test_precomputed_detail_matches_direct_computation(client):
    from spoorradar.web.app import _build_detail, _stale_details

    ctx = client.app_ctx
    now = int(ctx.clock.now())
    direct_station = ctx.stats.station_detail("GD", now)
    direct_route = ctx.stats.route("RTD", "UT", now)
    stale = _stale_details(ctx, ctx.stats)
    assert ("station", "GD") in stale and ("route", "RTD|UT") in stale
    for kind, key in stale:
        _build_detail(ctx, ctx.stats, kind, key)
    assert _stale_details(ctx, ctx.stats) == []
    ctx.stats.clear_cache()
    assert ctx.stats._stored("station", "GD") is not None
    assert ctx.stats.station_detail("GD", now) == direct_station
    assert ctx.stats.route("RTD", "UT", now) == direct_route
    assert direct_route["total"].planned > 0
    assert client.get("/station/gouda").status_code == 200
    assert client.get("/traject/rotterdam-centraal/utrecht-centraal").status_code == 200


def test_counts_serve_last_known_value_until_refreshed(client):
    ctx = client.app_ctx
    before = ctx.stats.refresh_counts()
    assert before["stops"] > 0
    with ctx.store.lock:
        ctx.store.conn.execute("DELETE FROM stops")
        ctx.store.conn.commit()

    assert ctx.stats.counts() == before
    assert ctx.stats.refresh_counts()["stops"] == 0
    assert ctx.stats.counts_age() < 5


def test_counts_survive_a_restart_without_recounting(client):
    from spoorradar.stats.queries import Stats
    from spoorradar.web.app import _prewarm

    ctx = client.app_ctx
    ctx.stats._counted = float("-inf")
    _prewarm(ctx)
    saved = ctx.stats.counts()
    fresh = Stats(ctx.settings.db_path)
    fresh.refresh_counts = lambda: (_ for _ in ()).throw(AssertionError("telt opnieuw"))

    try:
        assert fresh.counts() == saved
    finally:
        fresh.close()


def test_visitor_address_behind_cloudflare_comes_from_its_header_only():
    from spoorradar.web.guard import client_ip

    via_cloudflare = {"fly-client-ip": "172.70.1.2", "cf-connecting-ip": "5.6.7.8"}
    spoofed = {"fly-client-ip": "1.2.3.4", "cf-connecting-ip": "5.6.7.8"}

    assert client_ip(via_cloudflare, "10.0.0.1", trust_proxy=True) == "5.6.7.8"
    assert client_ip(spoofed, "10.0.0.1", trust_proxy=True) == "1.2.3.4"
    assert client_ip(via_cloudflare, "10.0.0.1", trust_proxy=False) == "10.0.0.1"


def test_refund_page_is_linked_and_in_sitemap(client):
    page = client.get("/geld-terug-bij-treinvertraging")
    english = client.get("/en/train-delay-refund")

    assert page.status_code == 200 and english.status_code == 200
    assert "<h1>Geld terug bij treinvertraging" in page.text
    assert "<h1>Money back for a delayed train" in english.text
    assert '"@type":"FAQPage"' in page.text
    assert 'href="/geld-terug-bij-treinvertraging"' in client.get("/over").text      # in de voet van elke pagina
    assert "https://example.test/geld-terug-bij-treinvertraging" in client.get("/sitemaps/pages.xml").text


def test_without_adsense_nothing_from_google_is_loaded(client):
    for path in ("/", "/over", "/privacy"):
        page = client.get(path)
        assert "googlesyndication" not in page.text, path
        assert "googlesyndication" not in page.headers["content-security-policy"], path
    assert client.get("/ads.txt").status_code == 404
    assert "geen cookies" in client.get("/privacy").text


@pytest.mark.parametrize("path", ["/", "/en/", "/over", "/station/utrecht-centraal"])
def test_with_adsense_every_page_loads_the_ad_script(ads_client, path):
    page = ads_client.get(path)
    policy = page.headers["content-security-policy"]

    assert "pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-1234567890123456" in page.text
    assert "'strict-dynamic'" in policy and "frame-src https:" in policy
    assert "object-src 'none'" in policy and "frame-ancestors 'none'" in policy


def test_with_adsense_ads_txt_and_honest_privacy_texts(ads_client):
    ads_txt = ads_client.get("/ads.txt")
    privacy = ads_client.get("/privacy").text
    about = ads_client.get("/over").text

    assert ads_txt.text.strip() == "google.com, pub-1234567890123456, DIRECT, f08c47fec0942fa0"
    assert ads_txt.headers["content-type"].startswith("text/plain")
    assert "Google AdSense" in privacy and "plaatst geen cookies" not in privacy
    assert "toont geen advertenties" not in about and "Google AdSense" in about
    assert "No ads" not in ads_client.get("/en/about").text


def test_adsense_client_setting_is_validated(monkeypatch):
    monkeypatch.setenv("SPOORRADAR_ADSENSE_CLIENT", "ca-pub-1234567890123456")
    assert config.load().adsense_client == "ca-pub-1234567890123456"
    monkeypatch.setenv("SPOORRADAR_ADSENSE_CLIENT", "<script>")
    with pytest.raises(ValueError):
        config.load()
