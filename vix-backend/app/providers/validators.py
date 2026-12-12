"""Sanity checks applied to every candle before it can be written."""

import datetime as dt
import logging
import math
from decimal import Decimal

from app.candles import Candle, DailyCandle

logger = logging.getLogger(__name__)

# Exclusive bounds on any plausible VIX value.
MINIMUM_VALUE = Decimal(5)
MAXIMUM_VALUE = Decimal(200)


def is_valid_ohlc(open_value: Decimal, high: Decimal, low: Decimal, close: Decimal) -> bool:
    values = (open_value, high, low, close)
    if not all(value.is_finite() for value in values):
        return False
    if not all(MINIMUM_VALUE < value < MAXIMUM_VALUE for value in values):
        return False
    return low <= open_value <= high and low <= close <= high


def is_valid_candle(candle: Candle, now: dt.datetime) -> bool:
    """`now` must be timezone-aware; candles after it are rejected."""
    if candle.time_stamp.tzinfo is None or candle.time_stamp > now:
        return False
    return is_valid_ohlc(candle.open, candle.high, candle.low, candle.close)


def is_valid_daily_candle(candle: DailyCandle, today: dt.date) -> bool:
    if candle.date > today:
        return False
    return is_valid_ohlc(candle.open, candle.high, candle.low, candle.close)


def keep_valid_candles(candles: list[Candle], now: dt.datetime) -> list[Candle]:
    valid = [candle for candle in candles if is_valid_candle(candle, now)]
    _log_dropped(len(candles) - len(valid), "intraday")
    return valid


def keep_valid_daily_candles(candles: list[DailyCandle], today: dt.date) -> list[DailyCandle]:
    valid = [candle for candle in candles if is_valid_daily_candle(candle, today)]
    _log_dropped(len(candles) - len(valid), "daily")
    return valid


def is_finite_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _log_dropped(dropped_count: int, kind: str) -> None:
    if dropped_count:
        logger.warning("Dropped %d invalid %s candle(s)", dropped_count, kind)
