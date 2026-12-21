"""A queued agent run lands in a shared session only while its caller may run there, and is refused at start otherwise."""

from dataclasses import dataclass, field
from typing import Any, List

import pytest

from agno.agent import Agent
from agno.agents.base import BaseExternalAgent
from agno.db.base import AsyncBaseDb
from agno.db.in_memory import InMemoryDb
from agno.db.schemas.jobs import QueuedJob
from agno.db.sqlite import SqliteDb
from agno.db.sqlite.async_sqlite import AsyncSqliteDb
from agno.job_queue.config import QueueConfig
from agno.job_queue.store import InMemoryQueueStore
from agno.os.job_queue import QueueWorker, aprepare_queued_run
from agno.run.agent import RunContentEvent
from agno.run.base import RunStatus
from agno.session.sharing import SessionAccessError, ashare_session, share_session
from tests.unit.agent.test_session_sharing import RecordingModel, gate


@dataclass
class CountingAgent(BaseExternalAgent):
    calls: List[str] = field(default_factory=list)

    async def _arun_adapter(self, input: Any, **kwargs: Any) -> str:
        self.calls.append(kwargs["run_id"])
        return f"echo {input}"

    async def _arun_adapter_stream(self, input: Any, **kwargs: Any):
        self.calls.append(kwargs["run_id"])
        yield RunContentEvent(run_id=kwargs["run_id"], content=f"echo {input}")


@pytest.fixture(params=["sqlite", "async-sqlite", "memory"])
def db(request, tmp_path):
    if request.param == "memory":
        return InMemoryDb()
    cls = AsyncSqliteDb if request.param == "async-sqlite" else SqliteDb
    return cls(db_file=str(tmp_path / "runs.db"))


@pytest.fixture(params=["native", "external"])
def agent(request, db):
    if request.param == "native":
        return Agent(id="writer", model=RecordingModel([]), db=db)
    return CountingAgent(id="writer", db=db)


def model_calls(agent: Any) -> int:
    return len(agent.model.seen) if isinstance(agent, Agent) else len(agent.calls)


async def stored_run(db: Any, run_id: str) -> Any:
    return await db.get_run(run_id) if isinstance(db, AsyncBaseDb) else db.get_run(run_id)


async def shared_with_bob(agent: Any) -> None:
    await agent.arun("a1", session_id="team", user_id="alice")
    await ashare_session(agent.db, "team", ["bob"], user_id="alice")


def unshare(db: Any) -> Any:
    if isinstance(db, AsyncBaseDb):
        return lambda: ashare_session(db, "team", [], user_id="alice")
    return lambda: share_session(db, "team", [], user_id="alice")


@pytest.mark.asyncio
async def test_an_unshare_between_the_admission_read_and_the_insert_is_refused(agent, monkeypatch):
    await shared_with_bob(agent)
    if callable(getattr(agent.db, "append_agent_run_if_absent", None)):
        # Admission reads and inserts in one locked step: the latest an unshare can land is just before it.
        gate(monkeypatch, agent.db, "append_agent_run_if_absent", unshare(agent.db))
    else:
        gate(monkeypatch, agent.db, "get_session", unshare(agent.db), after=True)
    with pytest.raises(SessionAccessError):
        await aprepare_queued_run(agent, "agent", "bob-run", "team", "bob", "hi")
    assert await stored_run(agent.db, "bob-run") is None


@pytest.mark.asyncio
async def test_a_run_unshared_after_admission_is_refused_when_the_worker_starts_it(agent):
    await shared_with_bob(agent)
    await aprepare_queued_run(agent, "agent", "bob-run", "team", "bob", "hi")
    await ashare_session(agent.db, "team", [], user_id="alice")
    calls = model_calls(agent)
    store = InMemoryQueueStore()
    job = QueuedJob(
        id="bob-run", component_type="agent", component_id="writer", session_id="team", user_id="bob"
    ).to_dict()
    await store.enqueue_job({**job, "payload": {"input": "hi"}})
    worker = QueueWorker(
        store=store, resolve_component=lambda *a: agent, config=QueueConfig(durable=True), worker_id="w1"
    )
    await worker._execute_claimed(await store.claim_job("w1"))

    run = await stored_run(agent.db, "bob-run")
    assert (run.status, run.content, run.user_id) == (
        RunStatus.error,
        "Access to this session was removed before the run started",
        "bob",
    )
    assert run.error_cause is None
    ticket = await store.get_job("bob-run")
    assert ticket["status"] == "failed" and ticket["error"].startswith("permanent:")
    assert model_calls(agent) == calls


@pytest.mark.asyncio
async def test_a_live_viewer_sees_the_stream_of_a_refused_run_end(agent, monkeypatch):
    import agno.os.event_streams as event_streams

    stream = event_streams.InMemoryEventStream()
    monkeypatch.setattr(event_streams, "_event_stream", stream)
    await shared_with_bob(agent)
    await aprepare_queued_run(agent, "agent", "bob-run", "team", "bob", "hi")
    # The streaming seam registers the run before the worker claims it, and a viewer tails it from there.
    await stream.register_run("bob-run", RunStatus.pending)
    await ashare_session(agent.db, "team", [], user_id="alice")
    store = InMemoryQueueStore()
    job = QueuedJob(
        id="bob-run", component_type="agent", component_id="writer", session_id="team", user_id="bob"
    ).to_dict()
    await store.enqueue_job({**job, "payload": {"input": "hi", "stream": True}})
    worker = QueueWorker(
        store=store, resolve_component=lambda *a: agent, config=QueueConfig(durable=True), worker_id="w1"
    )
    await worker._execute_claimed(await store.claim_job("w1"))

    assert await stream.get_run_status("bob-run") == RunStatus.error
    assert (await stored_run(agent.db, "bob-run")).status == RunStatus.error


@pytest.mark.asyncio
async def test_a_non_member_enqueue_is_refused_and_appends_nothing(agent):
    await shared_with_bob(agent)
    with pytest.raises(SessionAccessError):
        await aprepare_queued_run(agent, "agent", "carol-run", "team", "carol", "hi")
    assert await stored_run(agent.db, "carol-run") is None
    await aprepare_queued_run(agent, "agent", "bob-run", "team", "bob", "hi")
    assert (await stored_run(agent.db, "bob-run")).status == RunStatus.pending
