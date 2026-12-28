"""Model-free sandboxed Task start and retry regressions on all four Company stores."""

import pytest
import pytest_asyncio

from agno.company.execution import _call
from agno.job_queue import QueueConfig
from agno.sandbox import Repository
from agno.sandbox.checkpoint import FileCheckpointStore
from agno.sandbox.docker import DockerSandbox
from agno.sandbox.fixture import FixtureAgent
from tests.integration.db.test_company_execution_parity import accepted, system  # noqa: F401, F811

URL = "https://github.com/octocat/Hello-World"
PIN = {"url": URL, "branch": "master", "commit": "a" * 40}


@pytest_asyncio.fixture
async def sandbox_system(system, monkeypatch, tmp_path):  # noqa: F811
    import agno.os.event_streams as streams
    import agno.run.cancel as cancel

    # Queue configuration can replace process defaults; restore them after each case.
    monkeypatch.setattr(streams, "_event_stream", streams._event_stream)
    monkeypatch.setattr(streams, "_event_stream_explicitly_set", streams._event_stream_explicitly_set)
    monkeypatch.setattr(cancel, "_cancellation_manager", cancel._cancellation_manager)
    monkeypatch.setattr(cancel, "_cancellation_manager_explicitly_set", cancel._cancellation_manager_explicitly_set)
    client, db, worker, os, components = system
    agent = FixtureAgent(
        id="engineer",
        db=worker.config.db,
        sandbox=DockerSandbox(
            "unused", env={"AGNO_SANDBOX_TEST_RUNTIME": "1"}, checkpoints=FileCheckpointStore(tmp_path / "checkpoints")
        ),
        repository=Repository(URL, "master"),
    )
    os.agents.append(agent)
    os.registry.agents.append(agent)
    os.dbs[agent.db.id] = [agent.db]
    components["engineer"] = agent
    worker.config = QueueConfig(durable=True, db=worker.config.db, redis="redis://localhost:6379/0", max_attempts=1)
    yield client, db, worker, os, agent


async def engineering_task(client, db):
    task = await accepted(client)
    path = "/company/tasks/" + task["id"]
    assert (
        await client.post(path + "/transitions", json={"target": "backlog", "reason": "Select engineer"})
    ).status_code == 200
    await _call(
        db,
        "create_source",
        {"id": task["id"], "goal_id": task["goal_id"], "type": "git", "reference": URL, "created_at": 1},
    )
    ready = await client.post(
        path + "/transitions",
        json={"target": "ready", "reason": "Approved", "executor_type": "agent", "executor_id": "engineer"},
    )
    assert ready.status_code == 200, ready.text
    return ready.json()


@pytest.mark.asyncio
@pytest.mark.parametrize("first", ["running", "failed", "cancelled"])
async def test_second_sandboxed_task_starts_whatever_the_first_is_doing(sandbox_system, first):
    client, db, worker, _, _ = sandbox_system
    one = await engineering_task(client, db)
    two = await engineering_task(client, db)
    started = await client.post("/company/tasks/" + one["id"] + "/runs")
    assert started.status_code == 202, started.text
    job = await worker.store.claim_job(worker.worker_id, worker.config.lock_grace_seconds)
    assert job["id"] == started.json()["run_id"] and job["status"] == "running"
    if first != "running":
        await worker.store.complete_job(job["id"], worker.worker_id, job["attempt"], first)
    second = await client.post("/company/tasks/" + two["id"] + "/runs")
    assert second.status_code == 202, second.text
    # Each Task runs in its own session, so the queue's one-turn-per-session rule holds neither back.
    other = await worker.store.claim_job(worker.worker_id, worker.config.lock_grace_seconds)
    assert other["id"] == second.json()["run_id"] and other["status"] == "running"
    assert other["session_id"] == two["session_id"] != one["session_id"] == job["session_id"]
    assert (await worker.store.get_job(job["id"]))["status"] == first
    assert [(await _call(db, "get_task", task["id"]))["status"] for task in (one, two)] == ["in_progress"] * 2


@pytest.mark.asyncio
async def test_three_sandboxed_tasks_started_together_are_all_queued(sandbox_system):
    import asyncio

    client, db, worker, _, _ = sandbox_system
    tasks = [await engineering_task(client, db) for _ in range(3)]
    starts = await asyncio.gather(*(client.post("/company/tasks/" + task["id"] + "/runs") for task in tasks))
    assert [response.status_code for response in starts] == [202] * 3, [response.text for response in starts]
    jobs, total = await worker.store.list_jobs(status=["queued"])
    assert total == 3 and {job["payload"]["company_task_id"] for job in jobs} == {task["id"] for task in tasks}
    assert len({job["session_id"] for job in jobs}) == 3


