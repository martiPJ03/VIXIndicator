"""How out of date an observation is (API_CONTRACT.md section 3, "Status")."""

import datetime as dt

from app.market_calendar import MarketCalendar
from app.schemas import DataStatus

DELAYED_AFTER = dt.timedelta(minutes=20)


def get_data_status(
    observed_at: dt.datetime,
    *,
    now: dt.datetime,
    calendar: MarketCalendar,
    stale_after: dt.timedelta,
) -> DataStatus:
    """Classify an observation by its age.

    While the market is closed the age is measured up to the last close, so
    data that reaches the close does not go stale overnight or over a weekend.
    """
    reference = now if calendar.is_open(now) else calendar.last_close(now)
    age = reference - observed_at

    if age > stale_after:
        return DataStatus.STALE
    if age > DELAYED_AFTER:
        return DataStatus.DELAYED
    return DataStatus.CURRENT
