"""Base of the candles in a history response."""

from pydantic import BaseModel, ConfigDict


class OhlcPoint(BaseModel):
    """Prices shared by both kinds of candle."""

    # Forbidding extra keys stops one point type being read as the other.
    model_config = ConfigDict(extra="forbid")

    open: float
    high: float
    low: float
    close: float
