"""Candles in a history response."""

import datetime as dt

from pydantic import BaseModel, ConfigDict

from app.schemas.common import UtcDatetime


class _Point(BaseModel):
    # Forbidding extra keys stops one point type being read as the other.
    model_config = ConfigDict(extra="forbid")

    open: float
    high: float
    low: float
    close: float


class IntradayPoint(_Point):
    timestamp: UtcDatetime


class DailyPoint(_Point):
    date: dt.date
