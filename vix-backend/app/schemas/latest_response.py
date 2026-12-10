"""Latest value (migrationPlan.md section 5)."""

from enum import StrEnum

from pydantic import BaseModel, computed_field

from app.schemas.common import SYMBOL, UtcDatetime


class DataStatus(StrEnum):
    CURRENT = "current"
    DELAYED = "delayed"
    STALE = "stale"
    UNAVAILABLE = "unavailable"


class LatestResponse(BaseModel):
    """GET /api/v1/vix/latest"""

    symbol: str = SYMBOL
    value: float
    # The next three are null when there is no earlier daily close to compare to.
    change: float | None
    change_percent: float | None
    previous_close: float | None
    # When the value was observed at the exchange.
    timestamp: UtcDatetime
    # When the backend last fetched it from the provider.
    last_updated: UtcDatetime
    source: str
    status: DataStatus

    @computed_field
    @property
    def is_stale(self) -> bool:
        """Derived from `status`, so the two cannot disagree."""
        return self.status in (DataStatus.STALE, DataStatus.UNAVAILABLE)
