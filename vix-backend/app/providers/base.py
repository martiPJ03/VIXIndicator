"""Interface every market data provider implements."""

from typing import Protocol

from app.candles import Candle, DailyCandle


class MarketDataProvider(Protocol):
    """Source of VIX candles. Returned candles are validated and sorted oldest first."""

    name: str

    def fetch_intraday(self, range_text: str = "1d", interval: str = "1m") -> list[Candle]: ...

    def fetch_daily(self, range_text: str = "5d") -> list[DailyCandle]: ...
