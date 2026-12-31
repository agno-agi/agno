"""Sending a run that waits in the queue to the running run of its session, as a steer.

A real Agent or Team sits behind a real AgentOS app and a real queue worker. Runs are accepted
onto the queue the way the run route accepts them, claimed, and executed by the worker.
"""

import asyncio
from typing import Any, Dict, List, Optional

import httpx
import pytest

from agno.agent.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.job_queue.config import QueueConfig
from agno.job_queue.store import InMemoryQueueStore
from agno.os import AgentOS
from agno.os import steering as os_steering
from agno.os.job_queue import QueueWorker, aaccept_queued_run
from agno.run import RunStatus
from agno.run import steer as steer_module
from agno.run.base import CancellationStage
from agno.run.steering_management import InMemoryRunSteeringManager
from agno.team.team import Team
from agno.tools import tool
from tests.unit.os.test_queue_resume_from_checkpoint import _TranscriptModel

SESSION_ID = "s1"
RUNNING = "run-a"
QUEUED = "run-b"
MESSAGE = "also check the logs"


@pytest.fixture(autouse=True)
def manager(monkeypatch) -> InMemoryRunSteeringManager:
    fresh = InMemoryRunSteeringManager()
    monkeypatch.setattr(steer_module, "_steering_manager", fresh)
    return fresh


class _Queue:
    """One component behind an AgentOS app, with the queue store and the worker of that app."""

    def __init__(self, component_type: str = "agent", plan: Optional[List[List[tuple]]] = None):
        self.component_type = component_type
        self.tool_calls: List[str] = []
        # Awaited once, inside the first call of the tool.
        self.during: Any = None
        self.model = _TranscriptModel([[("work", {})]] if plan is None else plan)

        @tool
        async def work() -> str:
            """The tool batch a run is in."""
            self.tool_calls.append("work")
            hook, self.during = self.during, None
            if hook is not None:
                await hook()
            return "work done"

        if component_type == "team":
            member = Agent(id="member", name="Member", model=_TranscriptModel([]), telemetry=False)
            self.component: Any = Team(
                id="component-1", model=self.model, members=[member], tools=[work], db=InMemoryDb(), telemetry=False
            )
            agent_os = AgentOS(teams=[self.component], telemetry=False)
        else:
            self.component = Agent(id="component-1", model=self.model, tools=[work], db=InMemoryDb(), telemetry=False)
            agent_os = AgentOS(agents=[self.component], telemetry=False)
        self.store = InMemoryQueueStore()
        self.worker = QueueWorker(
            store=self.store,
            resolve_component=lambda ctype, cid: self.component if cid == "component-1" else None,
            config=QueueConfig(durable=True, poll_interval=0.02, timeout_seconds=None, retry_delay_seconds=0),
            worker_id="w",
        )
        app = agent_os.get_app()
        app.state.queue_worker = self.worker
        self.app = app
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def accept(
        self,
        run_id: str,
        input: Any = "go",
        session_id: str = SESSION_ID,
        user_id: Optional[str] = None,
        component_type: Optional[str] = None,
        **payload: Any,
    ) -> None:
        result = await aaccept_queued_run(
            self.worker,
            self.component,
            component_type or self.component_type,
            "component-1",
            run_id=run_id,
            session_id=session_id,
            user_id=user_id,
            payload={"input": input, "kwargs": {}, **payload},
        )
        assert result["accepted"]

    async def claim(self) -> Optional[Dict[str, Any]]:
        return await self.store.claim_job("w")

    async def run_next(self) -> Optional[str]:
        """Claim the next ticket and let the worker handle it. Returns its run id."""
        claimed = await self.claim()
        if claimed is None:
            return None
        await self.worker._execute_claimed(claimed)
        return claimed["id"]

    async def steer(self, run_id: str = RUNNING, session_id: Optional[str] = None, **data: Any) -> httpx.Response:
        route = "teams" if self.component_type == "team" else "agents"
        params = {"session_id": session_id} if session_id else {}
        return await self.client.post(f"/{route}/component-1/runs/{run_id}/steer", data=data, params=params)

    async def edit(self, run_id: str, message: str) -> httpx.Response:
        route = "teams" if self.component_type == "team" else "agents"
        data = {"message": message, "session_id": SESSION_ID}
        return await self.client.post(f"/{route}/component-1/runs/{run_id}/edit", data=data)

    async def ticket(self, run_id: str) -> Dict[str, Any]:
        ticket = await self.store.get_job(run_id)
        assert ticket is not None
        return ticket

    async def run(self, run_id: str) -> Any:
        return await self.component.aget_run_output(run_id, SESSION_ID)

    def steer_from_the_tool(self, **data: Any) -> List[httpx.Response]:
        """Send the steer while the running run is inside its tool batch. Returns where the response lands."""
        responses: List[httpx.Response] = []

        async def _send() -> None:
            responses.append(await self.steer(**data))

        self.during = _send
        return responses


def _steer_messages(run: Any, steer_id: str = QUEUED) -> List[Any]:
    return [m for m in run.messages or [] if m.id == steer_id]


