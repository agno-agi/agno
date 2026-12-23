"""An edit's run-row write on Postgres.

The edited input lands on the PENDING run row through the fenced run patch, so
a row a worker has claimed, or one that was cancelled, keeps what it holds even
when the edit read it a moment earlier.
"""

import os
import socket
import uuid

import pytest
from sqlalchemy import create_engine, text

from agno.agent import Agent
from agno.db.postgres import AsyncPostgresDb
from agno.job_queue.config import QueueConfig
from agno.job_queue.store import InMemoryQueueStore
from agno.os.job_queue import QueueWorker, aaccept_queued_run
from agno.run.base import RunStatus
from agno.run.status_persist import RunPersistOutcome, apersist_run_status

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
def queued():
    """An agent on Postgres with one run accepted on the queue and never claimed."""
    schema = "queue_edit_" + uuid.uuid4().hex[:10]
    engine = create_engine(PG_URL)
    with engine.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    agent = Agent(id="a1", name="A1", db=AsyncPostgresDb(db_url=PG_URL, db_schema=schema))
    worker = QueueWorker(
        store=InMemoryQueueStore(),
        resolve_component=lambda component_type, component_id, scope=None: agent,
        config=QueueConfig(durable=True),
    )
    try:
        yield agent, worker
    finally:
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


async def _accept(agent: Agent, worker: QueueWorker, run_id: str = "r1") -> None:
    result = await aaccept_queued_run(
        worker, agent, "agent", "a1", run_id, "s1", None, {"input": "first draft", "kwargs": {}}
    )
    assert result["accepted"] is True


async def _row(agent: Agent, run_id: str = "r1"):
    run = await agent.aget_run_output(run_id, "s1")
    assert run is not None
    return run


@pytest.mark.asyncio
async def test_an_edit_lands_on_the_pending_run_row(queued):
    agent, worker = queued
    await _accept(agent, worker)

    edited = await worker.aedit_queued("r1", "final wording")

    assert edited is not None and edited["payload"]["input"] == "final wording"
    run = await _row(agent)
    assert run.input.input_content == "final wording"
    assert run.status == RunStatus.pending
    assert run.queue_attempt == 0, "the edit must leave the row unclaimed"


@pytest.mark.asyncio
async def test_an_edit_does_not_write_a_row_a_claim_has_stamped(queued, monkeypatch):
    agent, worker = queued
    await _accept(agent, worker)
    stale = await _row(agent)
    # The worker's claim stamps its attempt on the row before it executes.
    stamped = await apersist_run_status(agent, "agent", "s1", "r1", fields={"queue_attempt": 1}, expected_attempt=1)
    assert stamped == RunPersistOutcome.UPDATED

    async def read_before_the_claim(run_id, session_id=None, user_id=None):
        return stale

    monkeypatch.setattr(agent, "aget_run_output", read_before_the_claim)
    await QueueWorker._ashow_edited_input(agent, await worker.store.get_job("r1"), "final wording")
    monkeypatch.undo()

    run = await _row(agent)
    assert run.input.input_content == "first draft"
    assert run.queue_attempt == 1


@pytest.mark.asyncio
async def test_an_edit_does_not_reopen_a_cancelled_row(queued, monkeypatch):
    agent, worker = queued
    await _accept(agent, worker)
    stale = await _row(agent)
    cancelled = await apersist_run_status(agent, "agent", "s1", "r1", fields={"status": "CANCELLED"})
    assert cancelled == RunPersistOutcome.UPDATED

    async def read_before_the_cancel(run_id, session_id=None, user_id=None):
        return stale

    monkeypatch.setattr(agent, "aget_run_output", read_before_the_cancel)
    await QueueWorker._ashow_edited_input(agent, await worker.store.get_job("r1"), "final wording")
    monkeypatch.undo()

    run = await _row(agent)
    assert run.status == RunStatus.cancelled
    assert run.input.input_content == "first draft"
