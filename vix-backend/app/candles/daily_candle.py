"""Daily candle passed into the repository."""

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class DailyCandle:
    date: dt.date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
