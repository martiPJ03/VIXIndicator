"""The `error` object inside an error body."""

from pydantic import BaseModel


class ErrorDetail(BaseModel):
    # Stable, machine-readable identifier such as "rate_limited".
    code: str
    # Human-readable explanation.
    message: str
