"""One collection cycle: fetch from the provider and store the result.

`run_once` is what the worker schedules. Two guards keep provider traffic at
one request set per cycle: a Postgres advisory lock (so a second process or an
overlapping run does nothing) and a retry loop with backoff for transient
provider failures. A failed cycle writes no candles; it only records the
error in `collector_status`, so the API keeps serving the last valid data.
"""

import logging
import random
import time
from collections.abc import Callable

from sqlalchemy import Connection, Engine, func, select
from sqlalchemy.orm import Session

from app import repo
from app.collector.fetched_data import FetchedData
from app.collector.run_result import RunResult
from app.providers import MarketDataProvider, ProviderError

logger = logging.getLogger(__name__)

# Arbitrary constant identifying the collector among the database's advisory locks.
COLLECTOR_LOCK_KEY = 7_204_001

INTRADAY_RANGE = "1d"
INTRADAY_INTERVAL = "5m"
# Covers today's candle plus the days before it, so a missed close gets finalized.
DAILY_RANGE = "5d"

MAX_RETRIES = 3
BACKOFF_BASE_SECONDS = 2.0
MAX_ERROR_LENGTH = 500


def run_once(
    engine: Engine,
    provider: MarketDataProvider,
    *,
    sleep: Callable[[float], None] = time.sleep,
    jitter: Callable[[], float] = random.random,
) -> RunResult:
    """Run one collection cycle. Never raises for provider or database failures."""
    # The lock belongs to this connection, so it must stay open for the whole run.
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as lock_connection:
        if not _try_lock(lock_connection):
            logger.info("Another collector run holds the lock; skipping")
            return RunResult.SKIPPED
        try:
            return _collect(engine, provider, sleep, jitter)
        finally:
            _unlock(lock_connection)


def _collect(
    engine: Engine,
    provider: MarketDataProvider,
    sleep: Callable[[float], None],
    jitter: Callable[[], float],
) -> RunResult:
    try:
        with Session(engine) as session:
            repo.update_collector_status(session, "running")
            session.commit()

        data = _fetch_with_retries(provider, sleep, jitter)

        with Session(engine) as session:
            repo.upsert_observations(session, data.intraday, provider.name)
            repo.upsert_daily(session, data.daily, provider.name)
            repo.update_collector_status(session, "ok")
            session.commit()  # candles and status change together or not at all
    except Exception as error:
        logger.exception("Collector run failed")
        _record_failure(engine, error)
        return RunResult.ERROR

    logger.info(
        "Collected %d intraday and %d daily candle(s) from %s",
        len(data.intraday),
        len(data.daily),
        provider.name,
    )
    return RunResult.OK


def _fetch_with_retries(
    provider: MarketDataProvider,
    sleep: Callable[[float], None],
    jitter: Callable[[], float],
) -> FetchedData:
    """Fetch both series, retrying retryable provider errors up to MAX_RETRIES times."""
    for attempt in range(MAX_RETRIES + 1):
        try:
            return FetchedData(
                intraday=provider.fetch_intraday(INTRADAY_RANGE, INTRADAY_INTERVAL),
                daily=provider.fetch_daily(DAILY_RANGE),
            )
        except ProviderError as error:
            if not error.retryable or attempt == MAX_RETRIES:
                raise
            delay_seconds = BACKOFF_BASE_SECONDS * 2**attempt * (1 + jitter())
            logger.warning(
                "Provider attempt %d failed (%s); retrying in %.1fs",
                attempt + 1,
                error,
                delay_seconds,
            )
            sleep(delay_seconds)
    raise AssertionError("unreachable")


def _record_failure(engine: Engine, error: Exception) -> None:
    message = f"{type(error).__name__}: {error}"[:MAX_ERROR_LENGTH]
    try:
        with Session(engine) as session:
            repo.update_collector_status(session, "error", error=message)
            session.commit()
    except Exception:
        # E.g. the database is down; the next cycle will try again.
        logger.exception("Could not record the collector failure")


def _try_lock(connection: Connection) -> bool:
    return bool(connection.scalar(select(func.pg_try_advisory_lock(COLLECTOR_LOCK_KEY))))


def _unlock(connection: Connection) -> None:
    try:
        connection.scalar(select(func.pg_advisory_unlock(COLLECTOR_LOCK_KEY)))
    except Exception:
        # Closing the connection releases the lock too; keep it out of the pool.
        logger.exception("Could not release the collector lock")
        connection.invalidate()