# -- Delivered: the queued run does not execute ----------------------------------


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_a_queued_run_the_running_run_took_in_does_not_execute(component_type: str, manager):
    queue = _Queue(component_type)
    await queue.accept(RUNNING)
    await queue.accept(QUEUED, MESSAGE)
    responses = queue.steer_from_the_tool(queued_run_id=QUEUED)

    assert await queue.run_next() == RUNNING

    # The steer is the queued run's input, under the queued run's id.
    assert [r.status_code for r in responses] == [202]
    assert responses[0].json() == {"run_id": RUNNING, "steer_id": QUEUED}
    running = await queue.run(RUNNING)
    assert running.status == RunStatus.completed
    assert [(m.role, m.content) for m in _steer_messages(running)] == [("user", MESSAGE)]
    # The queued run waited behind it, with the record of where its input went.
    waiting = await queue.ticket(QUEUED)
    assert (waiting["status"], waiting["attempt"]) == ("queued", 0)
    assert waiting["payload"]["steered_into"] == {"run_id": RUNNING, "interrupt": False}

    model_calls = queue.model.calls
    assert await queue.run_next() == QUEUED

    # Its turn came: it is settled without a model call or a tool call.
    assert queue.model.calls == model_calls
    assert queue.tool_calls == ["work"]
    assert (await queue.ticket(QUEUED))["status"] == "cancelled"
    skipped = await queue.run(QUEUED)
    assert skipped.status == RunStatus.cancelled
    assert skipped.cancellation_stage == CancellationStage.pending
    assert skipped.content == f"Delivered to run {RUNNING} as a steer"
    assert manager.get_pending_steers(RUNNING) == []
    assert await queue.run_next() is None


@pytest.mark.asyncio
async def test_an_interrupting_steer_of_a_queued_run_stops_the_running_run(manager):
    queue = _Queue()
    await queue.accept(RUNNING)
    await queue.accept(QUEUED, MESSAGE)
    in_the_tool = asyncio.Event()

    async def _never_finishes() -> None:
        in_the_tool.set()
        await asyncio.Event().wait()

    queue.during = _never_finishes
    running = asyncio.create_task(queue.run_next())
    await asyncio.wait_for(in_the_tool.wait(), timeout=5)

    response = await queue.steer(queued_run_id=QUEUED, interrupt="true")
    await asyncio.wait_for(running, timeout=5)

    assert response.status_code == 202
    run = await queue.run(RUNNING)
    assert run.status == RunStatus.completed
    assert len(_steer_messages(run)) == 1
    assert "interrupted" in next(m.content for m in run.messages if m.role == "tool")
    assert await queue.run_next() == QUEUED
    assert (await queue.run(QUEUED)).status == RunStatus.cancelled


@pytest.mark.asyncio
async def test_the_runs_queued_before_a_steered_one_still_execute_in_order(manager):
    queue = _Queue()
    await queue.accept(RUNNING)
    await queue.accept("run-b1", "first in line")
    await queue.accept(QUEUED, MESSAGE)
    responses = queue.steer_from_the_tool(queued_run_id=QUEUED)

    assert await queue.run_next() == RUNNING
    assert [r.status_code for r in responses] == [202]
    assert await queue.run_next() == "run-b1"
    assert await queue.run_next() == QUEUED

    assert (await queue.run("run-b1")).status == RunStatus.completed
    assert (await queue.run(QUEUED)).status == RunStatus.cancelled
    assert queue.tool_calls == ["work", "work"]


# -- Not delivered: the queued run executes as its own run -----------------------


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_a_queued_run_the_running_run_did_not_take_in_executes(component_type: str, manager):
    # The steer arrives once the model has stopped (here from a post-hook): the running run has
    # looked for steers for the last time, and ends without it.
    queue = _Queue(component_type, plan=[])
    responses: List[httpx.Response] = []

    async def _steer_too_late() -> None:
        responses.append(await queue.steer(queued_run_id=QUEUED))

    queue.component.post_hooks = [_steer_too_late]
    await queue.accept(RUNNING)
    await queue.accept(QUEUED, MESSAGE)
    claimed = await queue.claim()
    assert claimed is not None

    await queue.worker._execute_claimed(claimed)

    assert [r.status_code for r in responses] == [202]
    assert _steer_messages(await queue.run(RUNNING)) == []

    assert await queue.run_next() == QUEUED

    assert (await queue.ticket(QUEUED))["status"] == "completed"
    run = await queue.run(QUEUED)
    assert run.status == RunStatus.completed
    assert [m.content for m in run.messages if m.role == "user"] == [MESSAGE]
    # The steer is withdrawn: a later continue of the first run cannot take in what ran here.
    assert manager.get_pending_steers(RUNNING) == []


@pytest.mark.asyncio
async def test_a_queued_run_is_handed_back_while_the_run_it_was_sent_to_cannot_be_read(manager, monkeypatch):
    queue = _Queue()
    await queue.accept(RUNNING)
    await queue.accept(QUEUED, MESSAGE)
    queue.steer_from_the_tool(queued_run_id=QUEUED)
    await queue.run_next()
    known = steer_module.aholds_steer

    async def _unreadable(*args: Any, **kwargs: Any) -> bool:
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(steer_module, "aholds_steer", _unreadable)
    assert await queue.run_next() == QUEUED

    # Neither executed nor settled: the claim did not count, and the run still reads as waiting.
    waiting = await queue.ticket(QUEUED)
    assert (waiting["status"], waiting["attempt"]) == ("queued", 0)
    assert (await queue.run(QUEUED)).status == RunStatus.pending
    assert queue.tool_calls == ["work"]

    monkeypatch.setattr(steer_module, "aholds_steer", known)
    queue.store._jobs[QUEUED]["available_at"] = 0
    assert await queue.run_next() == QUEUED
    assert (await queue.ticket(QUEUED))["status"] == "cancelled"
    assert queue.tool_calls == ["work"]


