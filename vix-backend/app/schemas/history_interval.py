"""Candle sizes a history request can ask for."""

from enum import StrEnum


class HistoryInterval(StrEnum):
    """Candle size. Note that "1m" here is one minute, not one month."""

    ONE_MINUTE = "1m"
    FIVE_MINUTES = "5m"
    THIRTY_MINUTES = "30m"
    ONE_HOUR = "1h"
    ONE_DAY = "1d"
