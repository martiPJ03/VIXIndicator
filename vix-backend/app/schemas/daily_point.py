"""Daily candle in a history response."""

import datetime as dt

from app.schemas.ohlc_point import OhlcPoint


class DailyPoint(OhlcPoint):
    date: dt.date
