"""Candles fetched from the provider in one collection cycle."""

from dataclasses import dataclass

from app.candles import Candle, DailyCandle


@dataclass(frozen=True)
class FetchedData:
    intraday: list[Candle]
    daily: list[DailyCandle]
