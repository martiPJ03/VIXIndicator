"""Market calendar backed by a hand-maintained holiday list."""

import datetime as dt
from zoneinfo import ZoneInfo

from app.repo import EXCHANGE_TIMEZONE

SESSION_OPEN = dt.time(3, 15)
SESSION_CLOSE = dt.time(16, 15)

# Full-day exchange holidays, maintained by hand: add each new year before it
# starts, or its holidays will be treated as trading days. Early closes are not
# modelled.
HOLIDAYS = frozenset(
    dt.date.fromisoformat(day)
    for day in (
        # 2026
        "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25",
        "2026-06-19", "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
        # 2027
        "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31",
        "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
        # 2028
        "2028-01-17", "2028-02-21", "2028-04-14", "2028-05-29", "2028-06-19",
        "2028-07-04", "2028-09-04", "2028-11-23", "2028-12-25",
    )
)


class HolidayListCalendar:
    """Weekday sessions, minus a fixed list of holidays."""

    def __init__(self, holidays: frozenset[dt.date] = HOLIDAYS):
        self._holidays = holidays
        self._timezone = ZoneInfo(EXCHANGE_TIMEZONE)

    def _is_trading_day(self, date: dt.date) -> bool:
        saturday = 5
        return date.weekday() < saturday and date not in self._holidays

    def is_open(self, instant: dt.datetime) -> bool:
        local_time = instant.astimezone(self._timezone)
        return (
            self._is_trading_day(local_time.date())
            and SESSION_OPEN <= local_time.time() < SESSION_CLOSE
        )

    def last_close(self, instant: dt.datetime) -> dt.datetime:
        local_time = instant.astimezone(self._timezone)
        date = local_time.date()
        # Today only counts if its session is already over.
        if local_time.time() < SESSION_CLOSE:
            date -= dt.timedelta(days=1)
        while not self._is_trading_day(date):
            date -= dt.timedelta(days=1)
        return dt.datetime.combine(date, SESSION_CLOSE, self._timezone)
