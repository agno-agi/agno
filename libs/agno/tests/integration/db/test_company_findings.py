"""Exercise the same Finding transactions on all four Company SQL adapters."""

import asyncio
import os
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import MetaData, Table, inspect, text
from sqlalchemy.exc import IntegrityError

from agno.company.execution import _call
from agno.db.postgres import AsyncPostgresDb, PostgresDb
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.os import AgentOS, CompanyConfig


@pytest_asyncio.fixture(params=[SqliteDb, AsyncSqliteDb, PostgresDb, AsyncPostgresDb])
async def db(tmp_path, request):
    adapter = request.param
    schema = "findings_" + uuid4().hex
    postgres = adapter in (PostgresDb, AsyncPostgresDb)
    if postgres:
        url = os.getenv("AGNO_TEST_POSTGRES_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai")
        db = adapter(db_url=url, db_schema=schema, goals_table="company_goals_with_a_long_table_name")
    else:
        db = adapter(db_file=str(tmp_path / "pilot.db"))
    try:
        yield db
    finally:
        await _call(db, "close")
        if postgres:
            admin = PostgresDb(db_url=url)
            with admin.db_engine.begin() as conn:
                conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
            admin.close()


@pytest.mark.asyncio
async def test_routine_history_filters_before_pagination(db):
    for goal in ("pilots", "other"):
        await _call(db, "create_goal", dict(id=goal, name=goal, created_at=1))
    await _call(db, "create_source", dict(id="sales", goal_id="pilots", reference="#sales", type="slack", created_at=1))
    for tick, routine in enumerate(("watch", "another", "watch", None), start=1):
        record = dict(id=str(tick), created_at=tick, goal_id="pilots", routine_id=routine)
        await _call(
            db,
            "create_task",
            dict(**record, title="Review pilot", status="done" if tick == 1 else "backlog", transitions=[]),
        )
        await _call(
            db,
            "create_finding",
            dict(
                **record,
                finding="Pilot update",
                schedule_run_id=str(tick) if routine else None,
                evidence=[dict(source_id="sales", link="https://example.com/post", content_hash="abc")],
            ),
        )
    await _call(db, "acknowledge_finding", "1", "sam")
    os = AgentOS(db=db, company=CompanyConfig(), telemetry=False)
    async with AsyncClient(transport=ASGITransport(app=os.get_app()), base_url="http://test") as client:

        async def history(path, **params):
            response = await client.get("/company/" + path, params=params)
            assert response.status_code == 200, response.text
            body = response.json()
            return [row["id"] for row in body["data"]], body["meta"]["total_count"]

        for path in ("tasks", "findings", "goals/pilots/findings"):
            assert await history(path, routine_id="watch", limit=1) == (["3"], 2)
            assert await history(path, routine_id="watch", limit=1, page=2) == (["1"], 2)
            assert await history(path, routine_id="missing") == ([], 0)
        assert await history("tasks", routine_id="watch", status="done") == (["1"], 1)
        assert await history("tasks", routine_id="watch", goal_id="other") == ([], 0)
        assert await history("goals/other/findings", routine_id="watch") == ([], 0)
        assert await history("findings", routine_id="watch", acknowledged=False) == (["3"], 1)
        assert await history("findings") == ([], 0)
        assert await history("goals/pilots/findings") == (["4", "3", "2", "1"], 4)
        await _call(db, "delete_goal", "pilots")
        for path in ("tasks", "findings"):
            assert await history(path, routine_id="watch") == ([], 0)