@pytest.mark.asyncio
async def test_a_task_itself_still_has_one_run_at_a_time(sandbox_system):
    client, db, worker, _, _ = sandbox_system
    task = await engineering_task(client, db)
    path = "/company/tasks/" + task["id"] + "/runs"
    first = await client.post(path)
    assert first.status_code == 202, first.text
    assert await worker.store.claim_job(worker.worker_id, worker.config.lock_grace_seconds) is not None
    # A repeated start joins the live attempt, and the next attempt waits for it to end.
    again = await client.post(path)
    assert again.status_code == 202 and again.json()["run_id"] == first.json()["run_id"]
    refused = await client.post(path, json={"attempt": 2})
    assert refused.status_code == 409, refused.text
    assert (await worker.store.list_jobs())[1] == 1


@pytest.mark.asyncio
async def test_automatic_pickup_starts_a_sandboxed_task_while_another_is_live(sandbox_system, system):  # noqa: F811
    from tests.integration.db.test_company_execution_parity import automation

    client, db, worker, _, _ = sandbox_system
    first = await engineering_task(client, db)
    second = await engineering_task(client, db)
    assert (await client.post("/company/tasks/" + first["id"] + "/runs")).status_code == 202
    assert await worker.store.claim_job(worker.worker_id, worker.config.lock_grace_seconds) is not None
    executor, _ = await automation(system)
    await executor._dispatch(await _call(db, "get_task", second["id"]))
    jobs, total = await worker.store.list_jobs(status=["queued", "running"])
    assert total == 2 and {job["payload"]["company_task_id"] for job in jobs} == {first["id"], second["id"]}
    assert (await _call(db, "get_task", second["id"]))["status"] == "in_progress"


@pytest.mark.asyncio
@pytest.mark.parametrize("authorized", [True, False])
async def test_start_checks_permission_once_before_queueing(sandbox_system, monkeypatch, authorized):
    from unittest.mock import AsyncMock

    from fastapi import HTTPException

    import agno.os.routers.company.runs as routes

    client, db, worker, _, _ = sandbox_system
    task = await engineering_task(client, db)
    permission = AsyncMock(side_effect=None if authorized else HTTPException(403, "Denied"))
    monkeypatch.setattr(routes, "_require_endpoint_permission", permission)
    response = await client.post("/company/tasks/" + task["id"] + "/runs")
    assert response.status_code == (202 if authorized else 403), response.text
    permission.assert_awaited_once()
    assert (await worker.store.list_jobs())[1] == (1 if authorized else 0)


@pytest.mark.asyncio
@pytest.mark.parametrize("legacy", [False, True])
async def test_settled_retired_executor_does_not_block_admission(sandbox_system, legacy):
    from agno.db.base import AsyncBaseDb
    from tests.integration.db.test_company_execution_parity import execute

    client, db, worker, os, engineer = sandbox_system
    # The fixture serves only the engineer's instance under a shared id; the writer runs first.
    os._register_db_with_validation(os.dbs, db)
    old = await accepted(client)
    other = await engineering_task(client, db)
    path = "/company/tasks/" + old["id"]
    assert (await client.post(path + "/runs")).status_code == 202
    assert (await execute(worker))["status"] == "completed"
    assert (await client.post(path + "/transitions", json={"target": "done", "reason": "Accepted"})).status_code == 200
    old = await _call(db, "get_task", old["id"])
    table = worker.config.db._get_table("jobs")
    with worker.config.db.Session() as session, session.begin():
        session.execute(table.delete().where(table.c.id == old["job_id"]))
    if legacy:
        history = [{k: v for k, v in entry.items() if k != "run_db_id"} for entry in old["transitions"]]
        if isinstance(db, AsyncBaseDb):
            table = await db._get_table("tasks")
            async with db.db_engine.begin() as connection:
                await connection.execute(table.update().where(table.c.id == old["id"]).values(transitions=history))
        else:
            table = db._get_table("tasks")
            with db.db_engine.begin() as connection:
                connection.execute(table.update().where(table.c.id == old["id"]).values(transitions=history))
    os.dbs.pop(db.id, None)
    # The engineer's runs are read back through its database, so AgentOS must still serve it.
    os._register_db_with_validation(os.dbs, engineer.db)
    os.registry.agents[:] = [agent for agent in os.registry.agents if agent.id != "writer"]
    started = await client.post("/company/tasks/" + other["id"] + "/runs")
    assert started.status_code == 202, started.text
