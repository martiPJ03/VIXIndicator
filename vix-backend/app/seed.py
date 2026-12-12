"""One-off seed: 5 years of daily candles and ~30 days of 5-minute candles.

Run once after the first `alembic upgrade head`:
    docker compose run --rm api python -m app.seed
Safe to repeat; candles are upserted.
"""

import logging

from app import repo
from app.config import get_settings
from app.db import get_session_factory
from app.providers import YahooProvider

logger = logging.getLogger(__name__)

DAILY_RANGE = "5y"
INTRADAY_RANGE = "1mo"
INTRADAY_INTERVAL = "5m"


def seed(provider: YahooProvider) -> tuple[int, int]:
    """Fetch both series (one provider call each) and store them in one transaction."""
    daily = provider.fetch_daily(DAILY_RANGE)
    intraday = provider.fetch_intraday(INTRADAY_RANGE, INTRADAY_INTERVAL)
    with get_session_factory()() as session:
        daily_count = repo.upsert_daily(session, daily, provider.name)
        intraday_count = repo.upsert_observations(session, intraday, provider.name)
        session.commit()
    return daily_count, intraday_count


def main() -> None:
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    daily_count, intraday_count = seed(YahooProvider(settings.yahoo_base_url))
    logger.info("Seeded %d daily and %d intraday candle(s)", daily_count, intraday_count)


if __name__ == "__main__":
    main()
