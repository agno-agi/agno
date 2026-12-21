"""Shared agent sessions on real async Postgres: member-list changes, saves and admissions do not undo each other."""

import asyncio
import time
import uuid
from typing import Optional

import pytest

from agno.db.base import SessionType
from agno.db.postgres import AsyncPostgresDb
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.session import AgentSession
from agno.session.sharing import SHARING_KEY, SessionAccessError, ashare_session, session_members

DB_URL = "postgresql+psycopg://ai:ai@localhost:5532/ai"


def _pg_available() -> bool:
    import socket

    try:
        with socket.create_connection(("localhost", 5532), timeout=2):
            return True
    except OSError:
        return False


pytestmark = pytest.mark.skipif(not _pg_available(), reason="Postgres not available on localhost:5532")


def session(session_id: str, user_id: Optional[str] = "alice") -> AgentSession:
    return AgentSession(session_id=session_id, user_id=user_id, agent_id="a1", created_at=int(time.time()))


@pytest.fixture()
def db():
    # Unique tables: the runs table's FK binds to the session table it was created with
    suffix = uuid.uuid4().hex[:8]
    database = AsyncPostgresDb(
        db_url=DB_URL, session_table=f"test_ashare_{suffix}", runs_table=f"test_ashare_runs_{suffix}"
    )
    yield database
    import sqlalchemy

    engine = sqlalchemy.create_engine(DB_URL)
    with engine.begin() as conn:
        conn.execute(sqlalchemy.text(f'DROP TABLE IF EXISTS {database.db_schema}."{database.runs_table_name}"'))
        conn.execute(sqlalchemy.text(f'DROP TABLE IF EXISTS {database.db_schema}."{database.session_table_name}"'))
    engine.dispose()


async def members(db: AsyncPostgresDb) -> list:
    return session_members(await db.get_session(session_id="team", session_type=SessionType.AGENT))


def pending(run_id: str, user_id: Optional[str]) -> dict:
    return RunOutput(run_id=run_id, session_id="team", user_id=user_id, status=RunStatus.pending).to_dict()


@pytest.mark.asyncio
async def test_saving_an_old_copy_keeps_the_stored_members(db):
    await db.upsert_session(session("team"))
    stale = await db.get_session(session_id="team", session_type=SessionType.AGENT)
    await ashare_session(db, "team", ["bob"], user_id="alice")
    await db.upsert_session(stale)
    assert await members(db) == ["bob"]

    stale.metadata = {"tag": "x", SHARING_KEY: {"members": ["mallory"]}}
    await ashare_session(db, "team", [], user_id="alice")
    await db.upsert_session(stale)
    stored = await db.get_session(session_id="team", session_type=SessionType.AGENT)
    assert stored.metadata == {"tag": "x", SHARING_KEY: {"members": []}}


@pytest.mark.asyncio
async def test_concurrent_joins_all_stay(db):
    await db.upsert_session(session("team"))
    names = [f"user-{i}" for i in range(8)]
    await asyncio.gather(*(db.add_session_member("team", name) for name in names))
    assert sorted(await members(db)) == sorted(names)


@pytest.mark.asyncio
async def test_admission_checks_access_in_its_transaction(db):
    await db.upsert_session(session("team"))
    await ashare_session(db, "team", ["bob"], user_id="alice")
    assert await db.append_agent_run_if_absent("team", pending("r1", "bob"), "bob") is True
    assert await db.append_agent_run_if_absent("team", pending("r1", "bob"), "bob") is False
    await ashare_session(db, "team", [], user_id="alice")
    with pytest.raises(SessionAccessError):
        await db.append_agent_run_if_absent("team", pending("r1", "bob"), "bob")
    with pytest.raises(SessionAccessError):
        await db.append_agent_run_if_absent("team", pending("r2", "carol"), "carol")
    assert await db.get_run("r2") is None
