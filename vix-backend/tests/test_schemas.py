import pytest
from pydantic import ValidationError

from app.schemas import (
    DailyPoint,
    ErrorEnvelope,
    HealthResponse,
    HistoryResponse,
    IntradayPoint,
    LatestResponse,
)

LATEST = {
    "symbol": "VIX",
    "value": 17.42,
    "change": -0.38,
    "change_percent": -2.13,
    "previous_close": 17.8,
    "timestamp": "2026-12-10T15:30:00Z",
    "last_updated": "2026-12-10T15:32:05Z",
    "source": "yahoo",
    "status": "current",
    "is_stale": False,
}

PRICES = {"open": 17.5, "high": 17.9, "low": 17.2, "close": 17.4}
INTRADAY = {"timestamp": "2026-12-10T15:30:00Z", **PRICES}
DAILY = {"date": "2026-12-10", **PRICES}


def history(data, **overrides):
    return {
        "symbol": "VIX",
        "range": "1d",
        "interval": "5m",
        "data": data,
        "last_updated": "2026-12-10T15:32:05Z",
        **overrides,
    }


def test_latest_round_trips():
    response = LatestResponse.model_validate(LATEST)

    assert response.model_dump(mode="json") == LATEST


@pytest.mark.parametrize(
    "status, is_stale",
    [("current", False), ("delayed", False), ("stale", True), ("unavailable", True)],
)
def test_latest_is_stale_follows_status(status, is_stale):
    response = LatestResponse.model_validate({**LATEST, "status": status})

    assert response.is_stale is is_stale


def test_latest_allows_missing_previous_close():
    payload = {**LATEST, "previous_close": None, "change": None, "change_percent": None}

    assert LatestResponse.model_validate(payload).change is None


def test_timestamps_are_converted_to_utc():
    payload = {**LATEST, "timestamp": "2026-12-10T10:30:00-05:00"}

    dumped = LatestResponse.model_validate(payload).model_dump(mode="json")

    assert dumped["timestamp"] == "2026-12-10T15:30:00Z"


@pytest.mark.parametrize(
    "override",
    [{"timestamp": "2026-12-10T15:30:00"}, {"status": "old"}, {"value": None}],
)
def test_latest_rejects_invalid_values(override):
    with pytest.raises(ValidationError):
        LatestResponse.model_validate({**LATEST, **override})


@pytest.mark.parametrize(
    "point, point_type, range_value, interval",
    [(INTRADAY, IntradayPoint, "1d", "5m"), (DAILY, DailyPoint, "1y", "1d")],
)
def test_history_round_trips(point, point_type, range_value, interval):
    payload = history([point], range=range_value, interval=interval)

    response = HistoryResponse.model_validate(payload)

    assert isinstance(response.data[0], point_type)
    assert response.model_dump(mode="json") == payload


def test_history_can_be_empty():
    response = HistoryResponse.model_validate(history([], last_updated=None))

    assert response.data == []


@pytest.mark.parametrize(
    "payload",
    [
        history([INTRADAY, DAILY]),
        history([{**INTRADAY, **DAILY}]),
        history([], range="2d"),
        history([], interval="2m"),
    ],
)
def test_history_rejects_invalid_payloads(payload):
    with pytest.raises(ValidationError):
        HistoryResponse.model_validate(payload)


@pytest.mark.parametrize(
    "payload",
    [
        {
            "status": "ok",
            "database": "ok",
            "collector": {
                "status": "ok",
                "last_attempt_at": "2026-12-10T15:32:00Z",
                "last_success_at": "2026-12-10T15:32:05Z",
                "consecutive_failures": 0,
            },
        },
        {"status": "degraded", "database": "error", "collector": None},
    ],
)
def test_health_round_trips(payload):
    assert HealthResponse.model_validate(payload).model_dump(mode="json") == payload


def test_error_envelope_round_trips():
    payload = {"error": {"code": "rate_limited", "message": "Too many requests."}}

    assert ErrorEnvelope.model_validate(payload).model_dump(mode="json") == payload
