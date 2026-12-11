"""Service health (migrationPlan.md section 5)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.schemas.collector_health import CollectorHealth


class HealthResponse(BaseModel):
    """GET /api/v1/health"""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "status": "ok",
                    "database": "ok",
                    "collector": {
                        "status": "ok",
                        "last_attempt_at": "2026-12-10T15:32:00Z",
                        "last_success_at": "2026-12-10T15:32:05Z",
                        "consecutive_failures": 0,
                    },
                }
            ]
        }
    )

    status: Literal["ok", "degraded"]
    database: Literal["ok", "error"]
    # Null when the database cannot be read.
    collector: CollectorHealth | None