class _SteeredAsItAnswers(_TranscriptModel):
    """Answers without a tool. The steer arrives during its first call, and its second call fails."""

    def __init__(self, steer: Any):
        super().__init__([], fail_on_call=2)
        self._steer = steer

    async def ainvoke(self, *args: Any, **kwargs: Any) -> Any:
        if self.calls == 0:
            await self._steer()
        return self._next(args, kwargs)


@pytest.mark.parametrize("checkpoint", [None, "tool-batch"])
@pytest.mark.asyncio
async def test_a_queued_run_a_failed_run_stores_without_a_tool_result_does_not_execute(
    manager, checkpoint: Optional[str]
):
    # The run answers, takes the steer in after its answer, and fails on the model call that
    # would answer it. A person who continues the failed run continues from its whole transcript,
    # the steer included: the queued run must not run the same message as well.
    from agno.db.schemas.jobs import QueuedJob

    queue = _Queue(plan=[])
    responses: List[httpx.Response] = []

    async def _send() -> None:
        responses.append(await queue.steer(queued_run_id=QUEUED))

    queue.component.model = _SteeredAsItAnswers(_send)
    queue.component.checkpoint = checkpoint
    # One attempt: the failure is final, and what is left is a person continuing the run.
    await queue.store.enqueue_job(
        QueuedJob(
            id=RUNNING,
            component_type="agent",
            component_id="component-1",
            session_id=SESSION_ID,
            payload={"input": "go", "kwargs": {}, "serialize_session": True},
            max_attempts=1,
        ).to_dict()
    )
    await queue.accept(QUEUED, MESSAGE)

    assert await queue.run_next() == RUNNING

    assert [r.status_code for r in responses] == [202]
    assert (await queue.ticket(RUNNING))["status"] == "failed"
    failed = await queue.run(RUNNING)
    assert failed.status == RunStatus.error
    assert [m.role for m in failed.messages] == ["user", "assistant", "user"]
    assert len(_steer_messages(failed)) == 1

    assert await queue.run_next() == QUEUED

    assert (await queue.ticket(QUEUED))["status"] == "cancelled"
    assert (await queue.run(QUEUED)).status == RunStatus.cancelled
    # A checkpointed run acknowledges a steer once a retry would resume with it, which this one
    # would not. The steer is not taken from it: started over from its input, which drops what it
    # stored, the run takes the message in again.
    assert [s.id for s in manager.get_pending_steers(RUNNING)] == ([QUEUED] if checkpoint else [])

    # Continued, the failed run answers the steer, which it holds once.
    queue.component.model = _TranscriptModel([])
    continued = await queue.component.acontinue_run(run_id=RUNNING, session_id=SESSION_ID)
    assert continued.status == RunStatus.completed
    assert len(_steer_messages(continued)) == 1
    assert manager.get_pending_steers(RUNNING) == []


class _AnswersNothing:
    """A database that answers a read it could not make with nothing, as AsyncPostgresDb does."""

    async def get_run(self, run_id: str, deserialize: bool = True) -> None:
        return None

    async def get_session(self, session_id: str, deserialize: bool = True) -> None:
        return None

    async def get_runs(self, session_id: Optional[str] = None, deserialize: bool = True) -> Any:
        return [] if deserialize else ([], 0)


@pytest.mark.asyncio
async def test_a_queued_run_is_handed_back_while_the_database_answers_nothing(manager, monkeypatch):
    # The run took the steer in. A database that does not raise on a failed read answers that it
    # stores no such run: that is not an answer, and the queued run must not run the message again.
    queue = _Queue()
    await queue.accept(RUNNING)
    await queue.accept(QUEUED, MESSAGE)
    queue.steer_from_the_tool(queued_run_id=QUEUED)
    await queue.run_next()
    assert len(_steer_messages(await queue.run(RUNNING))) == 1
    known = steer_module.aholds_steer

    async def _through_an_outage(db: Any, *args: Any, **kwargs: Any) -> bool:
        return await known(_AnswersNothing(), *args, **kwargs)

    monkeypatch.setattr(steer_module, "aholds_steer", _through_an_outage)
    assert await queue.run_next() == QUEUED

    waiting = await queue.ticket(QUEUED)
    assert (waiting["status"], waiting["attempt"]) == ("queued", 0)
    assert (await queue.run(QUEUED)).status == RunStatus.pending
    assert queue.tool_calls == ["work"]

    monkeypatch.setattr(steer_module, "aholds_steer", known)
    queue.store._jobs[QUEUED]["available_at"] = 0
    assert await queue.run_next() == QUEUED
    assert (await queue.ticket(QUEUED))["status"] == "cancelled"
    assert queue.tool_calls == ["work"]


