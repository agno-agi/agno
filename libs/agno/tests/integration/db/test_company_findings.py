"""Exercise the same Finding transactions on all four Company SQL adapters."""

import asyncio
import os
from uuid import uuid4

import pytest
from sqlalchemy import text

from agno.company.execution import _call
from agno.db.postgres import AsyncPostgresDb, PostgresDb
from agno.db.sqlite import AsyncSqliteDb, SqliteDb


@pytest.mark.asyncio
@pytest.mark.parametrize("adapter", [SqliteDb, AsyncSqliteDb, PostgresDb, AsyncPostgresDb])
async def test_concurrent_reports_and_acknowledgements(tmp_path, adapter):
    schema = "findings_" + uuid4().hex
    postgres = adapter in (PostgresDb, AsyncPostgresDb)
    if postgres:
        url = os.getenv("AGNO_TEST_POSTGRES_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai")
        db = adapter(db_url=url, db_schema=schema)
    else:
        db = adapter(db_file=str(tmp_path / "pilot.db"))

    async def report(key, tick="tick", goal="pilots", source="sales", run_id=None):
        return await _call(
            db,
            "create_finding",
            dict(
                id=str(uuid4()),
                goal_id=goal,
                routine_id="watch" if tick else None,
                run_id=run_id or str(uuid4()),
                schedule_run_id=tick,
                key=key,
                title=key,
                finding="A sandbox is available",
                why_it_matters="Testing can start",
                created_at=1,
                evidence=[dict(source_id=source, link="https://example.com/post", content_hash="abc")],
            ),
        )

    try:
        assert await _call(db, "get_findings") == ([], 0)
        for goal in ["pilots", "other"]:
            await _call(db, "create_goal", dict(id=goal, name=goal, created_at=1))
        await _call(
            db, "create_source", dict(id="sales", goal_id="pilots", reference="#sales", type="slack", created_at=1)
        )
        await _call(db, "create_source", dict(id="eng", goal_id="other", reference="#eng", type="slack", created_at=1))
        with pytest.raises(ValueError, match="Sources"):
            await report("wrong", goal="other")
        results = await asyncio.gather(*[report("sandbox") for _ in range(4)])
        assert sum(created for _, created in results) == 1
        assert len({row["id"] for row, _ in results}) == 1
        finding_id = results[0][0]["id"]
        more = await asyncio.gather(*[report(str(i)) for i in range(5)])
        assert sum(created for _, created in more) == 2
        assert more.count((None, False)) == 3
        assert (await report("sandbox"))[0]["id"] == finding_id
        changed, created = await report("sandbox-limit", "tomorrow")
        assert created and changed["id"] != finding_id
        assert (await report("sandbox", goal="other", source="eng"))[1]
        rows, total = await _call(db, "get_findings", goal_id="pilots")
        assert total == 4
        assert await _call(db, "get_findings", goal_id="pilots", page=2, limit=2) == (rows[2:], 4)
        first, second = await asyncio.gather(
            *[_call(db, "acknowledge_finding", finding_id, user) for user in ("alex", "sam")]
        )
        assert first == second and first["acknowledged_by"] in ("alex", "sam")
        assert (await report("sandbox", "another-day")) == (first, False)
        assert (await _call(db, "get_findings", acknowledged=False, goal_id="pilots"))[1] == 3
        receipt = dict(channel_id="C123", message_ts="1790000000.123456", delivered_at=2)
        delivered = await _call(db, "record_finding_delivery", changed["id"], receipt)
        assert delivered["delivery"] == receipt and delivered["acknowledged_at"] is None
        assert (await _call(db, "get_findings", pending_only=True, goal_id="pilots"))[1] == 2
        assert (await _call(db, "get_findings", acknowledged=False, goal_id="pilots"))[1] == 3
        assert await _call(db, "record_finding_delivery", changed["id"], dict(receipt, channel_id="C456")) == delivered
        assert await _call(db, "delete_goal", "pilots")
        assert (await _call(db, "get_findings"))[1] == 1
        assert await _call(db, "get_finding", finding_id) is None
        assert await _call(db, "acknowledge_finding", finding_id, "alex") is None
        assert await _call(db, "acknowledge_goal_findings", "pilots", "alex") == 0
        with pytest.raises(ValueError, match="archived"):
            await report("another")
        await _call(db, "restore_goal", "pilots")
        assert await _call(db, "get_finding", changed["id"]) == delivered
        assert await _call(db, "get_finding", finding_id) == first

        # A whole-Goal acknowledgement includes delivered Findings and preserves the first actor.
        assert await _call(db, "acknowledge_goal_findings", "other", "alex", finding_id=changed["id"]) == 0
        assert await _call(db, "acknowledge_goal_findings", "pilots", "alex") == 3
        assert await _call(db, "acknowledge_goal_findings", "pilots", "sam") == 0
        assert await _call(db, "get_finding", finding_id) == first
        assert (await _call(db, "get_finding", changed["id"]))["delivery"] == receipt
        assert (await _call(db, "get_findings", goal_id="other", acknowledged=False))[1] == 1

        # Direct reports across Goals share a run limit, independent of any Routine's tick.
        async def direct(i):
            goal, source = ("other", "eng") if i % 2 else ("pilots", "sales")
            return await report(f"direct-{i}", None, goal, source, run_id="tick")

        direct_results = await asyncio.gather(*(direct(i) for i in range(6)))
        assert sum(created for _, created in direct_results) == 3
        assert direct_results.count((None, False)) == 3
        assert (await report("sandbox", None, run_id="tick")) == (first, False)
        another, created = await report("another", None, run_id="next")
        assert created and another["routine_id"] is None and another["schedule_run_id"] is None
    finally:
        await _call(db, "close")
        if postgres:
            admin = PostgresDb(db_url=url)
            with admin.db_engine.begin() as conn:
                conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
            admin.close()
