"""Intraday candle passed into and out of the repository."""

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Candle:
    """Intraday candle. `time_stamp` is timezone-aware."""

    time_stamp: dt.datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
