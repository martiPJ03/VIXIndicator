"""API response models. The contract they implement is API_CONTRACT.md.

Prices are JSON numbers. Timestamps are timezone-aware and always sent as UTC
ISO-8601; daily points carry a plain YYYY-MM-DD date instead.
"""

from app.schemas.common import SYMBOL, UtcDatetime
from app.schemas.error_envelope import ErrorDetail, ErrorEnvelope
from app.schemas.health_response import CollectorHealth, HealthResponse
from app.schemas.history_point import DailyPoint, IntradayPoint
from app.schemas.history_response import HistoryInterval, HistoryRange, HistoryResponse
from app.schemas.latest_response import DataStatus, LatestResponse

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
