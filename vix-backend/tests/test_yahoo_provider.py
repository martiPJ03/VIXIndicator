"""Yahoo provider parsing against saved fixtures. No network access."""

import datetime as dt
import json
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from app.providers import ProviderError, YahooProvider

FIXTURES = Path(__file__).parent / "fixtures" / "yahoo"


def provider_returning(status_code: int = 200, body: str | None = None, fixture: str | None = None):
    if fixture is not None:
        body = (FIXTURES / fixture).read_text()
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(status_code, text=body or "")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return YahooProvider(base_url="https://yahoo.test", client=client), requests


def test_intraday_parses_fixture():
    provider, requests = provider_returning(fixture="intraday.json")
    candles = provider.fetch_intraday()

    assert len(candles) == 8
    assert candles[0].time_stamp == dt.datetime(2026, 12, 11, 8, 15, tzinfo=dt.timezone.utc)
    assert candles[0].open == Decimal("27.37")
    assert candles[0].close == Decimal("27.41")
    assert candles == sorted(candles, key=lambda candle: candle.time_stamp)
    assert requests[0].url.path == "/v8/finance/chart/^VIX"
    assert requests[0].url.params["interval"] == "1m"


def test_intraday_skips_null_candles():
    provider, _ = provider_returning(fixture="intraday_with_nulls.json")
    candles = provider.fetch_intraday()

    assert len(candles) == 6  # 8 rows, one fully null and one with a null close
    assert all(candle.close > 0 for candle in candles)


def test_daily_uses_exchange_local_date():
    provider, _ = provider_returning(fixture="daily.json")
    candles = provider.fetch_daily()

    assert [candle.date for candle in candles] == [
        dt.date(2026, 12, day) for day in (7, 8, 9, 10, 11)
    ]
    assert candles[-1].close == Decimal("23.25")
    assert candles[-1].high == Decimal("27.95")


@pytest.mark.parametrize("fixture", ["empty_result.json", "error_not_found.json"])
def test_empty_result_returns_no_candles(fixture):
    provider, _ = provider_returning(fixture=fixture)
    assert provider.fetch_intraday() == []
    assert provider.fetch_daily() == []


@pytest.mark.parametrize("status_code", [429, 500, 502, 503])
def test_rate_limit_and_server_errors_are_retryable(status_code):
    provider, _ = provider_returning(status_code=status_code)
    with pytest.raises(ProviderError) as error_info:
        provider.fetch_intraday()
    assert error_info.value.retryable


def test_client_error_is_not_retryable():
    provider, _ = provider_returning(status_code=403)
    with pytest.raises(ProviderError) as error_info:
        provider.fetch_daily()
    assert not error_info.value.retryable


def test_network_failure_is_retryable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = YahooProvider(base_url="https://yahoo.test", client=client)
    with pytest.raises(ProviderError) as error_info:
        provider.fetch_intraday()
    assert error_info.value.retryable


@pytest.mark.parametrize("body", ["not json", "{}", '{"chart": null}'])
def test_malformed_body_raises(body):
    provider, _ = provider_returning(body=body)
    with pytest.raises(ProviderError):
        provider.fetch_intraday()


def test_unexpected_error_body_raises():
    body = json.dumps({"chart": {"result": None, "error": {"code": "Bad Request", "description": "x"}}})
    provider, _ = provider_returning(body=body)
    with pytest.raises(ProviderError):
        provider.fetch_intraday()


def test_invalid_candles_are_dropped():
    body = json.loads((FIXTURES / "intraday.json").read_text())
    quote = body["chart"]["result"][0]["indicators"]["quote"][0]
    quote["high"][1] = quote["low"][1] - 1  # high below low
    quote["close"][2] = 500.0  # out of range
    body["chart"]["result"][0]["timestamp"][3] = int(dt.datetime.now(dt.timezone.utc).timestamp()) + 3600
    provider, _ = provider_returning(body=json.dumps(body))

    assert len(provider.fetch_intraday()) == 5
