"""Price history (migrationPlan.md section 5)."""

from enum import StrEnum

from pydantic import BaseModel

from app.schemas.common import SYMBOL, UtcDatetime
from app.schemas.history_point import DailyPoint, IntradayPoint


class HistoryRange(StrEnum):
    DAY = "1d"
    WEEK = "1w"
    MONTH = "1m"
    YEAR = "1y"
    FIVE_YEARS = "5y"


class HistoryInterval(StrEnum):
    """Candle size. Note that "1m" here is one minute, not one month."""

    ONE_MINUTE = "1m"
    FIVE_MINUTES = "5m"
    THIRTY_MINUTES = "30m"
    ONE_HOUR = "1h"
    ONE_DAY = "1d"


class HistoryResponse(BaseModel):
    """GET /api/v1/vix/history

    `data` is oldest first, and is all intraday points or all daily points.
    """

    symbol: str = SYMBOL
    range: HistoryRange
    interval: HistoryInterval
    data: list[IntradayPoint] | list[DailyPoint]
    # Null when `data` is empty.
    last_updated: UtcDatetime | None
