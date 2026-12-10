import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import Session

from app import repo
from app.db import get_session
from app.main import create_app
from app.models import CollectorStatus

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "api"


@pytest.fixture
def client(session):
    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    return TestClient(app)


def test_health_before_the_first_collector_run(client):
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json() == {
        "status": "ok",
        "database": "ok",
        "collector": {
            "status": None,
            "last_attempt_at": None,
            "last_success_at": None,
            "consecutive_failures": 0,
        },
    }


def test_health_after_a_successful_run(client, session):
    repo.update_collector_status(session, "running")
    repo.update_collector_status(session, "ok")

    body = client.get("/api/v1/health").json()

    assert body["status"] == "ok"
    assert body["collector"]["status"] == "ok"
    assert body["collector"]["last_success_at"].endswith("Z")


def test_health_is_degraded_when_the_collector_fails(client, session):
    repo.update_collector_status(session, "running")
    repo.update_collector_status(session, "error", error="provider timed out")

    response = client.get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "degraded"
    assert body["database"] == "ok"
    assert body["collector"]["consecutive_failures"] == 1
    assert "provider timed out" not in response.text


def test_health_is_degraded_when_the_status_row_is_missing(client, session):
    session.execute(delete(CollectorStatus))

    body = client.get("/api/v1/health").json()

    assert body == {"status": "degraded", "database": "error", "collector": None}


def test_health_is_degraded_when_the_database_is_unreachable():
    # Nothing listens on port 1.
    engine = create_engine(
        "postgresql+psycopg://vix:vix@127.0.0.1:1/vix",
        connect_args={"connect_timeout": 2},
    )
    app = create_app()
    app.dependency_overrides[get_session] = lambda: Session(engine)

    response = TestClient(app).get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "degraded", "database": "error", "collector": None}


@pytest.mark.parametrize(
    ("method", "path", "status_code", "code"),
    [
        ("GET", "/api/v1/nothing", 404, "not_found"),
        ("POST", "/api/v1/health", 405, "method_not_allowed"),
    ],
)
def test_framework_errors_use_the_envelope(client, method, path, status_code, code):
    response = client.request(method, path)

    assert response.status_code == status_code
    assert response.headers["Cache-Control"] == "no-store"
    expected = json.loads((FIXTURES / f"error_{code}.json").read_text(encoding="utf-8"))
    assert response.json() == expected


def test_unexpected_errors_hide_their_details():
    app = create_app()

    @app.get("/boom")
    def boom():
        raise RuntimeError("secret detail")

    response = TestClient(app, raise_server_exceptions=False).get("/boom")

    assert response.status_code == 500
    expected = json.loads((FIXTURES / "error_internal_error.json").read_text(encoding="utf-8"))
    assert response.json() == expected