@pytest.mark.asyncio
async def test_a_queued_run_whose_target_is_no_longer_stored_executes(manager, monkeypatch):
    # The database reads, and shows the queued run without the run it was sent to (its session
    # was deleted, say). Nothing holds the message: the queued run executes, and is not handed back for ever.
    queue = _Queue(plan=[])
    await _held(queue)
    assert (await queue.steer(queued_run_id=QUEUED)).status_code == 202
    await _fails_and_the_queue_moves_on_to(queue, executes=False)
    known_run, known_session = queue.component.db.get_run, queue.component.db.get_session

    def _without_the_target(run_id: str, *args: Any, **kwargs: Any) -> Any:
        return None if run_id == RUNNING else known_run(run_id, *args, **kwargs)

    def _session_without_the_target(*args: Any, **kwargs: Any) -> Any:
        session = known_session(*args, **kwargs)
        if isinstance(session, dict) and session.get("runs"):
            session = {**session, "runs": [r for r in session["runs"] if r.get("run_id") != RUNNING]}
        return session

    listed = queue.component.db.get_runs

    def _listed_without_the_target(*args: Any, **kwargs: Any) -> Any:
        rows, total = listed(*args, **{**kwargs, "deserialize": False})
        return [r for r in rows if r.get("run_id") != RUNNING], total

    monkeypatch.setattr(queue.component.db, "get_run", _without_the_target)
    monkeypatch.setattr(queue.component.db, "get_session", _session_without_the_target)
    monkeypatch.setattr(queue.component.db, "get_runs", _listed_without_the_target)

    assert await queue.run_next() == QUEUED

    assert (await queue.ticket(QUEUED))["status"] == "completed"
    assert manager.get_pending_steers(RUNNING) == []


@pytest.mark.asyncio
async def test_a_queued_run_is_handed_back_while_its_steer_cannot_be_withdrawn(monkeypatch):
    # The run the steer waits for failed without taking it in, and Redis fails as the worker
    # withdraws it. Executing the queued run now would leave the steer for a continue of the
    # failed run to take in once Redis is back: the message would be answered twice.
    redis = _redis_manager(monkeypatch)
    queue = _Queue(plan=[])
    await _held(queue)
    assert (await queue.steer(queued_run_id=QUEUED)).status_code == 202
    await _fails_and_the_queue_moves_on_to(queue, executes=False)

    with monkeypatch.context() as outage:
        outage.setattr(redis, "_ensure_async_client", _unreachable)
        assert await queue.run_next() == QUEUED

    waiting = await queue.ticket(QUEUED)
    assert (waiting["status"], waiting["attempt"]) == ("queued", 0)
    assert (await queue.run(QUEUED)).status == RunStatus.pending
    assert [s.id for s in await redis.aget_pending_steers(RUNNING)] == [QUEUED]

    queue.store._jobs[QUEUED]["available_at"] = 0
    assert await queue.run_next() == QUEUED
    assert (await queue.ticket(QUEUED))["status"] == "completed"
    assert await redis.aget_pending_steers(RUNNING) == []


# -- What the endpoint accepts ---------------------------------------------------


async def _held(queue: _Queue, **queued: Any) -> None:
    """The first run is claimed and waits to execute; a second run is queued behind it."""
    await queue.accept(RUNNING)
    await queue.accept(QUEUED, **{"input": MESSAGE, **queued})
    assert (await queue.claim())["id"] == RUNNING  # type: ignore[index]


async def _fails_and_the_queue_moves_on_to(queue: _Queue, executes: bool = True) -> None:
    """The running run fails. With ``executes`` the worker claims the run that waited behind it and handles it."""
    running = await queue.ticket(RUNNING)
    assert await queue.store.complete_job(RUNNING, "w", running["attempt"], "failed", "boom")
    if executes:
        assert await queue.run_next() == QUEUED


@pytest.mark.asyncio
async def test_the_same_queued_run_can_be_sent_again_to_interrupt(manager):
    queue = _Queue()
    await _held(queue)

    assert (await queue.steer(queued_run_id=QUEUED)).status_code == 202
    assert (await queue.steer(queued_run_id=QUEUED, interrupt="true")).status_code == 202

    assert [(s.id, s.content, s.interrupt) for s in manager.get_pending_steers(RUNNING)] == [(QUEUED, MESSAGE, True)]
    assert (await queue.ticket(QUEUED))["payload"]["steered_into"] == {"run_id": RUNNING, "interrupt": True}


@pytest.mark.asyncio
async def test_cancelling_a_queued_run_withdraws_its_steer(manager):
    queue = _Queue(plan=[])
    await _held(queue)
    assert (await queue.steer(queued_run_id=QUEUED)).status_code == 202
    assert [s.id for s in manager.get_pending_steers(RUNNING)] == [QUEUED]

    response = await queue.client.post(f"/agents/component-1/runs/{QUEUED}/cancel")

    # The message is gone from the queue and from the run it was sent to.
    assert response.status_code == 200
    assert manager.get_pending_steers(RUNNING) == []
    assert (await queue.ticket(QUEUED))["status"] == "cancelled"
    assert (await queue.run(QUEUED)).status == RunStatus.cancelled
    assert await queue.run_next() is None


