"""Routine HTTP controls and Project-required proposals across the SQL adapters."""

import asyncio
import json
import time
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import event

from agno.company.bootstrap import arehydrate_goal
from agno.company.declarations import CompanyDeclarations
from agno.company.execution import _call
from agno.company.manager import AsyncCompanyManager, CompanyManager
from agno.company.routines import _manager_call
from agno.company.scheduler import CompanyScheduleExecutor
from agno.db.base import AsyncBaseDb
from agno.db.schemas.scheduler import COMPANY_AUTOMATION_SCHEDULE_ID, Schedule, routine_write_condition
from agno.scheduler import ScheduleManager
from agno.scheduler.poller import SchedulePoller
from agno.tools.company import CompanyTools
from tests.integration.db.test_company_execution_parity import routine_executor
from tests.integration.db.test_company_execution_parity import system as execution_system

system = execution_system


async def create_routine(client, **fields):
    goal = (await client.post("/company/goals", json={"name": "Routine controls"})).json()
    response = await client.post(
        "/company/routines",
        json=dict(
            goal_id=goal["id"],
            name="scan",
            instructions="Review changes",
            executor_type="agent",
            executor_id="writer",
            **fields,
        ),
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.asyncio
async def test_trigger_read_pause_and_latest_run(system):
    client, db, worker, _, _ = system
    routine = await create_routine(client, cron_expr="0 * * * *")
    path = "/company/routines/" + routine["id"]
    assert routine["last_run"] is None and routine["schedule_type"] == "scheduled"
    # The create response also says what the new Routine does with its own proposals.
    assert routine["auto_accept_note"].startswith("Auto-accept is off: Mini Agent is unavailable")
    routine["auto_accept_note"] = None
    assert (await client.get(path)).json() == routine
    assert (await client.get("/company/routines")).json()["data"] == [routine]
    worker.authorization_app.state.scheduler_executor = await routine_executor(system)
    started = await client.post(path + "/trigger")
    assert started.status_code == 200, started.text
    assert started.json()["status"] == "success", started.text
    last = (await client.get(path)).json()["last_run"]
    assert set(last) == {
        "status",
        "triggered_at",
        "user_id",
        "completed_at",
        "run_id",
        "session_id",
        "error",
    }
    assert last["run_id"] == started.json()["run_id"] and last["session_id"]
    assert last["status"] == "success" and last["completed_at"] >= last["triggered_at"]
    assert last["error"] is None
    assert (await client.post(path + "/pause")).json()["last_run"] == last
    assert (await client.post(path + "/trigger")).status_code == 409
    assert (await client.post(path + "/resume")).json()["enabled"]
    ordinary = await ScheduleManager(db).acreate(name="ordinary", cron="0 * * * *", endpoint="/agents/writer/runs")
    for hidden in (COMPANY_AUTOMATION_SCHEDULE_ID, ordinary.id):
        assert (await client.get("/company/routines/" + hidden)).status_code == 404
        assert (await client.post("/company/routines/" + hidden + "/trigger")).status_code == 404


def spy_goal_links(db, monkeypatch):
    calls = []
    original = type(db).add_goal_routine
    if isinstance(db, AsyncBaseDb):

        async def link(self, *args, **kwargs):
            calls.append(args)
            return await original(self, *args, **kwargs)

    else:

        def link(self, *args, **kwargs):
            calls.append(args)
            return original(self, *args, **kwargs)

    monkeypatch.setattr(type(db), "add_goal_routine", link)
    return calls


async def stored_state(db, routine):
    return (
        await _call(db, "get_schedule", routine["id"]),
        await _call(db, "get_schedule_runs", routine["id"]),
        await _call(db, "get_goal", routine["payload"]["metadata"]["goal_id"]),
    )


@pytest.mark.asyncio
async def test_enabled_on_demand_routine_refuses_pause_and_resume(system, monkeypatch):
    client, db, _, _, _ = system
    routine = await create_routine(client)
    path = "/company/routines/" + routine["id"]
    assert routine["schedule_type"] == "on_demand" and routine["enabled"]
    before = await stored_state(db, routine)
    links = spy_goal_links(db, monkeypatch)
    # A later clock keeps a refused request that still wrote updated_at from hiding in the same second.
    monkeypatch.setattr(time, "time", lambda: before[0]["updated_at"] + 100)
    for _ in range(2):
        paused = await client.post(path + "/pause")
        assert paused.status_code == 409, paused.text
        assert paused.json()["detail"] == "On-demand Routines cannot be paused"
        resumed = await client.post(path + "/resume")
        assert resumed.status_code == 409, resumed.text
        assert resumed.json()["detail"] == "On-demand Routine is already enabled"
    assert links == []
    assert await stored_state(db, routine) == before


@pytest.mark.asyncio
async def test_disabled_on_demand_routine_recovers_through_resume_without_running(system, monkeypatch):
    client, db, _, _, _ = system
    routine = await create_routine(client)
    path = "/company/routines/" + routine["id"]
    await _call(db, "update_schedule", routine["id"], enabled=False)
    assert (await client.post(path + "/trigger")).status_code == 409
    disabled = await stored_state(db, routine)
    monkeypatch.setattr(time, "time", lambda: disabled[0]["updated_at"] + 100)
    for _ in range(2):
        paused = await client.post(path + "/pause")
        assert paused.status_code == 409, paused.text
        assert paused.json()["detail"] == "On-demand Routines cannot be paused"
    assert await stored_state(db, routine) == disabled
    # Resume repairs a link left missing by interrupted setup.
    await _call(db, "update_goal", disabled[2]["id"], metadata={**disabled[2]["metadata"], "routine_ids": []})
    links = spy_goal_links(db, monkeypatch)
    resumed = await client.post(path + "/resume")
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["enabled"] and resumed.json()["next_run_at"] is None
    assert resumed.json()["schedule_type"] == "on_demand"
    assert len(links) == 1
    assert (await _call(db, "get_schedule_runs", routine["id"]))[1] == 0
    recovered = await stored_state(db, routine)
    monkeypatch.setattr(time, "time", lambda: recovered[0]["updated_at"] + 100)
    again = await client.post(path + "/resume")
    assert again.status_code == 409 and again.json()["detail"] == "On-demand Routine is already enabled"
    assert len(links) == 1 and await stored_state(db, routine) == recovered


@pytest.mark.asyncio
async def test_disabled_on_demand_routine_stays_disabled_through_goal_delete_and_restore(system):
    client, db, _, _, _ = system
    routine = await create_routine(client)
    path = "/company/routines/" + routine["id"]
    await _call(db, "update_schedule", routine["id"], enabled=False)
    before = await _call(db, "get_schedule", routine["id"])
    goal_id = routine["payload"]["metadata"]["goal_id"]
    assert (await client.post("/company/goals/" + goal_id + "/archive")).status_code == 200
    archived = await _call(db, "get_schedule", routine["id"])
    assert archived["enabled"] is False and archived["payload"]["metadata"]["deleted_at"] is not None
    refused = await client.post(path + "/resume")
    assert refused.status_code == 404, refused.text
    assert (await client.post(f"/company/goals/{goal_id}/restore")).status_code == 200
    # The Routine returns as it was: disabled, and not edited.
    assert await _call(db, "get_schedule", routine["id"]) == before
    assert (await client.post(path + "/resume")).status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("in_flight", ["claim", "run"])
async def test_goal_delete_waits_for_routine_work_then_keeps_history(system, in_flight):
    from agno.db.schemas.scheduler import ScheduleRun

    client, db, _, _, _ = system
    routine = await create_routine(client, cron_expr="0 * * * *")
    goal_path = "/company/goals/" + routine["payload"]["metadata"]["goal_id"]
    schedule_id = routine["id"]
    if in_flight == "claim":
        claimed = await claim_routine(db, schedule_id)
    else:
        await _call(
            db,
            "create_schedule_run",
            ScheduleRun(id="live", schedule_id=schedule_id, triggered_at=int(time.time())).to_dict(),
        )
    refused = await client.post(goal_path + "/archive")
    assert refused.status_code == 409 and schedule_id in refused.json()["detail"]
    assert (await client.get(goal_path)).json()["metadata"]["routine_ids"] == [schedule_id]
    assert await _call(db, "get_schedule", schedule_id)
    if in_flight == "claim":
        await _call(
            db, "release_schedule", schedule_id, next_run_at=None, worker_id="worker", locked_at=claimed["locked_at"]
        )
    else:
        await _call(db, "update_schedule_run", "live", status="success", completed_at=int(time.time()))
    edited = (await _call(db, "get_schedule", schedule_id))["updated_at"]
    assert (await client.post(goal_path + "/archive")).status_code == 200
    archived = await _call(db, "get_schedule", schedule_id)
    assert archived["enabled"] is False and archived["payload"]["metadata"]["deleted_at"] is not None
    assert archived["updated_at"] == edited
    assert (await _call(db, "get_schedule_runs", schedule_id))[1] == (0 if in_flight == "claim" else 1)
    assert (await client.get("/company/routines/" + schedule_id)).status_code == 404
    restored = (await client.post(goal_path + "/restore")).json()
    assert restored["metadata"]["routine_ids"] == [schedule_id] and restored["counts"]["routines"] == 1
    # A scheduled Routine comes back paused, with the reason, for a person to resume.
    paused = (await client.get("/company/routines/" + schedule_id)).json()
    assert paused["enabled"] is False and paused["disabled_reason"] == "company_goal_archived"
    assert paused["deleted_at"] is None and paused["updated_at"] == edited
    assert (await client.post(f"/company/routines/{schedule_id}/resume")).json()["enabled"] is True


@pytest.mark.asyncio
async def test_restored_on_demand_routine_is_enabled_then_triggers(system):
    client, db, worker, _, _ = system
    routine = await create_routine(client)
    path = "/company/routines/" + routine["id"]
    assert (await client.post(path + "/archive")).status_code == 200
    for action in ("trigger", "pause", "resume"):
        assert (await client.post(path + "/" + action)).status_code == 404, action
    restored = await client.post(path + "/restore")
    assert restored.status_code == 200, restored.text
    assert restored.json()["enabled"] and restored.json()["deleted_at"] is None
    assert restored.json()["next_run_at"] is None
    assert (await client.post(path + "/pause")).status_code == 409
    assert (await client.post(path + "/resume")).status_code == 409
    assert (await _call(db, "get_schedule_runs", routine["id"]))[1] == 0
    worker.authorization_app.state.scheduler_executor = await routine_executor(system)
    started = await client.post(path + "/trigger")
    assert started.status_code == 200, started.text
    assert started.json()["status"] == "success", started.text
    assert (await _call(db, "get_schedule_runs", routine["id"]))[1] == 1


@pytest.mark.asyncio
async def test_archived_routines_are_filtered_before_sorting_and_paging(system):
    client, db, _, _, _ = system
    goal_id = await seed_routines(client, db, {"r-a": (100, 500), "r-b": (200, 300), "r-c": (300, 400)})
    assert (await client.post("/company/routines/r-b/archive")).status_code == 200
    params = {"goal_id": goal_id, "sort_by": "updated_at", "sort_order": "asc"}
    assert await listed_ids(client, **params) == (["r-c", "r-a"], 2)
    everything = await listed_ids(client, include_deleted=True, **params)
    assert sorted(everything[0]) == ["r-a", "r-b", "r-c"] and everything[1] == 3


@pytest.mark.asyncio
async def test_last_run_is_one_query_per_page(system):
    client, db, _, _, _ = system
    routines = [await create_routine(client) for _ in range(5)]
    for index, routine in enumerate(routines):
        for stamp in (10, 20):
            await _call(
                db,
                "create_schedule_run",
                dict(
                    id=f"run-{index}-{stamp}",
                    schedule_id=routine["id"],
                    status="success",
                    attempt=1,
                    triggered_at=stamp,
                    created_at=stamp,
                    run_id=f"execution-{stamp}",
                ),
            )
    engine = db.db_engine.sync_engine if isinstance(db, AsyncBaseDb) else db.db_engine
    queries = []

    def count(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT") and "schedule_runs" in statement:
            queries.append(statement)

    event.listen(engine, "before_cursor_execute", count)
    try:
        for limit in (1, 5):
            queries.clear()
            response = await client.get("/company/routines", params={"limit": limit})
            assert response.status_code == 200, response.text
            assert len(response.json()["data"]) == limit
            assert all(row["last_run"]["run_id"] == "execution-20" for row in response.json()["data"])
            assert len(queries) == 1, queries
    finally:
        event.remove(engine, "before_cursor_execute", count)


@pytest.mark.asyncio
async def test_on_demand_never_polled_restart_and_cron_changes(system):
    client, db, worker, os, _ = system
    # YAML and code startup use the same validated declarations and stable ids.
    declaration = CompanyDeclarations.model_validate(
        {
            "goals": [
                {
                    "name": "Declared",
                    "routines": [
                        {"name": "manual", "template": "summary", "executor_type": "agent", "executor_id": "writer"}
                    ],
                }
            ]
        }
    ).goals[0]
    goal = await arehydrate_goal(db, declaration, os.registry)
    rows = (await client.get("/company/routines", params={"goal_id": goal["id"]})).json()["data"]
    assert len(rows) == 1
    routine = rows[0]
    assert routine["enabled"] and routine["cron_expr"] is None and routine["next_run_at"] is None
    assert routine["schedule_type"] == "on_demand"
    executor = AsyncMock()
    reopened = type(db).from_dict(db.to_dict())
    try:
        for storage in (db, reopened):
            await arehydrate_goal(storage, declaration, os.registry)
            poller = SchedulePoller(storage, executor)
            poller._running = True
            await poller._poll_once()
            await poller._poll_once()
            assert not poller._in_flight
            executor.execute.assert_not_called()
    finally:
        await _call(reopened, "close")
    path = "/company/routines/" + routine["id"]
    worker.authorization_app.state.scheduler_executor = await routine_executor(system)
    triggered = await client.post(path + "/trigger")
    assert triggered.status_code == 200 and triggered.json()["status"] == "success", triggered.text
    history = (await client.get(path + "/runs")).json()["data"]
    assert len(history) == 1
    recurring = await client.patch(path, json={"cron_expr": "0 * * * *"})
    assert recurring.status_code == 200, recurring.text
    assert recurring.json()["next_run_at"] is not None and recurring.json()["schedule_type"] == "scheduled"
    assert (await client.patch(path, json={"cron_expr": ""})).status_code == 422
    assert (await client.post(path + "/pause")).status_code == 200
    manual = await client.patch(path, json={"cron_expr": None})
    assert manual.status_code == 200, manual.text
    assert manual.json()["next_run_at"] is None and manual.json()["schedule_type"] == "on_demand"
    assert (await client.post(path + "/trigger")).status_code == 409
    resumed = (await client.post(path + "/resume")).json()
    assert resumed["enabled"] and resumed["next_run_at"] is None
    assert (await client.post(path + "/resume")).status_code == 409
    assert (await client.get(path + "/runs")).json()["data"] == history
    await arehydrate_goal(db, declaration, os.registry)
    assert (await client.get(path)).json()["next_run_at"] is None


@pytest.mark.asyncio
async def test_a_task_with_no_project_goes_to_the_default_project(system):
    client, db, _, os, _ = system
    goal = (await client.post("/company/goals", json={"name": "No Project named"})).json()
    for missing in ({}, {"project_id": None}):
        created = await client.post("/company/tasks", json={"goal_id": goal["id"], "title": "Work", **missing})
        assert created.status_code == 201, created.text
        assert (created.json()["project_id"], created.json()["goal_id"]) == ("default", goal["id"])
    # An empty id names no Project.
    empty = await client.post("/company/tasks", json={"goal_id": goal["id"], "title": "Work", "project_id": ""})
    assert empty.status_code == 422, empty.text
    manager = AsyncCompanyManager(db, os.registry) if isinstance(db, AsyncBaseDb) else CompanyManager(db, os.registry)
    stored = await _manager_call(manager, "create_task", goal_id=goal["id"], title="Work")
    assert stored["project_id"] == "default"
    loose = await _manager_call(manager, "create_task", title="Work with no Goal")
    assert (loose["project_id"], loose["goal_id"]) == ("default", None)
    with pytest.raises(LookupError, match="Source not found"):
        await _manager_call(manager, "intake", source_id="source", run_id="run", proposal={})
    tools = CompanyTools(db)
    for async_tools in (False, True):
        if not async_tools and isinstance(db, AsyncBaseDb):
            continue
        propose = getattr(tools, ("a" if async_tools else "") + "propose_company_task")
        result = propose(None, "Work")
        proposed = json.loads(await result if asyncio.iscoroutine(result) else result)
        assert (proposed["project_id"], proposed["goal_id"]) == ("default", None)
        # A Goal given with no Project tags the Task in the Default Project, as the HTTP route does.
        result = propose(goal["id"], "Work")
        tagged = json.loads(await result if asyncio.iscoroutine(result) else result)
        assert (tagged["project_id"], tagged["goal_id"]) == ("default", goal["id"])
    project = (await client.post("/company/projects", json={"goal_id": goal["id"], "name": "Release"})).json()
    approval = {"target": "active", "reason": "Approved"}
    await client.post("/company/projects/" + project["id"] + "/transitions", json=approval)
    task = await client.post(
        "/company/tasks", json={"goal_id": goal["id"], "project_id": project["id"], "title": "Work"}
    )
    assert task.status_code == 201, task.text
    # Taken out of its Project, a Task goes to the Default Project and keeps its Goal.
    moved = await client.patch("/company/tasks/" + task.json()["id"], json={"project_id": None})
    assert moved.status_code == 200, moved.text
    assert (moved.json()["project_id"], moved.json()["goal_id"]) == ("default", goal["id"])
    default = (await client.get("/company/projects/default")).json()
    assert default["is_default"] is True and default["status"] == "active"


@pytest.mark.asyncio
async def test_running_routine_exposes_cancel_id_before_completion(system):
    from agno.scheduler.executor import ScheduleExecutor
    from tests.integration.db.test_company_execution_parity import SimpleClient, execute

    client, db, worker, _, _ = system
    routine = await create_routine(client)
    app = worker.authorization_app
    app.state.internal_service_token = "contract-internal"
    executor = ScheduleExecutor(base_url="http://test", internal_service_token="contract-internal", poll_interval=0)
    executor._get_client = AsyncMock(return_value=SimpleClient(client.request))
    polling = asyncio.Event()
    finish = asyncio.Event()
    original = executor._poll_run

    async def hold_poll(*args):
        polling.set()
        await finish.wait()
        return await original(*args)

    executor._poll_run = hold_poll
    app.state.scheduler_executor = executor
    path = "/company/routines/" + routine["id"]
    trigger = asyncio.create_task(client.post(path + "/trigger"))
    try:
        await asyncio.wait_for(polling.wait(), 10)
        live = (await client.get(path)).json()["last_run"]
        assert live["status"] == "running" and live["completed_at"] is None
        assert live["run_id"] and live["session_id"]
        cancel = await client.post(f"/agents/writer/runs/{live['run_id']}/cancel")
        assert cancel.status_code == 200, cancel.text
        # The existing queue cancellation path owns the run's terminal state.
        job = await worker.store.get_job(live["run_id"])
        if job["status"] == "pending":
            await execute(worker)
        finish.set()
        result = await asyncio.wait_for(trigger, 10)
        assert result.status_code == 200, result.text
        assert result.json()["run_id"] == live["run_id"]
        final = (await client.get(path)).json()["last_run"]
        assert final["run_id"] == live["run_id"] and final["completed_at"] is not None
    finally:
        finish.set()
        if not trigger.done():
            trigger.cancel()
        await asyncio.gather(trigger, return_exceptions=True)


@pytest.mark.asyncio
async def test_clearing_cron_during_claim_cannot_rearm_routine(system):
    client, db, _, _, _ = system
    routine = await create_routine(client, cron_expr="0 * * * *")
    await _call(db, "update_schedule", routine["id"], next_run_at=1)
    claimed = await _call(db, "claim_due_schedule", "worker")
    assert claimed["id"] == routine["id"]
    path = "/company/routines/" + routine["id"]
    cleared = await client.patch(path, json={"cron_expr": None})
    assert cleared.status_code == 200, cleared.text
    assert await _call(
        db, "release_schedule", routine["id"], next_run_at=1, worker_id="worker", locked_at=claimed["locked_at"]
    )
    saved = await _call(db, "get_schedule", routine["id"])
    assert saved["enabled"] and saved["next_run_at"] is None and saved["locked_by"] is None
    assert await _call(db, "claim_due_schedule", "worker") is None


@pytest.fixture
def clock(monkeypatch):
    """A time.time the test advances itself, so no two writes share a second."""
    now = [int(time.time())]
    monkeypatch.setattr(time, "time", lambda: now[0])
    return now


async def company_executor(system):
    _, db, _, _, _ = system
    plain = await routine_executor(system)
    executor = CompanyScheduleExecutor(
        company_db=db,
        schedule_db=db,
        base_url="http://test",
        internal_service_token="contract-internal",
        poll_interval=0,
    )
    executor._get_client = plain._get_client
    return executor


async def claim_routine(db, routine_id):
    # The setup write stamps updated_at; tests read the stored value after it.
    await _call(db, "update_schedule", routine_id, next_run_at=1)
    claimed = await _call(db, "claim_due_schedule", "worker")
    assert claimed["id"] == routine_id
    return claimed


async def stored_updated_at(db, routine_id):
    return (await _call(db, "get_schedule", routine_id))["updated_at"]


@pytest.mark.asyncio
async def test_user_edits_advance_routine_updated_at(system, clock):
    client, db, _, _, _ = system
    routine = await create_routine(client, cron_expr="0 * * * *")
    path = "/company/routines/" + routine["id"]
    edits = [
        ("PATCH", "", {"name": "renamed"}),
        ("PATCH", "", {"instructions": "Review again"}),
        ("PATCH", "", {"cron_expr": "30 * * * *", "timezone": "Asia/Kolkata"}),
        ("PATCH", "", {"executor_type": "team", "executor_id": "editors"}),
        ("POST", "/pause", None),
        ("POST", "/resume", None),
    ]
    for method, suffix, body in edits:
        clock[0] += 100
        response = await client.request(method, path + suffix, json=body)
        assert response.status_code == 200, response.text
        assert await stored_updated_at(db, routine["id"]) == clock[0], (method, suffix, body)


@pytest.mark.asyncio
@pytest.mark.parametrize("trigger", ["scheduled", "manual"])
async def test_execution_leaves_routine_updated_at(system, clock, trigger):
    client, db, worker, _, _ = system
    routine = await create_routine(client, cron_expr="0 * * * *")
    path = "/company/routines/" + routine["id"]
    executor = await company_executor(system)
    worker.authorization_app.state.scheduler_executor = executor
    for _ in range(2):
        clock[0] += 1000
        claimed = await claim_routine(db, routine["id"]) if trigger == "scheduled" else None
        edited = await stored_updated_at(db, routine["id"])
        clock[0] += 1000
        if claimed:
            assert (await executor.execute(claimed, db))["status"] == "success"
        else:
            assert (await client.post(path + "/trigger")).status_code == 200
        saved = await _call(db, "get_schedule", routine["id"])
        assert saved["updated_at"] == edited
        assert saved["locked_by"] is None
        if claimed:
            assert saved["next_run_at"] not in (None, 1)
        assert (await client.get(path)).json()["last_run"]["status"] == "success"


@pytest.mark.asyncio
async def test_user_edit_during_run_survives_release(system, clock):
    client, db, _, _, _ = system
    routine = await create_routine(client, cron_expr="0 * * * *")
    claimed = await claim_routine(db, routine["id"])
    clock[0] += 500
    edited = await client.patch("/company/routines/" + routine["id"], json={"name": "edited mid-run"})
    assert edited.status_code == 200, edited.text
    edit_time = clock[0]
    clock[0] += 500
    # A release from another worker is fenced out and writes nothing.
    assert not await _call(
        db, "release_schedule", routine["id"], next_run_at=1, worker_id="other", locked_at=claimed["locked_at"]
    )
    assert await stored_updated_at(db, routine["id"]) == edit_time
    # The run finishes with the claim-time snapshot and releases the lock.
    assert (await (await company_executor(system)).execute(claimed, db))["status"] == "success"
    saved = await _call(db, "get_schedule", routine["id"])
    assert saved["locked_by"] is None and saved["updated_at"] == edit_time
    assert saved["name"].endswith("edited mid-run")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "cause,reason",
    [
        ("endpoint_drift", "endpoint_drift:/agents/other/runs!=agent:writer"),
        ("invalid_cron", None),
    ],
)
async def test_automatic_disable_leaves_routine_updated_at(system, clock, cause, reason):
    client, db, _, _, _ = system
    routine = await create_routine(client, cron_expr="0 * * * *")
    if cause == "endpoint_drift":
        await _call(db, "update_schedule", routine["id"], endpoint="/agents/other/runs")
    elif cause == "invalid_cron":
        await _call(db, "update_schedule", routine["id"], cron_expr="not a cron")
    claimed = await claim_routine(db, routine["id"])
    edited = await stored_updated_at(db, routine["id"])
    clock[0] += 1000
    await (await company_executor(system)).execute(claimed, db)
    saved = await _call(db, "get_schedule", routine["id"])
    assert saved["enabled"] is False and saved["disabled_reason"] == reason
    assert saved["locked_by"] is None
    assert saved["updated_at"] == edited


@pytest.mark.asyncio
async def test_target_archive_cascade_leaves_routine_updated_at(system, clock):
    client, db, _, _, _ = system
    routine = await create_routine(client)
    ordinary = await ScheduleManager(db).acreate(name="ordinary", cron="0 * * * *", endpoint="/agents/writer/runs")
    legacy = Schedule(
        id="legacy",
        name="legacy",
        cron_expr="",
        endpoint="/agents/writer/runs",
        managed_by="company",
        target_type="agent",
        target_id="writer",
    )
    await _call(db, "create_schedule", legacy.to_dict())
    edited = await stored_updated_at(db, routine["id"])
    clock[0] += 1000
    reason = "target_archived:agent:writer"
    assert await _call(db, "disable_schedules_for_target", "agent", "writer", reason=reason) == 3
    saved = await _call(db, "get_schedule", routine["id"])
    assert saved["enabled"] is False and saved["disabled_reason"] == reason
    assert saved["updated_at"] == edited
    assert await stored_updated_at(db, "legacy") is None
    assert await stored_updated_at(db, ordinary.id) == clock[0]


@pytest.mark.asyncio
async def test_release_and_update_still_stamp_ordinary_schedules(system, clock):
    _, db, _, _, _ = system
    ordinary = await ScheduleManager(db).acreate(name="ordinary", cron="0 * * * *", endpoint="/agents/writer/runs")
    await _call(db, "update_schedule", ordinary.id, next_run_at=1)
    claimed = await _call(db, "claim_due_schedule", "worker")
    assert claimed["id"] == ordinary.id
    clock[0] += 1000
    assert await _call(
        db, "release_schedule", ordinary.id, next_run_at=2, worker_id="worker", locked_at=claimed["locked_at"]
    )
    assert await stored_updated_at(db, ordinary.id) == clock[0]
    clock[0] += 1000
    await _call(db, "update_schedule", ordinary.id, enabled=False)
    assert await stored_updated_at(db, ordinary.id) == clock[0]


async def seed_routines(client, db, rows):
    """Store routines of one Goal with fixed timestamps, as {id: (created_at, updated_at)} or {id: fields}."""
    template = await create_routine(client)
    stored = await _call(db, "get_schedule", template["id"])
    goal_id = stored["payload"]["metadata"]["goal_id"]
    assert await _call(db, "delete_schedule", template["id"])
    for routine_id, fields in rows.items():
        if isinstance(fields, tuple):
            fields = {"created_at": fields[0], "updated_at": fields[1]}
        name = goal_id + "." + routine_id
        await _call(db, "create_schedule", {**stored, "id": routine_id, "name": name, **fields})
    return goal_id


async def listed_ids(client, **params):
    """Walk every page of one item and return (ids, total_count)."""
    ids, page = [], 1
    while True:
        response = await client.get("/company/routines", params={**params, "limit": 1, "page": page})
        assert response.status_code == 200, response.text
        body = response.json()
        ids += [row["id"] for row in body["data"]]
        if page >= body["meta"]["total_pages"]:
            return ids, body["meta"]["total_count"]
        page += 1


@pytest.mark.asyncio
async def test_routine_sorting_precedes_paging(system):
    client, db, _, _, _ = system
    # Creation order differs from update order; one NULL updated_at; two pairs of equal timestamps.
    goal_id = await seed_routines(
        client,
        db,
        {
            "r-a": (100, 500),
            "r-b": (200, 300),
            "r-c": (300, None),
            "r-d": (400, 400),
            "r-e": (400, 400),
        },
    )
    other = await create_routine(client)
    ordinary = await ScheduleManager(db).acreate(name="ordinary", cron="0 * * * *", endpoint="/agents/writer/runs")
    expected = {
        ("created_at", "desc"): ["r-e", "r-d", "r-c", "r-b", "r-a"],
        ("created_at", "asc"): ["r-a", "r-b", "r-c", "r-d", "r-e"],
        ("updated_at", "desc"): ["r-a", "r-e", "r-d", "r-c", "r-b"],
        ("updated_at", "asc"): ["r-b", "r-c", "r-d", "r-e", "r-a"],
    }
    for (sort_by, sort_order), ids in expected.items():
        found = await listed_ids(client, goal_id=goal_id, sort_by=sort_by, sort_order=sort_order)
        assert found == (ids, 5), (sort_by, sort_order)
    # A single parameter takes the other one's default.
    assert await listed_ids(client, goal_id=goal_id) == (expected[("created_at", "desc")], 5)
    updated = await listed_ids(client, goal_id=goal_id, sort_by="updated_at")
    assert updated == (expected[("updated_at", "desc")], 5)
    assert await listed_ids(client, goal_id=goal_id, sort_order="asc") == (expected[("created_at", "asc")], 5)
    # Filtering happens before counting; ordinary schedules never appear.
    everything, total = await listed_ids(client, sort_by="created_at", sort_order="asc")
    assert total == 6 and everything[:5] == expected[("created_at", "asc")] and everything[5] == other["id"]
    assert ordinary.id not in everything
    assert await listed_ids(client, goal_id=other["payload"]["metadata"]["goal_id"]) == ([other["id"]], 1)
    for bad in ({"sort_by": "name"}, {"sort_order": "sideways"}):
        assert (await client.get("/company/routines", params=bad)).status_code == 422


@pytest.mark.asyncio
async def test_routine_sorting_by_next_run_schedule_type_and_enabled(system):
    client, db, _, _, _ = system
    hourly = "0 * * * *"
    # Creation order differs from id order, so ties show which one breaks them.
    goal_id = await seed_routines(
        client,
        db,
        {
            "r-a": {"created_at": 500, "cron_expr": hourly, "enabled": True, "next_run_at": 1000},
            "r-b": {"created_at": 200, "cron_expr": hourly, "enabled": True, "next_run_at": 1000},
            # Paused: its stored next run doesn't count.
            "r-c": {"created_at": 400, "cron_expr": hourly, "enabled": False, "next_run_at": 500},
            "r-d": {"created_at": 300, "cron_expr": "", "enabled": True, "next_run_at": None},
            "r-e": {"created_at": 100, "cron_expr": hourly, "enabled": True, "next_run_at": 2000},
        },
    )
    expected = {
        # Routines without a next run come last in both directions.
        ("next_run_at", "asc"): ["r-b", "r-a", "r-e", "r-d", "r-c"],
        ("next_run_at", "desc"): ["r-e", "r-a", "r-b", "r-c", "r-d"],
        # Ties fall back to creation time in the same direction.
        ("schedule_type", "asc"): ["r-d", "r-e", "r-b", "r-c", "r-a"],
        ("schedule_type", "desc"): ["r-a", "r-c", "r-b", "r-e", "r-d"],
        ("enabled", "asc"): ["r-c", "r-e", "r-b", "r-d", "r-a"],
        ("enabled", "desc"): ["r-a", "r-d", "r-b", "r-e", "r-c"],
    }
    for (sort_by, sort_order), ids in expected.items():
        found = await listed_ids(client, goal_id=goal_id, sort_by=sort_by, sort_order=sort_order)
        assert found == (ids, 5), (sort_by, sort_order)


@pytest.mark.asyncio
async def test_execution_keeps_routine_order_and_edit_changes_it(system, clock):
    client, db, _, _, _ = system
    older = await create_routine(client, cron_expr="0 * * * *")
    clock[0] += 100
    newer = await create_routine(client, cron_expr="0 * * * *")

    async def order(sort_by):
        response = await client.get("/company/routines", params={"sort_by": sort_by})
        return [row["id"] for row in response.json()["data"]]

    clock[0] += 100
    claimed = await claim_routine(db, older["id"])
    clock[0] += 100
    assert (await client.patch("/company/routines/" + newer["id"], json={"name": "edited"})).status_code == 200
    assert await order("updated_at") == [newer["id"], older["id"]]
    # Running the older routine must not lift it above the one edited before the run.
    clock[0] += 1000
    assert (await (await routine_executor(system)).execute(claimed, db))["status"] == "success"
    assert await order("updated_at") == [newer["id"], older["id"]]
    clock[0] += 1000
    assert (await client.patch("/company/routines/" + older["id"], json={"name": "edited"})).status_code == 200
    assert await order("updated_at") == [older["id"], newer["id"]]
    assert await order("created_at") == [newer["id"], older["id"]]


@pytest.mark.asyncio
async def test_stale_routine_editor_cannot_replace_newer_work(system):
    client, db, _, _, _ = system
    routine = await create_routine(client)
    row = await _call(db, "get_schedule", routine["id"])
    condition = routine_write_condition(row)
    fresh = {**row["payload"], "message": "Use the revised instructions."}
    assert await _call(db, "update_schedule", row["id"], expected_routine=condition, payload=fresh)
    assert await _call(db, "update_schedule", row["id"], expected_routine=condition, payload=row["payload"]) is None
    assert (await _call(db, "get_schedule", row["id"]))["payload"] == fresh


@pytest.mark.asyncio
async def test_deployment_adopts_releases_and_readopts_children_independently(system, monkeypatch):
    from agno.company import Goal, Routine, Source

    client, db, worker, os, _ = system
    warnings = []
    monkeypatch.setattr("agno.utils.log.log_warning", warnings.append)
    routine = Routine(
        name="hourly", executor_type="agent", executor_id="writer", instructions="Scan bugs", cron="0 * * * *"
    )
    source = Source(id="issues", type="github", reference="org/sdk", config={"days": 3})
    goal = Goal(id="triage", name="Triage", sources=[source], routines=[routine])

    async def deploy(declaration):
        return await arehydrate_goal(db, declaration, registry=os.registry, agent_os=os, trusted=True)

    seeded = await deploy(goal)
    (routine_id,) = seeded["metadata"]["routine_ids"]
    path = "/company/routines/" + routine_id
    worker.authorization_app.state.scheduler_executor = await routine_executor(system)
    assert (await client.post(path + "/trigger")).status_code == 200
    paused = (await client.post(path + "/pause")).json()
    assert paused["last_run"]["status"] == "success"
    changed_source = source.model_copy(update={"reference": "org/next", "config": {"days": 5}})
    changed_routine = routine.model_copy(update={"instructions": "Review regressions", "cron": "30 * * * *"})
    changed = goal.model_copy(update={"sources": [changed_source], "routines": [changed_routine]})
    await deploy(changed)
    assert (await _call(db, "get_source", "issues"))["reference"] == "org/sdk"
    assert (await _call(db, "get_schedule", routine_id))["cron_expr"] == "0 * * * *"
    # Adopt the installed, seed-only declaration. A customized reader stays customized.
    assert (await client.patch("/company/sources/issues", json={"config": {"days": 2}})).status_code == 200
    managed = goal.model_copy(update={"sync_on_deploy": True})
    await deploy(managed)
    changed.sync_on_deploy = True
    await deploy(changed)
    schedule = await _call(db, "get_schedule", routine_id)
    assert (schedule["cron_expr"], schedule["enabled"], schedule["next_run_at"]) == ("30 * * * *", False, None)
    assert schedule["payload"]["message"].endswith("Review regressions")
    assert (await client.get(path)).json()["last_run"] == paused["last_run"]
    stored_source = await _call(db, "get_source", "issues")
    assert stored_source["config"]["days"] == 2 and stored_source["reference"] == "org/next"
    assert any("triage" in w and "issues" in w and "config" in w for w in warnings)
    # Removing both declarations keeps the rows, linkage, run history and reader revisions.
    empty = managed.model_copy(update={"sources": [], "routines": []})
    assert (await deploy(empty))["metadata"]["routine_ids"] == [routine_id]
    assert await _call(db, "get_schedule", routine_id) == schedule
    assert await _call(db, "get_source", "issues") == stored_source
    # A removed declaration has relinquished its baseline. A later return with different code
    # adopts both rows again, even when the saved field still equals its old declaration.
    await deploy(managed)
    assert await _call(db, "get_schedule", routine_id) == schedule
    assert await _call(db, "get_source", "issues") == stored_source


@pytest.mark.asyncio
async def test_deploy_retries_an_executor_change_after_the_run_finishes(system):
    from agno.company import Goal, Routine
    from agno.db.schemas.scheduler import ScheduleRun

    _, db, _, os, _ = system
    routine = Routine(name="triage", executor_type="agent", executor_id="writer", instructions="Review issues.")
    goal = Goal(id="triage", name="Triage", routines=[routine], sync_on_deploy=True)

    async def deploy(declaration):
        return await arehydrate_goal(db, declaration, registry=os.registry, agent_os=os, trusted=True)

    (sid,) = (await deploy(goal))["metadata"]["routine_ids"]
    run = ScheduleRun(id="running", schedule_id=sid, triggered_at=int(time.time()))
    await _call(db, "create_schedule_run", run.to_dict())
    changed = routine.model_copy(update={"executor_type": "team", "executor_id": "editors", "cron": "0 * * * *"})
    goal = goal.model_copy(update={"routines": [changed]})
    await deploy(goal)
    saved = await _call(db, "get_schedule", sid)
    assert saved["target_id"] == "writer" and saved["cron_expr"] == changed.cron
    await _call(db, "update_schedule_run", run.id, status="success")
    await deploy(goal)
    saved = await _call(db, "get_schedule", sid)
    assert (saved["endpoint"], saved["target_type"], saved["target_id"]) == ("/teams/editors/runs", "team", "editors")
    assert (await _call(db, "get_schedule_run", run.id))["status"] == "success"


@pytest.mark.asyncio
async def test_claimed_routine_keeps_its_executor_and_releases_to_the_new_cadence(system):
    from agno.company import Goal, Routine
    from agno.scheduler.cron import next_run_for

    _, db, _, os, _ = system
    old = Routine(name="scan", executor_type="agent", executor_id="writer", instructions="Review.", cron="0 0 1 1 *")
    goal = Goal(id="triage", name="Triage", routines=[old], sync_on_deploy=True)
    row = await arehydrate_goal(db, goal, registry=os.registry, trusted=True)
    (sid,) = row["metadata"]["routine_ids"]
    await _call(db, "update_schedule", sid, next_run_at=1)
    claimed = await _call(db, "claim_due_schedule", "worker")
    assert claimed["id"] == sid
    # No history row exists yet. Dispatch and cancellation must still agree on the target.
    new = old.model_copy(update={"executor_type": "team", "executor_id": "editors", "cron": "* * * * *"})
    changed = goal.model_copy(update={"routines": [new]})
    await arehydrate_goal(db, changed, registry=os.registry, trusted=True)
    current = await _call(db, "get_schedule", sid)
    assert current["endpoint"] == claimed["endpoint"]
    assert current["cron_expr"] == new.cron
    due = current["next_run_at"]
    assert claimed["locked_at"] < due <= int(time.time()) + 60
    released = await _call(
        db,
        "release_schedule",
        sid,
        next_run_at=next_run_for(claimed["cron_expr"], claimed["timezone"]),
        worker_id=claimed["locked_by"],
        locked_at=claimed["locked_at"],
    )
    assert released
    await arehydrate_goal(db, changed, registry=os.registry, trusted=True)
    current = await _call(db, "get_schedule", sid)
    assert current["endpoint"] == "/teams/editors/runs" and current["next_run_at"] == due
    assert current["locked_by"] is None


@pytest.mark.asyncio
async def test_archived_children_apply_pending_declaration_after_restore(system):
    from agno.company import Goal, Routine, Source

    client, db, _, os, _ = system
    routine = Routine(name="scan", executor_type="agent", executor_id="writer", instructions="Review.")
    source = Source(id="feed", type="github", reference="org/old")
    goal = Goal(id="triage", name="Triage", routines=[routine], sources=[source], sync_on_deploy=True)

    async def deploy():
        return await arehydrate_goal(db, goal, registry=os.registry, trusted=True)

    (sid,) = (await deploy())["metadata"]["routine_ids"]
    path = "/company/routines/" + sid
    assert (await client.post(path + "/archive")).status_code == 200
    assert (await client.post("/company/sources/feed/archive")).status_code == 200
    goal.routines = [routine.model_copy(update={"instructions": "Review regressions."})]
    goal.sources = [source.model_copy(update={"reference": "org/new"})]
    await deploy()
    assert (await client.get(path)).status_code == 404
    assert (await client.post(path + "/restore")).status_code == 200
    assert (await client.post("/company/sources/feed/restore")).status_code == 200
    await deploy()
    assert (await _call(db, "get_schedule", sid))["payload"]["message"].endswith("Review regressions.")
    assert (await _call(db, "get_source", "feed"))["reference"] == "org/new"


@pytest.mark.asyncio
async def test_manual_trigger_racing_deploy_reserves_selected_target(system, monkeypatch):
    from agno.company import Goal, Routine

    client, db, worker, os, _ = system
    routine = Routine(name="scan", executor_type="agent", executor_id="writer", instructions="Review.")
    goal = Goal(id="triage", name="Triage", routines=[routine], sync_on_deploy=True)
    (sid,) = (await arehydrate_goal(db, goal, registry=os.registry, trusted=True))["metadata"]["routine_ids"]
    path = "/company/routines/" + sid + "/trigger"
    goal.routines = [routine.model_copy(update={"executor_type": "team", "executor_id": "editors"})]
    executor = CompanyScheduleExecutor(
        company_db=db, schedule_db=db, base_url="http://test", internal_service_token="test"
    )
    worker.authorization_app.state.scheduler_executor = executor
    original = executor.execute
    dispatch = AsyncMock(return_value={"status": "success"})
    monkeypatch.setattr(executor, "_call_endpoint", dispatch)

    async def deploy_before_history(*args, **kwargs):
        await arehydrate_goal(db, goal, registry=os.registry, trusted=True)
        return await original(*args, **kwargs)

    monkeypatch.setattr(executor, "execute", deploy_before_history)
    stale = await client.post(path)
    assert stale.status_code == 409, stale.text
    dispatch.assert_not_awaited()

    # In the reverse ordering, a running-history row is visible before bootstrap can move the target.
    async def deploy_during_dispatch(selected):
        goal.routines = [routine]
        await arehydrate_goal(db, goal, registry=os.registry, trusted=True)
        saved = await _call(db, "get_schedule", sid)
        assert saved["endpoint"] == selected.endpoint == "/teams/editors/runs"
        return {"status": "success"}

    dispatch.side_effect = deploy_during_dispatch
    fresh = await client.post(path)
    assert fresh.status_code == 200, fresh.text
    assert fresh.json()["status"] == "success"
    dispatch.assert_awaited_once()
    await arehydrate_goal(db, goal, registry=os.registry, trusted=True)
    assert (await _call(db, "get_schedule", sid))["endpoint"] == "/agents/writer/runs"


@pytest.mark.asyncio
@pytest.mark.parametrize("recorded_baseline", [False, True], ids=["first-opt-in", "baseline-row-deleted"])
async def test_render_issue_triage_adopts_daily_cadence_once(system, recorded_baseline):
    from datetime import datetime, timezone

    from agno.company import Goal, Routine
    from agno.company.bootstrap import _start_company

    client, db, worker, os, _ = system
    hourly = Routine(
        name="agno-issue-intake",
        executor_type="agent",
        executor_id="writer",
        instructions="Review all issues.",
        cron="0 * * * *",
    )
    goal = Goal(id="agno-issue-triage", name="Issue triage", objective="Review all issues.", routines=[hourly])
    os.company.goals = [goal]
    await _start_company(os)
    (sid,) = (await _call(db, "get_goal", goal.id))["metadata"]["routine_ids"]
    path = "/company/routines/" + sid
    worker.authorization_app.state.scheduler_executor = await routine_executor(system)
    assert (await client.post(path + "/trigger")).status_code == 200
    history = await _call(db, "get_schedule_runs", sid)
    assert history[1] == 1
    extra = await client.post(
        "/company/routines",
        json={
            "goal_id": goal.id,
            "name": "customer-triage",
            "instructions": "Read escalations.",
            "executor_type": "agent",
            "executor_id": "writer",
        },
    )
    assert extra.status_code == 201, extra.text
    extra_id = extra.json()["id"]
    extra_source = await client.post(
        "/company/sources",
        json={
            "goal_id": goal.id,
            "type": "github",
            "reference": "org/customer-escalations",
        },
    )
    assert extra_source.status_code == 201, extra_source.text
    source_id = extra_source.json()["id"]

    daily = hourly.model_copy(
        update={"cron": "0 8 * * *", "timezone": "UTC", "instructions": "Propose at most two Tasks."}
    )
    goal = goal.model_copy(
        update={
            "objective": "Propose at most two Tasks per UTC day.",
            "routines": [daily],
            "sync_on_deploy": True,
        }
    )
    os.company.goals = [goal]
    if recorded_baseline:
        # A baseline that already records the daily declaration reads the hourly row as an operator's choice.
        from agno.company.routines import _routine_message

        declarations = await _call(db, "_get_table_on_first_use", "goal_declarations", db.goal_declarations_table_name)
        insert = declarations.insert().values(
            goal_id=goal.id,
            baseline={
                "name": goal.name,
                "objective": goal.objective,
                "routines": {
                    sid: {
                        "template": None,
                        "executor": "/agents/writer/runs",
                        "cron": daily.cron,
                        "timezone": daily.timezone,
                        "instructions": _routine_message(goal.id, daily.instructions),
                    }
                },
            },
        )
        if isinstance(db, AsyncBaseDb):
            async with db.async_session_factory.begin() as session:
                await session.execute(insert)
        else:
            with db.Session() as session, session.begin():
                session.execute(insert)
        await _start_company(os)
        assert (await _call(db, "get_schedule", sid))["cron_expr"] == hourly.cron
        assert (await _call(db, "get_goal", goal.id))["objective"] == "Review all issues."
        other = Goal(id="other", name="Other", objective="Other declaration", sync_on_deploy=True)
        await arehydrate_goal(db, other, trusted=True)
        await _call(db, "update_goal", other.id, objective="Operator edit")
        os.company.goals = [other, goal]
        # Without its baseline row, the next start is this Goal's first opt-in. Other Goals keep theirs.
        delete = declarations.delete().where(declarations.c.goal_id == goal.id)
        if isinstance(db, AsyncBaseDb):
            async with db.async_session_factory.begin() as session:
                await session.execute(delete)
        else:
            with db.Session() as session, session.begin():
                session.execute(delete)
    await _start_company(os)
    if recorded_baseline:
        assert (await _call(db, "get_goal", "other"))["objective"] == "Operator edit"

    saved = await _call(db, "get_goal", goal.id)
    assert saved["objective"] == goal.objective
    assert sorted(saved["metadata"]["routine_ids"]) == sorted([sid, extra_id])
    assert (await _call(db, "get_source", source_id))["reference"] == "org/customer-escalations"
    schedule = await _call(db, "get_schedule", sid)
    assert schedule["cron_expr"] == daily.cron and schedule["timezone"] == "UTC"
    assert datetime.fromtimestamp(schedule["next_run_at"], timezone.utc).strftime("%H:%M") == "08:00"
    assert schedule["payload"]["message"].endswith(daily.instructions)
    assert await _call(db, "get_schedule_runs", sid) == history
    await _start_company(os)
    assert await _call(db, "get_schedule", sid) == schedule

    assert (
        await client.patch("/company/goals/" + goal.id, json={"objective": "Only billing issues."})
    ).status_code == 200
    assert (await client.patch(path, json={"cron": "0 9 * * *", "instructions": "Review billing."})).status_code == 200
    edited = await _call(db, "get_schedule", sid)
    await _start_company(os)
    assert (await _call(db, "get_goal", goal.id))["objective"] == "Only billing issues."
    assert await _call(db, "get_schedule", sid) == edited


@pytest.mark.asyncio
async def test_deploy_syncs_skills_with_their_instructions(system):
    from agno.company import Goal, Routine

    client, db, _, os, _ = system
    routine = Routine(
        name="scan", template="intake", instructions="Review.", executor_type="agent", executor_id="writer"
    )
    goal = Goal(id="triage", name="Triage", routines=[routine], sync_on_deploy=True)

    async def deploy(**changes):
        goal.routines = [routine.model_copy(update=changes)]
        row = await arehydrate_goal(db, goal, registry=os.registry, trusted=True)
        (sid,) = row["metadata"]["routine_ids"]
        return await _call(db, "get_schedule", sid)

    original = await deploy()
    assert "skills" not in original["payload"]["metadata"]
    selected = await deploy(template=None, skills=["scan-sources"])
    assert selected["id"] == original["id"]
    assert selected["payload"]["metadata"]["skills"] == ["scan-sources"]
    assert selected["payload"]["metadata"]["template"] is None
    assert "list_goal_sources" in selected["payload"]["message"]
    assert (await deploy())["payload"] == original["payload"]

    selected = await deploy(template=None, skills=["propose-task"])
    edited = await client.patch("/company/routines/" + selected["id"], json={"instructions": "Check releases."})
    assert edited.status_code == 200, edited.text
    redeployed = await deploy(template=None, skills=["scan-sources"])
    assert redeployed["payload"]["message"] == edited.json()["payload"]["message"]
    assert redeployed["payload"]["metadata"]["skills"] == ["propose-task"]


@pytest.mark.asyncio
async def test_conflicted_template_migration_keeps_intake_and_human_edit(system):
    from agno.company import Goal, Routine

    client, db, _, os, _ = system
    routine = Routine(name="daily", template="intake", executor_type="agent", executor_id="writer")
    goal = Goal(id="triage", name="Triage", routines=[routine], sync_on_deploy=True)
    row = await arehydrate_goal(db, goal, registry=os.registry, trusted=True)
    (sid,) = row["metadata"]["routine_ids"]
    edited = await client.patch("/company/routines/" + sid, json={"instructions": "Track release blockers."})
    assert edited.status_code == 200, edited.text

    goal.routines = [
        routine.model_copy(update={"template": None, "skills": ["scan-sources", "propose-task"], "cron": "0 9 * * *"})
    ]
    for _ in range(2):
        await arehydrate_goal(db, goal, registry=os.registry, trusted=True)
        saved = await _call(db, "get_schedule", sid)
        assert saved["payload"]["metadata"]["template"] == "intake"
        assert "skills" not in saved["payload"]["metadata"]
        assert saved["payload"]["message"] == edited.json()["payload"]["message"]
        assert saved["cron_expr"] == "0 9 * * *"


@pytest.mark.asyncio
async def test_instructions_only_adoption_preserves_installed_skills_and_template(system):
    from agno.company import Goal, Routine
    from agno.company.routines import load_routine_skills

    client, db, _, os, _ = system
    goal = Goal(id="triage", name="Triage")

    async def deploy(instructions, **selection):
        goal.routines = [
            Routine(name="daily", executor_type="agent", executor_id="writer", instructions=instructions, **selection)
        ]
        row = await arehydrate_goal(db, goal, registry=os.registry, trusted=True)
        (sid,) = row["metadata"]["routine_ids"]
        return await _call(db, "get_schedule", sid)

    await deploy("Original.", template="summary", skills=["scan-sources"])
    goal.sync_on_deploy = True
    skill = load_routine_skills().get_skill("scan-sources").instructions
    for instructions in ("Adopt.", "Update.", "Update."):
        saved = await deploy(instructions)
        metadata = saved["payload"]["metadata"]
        assert (metadata["template"], metadata["skills"], metadata["instructions"]) == (
            "summary",
            ["scan-sources"],
            instructions,
        )
        assert saved["payload"]["message"] == f'Operate only on Goal "triage".\n\n{skill}\n\n{instructions}'

    edited = await client.patch("/company/routines/" + saved["id"], json={"instructions": "Human edit."})
    assert edited.status_code == 200
    assert (await deploy("New declaration."))["payload"]["message"] == edited.json()["payload"]["message"]


@pytest.mark.asyncio
async def test_adopted_legacy_template_can_migrate_to_skills(system):
    from agno.company import Goal, Routine
    from agno.company.routines import load_routine_skills

    _, db, _, os, _ = system
    goal = Goal(id="triage", name="Triage")

    async def deploy(**definition):
        goal.routines = [Routine(name="daily", executor_type="agent", executor_id="writer", **definition)]
        row = await arehydrate_goal(db, goal, registry=os.registry, trusted=True)
        (sid,) = row["metadata"]["routine_ids"]
        return await _call(db, "get_schedule", sid)

    original = await deploy(template="intake")
    goal.sync_on_deploy = True
    instructions = "Track releases."
    adopted = await deploy(instructions=instructions)
    assert adopted["id"] == original["id"]
    assert adopted["payload"]["metadata"] == original["payload"]["metadata"]
    preamble = 'Operate only on Goal "triage".'
    assert adopted["payload"]["message"] == f"{preamble}\n\n{instructions}"

    skill = load_routine_skills().get_skill("propose-task").instructions
    for _ in range(2):
        migrated = await deploy(instructions=instructions, skills=["propose-task"])
        assert migrated["id"] == original["id"]
        metadata = migrated["payload"]["metadata"]
        assert metadata["template"] is None
        assert metadata["skills"] == ["propose-task"]
        assert metadata["instructions"] == instructions
        assert migrated["payload"]["message"] == f"{preamble}\n\n{skill}\n\n{instructions}"
