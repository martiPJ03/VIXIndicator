"""Which range / interval pairs a history request may use (API_CONTRACT.md section 4)."""

import datetime as dt
from dataclasses import dataclass, replace
from typing import TypeVar

from app.candles import Candle, DailyCandle
from app.schemas import HistoryInterval, HistoryRange

MAX_POINTS = 2000

CandleT = TypeVar("CandleT", Candle, DailyCandle)


@dataclass(frozen=True)
class RangeRule:
    window: dt.timedelta
    default_interval: HistoryInterval
    allowed_intervals: tuple[HistoryInterval, ...]

    @property
    def is_daily(self) -> bool:
        return self.allowed_intervals == (HistoryInterval.ONE_DAY,)


_DAILY_ONLY = (HistoryInterval.ONE_DAY,)

RANGE_RULES: dict[HistoryRange, RangeRule] = {
    HistoryRange.DAY: RangeRule(
        dt.timedelta(hours=24),
        HistoryInterval.FIVE_MINUTES,
        (
            HistoryInterval.ONE_MINUTE,
            HistoryInterval.FIVE_MINUTES,
            HistoryInterval.THIRTY_MINUTES,
            HistoryInterval.ONE_HOUR,
        ),
    ),
    HistoryRange.WEEK: RangeRule(
        dt.timedelta(days=7),
        HistoryInterval.THIRTY_MINUTES,
        (
            HistoryInterval.FIVE_MINUTES,
            HistoryInterval.THIRTY_MINUTES,
            HistoryInterval.ONE_HOUR,
        ),
    ),
    # Matches INTRADAY_RETENTION in repo.py: older intraday candles are rolled up.
    HistoryRange.MONTH: RangeRule(
        dt.timedelta(days=30),
        HistoryInterval.ONE_HOUR,
        (HistoryInterval.ONE_HOUR,),
    ),
    HistoryRange.YEAR: RangeRule(dt.timedelta(days=365), HistoryInterval.ONE_DAY, _DAILY_ONLY),
    HistoryRange.FIVE_YEARS: RangeRule(
        dt.timedelta(days=1826), HistoryInterval.ONE_DAY, _DAILY_ONLY
    ),
}

INTERVAL_DURATIONS: dict[HistoryInterval, dt.timedelta] = {
    HistoryInterval.ONE_MINUTE: dt.timedelta(minutes=1),
    HistoryInterval.FIVE_MINUTES: dt.timedelta(minutes=5),
    HistoryInterval.THIRTY_MINUTES: dt.timedelta(minutes=30),
    HistoryInterval.ONE_HOUR: dt.timedelta(hours=1),
}


def downsample(candles: list[CandleT], limit: int = MAX_POINTS) -> list[CandleT]:
    """Merge neighbouring candles until there are at most `limit`.

    Each merged candle starts where its first candle starts and spans an equal
    number of the originals (the last one may span fewer).
    """
    if len(candles) <= limit:
        return candles
    group_size = -(-len(candles) // limit)  # ceiling division
    merged = []
    for start in range(0, len(candles), group_size):
        group = candles[start : start + group_size]
        merged.append(
            replace(
                group[0],
                high=max(candle.high for candle in group),
                low=min(candle.low for candle in group),
                close=group[-1].close,
            )
        )
    return merged
