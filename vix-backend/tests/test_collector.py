"""Collector behaviour against the test database. No network access.

run_once commits, so these tests clean the tables around each test instead of
relying on the rolled-back `session` fixture.
"""

import datetime as dt
import threading
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app import repo
from app.candles import Candle, DailyCandle
from app.collector import RunResult, collection_cycle as collector, run_once
from app.models import CollectorStatus, VixDaily, VixObservation
from app.providers import ProviderError

TIME_STAMP = dt.datetime(2026, 1, 5, 15, 30, tzinfo=dt.timezone.utc)
PRICES = dict(open=Decimal("20"), high=Decimal("21"), low=Decimal("19"), close=Decimal("20.5"))


class FakeProvider:
    name = "fake"

    def __init__(self, failures: list[ProviderError] | None = None) -> None:
        self.failures = list(failures or [])
        self.calls = 0

    def fetch_intraday(self, range_text="1d", interval="5m"):
        self.calls += 1
        if self.failures:
            raise self.failures.pop(0)
        return [Candle(time_stamp=TIME_STAMP, **PRICES)]

    def fetch_daily(self, range_text="5d"):
        return [DailyCandle(date=TIME_STAMP.date(), **PRICES)]


@pytest.fixture(autouse=True)
def clean_tables(engine):
    def reset():
        with Session(engine) as session:
            session.execute(text("DELETE FROM vix_observations"))
            session.execute(text("DELETE FROM vix_daily"))
            session.execute(
                text(
                    "UPDATE collector_status SET status = NULL, last_attempt_at = NULL, "
                    "last_success_at = NULL, last_error = NULL, consecutive_failures = 0"
                )
            )
            session.commit()

    reset()
    yield
    reset()


def no_sleep(_seconds: float) -> None:
    pass


def run(engine, provider, sleeps: list[float] | None = None) -> RunResult:
    record = sleeps.append if sleeps is not None else no_sleep
    return run_once(engine, provider, sleep=record, jitter=lambda: 0.0)


def counts(engine) -> tuple[int, int]:
    with Session(engine) as session:
        return (
            session.scalar(select(func.count()).select_from(VixObservation)),
            session.scalar(select(func.count()).select_from(VixDaily)),
        )


def status(engine) -> CollectorStatus:
    with Session(engine) as session:
        return repo.get_collector_status(session)


def test_success_stores_candles_and_marks_ok(engine):
    assert run(engine, FakeProvider()) is RunResult.OK

    assert counts(engine) == (1, 1)
    collector_status = status(engine)
    assert collector_status.status == "ok"
    assert collector_status.consecutive_failures == 0
    assert collector_status.last_success_at is not None


def test_repeated_runs_are_idempotent(engine):
    run(engine, FakeProvider())
    run(engine, FakeProvider())

    assert counts(engine) == (1, 1)


def test_retryable_errors_are_retried_with_exponential_backoff(engine):
    provider = FakeProvider([ProviderError("429", retryable=True)] * 3)
    sleeps: list[float] = []

    assert run(engine, provider, sleeps) is RunResult.OK

    assert provider.calls == 4
    assert sleeps == [2.0, 4.0, 8.0]


def test_jitter_lengthens_the_backoff(engine):
    provider = FakeProvider([ProviderError("503", retryable=True)])
    sleeps: list[float] = []

    run_once(engine, provider, sleep=sleeps.append, jitter=lambda: 0.5)

    assert sleeps == [3.0]


def test_failure_after_retries_leaves_data_untouched_and_updates_status(engine):
    assert run(engine, FakeProvider()) is RunResult.OK
    before = counts(engine)
    last_success_at = status(engine).last_success_at

    provider = FakeProvider([ProviderError("HTTP 503", retryable=True)] * 10)
    assert run(engine, provider) is RunResult.ERROR

    assert provider.calls == collector.MAX_RETRIES + 1
    assert counts(engine) == before
    collector_status = status(engine)
    assert collector_status.status == "error"
    assert collector_status.consecutive_failures == 1
    assert "HTTP 503" in collector_status.last_error
    assert collector_status.last_success_at == last_success_at


def test_non_retryable_error_is_not_retried(engine):
    provider = FakeProvider([ProviderError("HTTP 400")] * 5)

    assert run(engine, provider) is RunResult.ERROR

    assert provider.calls == 1
    assert counts(engine) == (0, 0)


def test_consecutive_failures_accumulate_then_reset_on_success(engine):
    failing = FakeProvider([ProviderError("down")] * 5)
    run(engine, failing)
    run(engine, failing)
    assert status(engine).consecutive_failures == 2

    run(engine, FakeProvider())

    collector_status = status(engine)
    assert collector_status.consecutive_failures == 0
    assert collector_status.last_error is None


def test_database_write_failure_is_recorded_and_stores_nothing(engine):
    class BadCandleProvider(FakeProvider):
        def fetch_daily(self, range_text="5d"):
            # A price outside Numeric(8, 3) makes the daily insert fail.
            return [DailyCandle(date=TIME_STAMP.date(), **{**PRICES, "high": Decimal("1e9")})]

    assert run(engine, BadCandleProvider()) is RunResult.ERROR

    assert counts(engine) == (0, 0)  # the intraday upsert was rolled back too
    assert status(engine).status == "error"


def test_second_run_is_skipped_while_the_lock_is_held(engine):
    provider = FakeProvider()
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as holder:
        assert collector._try_lock(holder)
        try:
            assert run(engine, provider) is RunResult.SKIPPED
        finally:
            collector._unlock(holder)

    assert provider.calls == 0
    assert counts(engine) == (0, 0)
    assert status(engine).status is None


def test_lock_is_released_after_a_run(engine):
    run(engine, FakeProvider([ProviderError("down")] * 5))

    assert run(engine, FakeProvider()) is RunResult.OK


def test_concurrent_runs_call_the_provider_once(engine):
    inside_fetch = threading.Event()
    release_fetch = threading.Event()

    class BlockingProvider(FakeProvider):
        def fetch_intraday(self, range_text="1d", interval="5m"):
            inside_fetch.set()
            assert release_fetch.wait(timeout=10)
            return super().fetch_intraday(range_text, interval)

    provider = BlockingProvider()
    results: list[RunResult] = []
    first = threading.Thread(target=lambda: results.append(run(engine, provider)))
    first.start()
    try:
        assert inside_fetch.wait(timeout=10)
        second_result = run(engine, provider)
    finally:
        release_fetch.set()
        first.join(timeout=10)

    assert second_result is RunResult.SKIPPED
    assert results == [RunResult.OK]
    assert provider.calls == 1
