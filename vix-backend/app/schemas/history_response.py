"""Price history (migrationPlan.md section 5)."""

from pydantic import BaseModel, ConfigDict

from app.schemas.common import SYMBOL, UtcDatetime
from app.schemas.daily_point import DailyPoint
from app.schemas.history_interval import HistoryInterval
from app.schemas.history_range import HistoryRange
from app.schemas.intraday_point import IntradayPoint


class HistoryResponse(BaseModel):
    """GET /api/v1/vix/history

    `data` is oldest first, and is all intraday points or all daily points.
    """

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "symbol": "VIX",
                    "range": "1d",
                    "interval": "5m",
                    "data": [
                        {
                            "timestamp": "2026-12-10T15:30:00Z",
                            "open": 17.47,
                            "high": 17.49,
                            "low": 17.39,
                            "close": 17.42,
                        }
                    ],
                    "last_updated": "2026-12-10T15:32:05Z",
                },
                {
                    "symbol": "VIX",
                    "range": "1y",
                    "interval": "1d",
                    "data": [
                        {
                            "date": "2026-12-10",
                            "open": 17.75,
                            "high": 17.9,
                            "low": 17.2,
                            "close": 17.42,
                        }
                    ],
                    "last_updated": "2026-12-10T15:32:05Z",
                },
            ]
        }
    )

    symbol: str = SYMBOL
    range: HistoryRange
    interval: HistoryInterval
    data: list[IntradayPoint] | list[DailyPoint]
    # Null when `data` is empty.
    last_updated: UtcDatetime | None
