"""Error body (migrationPlan.md section 5)."""

from pydantic import BaseModel, ConfigDict

from app.schemas.error_detail import ErrorDetail


class ErrorEnvelope(BaseModel):
    """Body of every non-2xx response."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"error": {"code": "rate_limited", "message": "Too many requests."}}
            ]
        }
    )

    error: ErrorDetail
