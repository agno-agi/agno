"""Rename sessions on SQL backends that update the name inside a JSON column."""

import inspect
import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, null
from sqlalchemy.engine import make_url

from agno.db.base import SessionType
from agno.db.mysql import AsyncMySQLDb, MySQLDb
from agno.db.postgres import AsyncPostgresDb, PostgresDb
from agno.db.singlestore import SingleStoreDb
from agno.db.utils import json_serializer
from agno.session import AgentSession


async def _resolve(value):
    return await value if inspect.isawaitable(value) else value


@pytest.mark.asyncio
@pytest.mark.parametrize("adapter", [PostgresDb, AsyncPostgresDb, MySQLDb, AsyncMySQLDb, SingleStoreDb])
@pytest.mark.parametrize("initial", ["unnamed", "sql_null", "named_with_state"])
async def test_rename_session_preserves_data(adapter, initial):
    if adapter in (PostgresDb, AsyncPostgresDb):
        url = os.getenv("POSTGRES_TEST_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai")
        db = adapter(db_url=url)
    elif adapter in (MySQLDb, AsyncMySQLDb):
        url = os.getenv("MYSQL_TEST_URL")
        if not url:
            pytest.skip("Set MYSQL_TEST_URL to run against MySQL")
        driver = "mysql+asyncmy" if adapter is AsyncMySQLDb else "mysql+pymysql"
        db = adapter(db_url=make_url(url).set(drivername=driver).render_as_string(hide_password=False))
    else:
        url = os.getenv("SINGLESTORE_TEST_URL")
        if not url:
            pytest.skip("Set SINGLESTORE_TEST_URL to run against SingleStore")
        db = adapter(db_engine=create_engine(url, json_serializer=json_serializer))

    session_id = str(uuid4())
    data = {"session_name": "Old", "session_state": {"count": 1}} if initial == "named_with_state" else None
    session = AgentSession(
        session_id=session_id, agent_id="a", user_id="owner", session_data=data, created_at=1000, updated_at=1000
    )
    try:
        await _resolve(db.upsert_session(session))
        if initial == "sql_null":
            table = await _resolve(db._get_table("sessions"))
            stmt = table.update().where(table.c.session_id == session_id).values(session_data=null())
            if adapter in (AsyncPostgresDb, AsyncMySQLDb):
                async with db.db_engine.begin() as conn:
                    await conn.execute(stmt)
            else:
                with db.db_engine.begin() as conn:
                    conn.execute(stmt)

        denied = await _resolve(db.rename_session(session_id, SessionType.AGENT, "Invalid", user_id="other"))
        assert denied is None
        renamed = await _resolve(db.rename_session(session_id, SessionType.AGENT, "New", user_id="owner"))
        expected = {**(data or {}), "session_name": "New"}
        assert renamed.session_data == expected
        stored = await _resolve(db.get_session(session_id, SessionType.AGENT))
        assert stored.session_data == expected
    finally:
        await _resolve(db.delete_session(session_id))
        await _resolve(db.db_engine.dispose())