@pytest.mark.asyncio
async def test_a_queued_run_cancelled_while_it_is_sent_is_not_held_as_a_steer(manager, monkeypatch):
    # The cancel lands between the record on the ticket and the steer: it found no steer to
    # withdraw, and the message of a cancelled run was then held for the running one.
    queue = _Queue()
    await _held(queue)
    record = queue.store.steer_job
    cancelled: List[bool] = []

    async def _cancelled_once_recorded(job_id: str, steered_into: Dict[str, Any]) -> bool:
        recorded = await record(job_id, steered_into)
        cancelled.append(await queue.worker.acancel_queued(job_id))
        return recorded

    monkeypatch.setattr(queue.store, "steer_job", _cancelled_once_recorded)

    held: List[str] = []
    hold = manager.add_steer
    monkeypatch.setattr(manager, "add_steer", lambda run_id, steer: held.append(steer.id) or hold(run_id, steer))

    response = await queue.steer(queued_run_id=QUEUED, interrupt="true")

    assert cancelled == [True]
    assert response.status_code == 409
    assert "cancelled" in response.json()["detail"]
    # Never held, so the running run is not stopped for a message that was cancelled.
    assert held == []
    assert manager.get_pending_steers(RUNNING) == []
    assert (await queue.ticket(QUEUED))["status"] == "cancelled"


@pytest.mark.asyncio
async def test_a_queued_run_cancelled_as_its_steer_is_held_has_the_steer_taken_back(manager, monkeypatch):
    # The cancel lands after the last look at the ticket and before the steer is held.
    queue = _Queue()
    await _held(queue)
    hold = manager.aadd_steer
    cancelled: List[bool] = []

    async def _cancelled_first(run_id: str, steer: Any) -> None:
        cancelled.append(await queue.worker.acancel_queued(steer.id))
        await hold(run_id, steer)

    monkeypatch.setattr(manager, "aadd_steer", _cancelled_first)

    response = await queue.steer(queued_run_id=QUEUED)

    assert cancelled == [True]
    assert response.status_code == 409
    assert manager.get_pending_steers(RUNNING) == []


def _redis_manager(monkeypatch) -> Any:
    fakeredis = pytest.importorskip("fakeredis")
    from agno.run.steering_management import RedisRunSteeringManager

    server = fakeredis.FakeServer()
    redis = RedisRunSteeringManager(
        redis_client=fakeredis.FakeRedis(server=server), async_redis_client=fakeredis.FakeAsyncRedis(server=server)
    )
    monkeypatch.setattr(steer_module, "_steering_manager", redis)
    return redis


def _unreachable() -> Any:
    raise ConnectionError("redis unavailable")


@pytest.mark.asyncio
async def test_a_queued_run_is_not_cancelled_while_its_steer_cannot_be_withdrawn(monkeypatch):
    # Redis fails as the cancel withdraws the steer. A cancel that answered 200 here would leave
    # the cancelled message for the running run to take in once Redis is back.
    redis = _redis_manager(monkeypatch)
    queue = _Queue()
    await _held(queue)
    assert (await queue.steer(queued_run_id=QUEUED, interrupt="true")).status_code == 202

    with monkeypatch.context() as outage:
        outage.setattr(redis, "_ensure_async_client", _unreachable)
        response = await queue.client.post(f"/agents/component-1/runs/{QUEUED}/cancel")

    assert response.status_code == 503
    assert "could not be withdrawn" in response.json()["detail"]
    # Nothing was written: the run still waits, sent as a steer, and the cancel can be sent again.
    assert (await queue.ticket(QUEUED))["status"] == "queued"
    assert (await queue.run(QUEUED)).status == RunStatus.pending
    assert [s.id for s in await redis.aget_pending_steers(RUNNING)] == [QUEUED]

    assert (await queue.client.post(f"/agents/component-1/runs/{QUEUED}/cancel")).status_code == 200
    assert (await queue.ticket(QUEUED))["status"] == "cancelled"
    assert await redis.aget_pending_steers(RUNNING) == []


@pytest.mark.asyncio
async def test_a_cancel_that_could_not_withdraw_a_steer_sent_meanwhile_is_sent_again(monkeypatch):
    # The run is sent as a steer after the cancel read its ticket, and Redis fails as the cancel
    # looks for that steer once the ticket is marked. The cancel landed; it says the steer is
    # still held, and sending it again takes the steer back.
    redis = _redis_manager(monkeypatch)
    queue = _Queue()
    await _held(queue)
    tombstone = queue.store.cancel_job

    async def _sent_before_the_tombstone(job_id: str) -> bool:
        assert (await queue.steer(queued_run_id=QUEUED)).status_code == 202
        marked = await tombstone(job_id)
        monkeypatch.setattr(redis, "_ensure_async_client", _unreachable)
        return marked

    monkeypatch.setattr(queue.store, "cancel_job", _sent_before_the_tombstone)

    response = await queue.client.post(f"/agents/component-1/runs/{QUEUED}/cancel")

    assert response.status_code == 503
    assert (await queue.ticket(QUEUED))["status"] == "cancelled"
    assert (await queue.run(QUEUED)).status == RunStatus.cancelled
    monkeypatch.undo()
    monkeypatch.setattr(steer_module, "_steering_manager", redis)
    assert [s.id for s in await redis.aget_pending_steers(RUNNING)] == [QUEUED]

    assert (await queue.client.post(f"/agents/component-1/runs/{QUEUED}/cancel")).status_code == 200
    assert await redis.aget_pending_steers(RUNNING) == []


