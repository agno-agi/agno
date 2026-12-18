"""A run the durable queue fails for a lost worker says why on its row and reads as one plain sentence.

The operator detail (attempt budget, QueueConfig.max_attempts, the requeue endpoint) stays on the ticket.
"""

import asyncio
from types import SimpleNamespace

import pytest

from agno.db.base import SessionType
from agno.job_queue.store import InMemoryQueueStore
from agno.os.job_queue import WORKER_LOST_REPLY
from agno.run.agent import RunOutput
from agno.run.base import RunErrorCause, RunStatus
from agno.run.team import TeamRunOutput
from agno.run.workflow import WorkflowRunOutput
from tests.unit.os.test_mini_agent_tasks import SCOPES, ScriptedModel, System, headers
from tests.unit.os.test_sweep_reconciliation import RUN_ID, FakeComponent, seed_stale_running, sweep_once

pytestmark = pytest.mark.usefixtures("unavailable_manager_docs")

OPERATOR = "Worker lost and attempt budget exhausted"


# ----------------------------------------------------------------- the field


@pytest.mark.parametrize("cause", ["worker_lost", "worker_shutdown"])
@pytest.mark.parametrize("kind", [RunOutput, TeamRunOutput, WorkflowRunOutput])
def test_the_cause_survives_a_round_trip(kind, cause):
    run = kind(run_id="r", status=RunStatus.error, error_cause=RunErrorCause(cause))
    stored = run.to_dict()
    assert stored["error_cause"] == cause
    assert kind.from_dict(stored).error_cause is RunErrorCause(cause)


@pytest.mark.parametrize("kind", [RunOutput, TeamRunOutput, WorkflowRunOutput])
def test_a_run_that_failed_by_itself_stores_no_cause_and_a_newer_cause_is_kept_as_written(kind):
    assert "error_cause" not in kind(run_id="r", status=RunStatus.error).to_dict()
    newer = {**kind(run_id="r", status=RunStatus.error).to_dict(), "error_cause": "a_cause_from_a_newer_server"}
    assert kind.from_dict(newer).error_cause == "a_cause_from_a_newer_server"


# ----------------------------------------------------------------- the fenced write


async def swept(row):
    component = FakeComponent({"run_id": RUN_ID, **row})
    store = InMemoryQueueStore()
    await seed_stale_running(store)
    await sweep_once(component, store)
    return component.db.rows[RUN_ID], await store.get_job(RUN_ID)


@pytest.mark.asyncio
async def test_the_fenced_sweep_stamps_the_cause_and_the_ticket_keeps_the_operator_text():
    row, ticket = await swept({"status": "RUNNING", "queue_attempt": 1})
    assert (row["status"], row["error_cause"], row["content"]) == ("ERROR", "worker_lost", WORKER_LOST_REPLY)
    assert ticket["status"] == "failed" and ticket["error"].startswith(OPERATOR)
    assert "QueueConfig.max_attempts" in ticket["error"] and "/requeue" in ticket["error"]
    assert OPERATOR not in row["content"]


@pytest.mark.asyncio
async def test_a_partial_draft_stays_as_the_content_of_a_stamped_run():
    row, _ = await swept({"status": "RUNNING", "queue_attempt": 1, "content": "Half an answer"})
    assert (row["error_cause"], row["content"]) == ("worker_lost", "Half an answer")


@pytest.mark.asyncio
async def test_a_run_that_had_failed_before_its_worker_was_lost_is_not_stamped():
    row, ticket = await swept({"status": "ERROR", "queue_attempt": 1, "content": "The model is down"})
    assert "error_cause" not in row and row["content"] == "The model is down"
    assert ticket["status"] == "failed"


@pytest.mark.asyncio
async def test_a_requeued_run_loses_the_cause_when_it_is_executed_again(monkeypatch):
    from agno.job_queue.config import QueueConfig
    from agno.os import job_queue
    from agno.os.job_queue import QueueWorker
    from tests.unit.os.test_sweep_reconciliation import make_stale_ticket

    class Runs(FakeComponent):
        async def arun(self, **kwargs):
            return SimpleNamespace(status=RunStatus.completed, content="done")

    async def prepared(*args, **kwargs):
        return None

    monkeypatch.setattr(job_queue, "aprepare_queued_run", prepared)
    component = Runs({"run_id": RUN_ID, "status": "ERROR", "error_cause": "worker_lost", "content": WORKER_LOST_REPLY})
    store = InMemoryQueueStore()
    await store.enqueue_job(make_stale_ticket(stream=False))
    worker = QueueWorker(store, lambda kind, id: component, QueueConfig(durable=True), worker_id="next")
    await worker._execute_claimed(await store.claim_job("next"))
    assert component.db.rows[RUN_ID]["error_cause"] is None


