"""A slow endpoint must keep its claim through completion and retries."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from agno.db.schemas.scheduler import Schedule
from agno.db.sqlite import SqliteDb
from agno.scheduler.executor import ScheduleExecutor
from agno.scheduler.poller import SchedulePoller


def _schedule(**options):
    return Schedule(id="job", name="slow", endpoint="/slow", cron="0 * * * *", next_run_at=999, **options)


@pytest.fixture
def executor():
    return ScheduleExecutor(base_url="http://test", internal_service_token="test")


@pytest.mark.asyncio
@pytest.mark.parametrize("peer", [False, True])
async def test_running_job_survives_expiry_and_releases_latest_claim(tmp_path, monkeypatch, executor, peer):
    now = 1000
    monkeypatch.setattr("agno.db.sqlite.sqlite.time", SimpleNamespace(time=lambda: now))
    monkeypatch.setattr("agno.scheduler.cron.next_run_for", lambda *_: 5000)
    monkeypatch.setattr("agno.scheduler.lease._RENEW_INTERVAL", 0.01)
    db = SqliteDb(db_file=str(tmp_path / "scheduler.db"))
    db.create_schedule(_schedule().to_dict())
    started, finish = asyncio.Event(), asyncio.Event()

    async def slow(schedule):
        started.set()
        await finish.wait()
        return {"status": "success"}

    endpoint = AsyncMock(side_effect=slow)
    monkeypatch.setattr(executor, "_call_endpoint", endpoint)
    first = SchedulePoller(db, executor, worker_id="first", max_concurrent=1 if peer else 2)
    second = SchedulePoller(db, executor, worker_id="second") if peer else first
    first._running = second._running = True

    async def renewed():
        while db.get_schedule("job")["locked_at"] != now:
            await asyncio.sleep(0.005)

    try:
        await first._poll_once()
        await asyncio.wait_for(started.wait(), 2)
        now = 1240
        await asyncio.wait_for(renewed(), 2)
        now = 1301
        await second._poll_once()
        await asyncio.sleep(0)
        assert endpoint.await_count == 1
        assert db.get_schedule("job")["locked_by"] == "first"
        finish.set()
        await asyncio.gather(*first._in_flight)
        row = db.get_schedule("job")
        assert row["locked_by"] is None and row["locked_at"] is None
        assert row["next_run_at"] == 5000
    finally:
        finish.set()
        await first.stop()
        if peer:
            await second.stop()
        db.close()


@pytest.mark.asyncio
async def test_manual_run_does_not_renew_or_release_an_automatic_claim(monkeypatch, executor):
    monkeypatch.setattr("agno.scheduler.lease._RENEW_INTERVAL", 0.001)
    db = Mock()

    async def slow(schedule):
        await asyncio.sleep(0.02)
        return {"status": "success"}

    monkeypatch.setattr(executor, "_call_endpoint", slow)
    await executor.execute(_schedule(locked_by="worker", locked_at=1000), db, release_schedule=False)
    db.renew_schedule.assert_not_called()
    db.release_schedule.assert_not_called()


@pytest.mark.asyncio
async def test_shutdown_waits_for_pending_renewal_before_releasing(monkeypatch, executor):
    monkeypatch.setattr("agno.scheduler.lease._RENEW_INTERVAL", 0.001)
    pending, finish = asyncio.Event(), asyncio.Event()

    async def renew(schedule_id, worker_id, locked_at):
        pending.set()
        await finish.wait()
        return 1060

    released = []

    async def release(schedule_id, next_run_at, *, worker_id, locked_at, claimed_at):
        released.append((worker_id, locked_at, claimed_at))

    db = Mock(renew_schedule=renew, release_schedule=release)

    async def slow(schedule):
        await asyncio.Event().wait()

    monkeypatch.setattr(executor, "_call_endpoint", slow)
    task = asyncio.create_task(executor.execute(_schedule(locked_by="worker", locked_at=1000), db))
    await asyncio.wait_for(pending.wait(), 2)
    task.cancel()
    await asyncio.sleep(0)
    assert not released
    finish.set()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, 2)
    assert released == [("worker", 1060, 1000)]


@pytest.mark.asyncio
async def test_renewal_retries_transient_error_and_stops_retries_on_lost_claim(monkeypatch, executor):
    monkeypatch.setattr("agno.scheduler.lease._RENEW_INTERVAL", 0.001)
    db = Mock()
    db.renew_schedule = AsyncMock(side_effect=[RuntimeError("temporary"), 1060, None])
    endpoint = AsyncMock(return_value={"status": "failed"})
    monkeypatch.setattr(executor, "_call_endpoint", endpoint)
    schedule = _schedule(locked_by="worker", locked_at=1000, max_retries=1, retry_delay_seconds=60)
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(executor.execute(schedule, db), 2)
    assert [call.args[2] for call in db.renew_schedule.await_args_list] == [1000, 1000, 1060]
    assert endpoint.await_count == 1
    db.release_schedule.assert_not_called()
    assert db.update_schedule_run.call_args.kwargs["error"] == "Schedule claim lost"


@pytest.mark.asyncio
async def test_legacy_adapter_without_renewal_keeps_original_release_signature(executor, monkeypatch):
    released = []

    def release(schedule_id, next_run_at):
        released.append((schedule_id, next_run_at))

    db = SimpleNamespace(create_schedule_run=Mock(), update_schedule_run=Mock(), release_schedule=release)
    monkeypatch.setattr(executor, "_call_endpoint", AsyncMock(return_value={"status": "success"}))
    monkeypatch.setattr("agno.scheduler.cron.next_run_for", lambda *_: 5000)
    await executor.execute(_schedule(locked_by="worker", locked_at=1000), db)
    assert released == [("job", 5000)]
