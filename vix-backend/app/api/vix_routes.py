"""Routes under /api/v1."""

import logging

from fastapi import APIRouter, Depends, Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import repo
from app.db import get_session
from app.schemas import CollectorHealth, HealthResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1")


@router.get("/health")
def get_health(
    response: Response, session: Session = Depends(get_session)
) -> HealthResponse:
    """Always answers 200; a problem shows up as `status: "degraded"`."""
    response.headers["Cache-Control"] = "no-store"

    # Reading the status row doubles as the database ping.
    try:
        collector_status = repo.get_collector_status(session)
    except SQLAlchemyError:
        logger.exception("Health check could not read the database")
        return HealthResponse(status="degraded", database="error", collector=None)

    return HealthResponse(
        status="degraded" if collector_status.status == "error" else "ok",
        database="ok",
        collector=CollectorHealth.model_validate(collector_status, from_attributes=True),
    )
