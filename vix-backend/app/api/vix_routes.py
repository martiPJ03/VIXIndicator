"""Routes under /api/v1."""

import datetime as dt
import logging
from decimal import Decimal

from fastapi import APIRouter, Depends, Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import repo
from app.api.errors import ApiError
from app.config import Settings, get_settings
from app.db import get_session
from app.market_calendar import HolidayListCalendar, MarketCalendar
from app.schemas import CollectorHealth, ErrorEnvelope, HealthResponse, LatestResponse
from app.staleness import get_data_status

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1")


def get_current_time() -> dt.datetime:
    """FastAPI dependency, so tests can choose the time."""
    return dt.datetime.now(dt.timezone.utc)


def get_market_calendar() -> MarketCalendar:
    return HolidayListCalendar()


def _compare_to_close(value: Decimal, previous_close: Decimal | None) -> dict:
    """The `change`, `change_percent` and `previous_close` response fields."""
    if previous_close is None:
        return {"change": None, "change_percent": None, "previous_close": None}
    change = value - previous_close
    return {
        "change": round(change, 2),
        "change_percent": round(change / previous_close * 100, 2),
        "previous_close": previous_close,
    }


@router.get("/vix/latest", responses={503: {"model": ErrorEnvelope}})
def get_latest_vix(
    session: Session = Depends(get_session),
    now: dt.datetime = Depends(get_current_time),
    calendar: MarketCalendar = Depends(get_market_calendar),
    settings: Settings = Depends(get_settings),
) -> LatestResponse:
    observation = repo.get_latest(session)
    if observation is None:
        raise ApiError(503, "data_unavailable", "No VIX data is available yet.")

    previous_close = repo.get_previous_close(session, observation.time_stamp)
    return LatestResponse(
        value=observation.close,
        **_compare_to_close(observation.close, previous_close),
        timestamp=observation.time_stamp,
        last_updated=observation.fetched_at,
        source=observation.source,
        status=get_data_status(
            observation.time_stamp,
            now=now,
            calendar=calendar,
            stale_after=dt.timedelta(minutes=settings.stale_after_minutes),
        ),
    )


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
