import datetime as dt
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app import repo
from app.candles import Candle, DailyCandle
from app.models import CollectorStatus, VixDaily, VixObservation

UTC = dt.timezone.utc
MINUTE = dt.timedelta(minutes=1)
DAY = dt.timedelta(days=1)


def utc(*args) -> dt.datetime:
    return dt.datetime(*args, tzinfo=UTC)


def ohlc(open, high, low, close) -> dict:
    values = (open, high, low, close)
    return dict(zip(("open", "high", "low", "close"), map(Decimal, map(str, values))))


def candle(time_stamp, open=20, high=21, low=19, close=20) -> Candle:
    return Candle(time_stamp=time_stamp, **ohlc(open, high, low, close))


def daily(date, open=20, high=21, low=19, close=20) -> DailyCandle:
    return DailyCandle(date=date, **ohlc(open, high, low, close))


def prices(row) -> tuple:
    return (row.open, row.high, row.low, row.close)


def count(session, model) -> int:
    return session.scalar(select(func.count()).select_from(model))


# --- upserts -----------------------------------------------------------------


def test_upsert_observations_is_idempotent(session):
    candles = [candle(utc(2026, 12, 7, 15, 0)), candle(utc(2026, 12, 7, 15, 5))]

    repo.upsert_observations(session, candles, "yahoo")
    repo.upsert_observations(session, candles, "yahoo")

    assert count(session, VixObservation) == 2


def test_upsert_observations_updates_a_forming_candle(session):
    time_stamp = utc(2026, 12, 7, 15, 0)
    repo.upsert_observations(session, [candle(time_stamp, close=20)], "yahoo")
    assert repo.get_latest(session).close == Decimal("20")

    repo.upsert_observations(session, [candle(time_stamp, high=23, close=22)], "yahoo")

    latest = repo.get_latest(session)
    assert prices(latest) == (20, 23, 19, 22)
    assert count(session, VixObservation) == 1


def test_upsert_observations_keeps_last_duplicate_in_a_batch(session):
    time_stamp = utc(2026, 12, 7, 15, 0)

    written = repo.upsert_observations(
        session, [candle(time_stamp, close=20), candle(time_stamp, close=21)], "yahoo"
    )

    assert written == 1
    assert repo.get_latest(session).close == Decimal("21")


def test_upsert_daily_is_idempotent_and_updates(session):
    date = dt.date(2026, 12, 7)
    repo.upsert_daily(session, [daily(date, close=20)], "yahoo")
    repo.upsert_daily(session, [daily(date, close=21)], "yahoo")

    rows = repo.query_daily(session, 7 * DAY)

    assert [(r.date, r.close) for r in rows] == [(date, Decimal("21"))]


def test_upserting_nothing_is_a_no_op(session):
    assert repo.upsert_observations(session, [], "yahoo") == 0
    assert repo.upsert_daily(session, [], "yahoo") == 0


# --- reads -------------------------------------------------------------------


def test_empty_database(session):
    assert repo.get_latest(session) is None
    assert repo.get_previous_close(session, utc(2026, 12, 7, 15)) is None
    assert repo.query_intraday(session, DAY, 5 * MINUTE) == []
    assert repo.query_daily(session, 30 * DAY) == []


def test_get_latest_returns_newest_observation(session):
    repo.upsert_observations(
        session,
        [candle(utc(2026, 12, 7, 15, 5)), candle(utc(2026, 12, 7, 15, 0))],
        "yahoo",
    )

    assert repo.get_latest(session).time_stamp == utc(2026, 12, 7, 15, 5)


def test_get_previous_close_skips_the_current_trading_day(session):
    repo.upsert_daily(
        session,
        [
            daily(dt.date(2026, 12, 3), close=19.5),
            daily(dt.date(2026, 12, 4), close=20.5),  # Friday
            daily(dt.date(2026, 12, 7), close=20.8),  # Monday
        ],
        "yahoo",
    )

    assert repo.get_previous_close(session, utc(2026, 12, 7, 15)) == Decimal("20.5")


def test_get_previous_close_uses_the_exchange_date(session):
    repo.upsert_daily(
        session,
        [
            daily(dt.date(2026, 12, 4), close=19.5),
            daily(dt.date(2026, 12, 7), close=20.5),
        ],
        "yahoo",
    )

    # 02:00 UTC on the 8th is still the 7th in New York.
    assert repo.get_previous_close(session, utc(2026, 12, 8, 2)) == Decimal("19.5")


def test_query_intraday_aggregates_into_buckets(session):
    start = utc(2026, 12, 7, 15, 0)
    repo.upsert_observations(
        session,
        [
            # Inserted out of order: open/close must follow time_stamp, not insertion.
            candle(start + 10 * MINUTE, open=22, high=22.5, low=18, close=21),
            candle(start, open=20, high=21, low=19.5, close=20.5),
            candle(start + 25 * MINUTE, open=21, high=24, low=20, close=23),
            candle(start + 30 * MINUTE, open=23, high=25, low=22, close=24),
            candle(start + 35 * MINUTE, open=24, high=26, low=23, close=25),
        ],
        "yahoo",
    )

    result = repo.query_intraday(session, DAY, 30 * MINUTE)

    assert [item.time_stamp for item in result] == [start, start + 30 * MINUTE]
    assert prices(result[0]) == (20, 24, 18, 23)
    assert prices(result[1]) == (23, 26, 22, 25)