@pytest.mark.asyncio
async def test_cancelling_a_run_that_executed_does_not_look_for_the_steer_its_claim_withdrew(monkeypatch):
    # The queued run was sent as a steer, was not taken in, and executes: its claim withdrew the
    # steer. The record stays on the ticket, and a cancel of the paused or retried run must not
    # fail on Redis for a steer that is long gone.
    redis = _redis_manager(monkeypatch)
    queue = _Queue(plan=[])
    await _held(queue)
    assert (await queue.steer(queued_run_id=QUEUED)).status_code == 202
    await _fails_and_the_queue_moves_on_to(queue, executes=False)
    claimed = await queue.claim()
    assert claimed is not None and claimed["id"] == QUEUED
    assert await queue.worker._ahonor_delivered_steer(queue.component, claimed) is False
    # Back in the queue for a retry, as after a failed attempt.
    queue.store._jobs[QUEUED].update(status="queued", locked_by=None, locked_at=None)
    assert (await queue.ticket(QUEUED))["attempt"] == 1

    monkeypatch.setattr(redis, "_ensure_async_client", _unreachable)

    assert await queue.worker.acancel_queued(QUEUED) is True
    assert (await queue.ticket(QUEUED))["status"] == "cancelled"


@pytest.mark.parametrize("claimed", ["before the steer is held", "as the steer is held"])
@pytest.mark.asyncio
async def test_a_queued_run_that_executes_while_it_is_sent_is_not_held_as_a_steer(manager, monkeypatch, claimed: str):
    # The run it is sent to fails between the record on the ticket and the steer. The worker claims
    # the queued run, finds no steer delivered and executes it. The steer was then held all the
    # same, for a continue of the failed run to take in: the message would be answered twice.
    queue = _Queue(plan=[])
    await _held(queue)
    held: List[str] = []
    hold = manager.aadd_steer

    if claimed == "before the steer is held":
        record = queue.store.steer_job

        async def _claimed_once_recorded(job_id: str, steered_into: Dict[str, Any]) -> bool:
            recorded = await record(job_id, steered_into)
            await _fails_and_the_queue_moves_on_to(queue)
            return recorded

        async def _hold(run_id: str, steer: Any) -> None:
            held.append(steer.id)
            await hold(run_id, steer)

        monkeypatch.setattr(queue.store, "steer_job", _claimed_once_recorded)
    else:

        async def _hold(run_id: str, steer: Any) -> None:
            await _fails_and_the_queue_moves_on_to(queue)
            await hold(run_id, steer)

    monkeypatch.setattr(manager, "aadd_steer", _hold)

    response = await queue.steer(queued_run_id=QUEUED)

    assert response.status_code == 409
    assert "no longer waiting" in response.json()["detail"]
    assert held == []
    assert manager.get_pending_steers(RUNNING) == []
    run = await queue.run(QUEUED)
    assert run.status == RunStatus.completed
    assert [m.content for m in run.messages if m.role == "user"] == [MESSAGE]


@pytest.mark.asyncio
async def test_a_queued_run_sent_while_it_is_cancelled_is_withdrawn(manager, monkeypatch):
    # The cancel read the ticket before it was sent anywhere, so it knew of no steer. The run is
    # sent and held as a steer before the cancel marks the ticket.
    queue = _Queue()
    await _held(queue)
    tombstone = queue.store.cancel_job
    responses: List[httpx.Response] = []

    async def _sent_before_the_tombstone(job_id: str) -> bool:
        responses.append(await queue.steer(queued_run_id=QUEUED))
        assert [s.id for s in manager.get_pending_steers(RUNNING)] == [QUEUED]
        return await tombstone(job_id)

    monkeypatch.setattr(queue.store, "cancel_job", _sent_before_the_tombstone)

    assert await queue.worker.acancel_queued(QUEUED) is True

    assert [r.status_code for r in responses] == [202]
    assert manager.get_pending_steers(RUNNING) == []
    assert (await queue.ticket(QUEUED))["status"] == "cancelled"


@pytest.mark.parametrize(
    "data",
    [{}, {"input": "hello", "queued_run_id": QUEUED}],
    ids=["neither", "both"],
)
@pytest.mark.asyncio
async def test_a_steer_is_an_input_or_a_queued_run(manager, data: Dict[str, str]):
    queue = _Queue()
    await _held(queue)

    assert (await queue.steer(**data)).status_code == 422
    assert manager.get_pending_steers(RUNNING) == []


@pytest.mark.asyncio
async def test_a_queued_run_that_started_is_not_sent(manager):
    queue = _Queue()
    await queue.accept(RUNNING)
    await queue.accept(QUEUED, MESSAGE, session_id="another-session")
    assert await queue.claim() is not None
    assert await queue.claim() is not None

    response = await queue.steer(queued_run_id=QUEUED)

    assert response.status_code == 409
    assert "no longer waiting" in response.json()["detail"]
    assert manager.get_pending_steers(RUNNING) == []


@pytest.mark.asyncio
async def test_a_queued_run_of_another_session_is_not_sent(manager):
    queue = _Queue()
    await queue.accept(RUNNING)
    # A run of the other session holds it, so this one waits there, not behind the run that is steered.
    await queue.accept("other-running", session_id="another-session")
    await queue.accept(QUEUED, MESSAGE, session_id="another-session")
    assert await queue.claim() is not None
    assert await queue.claim() is not None

    response = await queue.steer(queued_run_id=QUEUED)

    assert response.status_code == 409
    assert "does not wait behind" in response.json()["detail"]
    assert "steered_into" not in (await queue.ticket(QUEUED))["payload"]
    assert manager.get_pending_steers(RUNNING) == []


