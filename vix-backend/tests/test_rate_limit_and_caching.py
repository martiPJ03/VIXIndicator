import pytest
from fastapi.testclient import TestClient

from app.api.vix_routes import get_current_time
from app.config import get_settings
from app.db import get_session
from app.main import create_app
from tests.test_latest import NOW, add_observation, load


@pytest.fixture
def client(session):
    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_current_time] = lambda: NOW
    return TestClient(app)


@pytest.fixture
def small_limit(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT", "3/minute")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_requests_over_the_limit_get_429_with_the_envelope(client, session, small_limit):
    add_observation(session, NOW)
    for _ in range(3):
        assert client.get("/api/v1/vix/latest").status_code == 200

    response = client.get("/api/v1/vix/latest")

    assert response.status_code == 429
    assert response.json() == load("error_rate_limited")
    assert 1 <= int(response.headers["Retry-After"]) <= 60
    assert response.headers["Cache-Control"] == "no-store"


def test_the_limit_is_shared_by_latest_and_history_per_client(client, session, small_limit):
    for _ in range(3):
        client.get("/api/v1/vix/history", params={"range": "1d"})

    assert client.get("/api/v1/vix/latest").status_code == 429


def test_a_forwarded_for_header_cannot_dodge_the_limit(client, session, small_limit):
    add_observation(session, NOW)
    for _ in range(3):
        client.get("/api/v1/vix/latest")
    assert client.get("/api/v1/vix/latest").status_code == 429

    spoofed = client.get("/api/v1/vix/latest", headers={"X-Forwarded-For": "203.0.113.9"})
    # Only uvicorn's --forwarded-allow-ips may honour the header, not the app.
    assert spoofed.status_code == 429


def test_health_is_not_rate_limited(client, session, small_limit):
    for _ in range(5):
        assert client.get("/api/v1/health").status_code == 200


def test_latest_is_cacheable_for_30_seconds(client, session):
    add_observation(session, NOW)
    response = client.get("/api/v1/vix/latest")
    assert response.headers["Cache-Control"] == "public, max-age=30"


def test_history_is_cacheable_for_5_minutes(client, session):
    response = client.get("/api/v1/vix/history", params={"range": "1d"})
    assert response.headers["Cache-Control"] == "public, max-age=300"


def test_errors_are_never_cacheable(client, session):
    # No data yet: 503 from /latest.
    assert client.get("/api/v1/vix/latest").headers["Cache-Control"] == "no-store"
    # Invalid combination: 422 from /history.
    response = client.get("/api/v1/vix/history", params={"range": "5y", "interval": "5m"})
    assert response.status_code == 422
    assert response.headers["Cache-Control"] == "no-store"