@pytest.mark.asyncio
async def test_a_continued_run_loses_the_cause_before_it_is_executed_again():
    from agno.job_queue.config import QueueConfig
    from agno.os.job_queue import QueueWorker
    from tests.unit.os.test_sweep_reconciliation import make_stale_ticket

    seen = {}

    class Continues(FakeComponent):
        async def acontinue_run(self, **kwargs):
            seen.update(self.db.rows[RUN_ID])
            return SimpleNamespace(status=RunStatus.completed, content="done")

    lost_row = {"run_id": RUN_ID, "status": "ERROR", "error_cause": "worker_lost", "content": WORKER_LOST_REPLY}
    component = Continues(dict(lost_row))
    store = InMemoryQueueStore()
    ticket = make_stale_ticket(stream=False)
    await store.enqueue_job({**ticket, "payload": {**ticket["payload"], "continue": {"kwargs": {}}}})
    worker = QueueWorker(store, lambda kind, id: component, QueueConfig(durable=True), worker_id="next")
    await worker._execute_claimed(await store.claim_job("next"))
    # The leg starts from a row that no longer says a lost worker failed it, and keeps the rest.
    assert seen["error_cause"] is None
    assert (seen["status"], seen["content"]) == ("ERROR", WORKER_LOST_REPLY)


@pytest.mark.asyncio
async def test_the_sweep_resolves_the_component_once_for_its_read_and_its_write():
    from agno.job_queue.config import QueueConfig
    from agno.os.job_queue import QueueWorker

    component = FakeComponent({"run_id": RUN_ID, "status": "RUNNING", "queue_attempt": 1})
    resolved = []

    def resolve(kind, component_id):
        resolved.append(component_id)
        return component

    store = InMemoryQueueStore()
    await seed_stale_running(store)
    config = QueueConfig(durable=True, lock_grace_seconds=3)
    worker = QueueWorker(store, resolve, config, worker_id="sweeper", stop_timeout=0.2)
    await worker._sweep_exhausted()
    assert component.db.rows[RUN_ID]["error_cause"] == "worker_lost"
    # Once to reconcile, once for the read before the write and the write itself.
    assert len(resolved) == 2


# ----------------------------------------------------------------- the unfenced write, read back from SQLite


def lost(system, run_id):
    """A worker claims the queued run and is lost before it writes anything; the sweep fails the run."""

    async def claim_then_sweep():
        job = await system.queue.store.claim_job("lost-worker", system.queue.config.lock_grace_seconds)
        assert job["id"] == run_id
        system.queue.store._jobs[run_id]["locked_at"] -= 1000
        await system.queue._sweep_exhausted()
        return await system.queue.store.get_job(run_id)

    return asyncio.run(claim_then_sweep())


def queued(system, path):
    scopes = SCOPES + ["agents:run", "teams:run", "workflows:run"]
    form = {"message": "Write the notes", "session_id": "work", "background": "true", "stream": "false"}
    response = system.client.post(path, data=form, headers=headers(scopes))
    assert response.status_code == 202, response.text
    return response.json()["run_id"]


@pytest.mark.parametrize(
    "path, pausing, kind",
    [
        ("/agents/writer/runs", None, RunOutput),
        ("/teams/crew/runs", "team", TeamRunOutput),
        ("/workflows/pipeline/runs", "workflow", WorkflowRunOutput),
    ],
)
def test_a_swept_run_read_from_the_database_holds_the_cause_and_the_plain_reply(tmp_path, path, pausing, kind):
    system = System(tmp_path, pausing=pausing)
    try:
        run_id = queued(system, path)
        ticket = lost(system, run_id)
        run = system.db.get_run(run_id)
        assert isinstance(run, kind)
        assert (run.status, run.error_cause, run.content) == (
            RunStatus.error,
            RunErrorCause.worker_lost,
            WORKER_LOST_REPLY,
        )
        assert system.db.get_run(run_id, deserialize=False)["run_data"]["error_cause"] == "worker_lost"
        assert ticket["status"] == "failed" and ticket["error"].startswith(OPERATOR)
        assert "QueueConfig.max_attempts" in ticket["error"]
        # The run is still left out of the history a later run is sent.
        session_type = {RunOutput: SessionType.AGENT, TeamRunOutput: SessionType.TEAM}.get(kind)
        if session_type is not None:
            assert system.db.get_session(session_id="work", session_type=session_type).get_messages() == []
    finally:
        system.db.close()


@pytest.mark.parametrize(
    "path, pausing",
    [("/agents/writer/runs", None), ("/teams/crew/runs", "team"), ("/workflows/pipeline/runs", "workflow")],
)
def test_the_cause_is_cleared_for_a_continued_run_on_a_store_without_the_fenced_write(tmp_path, path, pausing):
    system = System(tmp_path, pausing=pausing)
    try:
        run_id = queued(system, path)
        lost(system, run_id)
        ticket = asyncio.run(system.queue.store.get_job(run_id))

        async def clear():
            component = await system.queue._aresolve_job_component(ticket)
            await system.queue._aclear_error_cause(component, ticket)

        asyncio.run(clear())
        run = system.db.get_run(run_id)
        assert (run.status, run.error_cause, run.content) == (RunStatus.error, None, WORKER_LOST_REPLY)
        assert "error_cause" not in system.db.get_run(run_id, deserialize=False)["run_data"]
    finally:
        system.db.close()


