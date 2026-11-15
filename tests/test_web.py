"""De website en API, zonder verbinding met de feed."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from spoorradar import config
from spoorradar.models import StationRef
from spoorradar.state.service import Service, Stop
from spoorradar.web.app import create_app


@pytest.fixture()
def client(tmp_path):
    settings = replace(config.load(), data_dir=tmp_path, ingest=False, replay=None)
    app = create_app(settings)
    with TestClient(app) as test_client:
        now = app.state.ctx.state.now()
        app.state.ctx.state.services[("2026-11-15", 2835)] = Service(
            "2026-11-15", 2835, operator="NS", type_code="IC", type_name="Intercity", has_journey=True, stops=[
                Stop("RTD", "Rotterdam Centraal", dep_planned=now - 600, dep_actual=now - 300, dep_delay=300),
                Stop("UT", "Utrecht <Centraal>", arr_planned=now + 600, arr_actual=now + 900, arr_delay=300),
            ])
        app.state.ctx.state.station_names["UT"] = StationRef("UT", "Utrecht Centraal")
        yield test_client


def test_health_and_status(client):
    assert client.get("/healthz").json() == {"ok": True}
    status = client.get("/api/v1/status").json()
    assert status["mode"] == "uit" and status["services_in_memory"] == 1


def test_map_page_in_both_languages(client):
    nl = client.get("/")
    assert nl.status_code == 200 and '<html lang="nl">' in nl.text and "Zoek trein of station" in nl.text
    assert "nonce-" in nl.headers["content-security-policy"]
    en = client.get("/en/")
    assert '<html lang="en">' in en.text and "Search train or station" in en.text


def test_train_partial_escapes_and_shows_delay(client):
    page = client.get("/partials/train/2835?lang=nl")
    assert page.status_code == 200
    assert "+5 min" in page.text and "Utrecht &lt;Centraal&gt;" in page.text and "<Centraal>" not in page.text
    assert client.get("/partials/train/99999").status_code == 404


def test_station_partial_and_api(client):
    board = client.get("/partials/station/ut")  # de trein komt hier over tien minuten aan
    assert board.status_code == 200 and "2835" in board.text
    assert client.get("/partials/station/XXXX").status_code == 404
    detail = client.get("/api/v1/trains/2835").json()
    assert detail["delay"] == 300 and detail["cls"] == 2 and len(detail["stops"]) == 2
    assert client.get("/api/v1/trains/1").status_code == 404
    assert "trains" in client.get("/api/v1/trains").json()
