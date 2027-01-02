"""Persistence, optimistic revisions and owner filtering across the four SQL adapters."""

import inspect
import os
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.schema import DropSchema

from agno.db.schemas.evals import EvalSuiteConflict
from agno.db.sqlite import AsyncSqliteDb, SqliteDb


async def _call(method, *args, **kwargs):
    result = method(*args, **kwargs)
    return await result if inspect.isawaitable(result) else result


@pytest_asyncio.fixture(params=["sqlite", "async_sqlite", "postgres", "async_postgres"])
async def db(request, tmp_path):
    asynchronous = request.param.startswith("async")
    if request.param.endswith("sqlite"):
        store = (AsyncSqliteDb if asynchronous else SqliteDb)(db_file=str(tmp_path / "suites.db"), eval_table="quality")
        yield store
        await _call(store.close)
        return

    pytest.importorskip("psycopg")
    from agno.db.postgres import AsyncPostgresDb, PostgresDb

    url = os.getenv("TEST_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai")
    engine = create_engine(url)
    try:
        with engine.connect():
            pass
    except OperationalError:
        if "TEST_DB_URL" in os.environ:
            raise
        pytest.skip("Local PostgreSQL is not running")
    schema = f"saved_suites_{uuid4().hex}"
    store = (AsyncPostgresDb if asynchronous else PostgresDb)(db_url=url, db_schema=schema, eval_table="quality")
    try:
        yield store
    finally:
        await _call(store.close)
        with engine.begin() as conn:
            conn.execute(DropSchema(schema, if_exists=True, cascade=True))
        engine.dispose()


@pytest.mark.asyncio
async def test_revision_conflict_and_visibility(db):
    definition = {
        "name": "Lookup",
        "cases": [{"name": "one", "input": "Details?", "criteria": "Cites sources."}],
        "default_timeout": 90,
    }
    assert db.eval_suites_table_name == "quality_suites"
    assert await _call(db.get_eval_suites) == ([], 0)
    suite = await _call(db.create_eval_suite, definition, user_id="alice")
    suite_id = suite["id"]
    assert await _call(db.get_eval_suite, suite_id, user_id="alice") == suite
    assert await _call(db.get_eval_suite, suite_id, user_id="bob") is None
    assert await _call(db.update_eval_suite, suite_id, definition, expected_revision=1, user_id="bob") is None
    assert not await _call(db.delete_eval_suite, suite_id, expected_revision=1, user_id="bob")
    assert await _call(db.get_eval_suites, user_id="bob") == ([], 0)
    other = await _call(db.create_eval_suite, definition, user_id="bob")
    rows, total = await _call(db.get_eval_suites, user_id="alice")
    assert total == len(rows) == 1
    assert rows[0]["id"] == suite_id and "cases" not in rows[0]
    page1, count = await _call(db.get_eval_suites, limit=1)
    page2, _ = await _call(db.get_eval_suites, limit=1, page=2)
    assert count == 2 and {r["id"] for r in page1 + page2} == {suite_id, other["id"]}
    edited = await _call(db.update_eval_suite, suite_id, {**definition, "name": "New"}, expected_revision=1)
    assert edited["revision"] == 2 and edited["user_id"] == "alice" and edited["name"] == "New"
    with pytest.raises(EvalSuiteConflict):
        await _call(db.update_eval_suite, suite_id, definition, expected_revision=1)
    with pytest.raises(EvalSuiteConflict):
        await _call(db.delete_eval_suite, suite_id, expected_revision=1)
    assert await _call(db.get_eval_suite, suite_id) == edited
    assert await _call(db.delete_eval_suite, suite_id, expected_revision=2, user_id="alice")
    assert await _call(db.get_eval_suite, suite_id) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("adapter", [SqliteDb, AsyncSqliteDb])
async def test_distinct_eval_tables_keep_their_own_suites(tmp_path, adapter):
    path = str(tmp_path / "shared.db")
    default = adapter(db_file=path)
    custom = adapter(db_file=path, eval_table="agno_eval")
    definition = {
        "name": "Lookup",
        "cases": [{"name": "one", "input": "Details?", "criteria": "Cites sources."}],
        "default_timeout": 90,
    }
    try:
        suite = await _call(default.create_eval_suite, definition)
        await _call(custom.create_eval_suite, definition)
        assert await _call(custom.get_eval_suite, suite["id"]) is None
        assert not await _call(custom.delete_eval_suite, suite["id"], expected_revision=1)
        assert await _call(default.get_eval_suite, suite["id"]) == suite
    finally:
        await _call(custom.close)
        await _call(default.close)