@pytest.mark.asyncio
async def test_company_findings_without_goals_or_sources(db):
    # Exercise the physical schema before a Goal or Source has ever been created.
    async def save(**fields):
        return await _call(
            db, "create_finding", dict(id=str(uuid4()), finding="Shared observation", created_at=1, **fields)
        )

    first, created = await save()
    assert created and {k for k, v in first.items() if v is not None} == {"id", "finding", "created_at"}
    assert (await save())[1]
    assert await _call(db, "get_finding", first["id"]) == first
    assert (await _call(db, "acknowledge_finding", first["id"], "alex"))["acknowledged_by"] == "alex"
    results = await asyncio.gather(*(save(key="shared", run_id=str(i)) for i in range(6)))
    assert sum(created for _, created in results) == 1
    assert len({row["id"] for row, _ in results}) == 1
    assert (await _call(db, "get_findings", company_only=True))[1] == 3
    assert await _call(db, "acknowledge_goal_findings", None, "sam") == 2

    def check_schema(conn):
        schema = getattr(db, "db_schema", None)
        columns = inspect(conn).get_columns(db.findings_table_name, schema=schema)
        assert {col["name"] for col in columns if not col["nullable"]} == {"id", "finding", "created_at"}
        table = Table(db.findings_table_name, MetaData(), schema=schema, autoload_with=conn)
        # Both adapters must index only outstanding Findings by Goal, even with a custom table name.
        indexes = inspect(conn).get_indexes(db.findings_table_name, schema=schema)
        (index,) = [idx for idx in indexes if idx["column_names"] == ["goal_id"]]
        assert not index["unique"]
        predicate = index["dialect_options"][conn.dialect.name + "_where"]
        assert str(predicate).strip("()") == "acknowledged_at IS NULL"
        # Bypass the application lookup to test the unique index for NULL goal_id.
        with pytest.raises(IntegrityError):
            conn.execute(table.insert().values(id="duplicate", key="shared", finding="Duplicate", created_at=1))

    if isinstance(db, (AsyncPostgresDb, AsyncSqliteDb)):
        async with db.db_engine.connect() as conn:
            await conn.run_sync(check_schema)
    else:
        with db.db_engine.connect() as conn:
            check_schema(conn)


@pytest.mark.asyncio
async def test_concurrent_reports_and_acknowledgements(db):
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

    assert await _call(db, "get_findings") == ([], 0)
    for goal in ["pilots", "other"]:
        await _call(db, "create_goal", dict(id=goal, name=goal, created_at=1))
    await _call(db, "create_source", dict(id="sales", goal_id="pilots", reference="#sales", type="slack", created_at=1))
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
    counts = await _call(db, "get_goal_counts", ["pilots", "other"])
    assert counts["pilots"]["findings"] == 3 and counts["other"]["findings"] == 1
    assert await _call(db, "record_finding_delivery", changed["id"], dict(receipt, channel_id="C456")) == delivered
    assert await _call(db, "delete_goal", "pilots")
    assert (await _call(db, "get_findings"))[1] == 1
    assert await _call(db, "get_finding", finding_id) is None
    assert await _call(db, "acknowledge_finding", finding_id, "alex") is None
    assert await _call(db, "acknowledge_goal_findings", "pilots", "alex") == 0
    with pytest.raises(ValueError, match="archived"):
        await report("another")
    with pytest.raises(ValueError, match="active Sources"):
        await report("archived-evidence", None, goal=None)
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

    # The same key can appear once in each Goal and once company-wide.
    shared, created = await report("sandbox", None, goal=None)
    assert created and shared["goal_id"] is None
    assert (await _call(db, "get_findings", company_only=True)) == ([shared], 1)
    assert await _call(db, "acknowledge_goal_findings", None, "sam") == 1
    assert (await _call(db, "get_findings", goal_id="other", acknowledged=False))[1] == 1

    # Direct reports across Goals share a run limit, independent of any Routine's tick.
    async def direct(i):
        goal, source = [(None, "sales"), ("other", "eng"), ("pilots", "sales")][i % 3]
        return await report(f"direct-{i}", None, goal, source, run_id="tick")

    direct_results = await asyncio.gather(*(direct(i) for i in range(6)))
    assert sum(created for _, created in direct_results) == 3
    assert direct_results.count((None, False)) == 3
    assert (await report("sandbox", None, run_id="tick")) == (first, False)
    another, created = await report("another", None, run_id="next")
    assert created and another["routine_id"] is None and another["schedule_run_id"] is None