@pytest.mark.asyncio
async def test_a_queued_run_sent_to_one_run_is_not_sent_to_another(manager):
    queue = _Queue()
    await _held(queue)
    await queue.store.steer_job(QUEUED, {"run_id": "an-earlier-run", "interrupt": False})

    response = await queue.steer(queued_run_id=QUEUED)

    assert response.status_code == 409
    assert "an-earlier-run" in response.json()["detail"]
    assert manager.get_pending_steers(RUNNING) == []


@pytest.mark.asyncio
async def test_a_queued_run_sent_to_the_next_run_meanwhile_is_not_sent_to_the_one_before(manager, monkeypatch):
    # A request sends the queued run to the running run, and is slow. That run finishes, the
    # next one starts, and a second request sends the queued run to it. The first request must
    # not put its own record over that one: the worker would look at the wrong run, find the
    # steer was not taken in, and execute a message the other run was given.
    queue = _Queue()
    await queue.accept(RUNNING)
    await queue.accept("run-b1", "first in line")
    await queue.accept(QUEUED, MESSAGE)
    assert (await queue.claim())["id"] == RUNNING  # type: ignore[index]
    checked = os_steering._aqueued_input
    meanwhile: List[httpx.Response] = []

    async def _slow_once_checked(*args: Any, **kwargs: Any) -> str:
        input = await checked(*args, **kwargs)
        if kwargs["run_id"] == RUNNING:
            running = await queue.ticket(RUNNING)
            assert await queue.store.complete_job(RUNNING, "w", running["attempt"], "completed")
            assert (await queue.claim())["id"] == "run-b1"  # type: ignore[index]
            meanwhile.append(await queue.steer(run_id="run-b1", queued_run_id=QUEUED))
        return input

    monkeypatch.setattr(os_steering, "_aqueued_input", _slow_once_checked)

    response = await queue.steer(queued_run_id=QUEUED)

    assert [r.status_code for r in meanwhile] == [202]
    assert response.status_code == 409
    assert "already sent to run run-b1" in response.json()["detail"]
    assert (await queue.ticket(QUEUED))["payload"]["steered_into"] == {"run_id": "run-b1", "interrupt": False}
    assert manager.get_pending_steers(RUNNING) == []
    assert [s.id for s in manager.get_pending_steers("run-b1")] == [QUEUED]


@pytest.mark.parametrize(
    "queued",
    [
        {"input": ["a", "list"]},
        {"input": "   "},
        {"kwargs": {"session_state": {"plan": "pro"}}},
        {"company_task_id": "task-1"},
        {"company_requested_from": {"interface": "slack"}},
    ],
    ids=["not text", "blank", "run settings", "company task", "requested from a conversation"],
)
@pytest.mark.asyncio
async def test_a_queued_run_that_carries_more_than_text_is_not_sent(manager, queued: Dict[str, Any]):
    queue = _Queue()
    await _held(queue, **queued)

    response = await queue.steer(queued_run_id=QUEUED)

    assert response.status_code == 422
    assert "steered_into" not in (await queue.ticket(QUEUED))["payload"]
    assert manager.get_pending_steers(RUNNING) == []


@pytest.mark.asyncio
async def test_an_unknown_queued_run_is_not_found(manager):
    queue = _Queue()
    await _held(queue)

    assert (await queue.steer(queued_run_id="unknown")).status_code == 404


@pytest.mark.asyncio
async def test_a_queued_run_of_another_component_is_not_found(manager):
    queue = _Queue()
    await queue.accept(RUNNING)
    await queue.store.enqueue_job(
        {**(await queue.ticket(RUNNING)), "id": QUEUED, "component_id": "another-agent", "idempotency_key": None}
    )
    assert (await queue.claim())["id"] == RUNNING  # type: ignore[index]

    assert (await queue.steer(queued_run_id=QUEUED)).status_code == 404
    assert manager.get_pending_steers(RUNNING) == []


@pytest.mark.asyncio
async def test_a_scoped_caller_must_own_the_queued_run(manager, monkeypatch):
    queue = _Queue()
    await queue.accept(RUNNING, user_id="owner")
    await queue.accept(QUEUED, MESSAGE, user_id="someone-else")
    assert (await queue.claim())["id"] == RUNNING  # type: ignore[index]
    monkeypatch.setattr(os_steering, "get_scoped_user_id", lambda request: "owner")

    response = await queue.steer(session_id=SESSION_ID, queued_run_id=QUEUED)

    assert response.status_code == 404
    assert "steered_into" not in (await queue.ticket(QUEUED))["payload"]
    assert manager.get_pending_steers(RUNNING) == []


# -- A steer the client names itself ----------------------------------------------


@pytest.mark.parametrize("sent_as_a_steer", [True, False])
@pytest.mark.asyncio
async def test_a_steer_cannot_take_the_id_of_a_queued_run(manager, sent_as_a_steer: bool):
    # The steer of a queued run is held under that run's id, and the worker tells by the id
    # whether the run it was sent to took it in. Another message under the id would replace the
    # queued run's, and the queued run would be settled as delivered without its input ever running.
    queue = _Queue()
    await _held(queue)
    if sent_as_a_steer:
        assert (await queue.steer(queued_run_id=QUEUED)).status_code == 202
    held = [(s.id, s.content) for s in manager.get_pending_steers(RUNNING)]

    response = await queue.steer(input="something else entirely", steer_id=QUEUED)

    assert response.status_code == 422
    assert "queued_run_id" in response.json()["detail"]
    assert [(s.id, s.content) for s in manager.get_pending_steers(RUNNING)] == held
    assert held == ([(QUEUED, MESSAGE)] if sent_as_a_steer else [])


