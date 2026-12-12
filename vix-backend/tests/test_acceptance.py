"""End-to-end acceptance checks (migrationPlan.md section 11, items 1-3).

Real committed data and real sessions, no mocked repository layer. The
provider is either a counting fake or the real YahooProvider pointed at a
dead address. No test touches the network.
"""

import datetime as dt
import threading
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app import repo
from app.api.vix_routes import get_current_time
from app.candles import Candle, DailyCandle
from app.collector import RunResult, run_once
from app.db import get_session
from app.main import create_app
from app.models import VixDaily, VixObservation
from app.providers import YahooProvider

PARALLEL_CLIENTS = 20
# A Thursday during market hours, shortly after the stored candle.
OBSERVED_AT = dt.datetime(2026, 12, 10, 15, 30, tzinfo=dt.timezone.utc)
NOW = dt.datetime(2026, 12, 10, 15, 35, tzinfo=dt.timezone.utc)
# Same day, long after the last candle but still inside the trading session.
LATER = dt.datetime(2026, 12, 10, 18, 0, tzinfo=dt.timezone.utc)
PRICES = dict(open=Decimal("17"), high=Decimal("18"), low=Decimal("16"), close=Decimal("17.42"))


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


@pytest.fixture
def make_client(engine):
    """Builds a test client whose requests each get their own committed-data session."""

    def build(now: dt.datetime) -> TestClient:
        app = create_app()

        def session_for_request():
            with Session(engine) as session:
                yield session

        app.dependency_overrides[get_session] = session_for_request
        app.dependency_overrides[get_current_time] = lambda: now
        return TestClient(app)

    return build


def store_candle(engine) -> None:
    with Session(engine) as session:
        repo.upsert_observations(session, [Candle(OBSERVED_AT, **PRICES)], "yahoo")
        repo.upsert_daily(session, [DailyCandle(OBSERVED_AT.date(), **PRICES)], "yahoo")
        session.commit()


class CountingProvider:
    """Counts requests and holds the first fetch open until released."""

    name = "counting"

    def __init__(self) -> None:
        self.request_count = 0
        self.fetch_started = threading.Event()
        self.release = threading.Event()
        self._lock = threading.Lock()

    def fetch_intraday(self, range_text="1d", interval="5m"):
        with self._lock:
            self.request_count += 1
        self.fetch_started.set()
        assert self.release.wait(timeout=10), "test never released the provider"
        return [Candle(OBSERVED_AT, **PRICES)]

    def fetch_daily(self, range_text="5d"):
        with self._lock:
            self.request_count += 1
        return [DailyCandle(OBSERVED_AT.date(), **PRICES)]


def test_parallel_api_clients_cause_exactly_one_provider_request_set(engine, make_client):
    store_candle(engine)
    client = make_client(NOW)
    provider = CountingProvider()
    collector_results: list[RunResult] = []

    collector_thread = threading.Thread(
        target=lambda: collector_results.append(
            run_once(engine, provider, sleep=lambda _s: None, jitter=lambda: 0.0)
        )
    )
    collector_thread.start()
    assert provider.fetch_started.wait(timeout=10)

    # The cycle is in flight: many clients read while it is, and a second
    # collector run (e.g. another worker) must not reach the provider either.
    with ThreadPoolExecutor(max_workers=PARALLEL_CLIENTS) as pool:
        api_responses = list(
            pool.map(lambda _i: client.get("/api/v1/vix/latest"), range(PARALLEL_CLIENTS))
        )
        second_run = pool.submit(
            run_once, engine, provider, sleep=lambda _s: None, jitter=lambda: 0.0
        ).result()

    provider.release.set()
    collector_thread.join(timeout=10)

    assert all(response.status_code == 200 for response in api_responses)
    assert second_run is RunResult.SKIPPED
    assert collector_results == [RunResult.OK]
    # One intraday request and one daily request: a single cycle, nothing more.
    assert provider.request_count == 2


def test_unreachable_provider_keeps_serving_the_last_value_as_stale(engine, make_client):
    store_candle(engine)
    # Nothing listens on this port, so every request fails to connect.
    provider = YahooProvider(base_url="http://127.0.0.1:1", timeout_seconds=1)
    with Session(engine) as session:
        before = (
            session.scalar(select(func.count()).select_from(VixObservation)),
            session.scalar(select(func.count()).select_from(VixDaily)),
        )

    result = run_once(engine, provider, sleep=lambda _s: None, jitter=lambda: 0.0)

    assert result is RunResult.ERROR
    with Session(engine) as session:
        after = (
            session.scalar(select(func.count()).select_from(VixObservation)),
            session.scalar(select(func.count()).select_from(VixDaily)),
        )
        collector_status = repo.get_collector_status(session)
        # No null or partial candle was written.
        assert session.scalar(
            select(func.count()).select_from(VixObservation).where(VixObservation.close.is_(None))
        ) == 0
    assert after == before
    assert collector_status.status == "error"
    assert collector_status.consecutive_failures == 1

    body = make_client(LATER).get("/api/v1/vix/latest").json()
    assert body["value"] == 17.42
    assert body["timestamp"] == "2026-12-10T15:30:00Z"
    assert body["is_stale"] is True
    assert body["status"] == "stale"