def test_query_intraday_range_ends_at_latest_observation(session):
    latest = utc(2026, 12, 4, 21, 0)
    repo.upsert_observations(
        session,
        [candle(latest - DAY), candle(latest - DAY + 5 * MINUTE), candle(latest)],
        "yahoo",
    )

    result = repo.query_intraday(session, DAY, 5 * MINUTE)

    # The window excludes its start, so exactly one day back is left out.
    assert [item.time_stamp for item in result] == [latest - DAY + 5 * MINUTE, latest]


def test_query_daily_filters_by_range_and_sorts(session):
    last = dt.date(2026, 12, 7)
    repo.upsert_daily(
        session, [daily(last), daily(last - 40 * DAY), daily(last - 10 * DAY)], "yahoo"
    )

    result = repo.query_daily(session, 30 * DAY)

    assert [r.date for r in result] == [last - 10 * DAY, last]


# --- retention ---------------------------------------------------------------

NOW = utc(2026, 12, 10, 12, 0)
OLD_DATE = dt.date(2026, 10, 5)


def test_retention_rolls_up_then_deletes_old_days(session):
    repo.upsert_observations(
        session,
        [
            candle(utc(2026, 10, 5, 14, 0), open=20, high=21, low=19, close=20.5),
            candle(utc(2026, 10, 5, 18, 0), open=21, high=25, low=20, close=22),
            candle(utc(2026, 10, 5, 20, 0), open=22, high=23, low=17, close=18),
            candle(utc(2026, 12, 9, 15, 0)),
        ],
        "yahoo",
    )

    deleted = repo.delete_intraday_older_than(session, now=NOW)

    assert deleted == 3
    assert count(session, VixObservation) == 1
    row = session.get(VixDaily, OLD_DATE)
    assert prices(row) == (20, 25, 17, 18)
    assert row.source == repo.ROLLUP_SOURCE
    assert count(session, VixDaily) == 1  # the recent day is not rolled up


def test_retention_does_not_overwrite_an_existing_daily_row(session):
    repo.upsert_daily(session, [daily(OLD_DATE, close=20.25)], "yahoo")
    repo.upsert_observations(
        session, [candle(utc(2026, 10, 5, 14, 0), close=19.5)], "yahoo"
    )

    assert repo.delete_intraday_older_than(session, now=NOW) == 1

    row = session.get(VixDaily, OLD_DATE)
    assert (row.close, row.source) == (Decimal("20.25"), "yahoo")


def test_retention_only_removes_whole_trading_days(session):
    # NOW - 30 days is 2026-11-10 12:00 UTC; the cutoff is rounded down to
    # midnight in New York that day (05:00 UTC).
    repo.upsert_observations(
        session,
        [
            candle(utc(2026, 11, 10, 4, 59)),  # 9 Nov in New York
            candle(utc(2026, 11, 10, 5, 0)),  # 10 Nov, before NOW - 30 days
            candle(utc(2026, 11, 10, 15, 0)),  # 10 Nov, after NOW - 30 days
        ],
        "yahoo",
    )

    assert repo.delete_intraday_older_than(session, now=NOW) == 1

    assert count(session, VixObservation) == 2
    assert session.scalars(select(VixDaily.date)).all() == [dt.date(2026, 11, 9)]


def test_retention_is_idempotent(session):
    repo.upsert_observations(session, [candle(utc(2026, 10, 5, 14, 0))], "yahoo")

    repo.delete_intraday_older_than(session, now=NOW)

    assert repo.delete_intraday_older_than(session, now=NOW) == 0
    assert count(session, VixDaily) == 1


# --- collector status --------------------------------------------------------


def status_row(session) -> CollectorStatus:
    return session.get(CollectorStatus, 1, populate_existing=True)


def test_collector_status_failures_accumulate_and_reset_on_success(session):
    for message in ("timeout", "HTTP 429"):
        repo.update_collector_status(session, "running")
        repo.update_collector_status(session, "error", error=message)

    row = status_row(session)
    assert (row.status, row.consecutive_failures) == ("error", 2)
    assert row.last_error == "HTTP 429"
    assert row.last_attempt_at is not None
    assert row.last_success_at is None

    repo.update_collector_status(session, "running")
    assert status_row(session).last_error == "HTTP 429"

    repo.update_collector_status(session, "ok")

    row = status_row(session)
    assert (row.status, row.consecutive_failures) == ("ok", 0)
    assert row.last_error is None
    assert row.last_success_at is not None


def test_collector_status_rejects_unknown_status(session):
    with pytest.raises(ValueError):
        repo.update_collector_status(session, "broken")
