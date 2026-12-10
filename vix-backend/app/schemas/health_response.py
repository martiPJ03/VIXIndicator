"""Service health (migrationPlan.md section 5)."""

from typing import Literal

from pydantic import BaseModel

from app.schemas.common import UtcDatetime


class CollectorHealth(BaseModel):
    # All null until the collector has run for the first time. The error text
    # stays in the database and logs; it is not exposed by the API.
    status: Literal["running", "ok", "error"] | None
    last_attempt_at: UtcDatetime | None
    last_success_at: UtcDatetime | None
    consecutive_failures: int


class HealthResponse(BaseModel):
    """GET /api/v1/health"""

    status: Literal["ok", "degraded"]
    database: Literal["ok", "error"]
    # Null when the database cannot be read.
    collector: CollectorHealth | None
