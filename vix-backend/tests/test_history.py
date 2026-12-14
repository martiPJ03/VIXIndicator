import datetime as dt
from decimal import Decimal

import pytest

from app import repo
from app.candles import Candle, DailyCandle
from app.history import MAX_POINTS, downsample
from tests.test_latest import add_daily_close, add_observation, client, load, utc  # noqa: F401

URL = "/api/v1/vix/history"
# Ends mid-bucket, so the window holds only whole buckets.
LATEST = utc(2026, 12, 10, 20, 59)


def add_minutes(session, count, end=LATEST):
    """One observation per minute, the last one at `end`."""
    for minutes_back in range(count):
        add_observation(session, end - dt.timedelta(minutes=minutes_back))


def add_days(session, count, last=dt.date(2026, 12, 10)):
    for days_back in range(count):
        add_daily_close(session, last - dt.timedelta(days=days_back), "17.00")


@pytest.mark.parametrize(
    "range_name, interval, minutes, expected_count",
    [
        ("1d", None, 3 * 24 * 60, 24 * 12),  # defaults to 5m
        ("1d", "1m", 3 * 24 * 60, 24 * 60),
        ("1d", "30m", 3 * 24 * 60, 48),
        ("1d", "1h", 3 * 24 * 60, 24),
        ("1w", None, 9 * 24 * 60, 7 * 48),  # defaults to 30m
        ("1w", "5m", 9 * 24 * 60, 7 * 24 * 12 // 2),  # 2016 buckets, merged in pairs
        ("1w", "1h", 9 * 24 * 60, 7 * 24),
        ("1m", None, 32 * 24 * 60, 30 * 24),  # defaults to 1h
    ],
)
def test_intraday_ranges(client, session, range_name, interval, minutes, expected_count):
    add_minutes(session, minutes)
    params = {"range": range_name, **({"interval": interval} if interval else {})}

    response = client.get(URL, params=params)

    assert response.status_code == 200
    body = response.json()
    assert body["range"] == range_name
    default_interval = {"1d": "5m", "1w": "30m", "1m": "1h"}[range_name]
    assert body["interval"] == (interval or default_interval)
    assert len(body["data"]) == expected_count
    assert all("timestamp" in point and "date" not in point for point in body["data"])
    stamps = [point["timestamp"] for point in body["data"]]
    assert stamps == sorted(stamps)
    assert body["last_updated"].endswith("Z")


def test_intraday_candles_are_aligned_and_merged(client, session):
    for minute, close in [(0, "10"), (10, "12"), (29, "11"), (30, "20")]:
        price = Decimal(close)
        candle = Candle(
            LATEST.replace(hour=15, minute=minute),
            open=price, high=price + 1, low=price - 1, close=price,
        )
        repo.upsert_observations(session, [candle], "yahoo")

    data = client.get(URL, params={"range": "1d", "interval": "30m"}).json()["data"]

    assert data == [
        {"timestamp": "2026-12-10T15:00:00Z", "open": 10, "high": 13, "low": 9, "close": 11},
        {"timestamp": "2026-12-10T15:30:00Z", "open": 20, "high": 21, "low": 19, "close": 20},
    ]


@pytest.mark.parametrize(
    "range_name, days, expected_count",
    [("1y", 500, 365), ("5y", 2000, 1826)],
)
def test_daily_ranges(client, session, range_name, days, expected_count):
    add_days(session, days)

    body = client.get(URL, params={"range": range_name}).json()

    assert body["interval"] == "1d"
    assert len(body["data"]) == expected_count
    assert all("date" in point and "timestamp" not in point for point in body["data"])
    assert body["data"][-1]["date"] == "2026-12-10"
    assert body["data"][0]["date"] == (
        dt.date(2026, 12, 10) - dt.timedelta(days=expected_count - 1)
    ).isoformat()
    assert body["last_updated"].endswith("Z")


def test_response_shape_matches_the_fixture(client, session):
    add_observation(session, utc(2026, 12, 10, 15, 30), close="17.42")
    expected = load("history_1d")

    body = client.get(URL, params={"range": "1d"}).json()

    assert body["data"] == [
        {"timestamp": "2026-12-10T15:30:00Z", "open": 17.42, "high": 17.42, "low": 17.42, "close": 17.42}
    ]
    assert set(body) == set(expected)


@pytest.mark.parametrize("range_name", ["1d", "1w", "1m", "1y", "5y"])
def test_empty_database_gives_empty_data(client, range_name):
    response = client.get(URL, params={"range": range_name})

    assert response.status_code == 200
    body = response.json()
    assert body["data"] == []
    assert body["last_updated"] is None
    assert body == {**load("history_empty"), "range": range_name, "interval": body["interval"]}


@pytest.mark.parametrize(
    "range_name, interval",
    [("1d", "1d"), ("1w", "1m"), ("1m", "1d"), ("1m", "5m"), ("1y", "5m")],
)
def test_disallowed_pair_is_422(client, range_name, interval):
    response = client.get(URL, params={"range": range_name, "interval": interval})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_range_interval"


@pytest.mark.parametrize(
    "params", [{}, {"range": "2d"}, {"range": "1d", "interval": "7m"}, {"interval": "5m"}]
)
def test_unknown_or_missing_parameter_is_422(client, params):
    response = client.get(URL, params=params)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_parameter"


def candle(minute, open, high, low, close):
    return Candle(
        LATEST + dt.timedelta(minutes=minute),
        *(Decimal(value) for value in (open, high, low, close)),
    )


def test_downsample_leaves_short_lists_alone():
    candles = [candle(0, 1, 2, 0, 1)]
    assert downsample(candles, limit=2) is candles


def test_downsample_merges_neighbours():
    candles = [
        candle(0, 5, 9, 4, 6),
        candle(1, 6, 7, 1, 2),
        candle(2, 2, 3, 2, 3),
        candle(3, 3, 8, 3, 7),
        candle(4, 7, 7, 6, 6),
    ]

    merged = downsample(candles, limit=3)  # groups of 2

    assert merged == [
        candle(0, 5, 9, 1, 2),
        candle(2, 2, 8, 2, 7),
        candle(4, 7, 7, 6, 6),
    ]


def test_downsample_handles_daily_candles():
    candles = [
        DailyCandle(dt.date(2026, 1, day), *(Decimal(value) for value in (5, 6, 4, 5)))
        for day in range(1, 8)
    ]

    merged = downsample(candles, limit=3)

    assert [item.date.day for item in merged] == [1, 4, 7]


def test_downsample_never_exceeds_the_limit():
    candles = [candle(minute, 1, 1, 1, 1) for minute in range(MAX_POINTS * 2 + 1)]

    assert len(downsample(candles)) <= MAX_POINTS
