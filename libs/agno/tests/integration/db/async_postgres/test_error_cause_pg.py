"""The error cause rides the fenced run-status patch on Postgres.

``update_run_in_session`` applies ``fields`` onto the stored run JSON, so the cause needs no adapter
knowledge; this pins that the key lands, loads back as the enum, and is cleared by the patch a
requeued run starts with.
"""

import os
import socket
import time
import uuid

import pytest
from sqlalchemy import create_engine, text

from agno.db.postgres import AsyncPostgresDb
from agno.run.agent import RunOutput
from agno.run.base import RunErrorCause, RunStatus
from agno.run.status_persist import RunPersistOutcome
from agno.session import AgentSession

PG_URL = os.getenv("AGNO_TEST_PG_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai")


def _reachable(url: str) -> bool:
    host_port = url.rsplit("@", 1)[-1].split("/", 1)[0]
    host, _, port = host_port.partition(":")
    try:
        with socket.create_connection((host, int(port or 5432)), timeout=2):
            return True
    except OSError:
        return False


pytestmark = pytest.mark.skipif(not _reachable(PG_URL), reason=f"Postgres not reachable at {PG_URL}")


@pytest.fixture
def db():
    schema = "error_cause_" + uuid.uuid4().hex[:10]
    engine = create_engine(PG_URL)
    with engine.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    database = AsyncPostgresDb(db_url=PG_URL, db_schema=schema)
    try:
        yield database
    finally:
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


async def _seed_running_run(db: AsyncPostgresDb, run_id: str, session_id: str = "s1") -> None:
    now = int(time.time())
    session = await db.upsert_session(
        AgentSession(session_id=session_id, agent_id="a1", created_at=now, updated_at=now)
    )
    assert session is not None, "the session row must exist before a run can reference it"
    await db.upsert_run(
        RunOutput(run_id=run_id, session_id=session_id, agent_id="a1", status=RunStatus.running, queue_attempt=1),
        session_id=session_id,
    )


@pytest.mark.asyncio
async def test_cause_lands_through_the_fenced_patch_and_loads_as_the_enum(db):
    await _seed_running_run(db, "r-lost")
    outcome = await db.update_run_in_session(
        "s1",
        "r-lost",
        fields={"status": "ERROR", "error_cause": RunErrorCause.worker_lost.value},
        expected_attempt=1,
        content_if_absent="plain reply",
    )
    assert outcome == RunPersistOutcome.UPDATED
    run = await db.get_run("r-lost")
    assert isinstance(run, RunOutput)
    assert (run.status, run.error_cause, run.content) == (RunStatus.error, RunErrorCause.worker_lost, "plain reply")


@pytest.mark.asyncio
async def test_run_that_failed_by_itself_loads_with_no_cause(db):
    await _seed_running_run(db, "r-plain")
    await db.update_run_in_session("s1", "r-plain", fields={"status": "ERROR"})
    run = await db.get_run("r-plain")
    assert isinstance(run, RunOutput) and run.status == RunStatus.error
    assert run.error_cause is None and "error_cause" not in run.to_dict()


@pytest.mark.asyncio
async def test_the_patch_a_requeued_run_starts_with_clears_the_cause(db):
    await _seed_running_run(db, "r-again")
    await db.update_run_in_session(
        "s1", "r-again", fields={"status": "ERROR", "error_cause": RunErrorCause.worker_lost.value}
    )
    outcome = await db.update_run_in_session(
        "s1", "r-again", fields={"status": "RUNNING", "error_cause": None}, expected_attempt=2
    )
    assert outcome == RunPersistOutcome.UPDATED
    run = await db.get_run("r-again")
    assert isinstance(run, RunOutput) and run.status == RunStatus.running
    assert run.error_cause is None