def test_a_run_that_fails_by_itself_on_the_queue_holds_no_cause(tmp_path):
    from tests.unit.os.test_mini_agent_tasks import FailingModel

    system = System(tmp_path)
    try:
        system.writer.model = FailingModel()
        run_id = queued(system, "/agents/writer/runs")

        async def execute():
            await system.queue._execute_claimed(await system.queue.store.claim_job(system.queue.worker_id))

        asyncio.run(execute())
        run = system.db.get_run(run_id)
        assert run.status == RunStatus.error and run.error_cause is None
        assert "The model is down" in str(run.content)
    finally:
        system.db.close()


# ----------------------------------------------------------------- a graceful stop


class NeverAnswers(ScriptedModel):
    """The run is still waiting for the model when its server is stopped."""

    stalled = False

    async def ainvoke(self, *args, **kwargs):
        self.stalled = True
        await asyncio.sleep(3600)


def stopped(system, model):
    """A worker is running the next queued run when its server is stopped: the drain cancels the run.

    model sets stalled once it will not answer. Returns the run id."""
    queue = system.queue

    async def run_then_stop():
        from agno.os.job_queue import QueueWorker

        stopping = QueueWorker(
            queue.store,
            queue.resolve_component,
            queue.config,
            worker_id="stopping",
            authorization_app=system.app,
            stop_timeout=0.2,
        )
        stopping._company_db = queue._company_db
        stopping._company_schedule_db = queue._company_schedule_db
        job = await queue.store.claim_job("stopping", queue.config.lock_grace_seconds)
        assert job is not None
        run = asyncio.create_task(stopping._execute_claimed(job))
        stopping._in_flight[job["id"]] = run

        async def reaches_the_model():
            while not model.stalled:
                assert not run.done(), "the run ended before the server was stopped"
                await asyncio.sleep(0.01)

        await asyncio.wait_for(reaches_the_model(), timeout=20)
        await stopping.stop()
        return job["id"]

    return asyncio.run(run_then_stop())


@pytest.mark.parametrize(
    "path, pausing, owner",
    [
        ("/agents/writer/runs", None, "writer"),
        ("/teams/crew/runs", "team", "crew"),
        ("/workflows/pipeline/runs", "workflow", "stepper"),
    ],
)
def test_a_run_cut_by_a_graceful_stop_holds_its_cause_and_the_plain_reply(tmp_path, path, pausing, owner):
    system = System(tmp_path, pausing=pausing)
    try:
        model = NeverAnswers()
        getattr(system, owner).model = model
        # The workflow's step runs at once, with no review to pause for.
        system.pipeline.steps[0].human_review = None
        run_id = queued(system, path)
        assert stopped(system, model) == run_id
        run = system.db.get_run(run_id)
        assert (run.status, run.error_cause, run.content) == (
            RunStatus.error,
            RunErrorCause.worker_shutdown,
            WORKER_LOST_REPLY,
        )
        ticket = asyncio.run(system.queue.store.get_job(run_id))
        assert (ticket["status"], ticket["error"]) == ("failed", "interrupted by worker shutdown")
    finally:
        system.db.close()


def test_a_run_stopped_with_an_attempt_left_goes_back_to_the_queue_with_no_cause(tmp_path):
    system = System(tmp_path)
    try:
        model = NeverAnswers()
        system.writer.model = model
        run_id = queued(system, "/agents/writer/runs")
        system.queue.store._jobs[run_id]["max_attempts"] = 2
        assert stopped(system, model) == run_id
        ticket = asyncio.run(system.queue.store.get_job(run_id))
        assert (ticket["status"], ticket["attempt"]) == ("queued", 1)
        run = system.db.get_run(run_id)
        assert run.status != RunStatus.error and run.error_cause is None
    finally:
        system.db.close()


# ----------------------------------------------------------------- continued outside the queue


@pytest.mark.parametrize("mode", ["sync", "async"])
@pytest.mark.parametrize(
    "path, name, pausing", [("/agents/writer/runs", "writer", None), ("/teams/crew/runs", "crew", "team")]
)
def test_a_swept_run_continued_outside_the_queue_that_fails_again_no_longer_blames_the_worker(
    tmp_path, path, name, pausing, mode
):
    from tests.unit.os.test_mini_agent_tasks import FailingModel

    system = System(tmp_path, pausing=pausing)
    try:
        run_id = queued(system, path)
        lost(system, run_id)
        assert system.db.get_run(run_id).error_cause is RunErrorCause.worker_lost
        component = getattr(system, name)
        component.model = FailingModel()
        if mode == "sync":
            continued = component.continue_run(run_id=run_id, session_id="work")
        else:
            continued = asyncio.run(component.acontinue_run(run_id=run_id, session_id="work"))
        stored = system.db.get_run(run_id)
        assert continued.status == RunStatus.error and stored.status == RunStatus.error
        assert continued.error_cause is None and stored.error_cause is None
        assert "error_cause" not in system.db.get_run(run_id, deserialize=False)["run_data"]
    finally:
        system.db.close()
