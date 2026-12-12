"""Database fixtures.

Tests run against a separate "<database>_test" database on the server in
DATABASE_URL (created on first use), so development data is never touched.
Start the server with: docker compose up -d postgres
"""

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.config import get_settings

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def engine():
    original = os.environ.get("DATABASE_URL")
    url = make_url(get_settings().database_url)
    test_url = url.set(database=f"{url.database}_test")

    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        exists = connection.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"),
            {"name": test_url.database},
        )
        if not exists:
            connection.execute(text(f'CREATE DATABASE "{test_url.database}"'))
    admin.dispose()

    # Alembic reads the URL from the settings, so point them at the test DB.
    os.environ["DATABASE_URL"] = test_url.render_as_string(hide_password=False)
    get_settings.cache_clear()
    command.upgrade(Config(ROOT / "alembic.ini"), "head")

    engine = create_engine(test_url)
    yield engine
    engine.dispose()

    if original is None:
        del os.environ["DATABASE_URL"]
    else:
        os.environ["DATABASE_URL"] = original
    get_settings.cache_clear()


@pytest.fixture
def session(engine):
    """A session whose changes are rolled back after the test."""
    with engine.connect() as connection:
        transaction = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            yield session
        transaction.rollback()


@pytest.fixture(autouse=True)
def reset_rate_limiter():
    """The limiter counts per process, so tests must not share counts."""
    from app.api.rate_limit import limiter

    limiter.reset()
    yield
    limiter.reset()
