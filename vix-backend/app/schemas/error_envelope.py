"""Error body (migrationPlan.md section 5)."""

from pydantic import BaseModel, ConfigDict


class ErrorDetail(BaseModel):
    # Stable, machine-readable identifier such as "rate_limited".
    code: str
    # Human-readable explanation.
    message: str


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
