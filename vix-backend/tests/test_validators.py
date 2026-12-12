import datetime as dt
from decimal import Decimal

import pytest

from app.candles import Candle, DailyCandle
from app.providers.validators import is_valid_candle, is_valid_daily_candle, is_valid_ohlc

NOW = dt.datetime(2026, 12, 11, 15, 0, tzinfo=dt.timezone.utc)


def candle(open_value="20", high="21", low="19", close="20.5", time_stamp=NOW):
    return Candle(time_stamp, Decimal(open_value), Decimal(high), Decimal(low), Decimal(close))


def test_valid_candle():
    assert is_valid_candle(candle(), NOW)


def test_flat_candle_is_valid():
    assert is_valid_candle(candle("20", "20", "20", "20"), NOW)


@pytest.mark.parametrize(
    "fields",
    [
        {"low": "20.6"},  # low above close
        {"high": "20.2"},  # high below close
        {"open_value": "22"},  # open above high
        {"open_value": "18"},  # open below low
        {"low": "5", "open_value": "5"},  # lower bound is exclusive
        {"high": "200", "close": "200"},  # upper bound is exclusive
        {"open_value": "NaN"},
        {"close": "Infinity"},
    ],
)
def test_invalid_candle(fields):
    assert not is_valid_candle(candle(**fields), NOW)


def test_bounds_just_inside_are_valid():
    assert is_valid_ohlc(Decimal("5.001"), Decimal("199.999"), Decimal("5.001"), Decimal("199.999"))


def test_future_timestamp_is_invalid():
    assert is_valid_candle(candle(time_stamp=NOW), NOW)
    assert not is_valid_candle(candle(time_stamp=NOW + dt.timedelta(seconds=1)), NOW)


def test_naive_timestamp_is_invalid():
    assert not is_valid_candle(candle(time_stamp=dt.datetime(2026, 12, 11, 14, 0)), NOW)


def test_daily_candle_future_date():
    today = NOW.date()
    daily = DailyCandle(today, Decimal("20"), Decimal("21"), Decimal("19"), Decimal("20"))
    assert is_valid_daily_candle(daily, today)
    future = DailyCandle(today + dt.timedelta(days=1), *(Decimal(v) for v in ("20", "21", "19", "20")))
    assert not is_valid_daily_candle(future, today)