@pytest.mark.asyncio
async def test_a_steer_named_by_the_client_is_held_beside_a_queue(manager):
    queue = _Queue()
    await _held(queue)

    first = await queue.steer(input="focus on Apple", steer_id="steer-1")
    again = await queue.steer(input="focus on Apple", steer_id="steer-1", interrupt="true")

    assert (first.status_code, again.status_code) == (202, 202)
    assert [(s.id, s.content, s.interrupt) for s in manager.get_pending_steers(RUNNING)] == [
        ("steer-1", "focus on Apple", True)
    ]


@pytest.mark.asyncio
async def test_a_scoped_caller_is_not_told_of_another_users_queued_run(manager, monkeypatch):
    # The answer must not say whether an id the caller cannot see is a run in the queue. A run
    # of another user cannot be sent to this one as a steer, so its id clashes with nothing here.
    queue = _Queue()
    await queue.accept(RUNNING, user_id="owner")
    await queue.accept(QUEUED, MESSAGE, session_id="another-session", user_id="someone-else")
    assert (await queue.claim())["id"] == RUNNING  # type: ignore[index]
    monkeypatch.setattr(os_steering, "get_scoped_user_id", lambda request: "owner")

    response = await queue.steer(session_id=SESSION_ID, input="focus on Apple", steer_id=QUEUED)

    assert response.status_code == 202


@pytest.mark.asyncio
async def test_a_queued_run_needs_a_queue(manager):
    from agno.run.cancel import cleanup_run, register_run

    queue = _Queue()
    queue.app.state.queue_worker = None
    register_run(RUNNING)
    try:
        response = await queue.steer(queued_run_id=QUEUED)
    finally:
        cleanup_run(RUNNING)

    assert response.status_code == 409
    assert "no queue" in response.json()["detail"]


# -- Editing a queued run that is sent as a steer -------------------------------

EDITED = "check the metrics instead"


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_a_queued_run_sent_as_a_steer_can_no_longer_be_edited(component_type: str, manager):
    # The running run holds the text as a steer. An edit accepted now would be skipped as delivered
    # when the run takes the earlier text in.
    queue = _Queue(component_type)
    await _held(queue)
    assert (await queue.steer(queued_run_id=QUEUED)).status_code == 202

    response = await queue.edit(QUEUED, EDITED)

    assert response.status_code == 409
    assert response.json()["detail"] == f"Run {QUEUED} was sent to run {RUNNING} as a steer and can no longer be edited"
    assert (await queue.ticket(QUEUED))["payload"]["input"] == MESSAGE
    assert (await queue.run(QUEUED)).input.input_content == MESSAGE
    assert [(s.id, s.content) for s in manager.get_pending_steers(RUNNING)] == [(QUEUED, MESSAGE)]


@pytest.mark.asyncio
async def test_a_queued_run_can_be_edited_before_it_is_sent_as_a_steer(manager):
    queue = _Queue()
    await _held(queue)

    assert (await queue.edit(QUEUED, EDITED)).status_code == 200
    assert (await queue.steer(queued_run_id=QUEUED)).status_code == 202

    assert [(s.id, s.content) for s in manager.get_pending_steers(RUNNING)] == [(QUEUED, EDITED)]


@pytest.mark.asyncio
async def test_a_queued_run_edited_while_it_is_sent_is_held_as_edited(manager, monkeypatch):
    # The edit lands after the handler read the ticket and before it records the hand-over: it was
    # accepted, so its text is the one the running run is sent.
    queue = _Queue()
    await _held(queue)
    record = queue.store.steer_job

    async def _edited_first(job_id: str, steered_into: Dict[str, Any]) -> bool:
        assert (await queue.edit(job_id, EDITED)).status_code == 200
        return await record(job_id, steered_into)

    monkeypatch.setattr(queue.store, "steer_job", _edited_first)

    response = await queue.steer(queued_run_id=QUEUED)

    assert response.status_code == 202
    assert (await queue.ticket(QUEUED))["payload"]["input"] == EDITED
    assert [(s.id, s.content) for s in manager.get_pending_steers(RUNNING)] == [(QUEUED, EDITED)]


@pytest.mark.asyncio
async def test_a_queued_run_edited_to_no_text_while_it_is_sent_is_not_held(manager, monkeypatch):
    queue = _Queue()
    await _held(queue)
    record = queue.store.steer_job

    async def _edited_first(job_id: str, steered_into: Dict[str, Any]) -> bool:
        assert await queue.store.edit_job(job_id, {"not": "text"}) is not None
        return await record(job_id, steered_into)

    monkeypatch.setattr(queue.store, "steer_job", _edited_first)

    response = await queue.steer(queued_run_id=QUEUED)

    # Nothing is held, so the queued run executes with its edited input when its turn comes.
    assert response.status_code == 422
    assert manager.get_pending_steers(RUNNING) == []
