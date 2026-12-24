"""Renewal and release must agree on the individual claim across all scheduler adapters."""

import inspect
import os
import time
from types import SimpleNamespace
from uuid import uuid4

import pytest
import pytest_asyncio

from agno.db.schemas.scheduler import Schedule


async def _call(fn, *args, **kwargs):
    result = fn(*args, **kwargs)
    return await result if inspect.isawaitable(result) else result


@pytest_asyncio.fixture(params=["sqlite", "async_sqlite", "postgres", "async_postgres", "mongo", "async_mongo"])
async def db(request, tmp_path):
    name = request.param
    suffix = uuid4().hex
    if "postgres" in name:
        url = os.getenv("AGNO_TEST_POSTGRES_URL")
        if not url:
            pytest.skip("requires AGNO_TEST_POSTGRES_URL")
        from agno.db.postgres import AsyncPostgresDb, PostgresDb

        cls = AsyncPostgresDb if name == "async_postgres" else PostgresDb
        adapter = cls(db_url=url, db_schema="lease_" + suffix)
    elif "mongo" in name:
        url = os.getenv("AGNO_TEST_MONGO_URL")
        if not url:
            pytest.skip("requires AGNO_TEST_MONGO_URL")
        from agno.db.mongo import AsyncMongoDb, MongoDb

        cls = AsyncMongoDb if name == "async_mongo" else MongoDb
        adapter = cls(db_url=url, db_name="lease_" + suffix)
    else:
        from agno.db.sqlite import AsyncSqliteDb, SqliteDb

        cls = AsyncSqliteDb if name == "async_sqlite" else SqliteDb
        adapter = cls(db_file=str(tmp_path / "schedule.db"))
    try:
        yield adapter
    finally:
        if "mongo" in name:
            await _call(adapter.db_client.drop_database, "lease_" + suffix)
        elif "postgres" in name:
            from sqlalchemy import text

            drop = text(f'DROP SCHEMA IF EXISTS "lease_{suffix}" CASCADE')
            if name == "async_postgres":
                async with adapter.db_engine.begin() as connection:
                    await connection.execute(drop)
            else:
                with adapter.db_engine.begin() as connection:
                    connection.execute(drop)
        await _call(adapter.close)


@pytest.mark.asyncio
async def test_renewal_fences_old_claims_and_preserves_schedule_edits(db, monkeypatch):
    start = int(time.time())
    now = start
    monkeypatch.setattr(f"{type(db).__module__}.time", SimpleNamespace(time=lambda: now))
    job = Schedule(id="slow", name="slow", endpoint="/slow", cron="0 * * * *", next_run_at=start - 1)
    await _call(db.create_schedule, job.to_dict())
    first = await _call(db.claim_due_schedule, "worker")
    assert first["locked_at"] == start
    # MongoDB may match a row without modifying it in the same second.
    assert await _call(db.renew_schedule, job.id, "worker", start) == start
    assert await _call(db.renew_schedule, job.id, "peer", start) is None
    now += 240
    assert await _call(db.renew_schedule, job.id, "worker", start) == now
    row = await _call(db.get_schedule, job.id)
    assert row["updated_at"] == first["updated_at"]
    assert row["next_run_at"] == start - 1
    now += 299
    assert await _call(db.claim_due_schedule, "peer") is None

    # A dead worker's claim expires after the usual grace period. Its ID can be reused.
    now += 1
    second = await _call(db.claim_due_schedule, "worker")
    assert second["locked_at"] == now
    assert await _call(db.renew_schedule, job.id, "worker", start + 240) is None
    assert not await _call(db.release_schedule, job.id, worker_id="worker", locked_at=start + 240)

    edited = now + 30
    await _call(db.update_schedule, job.id, next_run_at=edited)
    now += 60
    assert await _call(db.renew_schedule, job.id, "worker", second["locked_at"]) == now
    assert await _call(
        db.release_schedule,
        job.id,
        next_run_at=now + 3600,
        worker_id="worker",
        locked_at=now,
        claimed_at=second["locked_at"],
    )
    row = await _call(db.get_schedule, job.id)
    assert row["locked_at"] is None and row["locked_by"] is None
    assert row["next_run_at"] == edited
