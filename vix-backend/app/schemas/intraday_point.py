"""Intraday candle in a history response."""

from app.schemas.common import UtcDatetime
from app.schemas.ohlc_point import OhlcPoint


class IntradayPoint(OhlcPoint):
    timestamp: UtcDatetime
