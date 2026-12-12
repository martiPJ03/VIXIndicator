"""Worker process: runs the collection cycle on a schedule and prunes old data.

Run with: python -m app.worker

The API never calls the provider; this is the only process that does.
"""

import datetime as dt
import logging

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from app import repo
from app.collector import run_once
from app.config import get_settings
from app.db import get_engine, get_session_factory
from app.providers import YahooProvider

logger = logging.getLogger(__name__)

RETENTION_HOUR = 3
RETENTION_MINUTE = 15
# Nights are quiet at the exchange; the roll-up also works in that zone.
RETENTION_TIMEZONE = repo.EXCHANGE_TIMEZONE


def collect_job(provider: YahooProvider) -> None:
    run_once(get_engine(), provider)


def retention_job() -> None:
    with get_session_factory()() as session:
        deleted_count = repo.delete_intraday_older_than(session)
        session.commit()
    logger.info("Retention removed %d old intraday observation(s)", deleted_count)


def build_scheduler(provider: YahooProvider, interval_minutes: int) -> BlockingScheduler:
    scheduler = BlockingScheduler()
    # max_instances=1 and coalesce=True: a slow cycle never overlaps itself,
    # and missed runs collapse into one instead of piling up.
    scheduler.add_job(
        collect_job,
        "interval",
        args=[provider],
        minutes=interval_minutes,
        id="collect",
        max_instances=1,
        coalesce=True,
        next_run_time=dt.datetime.now(dt.timezone.utc),  # first cycle at startup
    )
    scheduler.add_job(
        retention_job,
        CronTrigger(hour=RETENTION_HOUR, minute=RETENTION_MINUTE, timezone=RETENTION_TIMEZONE),
        id="retention",
        max_instances=1,
        coalesce=True,
    )
    return scheduler


def main() -> None:
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    provider = YahooProvider(settings.yahoo_base_url)
    scheduler = build_scheduler(provider, settings.collect_interval_minutes)

    logger.info("Worker starting; collecting every %d minute(s)", settings.collect_interval_minutes)
    scheduler.start()


if __name__ == "__main__":
    main()
