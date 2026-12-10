"""Queries, upserts, aggregation and retention (migrationPlan.md section 4).

Every function takes a Session and leaves committing to the caller, so several
calls can share one transaction.
"""

import datetime as dt
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Literal

from sqlalchemy import Date, cast, delete, func, literal, select, update
from sqlalchemy.dialects.postgresql import aggregate_order_by, array_agg, insert
from sqlalchemy.orm import Session

from app.models import CollectorStatus, VixDaily, VixObservation

# A "trading day" is a calendar day at the exchange, not in UTC.
EXCHANGE_TZ = "America/New_York"

INTRADAY_RETENTION = dt.timedelta(days=30)

# Source recorded on daily rows built from intraday data during retention.
ROLLUP_SOURCE = "rollup"

# Buckets are aligned to this instant, so 30m buckets start at :00 and :30.
_BUCKET_ORIGIN = dt.datetime(2000, 1, 1, tzinfo=dt.timezone.utc)


@dataclass(frozen=True)
class Candle:
    """Intraday candle. `time_stamp` is timezone-aware."""

    time_stamp: dt.datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal


@dataclass(frozen=True)
class DailyCandle:
    date: dt.date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal


def _trading_date(time_stamp):
    """SQL expression: the exchange-local date of a timestamptz."""
    return cast(func.timezone(EXCHANGE_TZ, time_stamp), Date)


def _first(column, order_by):
    """SQL aggregate: the value of `column` in the first row by `order_by`."""
    return array_agg(aggregate_order_by(column, order_by))[1]


def _upsert(session: Session, model, key: str, candles: Iterable, source: str) -> int:
    # Postgres rejects a statement that touches the same row twice, so keep
    # only the last candle for each key.
    rows = {getattr(c, key): {**asdict(c), "source": source} for c in candles}
    if not rows:
        return 0

    stmt = insert(model)
    updated = {
        name: stmt.excluded[name]
        for name in ("open", "high", "low", "close", "source")
    }
    stmt = stmt.on_conflict_do_update(
        index_elements=[key], set_={**updated, "fetched_at": func.now()}
    )
    session.execute(stmt, list(rows.values()))
    return len(rows)


def upsert_observations(
    session: Session, candles: Iterable[Candle], source: str
) -> int:
    """Insert intraday candles, overwriting any with the same `time_stamp`.

    Returns the number of distinct candles written.
    """
    return _upsert(session, VixObservation, "time_stamp", candles, source)


def upsert_daily(
    session: Session, candles: Iterable[DailyCandle], source: str
) -> int:
    """Insert daily candles, overwriting any with the same `date`.

    Returns the number of distinct candles written.
    """
    return _upsert(session, VixDaily, "date", candles, source)


def get_latest(session: Session) -> VixObservation | None:
    """The most recent intraday observation, or None if there are none."""
    stmt = select(VixObservation).order_by(VixObservation.time_stamp.desc()).limit(1)
    return session.scalars(stmt.execution_options(populate_existing=True)).first()


def get_previous_close(session: Session, as_of: dt.datetime) -> Decimal | None:
    """Close of the last daily candle before the trading day containing `as_of`."""
    stmt = (
        select(VixDaily.close)
        .where(VixDaily.date < _trading_date(literal(as_of)))
        .order_by(VixDaily.date.desc())
        .limit(1)
    )
    return session.scalars(stmt).first()


def query_intraday(
    session: Session, range_: dt.timedelta, bucket: dt.timedelta
) -> list[Candle]:
    """Intraday candles aggregated into `bucket`-sized candles, oldest first.

    The window is the `range_` ending at the latest observation (not at the
    current time), so there is still data to show while the market is closed.
    """
    latest = select(func.max(VixObservation.time_stamp)).scalar_subquery()
    binned = (
        select(
            func.date_bin(bucket, VixObservation.time_stamp, _BUCKET_ORIGIN).label("bucket"),
            VixObservation.time_stamp,
            VixObservation.open,
            VixObservation.high,
            VixObservation.low,
            VixObservation.close,
        )
        .where(VixObservation.time_stamp > latest - range_)
        .subquery()
    )
    stmt = (
        select(
            binned.c.bucket.label("time_stamp"),
            _first(binned.c.open, binned.c.time_stamp.asc()).label("open"),
            func.max(binned.c.high).label("high"),
            func.min(binned.c.low).label("low"),
            _first(binned.c.close, binned.c.time_stamp.desc()).label("close"),
        )
        .group_by(binned.c.bucket)
        .order_by(binned.c.bucket)
    )
    return [Candle(**row) for row in session.execute(stmt).mappings()]


def query_daily(session: Session, range_: dt.timedelta) -> list[VixDaily]:
    """Daily candles in the `range_` ending at the latest one, oldest first."""
    latest = session.scalar(select(func.max(VixDaily.date)))
    if latest is None:
        return []
    stmt = (
        select(VixDaily)
        .where(VixDaily.date > latest - range_)
        .order_by(VixDaily.date)
    )
    return list(session.scalars(stmt.execution_options(populate_existing=True)))


def delete_intraday_older_than(
    session: Session,
    age: dt.timedelta = INTRADAY_RETENTION,
    *,
    now: dt.datetime | None = None,
) -> int:
    """Delete old intraday data, first saving any day missing from vix_daily.

    Only whole trading days are removed: the cutoff is rounded down to
    exchange-local midnight, so a roll-up never covers just part of a day.
    Existing daily rows are left untouched. Returns the number of
    observations deleted.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    cutoff_day = func.date_trunc("day", func.timezone(EXCHANGE_TZ, literal(now - age)))
    cutoff = func.timezone(EXCHANGE_TZ, cutoff_day)

    old = (
        select(
            _trading_date(VixObservation.time_stamp).label("date"),
            VixObservation.time_stamp,
            VixObservation.open,
            VixObservation.high,
            VixObservation.low,
            VixObservation.close,
        )
        .where(VixObservation.time_stamp < cutoff)
        .subquery()
    )
    daily = select(
        old.c.date,
        _first(old.c.open, old.c.time_stamp.asc()),
        func.max(old.c.high),
        func.min(old.c.low),
        _first(old.c.close, old.c.time_stamp.desc()),
        literal(ROLLUP_SOURCE),
    ).group_by(old.c.date)

    session.execute(
        insert(VixDaily)
        .from_select(["date", "open", "high", "low", "close", "source"], daily)
        .on_conflict_do_nothing(index_elements=["date"])
    )
    result = session.execute(
        delete(VixObservation)
        .where(VixObservation.time_stamp < cutoff)
        .execution_options(synchronize_session=False)
    )
    return result.rowcount


def update_collector_status(
    session: Session,
    status: Literal["running", "ok", "error"],
    *,
    error: str | None = None,
) -> None:
    """Record a collector state change.

    "running" marks the start of an attempt, "ok" a success (clearing the
    error and failure count) and "error" a failure. `last_error` is kept
    until the next success.
    """
    values: dict = {"status": status}
    if status == "running":
        values["last_attempt_at"] = func.now()
    elif status == "ok":
        values.update(
            last_success_at=func.now(), last_error=None, consecutive_failures=0
        )
    elif status == "error":
        values.update(
            last_error=error,
            consecutive_failures=CollectorStatus.consecutive_failures + 1,
        )
    else:
        raise ValueError(f"unknown collector status: {status!r}")

    result = session.execute(
        update(CollectorStatus).where(CollectorStatus.id == 1).values(**values)
    )
    if result.rowcount != 1:
        raise RuntimeError("collector_status row is missing; run alembic upgrade head")
