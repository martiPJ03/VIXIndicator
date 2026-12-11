"""API response models. The contract they implement is API_CONTRACT.md.

Prices are JSON numbers. Timestamps are timezone-aware and always sent as UTC
ISO-8601; daily points carry a plain YYYY-MM-DD date instead.
"""

from app.schemas.collector_health import CollectorHealth
from app.schemas.common import SYMBOL, UtcDatetime
from app.schemas.daily_point import DailyPoint
from app.schemas.data_status import DataStatus
from app.schemas.error_detail import ErrorDetail
from app.schemas.error_envelope import ErrorEnvelope
from app.schemas.health_response import HealthResponse
from app.schemas.history_interval import HistoryInterval
from app.schemas.history_range import HistoryRange
from app.schemas.history_response import HistoryResponse
from app.schemas.intraday_point import IntradayPoint
from app.schemas.latest_response import LatestResponse

__all__ = [
    "SYMBOL",
    "CollectorHealth",
    "DailyPoint",
    "DataStatus",
    "ErrorDetail",
    "ErrorEnvelope",
    "HealthResponse",
    "HistoryInterval",
    "HistoryRange",
    "HistoryResponse",
    "IntradayPoint",
    "LatestResponse",
    "UtcDatetime",
]
