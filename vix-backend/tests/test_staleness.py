import datetime as dt

import pytest

from app.market_calendar import HolidayListCalendar
from app.schemas import DataStatus
from app.staleness import get_data_status

MINUTE = dt.timedelta(minutes=1)
STALE_AFTER = 60 * MINUTE


def utc(*args) -> dt.datetime:
    return dt.datetime(*args, tzinfo=dt.timezone.utc)


def status(observed_at, now):
    return get_data_status(
        observed_at, now=now, calendar=HolidayListCalendar(), stale_after=STALE_AFTER
    )


# In December New York is UTC-5, so a session runs from 08:15 to 21:15 UTC.
# 2026-12-10 is a Thursday.


@pytest.mark.parametrize(
    "age, expected",
    [
        (0 * MINUTE, DataStatus.CURRENT),
        (20 * MINUTE, DataStatus.CURRENT),
        (21 * MINUTE, DataStatus.DELAYED),
        (60 * MINUTE, DataStatus.DELAYED),
        (61 * MINUTE, DataStatus.STALE),
    ],
)
def test_while_open_the_age_is_measured_from_now(age, expected):
    now = utc(2026, 12, 10, 15, 30)

    assert status(now - age, now) == expected


@pytest.mark.parametrize(
    "now",
    [
        pytest.param(utc(2026, 12, 10, 21, 15), id="at the close"),
        pytest.param(utc(2026, 12, 10, 23, 0), id="same evening"),
        pytest.param(utc(2026, 12, 11, 8, 14), id="before the next open"),
    ],
)
def test_after_the_close(now):
    assert status(utc(2026, 12, 10, 21, 10), now) == DataStatus.CURRENT
    assert status(utc(2026, 12, 10, 20, 30), now) == DataStatus.DELAYED
    assert status(utc(2026, 12, 10, 18, 0), now) == DataStatus.STALE


@pytest.mark.parametrize(
    "now",
    [
        pytest.param(utc(2026, 12, 12, 15, 0), id="Saturday"),
        pytest.param(utc(2026, 12, 13, 15, 0), id="Sunday"),
        pytest.param(utc(2026, 12, 14, 8, 0), id="Monday before the open"),
    ],
)
def test_over_a_weekend(now):
    assert status(utc(2026, 12, 11, 21, 10), now) == DataStatus.CURRENT
    # Missing Friday's session entirely.
    assert status(utc(2026, 12, 10, 21, 10), now) == DataStatus.STALE


@pytest.mark.parametrize(
    "now",
    [
        pytest.param(utc(2026, 12, 25, 15, 0), id="Christmas, during usual hours"),
        pytest.param(utc(2026, 12, 27, 15, 0), id="the Sunday after"),
    ],
)
def test_on_a_holiday(now):
    assert status(utc(2026, 12, 24, 21, 10), now) == DataStatus.CURRENT
    assert status(utc(2026, 12, 23, 21, 10), now) == DataStatus.STALE


def test_old_data_is_stale_once_the_market_reopens():
    assert status(utc(2026, 12, 11, 21, 10), utc(2026, 12, 14, 8, 15)) == DataStatus.STALE


@pytest.mark.parametrize(
    "instant, is_open",
    [
        (utc(2026, 12, 10, 8, 14), False),
        (utc(2026, 12, 10, 8, 15), True),
        (utc(2026, 12, 10, 21, 14), True),
        (utc(2026, 12, 10, 21, 15), False),
        # In July New York is UTC-4, so the session starts an hour earlier in UTC.
        (utc(2026, 7, 9, 7, 15), True),
        (utc(2026, 7, 9, 20, 15), False),
    ],
)
def test_session_hours_follow_new_york_time(instant, is_open):
    assert HolidayListCalendar().is_open(instant) is is_open
