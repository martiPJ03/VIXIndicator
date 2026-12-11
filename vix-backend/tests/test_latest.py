import datetime as dt
import json
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import repo
from app.candles import Candle, DailyCandle
from app.api.vix_routes import get_current_time
from app.db import get_session
from app.main import create_app

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "api"


def utc(*args) -> dt.datetime:
    return dt.datetime(*args, tzinfo=dt.timezone.utc)


# A Thursday, while the market is open.
NOW = utc(2026, 12, 10, 15, 35)


def load(name):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture
def client(session):
    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_current_time] = lambda: NOW
    return TestClient(app)


def add_observation(session, time_stamp, close="17.42"):
    price = Decimal(close)
    candle = Candle(time_stamp, open=price, high=price, low=price, close=price)
    repo.upsert_observations(session, [candle], "yahoo")


def add_daily_close(session, date, close):
    price = Decimal(close)
    candle = DailyCandle(date, open=price, high=price, low=price, close=price)
    repo.upsert_daily(session, [candle], "yahoo")


@pytest.mark.parametrize(
    "fixture_name", ["latest_current", "latest_delayed", "latest_stale"]
)
def test_latest_matches_the_contract_fixture(client, session, fixture_name):
    expected = load(fixture_name)
    add_observation(session, dt.datetime.fromisoformat(expected["timestamp"]))
    add_daily_close(session, dt.date(2026, 12, 9), "17.80")
    # Today's daily candle must not be used as the previous close.
    add_daily_close(session, dt.date(2026, 12, 10), "17.42")

    response = client.get("/api/v1/vix/latest")

    assert response.status_code == 200
    body = response.json()
    # Set by the database when the row is written.
    assert body.pop("last_updated").endswith("Z")
    del expected["last_updated"]
    assert body == expected


def test_latest_uses_the_newest_observation(client, session):
    add_observation(session, utc(2026, 12, 10, 15, 25), close="18.00")
    add_observation(session, utc(2026, 12, 10, 15, 30), close="17.42")

    assert client.get("/api/v1/vix/latest").json()["value"] == 17.42


def test_latest_without_a_previous_close(client, session):
    add_observation(session, utc(2026, 12, 10, 15, 30))

    body = client.get("/api/v1/vix/latest").json()

    assert body["previous_close"] is None
    assert body["change"] is None
    assert body["change_percent"] is None


def test_latest_with_an_empty_database(client):
    response = client.get("/api/v1/vix/latest")

    assert response.status_code == 503
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json() == load("error_data_unavailable")
