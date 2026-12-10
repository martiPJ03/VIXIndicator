"""Latest value (migrationPlan.md section 5)."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, computed_field

from app.schemas.common import SYMBOL, UtcDatetime


class DataStatus(StrEnum):
    CURRENT = "current"
    DELAYED = "delayed"
    STALE = "stale"
    UNAVAILABLE = "unavailable"


class LatestResponse(BaseModel):
    """GET /api/v1/vix/latest"""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "symbol": "VIX",
                    "value": 17.42,
                    "change": -0.38,
                    "change_percent": -2.13,
                    "previous_close": 17.8,
                    "timestamp": "2026-12-10T15:30:00Z",
                    "last_updated": "2026-12-10T15:32:05Z",
                    "source": "yahoo",
                    "status": "current",
                    "is_stale": False,
                }
            ]
        }
    )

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
