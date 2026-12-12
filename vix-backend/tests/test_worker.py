"""Worker scheduling configuration. No database or network access."""

from app.worker import build_scheduler


def test_jobs_are_single_instance_and_coalesced():
    scheduler = build_scheduler(provider=object(), interval_minutes=7)

    jobs = {job.id: job for job in scheduler.get_jobs()}
    assert set(jobs) == {"collect", "retention"}
    for job in jobs.values():
        assert job.max_instances == 1
        assert job.coalesce is True
    assert jobs["collect"].trigger.interval.total_seconds() == 7 * 60
