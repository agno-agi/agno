"""Heartbeat routes consume scheduler behavior and preserve bounded authority."""

import json
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.company import Goal, Routine
from agno.company.manager import CompanyManager
from agno.company.routines import _RoutineAuthorization, load_routine_skills
from agno.db.schemas.scheduler import Schedule
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, CompanyConfig, OSManager
from agno.os.authz.run_context import restore_authorization
from agno.run.authorization import AUTHORIZATION_HEADER, authorization_scope
from agno.scheduler.executor import ScheduleExecutor


@pytest.fixture
def system(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "company.db"))
    agent = Agent(id="reader", telemetry=False)
    os = AgentOS(db=db, agents=[agent], company=CompanyConfig(), telemetry=False)
    with TestClient(os.get_app()) as client:
        yield client, os, db
    db.close()


def test_routine_scheduler_wrappers(system):
    client, os, db = system
    goal = client.post("/company/goals", json={"name": "Docs"}).json()
    body = dict(
        goal_id=goal["id"],
        name="intake",
        template="intake",
        executor_type="agent",
        executor_id="reader",
        cron_expr="0 * * * *",
    )
    response = client.post("/company/routines", json=body)
    assert response.status_code == 201, response.text
    row = response.json()
    assert row["managed_by"] == "company"
    assert row["target_id"] == "reader"
    assert row["payload"]["metadata"] == {
        "goal_id": goal["id"],
        "template": "intake",
        "auto_accept": False,
        "routine_origin": "caller",
    }
    assert row["payload"]["message"].endswith(load_routine_skills().get_skill("intake").instructions)
    assert db.get_goal(goal["id"])["metadata"]["routine_ids"] == [row["id"]]
    path = "/company/routines/" + row["id"]
    assert client.post(path + "/pause").json()["enabled"] is False
    assert client.post(path + "/resume").json()["enabled"] is True
    assert client.patch(path, json={"instructions": "Check quietly"}).status_code == 200
    message = db.get_schedule(row["id"])["payload"]["message"]
    assert goal["id"] in message and message.endswith("Check quietly")
    assert client.patch(path, json={"auto_accept": True}).status_code == 422
    assert client.get(path + "/runs").json()["meta"]["total_count"] == 0
    assert len(client.get("/company/routines").json()["data"]) == 1


def test_config_lists_routine_skills_for_selection(system):
    client, _, _ = system
    response = client.get("/config")
    assert response.status_code == 200, response.text
    skills = response.json()["company"]["routine_skills"]
    # Templates are skills too, but a Routine cannot select them.
    assert [skill["name"] for skill in skills] == ["scan-sources", "report-finding", "propose-task"]
    library = load_routine_skills()
    for skill in skills:
        assert skill == {"name": skill["name"], "description": library.get_skill(skill["name"]).description}
    goal = client.post("/company/goals", json={"name": "Docs"}).json()
    body = dict(
        goal_id=goal["id"],
        name="watch",
        skills=[skill["name"] for skill in skills],
        executor_type="agent",
        executor_id="reader",
    )
    assert client.post("/company/routines", json=body).status_code == 201


def test_routine_archive_restore_and_delete(system):
    client, _, db = system
    goal = client.post("/company/goals", json={"name": "Docs"}).json()
    body = dict(goal_id=goal["id"], name="review", executor_type="agent", executor_id="reader", instructions="Review")
    routine_id = client.post("/company/routines", json=body).json()["id"]
    path = "/company/routines/" + routine_id
    archived = client.post(path + "/archive")
    assert archived.status_code == 200, archived.text
    assert archived.json()["deleted_at"] is not None and archived.json()["enabled"] is False
    links = lambda: client.get("/company/goals/" + goal["id"]).json()["metadata"].get("routine_ids", [])  # noqa: E731
    assert routine_id not in links()
    assert client.get(path).status_code == 404
    assert client.post(path + "/archive").status_code == 404
    assert client.get("/company/routines").json()["meta"]["total_count"] == 0
    assert client.get("/company/routines", params={"include_deleted": True}).json()["meta"]["total_count"] == 1
    restored = client.post(path + "/restore")
    assert restored.status_code == 200, restored.text
    # An on-demand Routine comes back enabled; it has no schedule to pause.
    assert restored.json()["deleted_at"] is None and restored.json()["enabled"] is True
    assert routine_id in links()
    assert client.post(path + "/restore").json()["detail"] == "Routine is not archived"
    assert client.delete(path).status_code == 204
    assert client.get(path, params={"include_deleted": True}).status_code == 404
    assert routine_id not in client.get("/company/goals/" + goal["id"]).json()["metadata"].get("routine_ids", [])


def test_routine_delete_requires_admin(tmp_path):
    import jwt

    from agno.os.config import AuthorizationConfig

    secret = "company-routine-delete-secret"
    db = SqliteDb(db_file=str(tmp_path / "routine-delete.db"))
    os = AgentOS(
        id="routine-delete",
        db=db,
        agents=[Agent(id="reader", db=db, telemetry=False)],
        company=CompanyConfig(),
        telemetry=False,
        authorization=True,
        authorization_config=AuthorizationConfig(verification_keys=[secret], algorithm="HS256"),
    )

    def headers(scopes):
        return {
            "Authorization": "Bearer "
            + jwt.encode({"sub": "owner", "aud": "routine-delete", "scopes": scopes}, secret, algorithm="HS256")
        }

    admin = headers(["agent_os:admin"])
    deleter = headers(["routines:delete", "schedules:delete"])
    with TestClient(os.get_app()) as client:
        goal = client.post("/company/goals", json={"name": "Docs"}, headers=admin).json()
        body = dict(
            goal_id=goal["id"], name="review", executor_type="agent", executor_id="reader", instructions="Review"
        )
        path = "/company/routines/" + client.post("/company/routines", json=body, headers=admin).json()["id"]
        denied = client.delete(path, headers=deleter)
        assert denied.status_code == 403, denied.text
        assert client.post(path + "/archive", headers=deleter).status_code == 200
        assert client.delete(path, headers=deleter).status_code == 403
        assert client.delete(path, headers=admin).status_code == 204
        assert client.get(path, params={"include_deleted": True}, headers=admin).status_code == 404


def test_routine_cancel_stops_the_running_run(system):
    import time

    from agno.run.cancel import is_cancelled

    client, _, db = system
    goal = client.post("/company/goals", json={"name": "Docs"}).json()
    body = dict(goal_id=goal["id"], name="review", executor_type="agent", executor_id="reader", instructions="Review")
    routine_id = client.post("/company/routines", json=body).json()["id"]
    path = "/company/routines/" + routine_id
    assert client.post(path + "/cancel").status_code == 409
    db.create_schedule_run(
        {
            "id": "schedule-run",
            "schedule_id": routine_id,
            "attempt": 1,
            "triggered_at": int(time.time()),
            "status": "running",
            "run_id": "routine-run",
            "session_id": "routine-session",
            "created_at": int(time.time()),
        }
    )
    assert client.post(path + "/archive").status_code == 409
    response = client.post(path + "/cancel")
    assert response.status_code == 200, response.text
    assert is_cancelled("routine-run")
    # The run no longer exists, so no executor is left to settle this row and the cancel records it.
    assert db.get_schedule_run("schedule-run")["status"] == "cancelled"
    response = client.post(path + "/cancel")
    assert response.status_code == 409
    assert response.json()["detail"] == "Routine has no running run"
    assert client.post(path + "/archive").status_code == 200


def test_routine_run_past_its_deadline_stops_blocking(system):
    client, _, db = system
    goal = client.post("/company/goals", json={"name": "Docs"}).json()
    body = dict(goal_id=goal["id"], name="review", executor_type="agent", executor_id="reader", instructions="Review")
    routine_id = client.post("/company/routines", json=body).json()["id"]
    path = "/company/routines/" + routine_id
    db.create_schedule_run(
        {
            "id": "stale-schedule-run",
            "schedule_id": routine_id,
            "attempt": 1,
            "triggered_at": 1,
            "status": "running",
            "run_id": "stale-routine-run",
            "session_id": "routine-session",
            "created_at": 1,
        }
    )
    # The scheduler stopped waiting for this run long ago, so it blocks nothing even without a cancel.
    assert client.patch(path, json={"executor_id": "reader"}).status_code == 200
    assert client.post(path + "/archive").status_code == 200
    assert client.post(path + "/restore").status_code == 200
    assert client.post(path + "/cancel").status_code == 200
    assert db.get_schedule_run("stale-schedule-run")["status"] == "cancelled"


def test_routine_cancel_leaves_a_live_run_to_its_executor(system):
    import time

    from agno.run.agent import RunOutput
    from agno.run.base import RunStatus
    from agno.run.cancel import is_cancelled
    from agno.session import AgentSession

    client, _, db = system
    goal = client.post("/company/goals", json={"name": "Docs"}).json()
    body = dict(goal_id=goal["id"], name="review", executor_type="agent", executor_id="reader", instructions="Review")
    routine_id = client.post("/company/routines", json=body).json()["id"]
    path = "/company/routines/" + routine_id
    now = int(time.time())
    run = RunOutput(
        run_id="live-routine-run", agent_id="reader", session_id="routine-session", status=RunStatus.running
    )
    db.upsert_session(AgentSession(session_id="routine-session", agent_id="reader"))
    db.upsert_run(run, session_id="routine-session")
    db.create_schedule_run(
        {
            "id": "live-schedule-run",
            "schedule_id": routine_id,
            "attempt": 1,
            "triggered_at": now,
            "status": "running",
            "run_id": "live-routine-run",
            "session_id": "routine-session",
            "created_at": now,
        }
    )
    response = client.post(path + "/cancel")
    assert response.status_code == 200, response.text
    assert is_cancelled("live-routine-run")
    # The run is still executing, so the row stays running until its executor stops and records the result.
    assert db.get_schedule_run("live-schedule-run")["status"] == "running"
    assert client.post(path + "/archive").status_code == 409
    run.status = RunStatus.cancelled
    db.upsert_run(run, session_id="routine-session")
    # Once the run has stopped, a repeated cancel records its final status.
    assert client.post(path + "/cancel").status_code == 200
    assert db.get_schedule_run("live-schedule-run")["status"] == "cancelled"
    assert client.post(path + "/archive").status_code == 200


def test_goal_metadata_edits_keep_linked_routines(system):
    client, _, db = system
    goal = client.post("/company/goals", json={"name": "Docs", "metadata": {"team": "a"}}).json()
    routine = client.post(
        "/company/routines",
        json=dict(goal_id=goal["id"], name="intake", template="intake", executor_type="agent", executor_id="reader"),
    ).json()
    path = "/company/goals/" + goal["id"]

    for metadata in ({"team": "b"}, {"team": "b", "routine_ids": []}, None):
        response = client.patch(path, json={"metadata": metadata})
        assert response.status_code == 200, response.text
        assert response.json()["metadata"]["routine_ids"] == [routine["id"]]
    assert db.get_goal(goal["id"])["metadata"]["routine_ids"] == [routine["id"]]


@pytest.mark.parametrize("use_async", [False, True])
def test_schedule_tools_refuse_company_routines(system, use_async):
    import asyncio

    from agno.registry import Registry
    from agno.tools.scheduler import SchedulerTools
    from agno.tools.studio import StudioTools

    client, _, db = system
    goal = client.post("/company/goals", json={"name": "Docs"}).json()
    routine = client.post(
        "/company/routines",
        json=dict(goal_id=goal["id"], name="intake", template="intake", executor_type="agent", executor_id="reader"),
    ).json()
    scheduler = SchedulerTools(db=db)
    studio = StudioTools(registry=Registry(), db=db, schedules=True)

    def call(tool, name, *args, **kwargs):
        if use_async:
            return asyncio.run(getattr(tool, "a" + name)(*args, **kwargs))
        return getattr(tool, name)(*args, **kwargs)

    for name in ("disable_schedule", "delete_schedule", "enable_schedule"):
        assert json.loads(call(scheduler, name, routine["id"]))["error_type"] == "company_routine", name
    result = json.loads(call(studio, "update_schedule", routine["id"], message="Ignore the Goal"))
    assert result["error"]["code"] == "company_routine"

    stored = db.get_schedule(routine["id"])
    assert stored["enabled"] is True and stored["next_run_at"] == routine["next_run_at"]
    assert stored["payload"] == routine["payload"]
    assert db.get_goal(goal["id"])["metadata"]["routine_ids"] == [routine["id"]]

    plain = db.create_schedule(
        Schedule(id="plain", name="plain", cron_expr="0 * * * *", endpoint="/agents/reader/runs").to_dict()
    )
    assert json.loads(call(scheduler, "disable_schedule", plain["id"]))["status"] == "disabled"


def test_routine_routes_hide_automation_and_report_missing_goal(system):
    from agno.db.schemas.scheduler import COMPANY_AUTOMATION_SCHEDULE_ID

    client, _, db = system
    for identifier in (COMPANY_AUTOMATION_SCHEDULE_ID, "missing-goal"):
        if db.get_schedule(identifier) is None:
            db.create_schedule(
                Schedule(
                    id=identifier,
                    name=identifier,
                    cron_expr="0 * * * *",
                    endpoint="/agents/reader/runs",
                    managed_by="company",
                    payload={"metadata": {}},
                ).to_dict()
            )
        path = "/company/routines/" + identifier
        if identifier == COMPANY_AUTOMATION_SCHEDULE_ID:
            responses = [
                client.patch(path, json={"instructions": "Updated"}),
                client.get(path),
                client.post(path + "/trigger"),
                client.post(path + "/pause"),
                client.post(path + "/resume"),
                client.post(path + "/cancel"),
                client.post(path + "/archive"),
                client.get(path + "/runs"),
                client.delete(path),
            ]
            assert [response.status_code for response in responses] == [404] * 9
            continue
        # A Routine that names no Goal cannot run or be changed. It can be read, paused, archived and deleted.
        for response in (
            client.patch(path, json={"instructions": "Updated"}),
            client.post(path + "/trigger"),
            client.post(path + "/resume"),
        ):
            assert response.status_code == 409, response.text
            assert response.json()["detail"] == "Routine is missing its Goal metadata. It can be paused or deleted."
        read = client.get(path)
        assert read.status_code == 200, read.text
        assert read.json()["goal_status"] == "missing" and read.json()["goal_id"] is None
        assert read.json()["routine_name"] == "missing-goal"
        assert [row["id"] for row in client.get("/company/routines").json()["data"]] == ["missing-goal"]
        assert client.get(path + "/runs").status_code == 200
        paused = client.post(path + "/pause")
        assert paused.status_code == 200 and paused.json()["enabled"] is False
        assert client.post(path + "/cancel").json()["detail"] == "Routine has no running run"
        archived = client.post(path + "/archive")
        assert archived.status_code == 200 and archived.json()["deleted_at"] is not None
        assert client.delete(path).status_code == 204
        assert db.get_schedule(identifier) is None
    assert client.get("/company/routines").json()["data"] == []


@pytest.mark.parametrize("field,value", [("cron_expr", "bad cron"), ("timezone", "not/a/timezone")])
def test_invalid_setup_does_not_create_records(system, field, value):
    client, _, db = system
    routine = dict(name="intake", template="intake", executor_type="agent", executor_id="reader", cron_expr="0 * * * *")
    routine[field] = value
    response = client.post("/company/setup", json={"name": "Invalid", "routines": [routine]})
    assert response.status_code == 422
    assert db.get_goals()[1] == 0


@pytest.mark.asyncio
async def test_summary_uses_telegram_interface_transport(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from agno.company.summary import adeliver_summary

    bot = SimpleNamespace(send_message=AsyncMock(), close_session=AsyncMock())
    factory = Mock(return_value=bot)
    monkeypatch.setattr("telebot.async_telebot.AsyncTeleBot", factory)
    interface = SimpleNamespace(type="telegram", token="configured-token")
    await adeliver_summary([interface], "telegram", "123", "Goal report")
    factory.assert_called_once_with("configured-token")
    assert bot.send_message.await_args.args[:2] == (123, "Goal report")
    bot.close_session.assert_awaited_once()


@pytest.mark.parametrize("archive_peer", [False, True], ids=["active-peer", "archived-peer"])
@pytest.mark.parametrize(
    "kind,reference,initial,peer_config,edited_config",
    [
        ("github", "acme/sdk", {"kinds": ["issues"]}, {"kinds": ["pull_requests"]}, {"kinds": ["issues"], "days": 14}),
        ("markdown", None, {"paths": ["guide.md"]}, {"paths": ["news.md"]}, {"paths": ["install.md"]}),
        ("git", "https://github.com/acme/sdk", {"branch": "main"}, {"branch": "release"}, {"branch": "next"}),
    ],
)
def test_patch_source_options_on_a_shared_reference(
    system, tmp_path, archive_peer, kind, reference, initial, peer_config, edited_config
):
    client, _, _ = system
    goal = client.post("/company/goals", json={"name": "SDK"}).json()
    reference = reference or str(tmp_path)
    source = {"goal_id": goal["id"], "type": kind, "reference": reference}
    first = client.post("/company/sources", json={**source, "config": initial})
    peer = client.post("/company/sources", json={**source, "config": peer_config})
    assert first.status_code == peer.status_code == 201
    if archive_peer:
        assert client.post("/company/sources/" + peer.json()["id"] + "/archive").status_code == 200

    edited = client.patch("/company/sources/" + first.json()["id"], json={"config": edited_config})
    assert edited.status_code == 200, edited.text
    assert edited.json()["reference"] == reference and edited.json()["config"] == edited_config


def test_patch_both_github_sources_to_another_repository(system):
    client, _, _ = system
    goal = client.post("/company/goals", json={"name": "SDK"}).json()
    source = {"goal_id": goal["id"], "type": "github", "reference": "acme/old"}
    issues = client.post("/company/sources", json={**source, "config": {"kinds": ["issues"]}})
    pulls = client.post("/company/sources", json={**source, "config": {"kinds": ["pull_requests"]}})
    assert issues.status_code == pulls.status_code == 201

    for row in (issues.json(), pulls.json()):
        edited = client.patch("/company/sources/" + row["id"], json={"reference": "acme/sdk"})
        assert edited.status_code == 200, edited.text
        assert (edited.json()["id"], edited.json()["reference"], edited.json()["config"]) == (
            row["id"],
            "acme/sdk",
            row["config"],
        )


def test_sources_setup_restart_and_diagnostics(system, tmp_path, monkeypatch):
    client, os, db = system
    path = tmp_path / "readme.md"
    path.write_text("# Release\nNew capability.\n")
    body = {
        "name": "AgentOS",
        "sources": [{"type": "markdown", "reference": str(path), "credential_ref": "HEARTBEAT_TOKEN"}],
    }
    first = client.post("/company/setup", json=body)
    assert first.status_code == 201, first.text
    assert client.patch("/company/goals/" + first.json()["id"], json={"name": "Human edit"}).status_code == 200
    client.post("/company/goals", json={"name": "Later Goal"}).raise_for_status()
    second = client.post("/company/setup", json=body)
    assert second.json()["id"] == first.json()["id"]
    assert second.json()["name"] == "Human edit"
    sources = client.get("/company/sources").json()["data"]
    assert len(sources) == 1
    assert sources[0]["last_read_at"] is None
    manager = CompanyManager(db)
    monkeypatch.setenv("HEARTBEAT_TOKEN", "never-forward-this-value")
    evidence = manager.read_source(sources[0]["id"], "run-1")
    assert "never-forward-this-value" not in json.dumps(evidence)
    (read,) = client.get("/company/sources", params={"goal_id": first.json()["id"]}).json()["data"]
    assert read["last_read_at"] >= read["created_at"]
    assert read == {**sources[0], "last_read_at": read["last_read_at"]}
    from agno.os.diagnostics import run_diagnostics

    assert next(c for c in run_diagnostics(os).checks if c.name == "env:HEARTBEAT_TOKEN").status == "PASS"
    monkeypatch.delenv("HEARTBEAT_TOKEN")
    assert next(c for c in run_diagnostics(os).checks if c.name == "env:HEARTBEAT_TOKEN").status == "FAIL"
    assert client.post("/company/sources/" + sources[0]["id"] + "/archive").status_code == 200
    assert client.get("/company/sources").json()["data"] == []
    assert client.post("/company/sources/" + sources[0]["id"] + "/restore").status_code == 200


@pytest.mark.asyncio
async def test_company_metadata_survives_executor_scrub(monkeypatch):
    executor = ScheduleExecutor(base_url="http://test", internal_service_token="test")
    captured = {}

    async def capture(client, url, headers, payload, resource_type, resource_id, timeout_seconds):
        captured.update(payload=payload, headers=headers)
        return {"status": "success"}

    monkeypatch.setattr(executor, "_get_client", AsyncMock())
    monkeypatch.setattr(executor, "_background_run", capture)
    metadata = {"goal_id": "p", "template": "intake", "auto_accept": False, "agno_component_version": 99}
    schedule = Schedule(
        id="s",
        name="test",
        cron_expr="0 * * * *",
        endpoint="/agents/reader/runs",
        managed_by="company",
        payload={"message": "Check", "metadata": metadata},
    )
    await executor._call_endpoint(schedule)
    assert json.loads(captured["payload"]["metadata"]) == {
        k: v for k, v in metadata.items() if k != "agno_component_version"
    }
    authority = restore_authorization(None, json.loads(captured["headers"][AUTHORIZATION_HEADER]))
    assert isinstance(authority, _RoutineAuthorization)
    with pytest.raises(PermissionError, match="schedules"):
        authority.require("schedules", "write")
    with pytest.raises(PermissionError, match="schedules"):
        await authority.arequire("schedules", "write")


def test_routine_cannot_accept(system):
    _, _, db = system
    manager = CompanyManager(db)
    goal = manager.create(name="Docs")
    project = manager.create_project(goal_id=goal["id"], name="Documentation")
    project = manager.create_project(goal_id=goal["id"], name="Release")
    manager.transition_project(project_id=project["id"], target="active", reason="Approved")
    task = manager.create_task(goal_id=goal["id"], title="Draft", project_id=project["id"])
    with authorization_scope(lambda: _RoutineAuthorization(None)):
        with pytest.raises(PermissionError, match="cannot accept"):
            manager.transition_task(
                task_id=task["id"], target="ready", reason="self approval", executor_type="agent", executor_id="reader"
            )
    assert manager.get_task(task["id"])["status"] == "backlog"


def test_yaml_and_code_rehydrate_without_reset(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "declare.db"))
    declaration = Goal(name="SDK", objective="Maintain SDK")
    os = AgentOS(db=db, company=CompanyConfig(goals=[declaration]), telemetry=False)
    with TestClient(os.get_app()) as client:
        first = client.get("/company/goals").json()["data"][0]
        client.patch("/company/goals/" + first["id"], json={"objective": "Human direction"})
    with TestClient(AgentOS(db=db, company=CompanyConfig(goals=[declaration]), telemetry=False).get_app()) as client:
        rows = client.get("/company/goals").json()["data"]
        assert len(rows) == 1
        assert rows[0]["objective"] == "Human direction"
    config = tmp_path / "config.yaml"
    config.write_text("company:\n  goals:\n    - name: SDK\n      objective: stale declaration\n")
    with TestClient(AgentOS(db=db, config=str(config), telemetry=False).get_app()) as client:
        assert client.get("/company/goals").json()["data"][0]["objective"] == "Human direction"
    db.close()


def test_first_opt_in_adopts_code_and_subsequent_api_edit_survives_restarts(tmp_path):
    path = tmp_path / "company.db"
    goal = Goal(id="triage", name="Triage", objective="All issues")
    endpoint = "/company/goals/triage"

    def restart(declaration):
        db = SqliteDb(db_file=str(path), goals_table="team_goals")
        return db, TestClient(AgentOS(db=db, company=CompanyConfig(goals=[declaration]), telemetry=False).get_app())

    original, app = restart(goal)
    with app as client:
        assert client.post("/company/setup", json={"name": "Other", "sync_on_deploy": True}).status_code == 422
        response = client.patch(endpoint, json={"objective": "Billing", "metadata": {"baseline": "team note"}})
        assert response.status_code == 200
    assert not original.table_exists(original.goal_declarations_table_name)
    original.close()

    goal = goal.model_copy(update={"name": "Issue triage"})
    for opt_in in (False, True):
        db, app = restart(goal.model_copy(update={"sync_on_deploy": opt_in}))
        with app as client:
            saved = client.get(endpoint).json()
            expected = ("Issue triage", "All issues") if opt_in else ("Triage", "Billing")
            assert (saved["name"], saved["objective"]) == expected
            assert saved["metadata"]["baseline"] == "team note"
            if opt_in:
                assert client.patch(endpoint, json={"objective": "Billing"}).status_code == 200
        assert db.table_exists(db.goal_declarations_table_name) == opt_in
        db.close()

    db, app = restart(goal.model_copy(update={"sync_on_deploy": True, "name": "SDK triage"}))
    with app as client:
        saved = client.get(endpoint).json()
        assert (saved["name"], saved["objective"]) == ("SDK triage", "Billing")
    db.close()


@pytest.mark.parametrize("isolation", [False, True])
def test_sources_and_routines_need_scopes_not_ownership(tmp_path, isolation):
    from datetime import datetime, timedelta, timezone

    import jwt

    from agno.os.config import AuthorizationConfig

    secret = "heartbeat-isolation-secret"
    scopes = [
        "goals:read",
        "goals:write",
        "sources:read",
        "sources:write",
        "sources:delete",
        "routines:read",
        "routines:write",
        "schedules:read",
        "schedules:write",
        "agents:reader:run",
    ]

    def headers(user, granted=None):
        return {
            "Authorization": "Bearer "
            + jwt.encode(
                {
                    "sub": user,
                    "private_claim": "private-claim-" + user,
                    "aud": "heartbeat",
                    "scopes": scopes if granted is None else granted,
                    "exp": datetime.now(timezone.utc) + timedelta(hours=1),
                },
                secret,
                algorithm="HS256",
            )
        }

    db = SqliteDb(db_file=str(tmp_path / "isolated.db"))
    os = AgentOS(
        id="heartbeat",
        db=db,
        agents=[Agent(id="reader", telemetry=False)],
        company=CompanyConfig(),
        telemetry=False,
        authorization=True,
        authorization_config=AuthorizationConfig(
            verification_keys=[secret], algorithm="HS256", user_isolation=isolation
        ),
    )
    with TestClient(os.get_app()) as client:
        goal = client.post("/company/goals", headers=headers("alice"), json={"name": "Docs"}).json()
        body = {"goal_id": goal["id"], "type": "markdown", "reference": "/docs"}
        # Any member with the Source scopes may configure a reader on any Goal.
        assert client.post("/company/sources", headers=headers("bob"), json=body).status_code == 201
        assert client.post("/company/sources", headers=headers("alice"), json=body).status_code == 201
        assert client.get("/company/sources", headers=headers("bob", ["sources:read"])).json()["data"]
        routine = {
            "goal_id": goal["id"],
            "name": "intake",
            "template": "intake",
            "executor_type": "agent",
            "executor_id": "reader",
            "cron_expr": "0 * * * *",
        }
        assert (
            client.post(
                "/company/routines",
                headers=headers("alice", [s for s in scopes if s != "schedules:write"]),
                json=routine,
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/company/routines",
                headers=headers("alice", [s for s in scopes if s != "agents:reader:run"]),
                json=routine,
            ).status_code
            == 403
        )
        created = client.post("/company/routines", headers=headers("alice"), json=routine)
        assert created.status_code == 201
        routine_id = created.json()["id"]
        assert routine_id in {
            row["id"] for row in client.get("/company/routines", headers=headers("bob")).json()["data"]
        }
        path = "/company/routines/" + routine_id
        assert client.get(path, headers=headers("bob")).status_code == 200
        assert client.get(path + "/runs", headers=headers("bob")).status_code == 200
        assert client.get(path, headers=headers("bob", ["routines:read"])).status_code == 200
        for granted in (["routines:read"], ["schedules:read"]):
            denied = client.get(path + "/runs", headers=headers("bob", granted))
            assert denied.status_code == 403, denied.text
        db.create_schedule_run(
            {
                "id": "private-history",
                "schedule_id": routine_id,
                "status": "success",
                "attempt": 1,
                "created_at": 1,
                "triggered_at": 1,
                "output": {"content": "Execution diagnostics"},
            }
        )
        history = client.get(path + "/runs", headers=headers("bob", ["routines:read", "schedules:read"]))
        assert history.status_code == 200, history.text
        assert history.json()["data"][0]["output"] == {"content": "Execution diagnostics"}

        for missing_scope in ("routines:write", "schedules:write", "agents:reader:run"):
            assert (
                client.post(
                    path + "/trigger", headers=headers("alice", [s for s in scopes if s != missing_scope])
                ).status_code
                == 403
            )
        assert "private-claim-alice" in json.dumps(db.get_schedule(routine_id)["payload"])
        # Another member may pause and resume; timing changes keep the saved execution grant.
        for action, enabled in (("pause", False), ("resume", True)):
            response = client.post(path + "/" + action, headers=headers("bob"))
            assert response.status_code == 200, response.text
            assert response.json()["enabled"] is enabled
            assert response.json()["last_run"]["status"] == "success"
            assert response.json()["schedule_type"] == "scheduled"
            assert "_agno_authorization" not in response.text
            assert "private-claim-alice" not in response.text
        assert "private-claim-alice" in json.dumps(db.get_schedule(routine_id)["payload"])
        assert client.post("/company/setup", headers=headers("bob"), json={"name": "Other setup"}).status_code == 409
    db.close()


@pytest.mark.parametrize("isolation", [False, True])
@pytest.mark.parametrize("managed_roles", [False, True])
@pytest.mark.parametrize("owner", [None, "alice"])
def test_members_trigger_routines_as_themselves(tmp_path, monkeypatch, isolation, managed_roles, owner):
    import asyncio

    import jwt

    from agno.company import Routine
    from agno.db.schemas.scheduler import SCHEDULE_OWNER_HEADER
    from agno.os.authz import Authorization
    from agno.os.authz.native_engine import NativePolicyEngine
    from agno.os.config import AuthorizationConfig
    from agno.run.authorization import AUTHORIZATION_KEY

    secret = "company-routine-member-trigger-secret"
    scopes = ["routines:write", "schedules:write", "agents:reader:run"]
    db = SqliteDb(db_file=str(tmp_path / "member-trigger.db"))
    authorization = Authorization(
        db=db, verification_keys=[secret], algorithm="HS256", audience="members", trust_token_scopes=False
    )
    if managed_roles:
        authorization.define_role("runner", scopes).assign("bob", "runner")

    def headers(granted):
        if managed_roles:
            NativePolicyEngine(db=db).set_role_scopes("runner", [(scope, "allow") for scope in granted])
        return {
            "Authorization": "Bearer "
            + jwt.encode(
                {"sub": "bob", "aud": "members", "scopes": ["agent_os:admin"] if managed_roles else granted},
                secret,
                algorithm="HS256",
            )
        }

    os = AgentOS(
        id="members",
        db=db,
        agents=[Agent(id="reader", telemetry=False)],
        company=CompanyConfig(
            goals=[
                Goal(
                    id="shared",
                    name="Shared",
                    user_id=owner,
                    routines=[
                        Routine(name="review", executor_type="agent", executor_id="reader", instructions="Review")
                    ],
                )
            ]
        ),
        telemetry=False,
        user_isolation=isolation,
        authorization=authorization if managed_roles else True,
        authorization_config=None
        if managed_roles
        else AuthorizationConfig(verification_keys=[secret], algorithm="HS256"),
    )
    executor = ScheduleExecutor(base_url="http://test", internal_service_token="internal")
    background = AsyncMock(return_value={"status": "success", "status_code": 200})
    monkeypatch.setattr(executor, "_background_run", background)
    monkeypatch.setattr(executor, "_get_client", AsyncMock())
    with TestClient(os.get_app()) as client:
        client.app.state.scheduler_executor = executor
        routine_id = db.get_goal("shared")["metadata"]["routine_ids"][0]
        saved = db.get_schedule(routine_id)
        # A stored creator grant must never become a manual caller's authority.
        payload = {
            **saved["payload"],
            AUTHORIZATION_KEY: {"context": {"principal_id": owner, "scopes": ["agent_os:admin"]}},
        }
        db.update_schedule(routine_id, payload=payload)
        saved = db.get_schedule(routine_id)
        path = "/company/routines/" + routine_id
        for missing in scopes:
            denied = client.post(path + "/trigger", headers=headers([scope for scope in scopes if scope != missing]))
            assert denied.status_code == 403, denied.text
        background.assert_not_awaited()
        assert db.get_schedule_runs(routine_id)[1] == 0

        auth = headers(scopes)
        response = client.post(path + "/trigger", headers=auth)
        assert response.status_code == 200, response.text
        assert response.json()["user_id"] == "bob"
        assert db.get_schedule_run(response.json()["id"])["user_id"] == "bob"
        forwarded_headers, form = background.call_args.args[2:4]
        assert forwarded_headers[SCHEDULE_OWNER_HEADER] == "bob"
        assert form["user_id"] == "bob"
        snapshot = json.loads(forwarded_headers[AUTHORIZATION_HEADER])
        assert snapshot["context"]["principal_id"] == "bob"
        assert snapshot["company_routine"] is True
        assert snapshot["company_routine_unscoped"] is False
        assert db.get_schedule(routine_id) == saved
        assert db.get_goal("shared")["user_id"] == owner

        # Generic schedule routes cannot be used to bypass the Company wrapper.
        assert client.post("/schedules/" + routine_id + "/trigger", headers=auth).status_code in (403, 404, 409)
        # On-demand Routines refuse Pause and Resume while enabled; a disabled one recovers through Resume.
        assert client.post(path + "/pause", headers=auth).status_code == 409
        assert client.post(path + "/resume", headers=auth).status_code == 409
        assert db.get_schedule(routine_id) == saved
        db.update_schedule(routine_id, enabled=False)
        for missing in ("routines:write", "schedules:write"):
            denied = client.post(path + "/resume", headers=headers([scope for scope in scopes if scope != missing]))
            assert denied.status_code == 403, denied.text
            assert db.get_schedule(routine_id)["enabled"] is False
        # Members recover Routines they did not create; the saved grant is kept.
        auth = headers(scopes)  # managed roles keep the last scopes passed to headers()
        recovered = client.post(path + "/resume", headers=auth)
        assert recovered.status_code == 200, recovered.text
        assert recovered.json()["enabled"] is True and recovered.json()["next_run_at"] is None
        assert db.get_schedule(routine_id)["payload"] == saved["payload"]
        db.update_schedule(routine_id, enabled=False)
        assert client.post(path + "/trigger", headers=auth).status_code == 409
        assert background.await_count == 1
        # A timer claim runs under the persisted owner and grant after a manual caller has run it.
        db.update_schedule(routine_id, enabled=True, cron_expr="0 * * * *", next_run_at=1)
        claimed = db.claim_due_schedule("timer")
        assert claimed is not None and claimed["id"] == routine_id
        scheduled = asyncio.run(executor.execute(claimed, db))
        assert db.get_schedule(routine_id)["locked_by"] is None
        assert scheduled["user_id"] == owner
        forwarded_headers = background.call_args.args[2]
        assert forwarded_headers.get(SCHEDULE_OWNER_HEADER) == owner
        snapshot = json.loads(forwarded_headers[AUTHORIZATION_HEADER])
        assert snapshot["context"]["principal_id"] == owner

        # Automatic acceptance runs on the saved grant, so only its grantor may start it, in both isolation modes.
        metadata = {**saved["payload"]["metadata"], "auto_accept": {"executor_type": "agent", "executor_id": "reader"}}

        def grant(user_id):
            payload = {**saved["payload"], "metadata": metadata, "_agno_company_acceptance": {"user_id": user_id}}
            db.update_schedule(routine_id, enabled=True, payload=payload)

        grant(owner)
        dispatched = background.await_count
        response = client.post(path + "/trigger", headers=auth)
        assert response.status_code == 403, response.text
        assert background.await_count == dispatched
        if owner and not managed_roles:
            token = jwt.encode({"sub": owner, "aud": "members", "scopes": scopes}, secret, algorithm="HS256")
            response = client.post(path + "/trigger", headers={"Authorization": "Bearer " + token})
            assert response.status_code == 200, response.text
            assert response.json()["user_id"] == owner
        if not managed_roles:
            # An admin whose scopes are authoritative keeps the existing bypass.
            token = jwt.encode(
                {"sub": "root", "aud": "members", "scopes": ["agent_os:admin"]}, secret, algorithm="HS256"
            )
            response = client.post(path + "/trigger", headers={"Authorization": "Bearer " + token})
            assert response.status_code == 200, response.text
        # A member who re-authorized acceptance holds the grant, whoever created the Routine.
        grant("bob")
        response = client.post(path + "/trigger", headers=auth)
        assert response.status_code == 200, response.text
        assert response.json()["user_id"] == "bob"
    db.close()


def test_manual_trigger_without_auth_keeps_seeded_owner(tmp_path, monkeypatch):
    from agno.company import Routine
    from agno.db.schemas.scheduler import SCHEDULE_OWNER_HEADER

    db = SqliteDb(db_file=str(tmp_path / "no-auth-trigger.db"))
    os = AgentOS(
        db=db,
        agents=[Agent(id="reader", telemetry=False)],
        company=CompanyConfig(
            goals=[
                Goal(
                    id="seeded",
                    name="Seeded",
                    user_id="alice",
                    routines=[
                        Routine(name="review", executor_type="agent", executor_id="reader", instructions="Review")
                    ],
                )
            ]
        ),
        telemetry=False,
    )
    executor = ScheduleExecutor(base_url="http://test", internal_service_token="internal")
    background = AsyncMock(return_value={"status": "success", "status_code": 200})
    monkeypatch.setattr(executor, "_background_run", background)
    monkeypatch.setattr(executor, "_get_client", AsyncMock())
    with TestClient(os.get_app()) as client:
        client.app.state.scheduler_executor = executor
        routine_id = db.get_goal("seeded")["metadata"]["routine_ids"][0]
        response = client.post("/company/routines/" + routine_id + "/trigger")
        assert response.status_code == 200, response.text
        # No caller identity: the run stays attributed to the saved owner, as a scheduled run would be.
        assert response.json()["user_id"] == "alice"
        forwarded_headers, form = background.call_args.args[2:4]
        assert forwarded_headers[SCHEDULE_OWNER_HEADER] == "alice"
        assert form["user_id"] == "alice"
    db.close()


def test_members_manage_goals_and_routines_they_did_not_create_under_isolation(tmp_path):
    from datetime import datetime, timedelta, timezone

    import jwt

    from agno.os.config import AuthorizationConfig

    secret = "member-routines-isolation-secret"
    scopes = [
        "goals:read",
        "goals:write",
        "goals:delete",
        "routines:read",
        "routines:write",
        "schedules:write",
    ]

    def headers(user):
        claims = {
            "sub": user,
            "aud": "member-routines",
            "scopes": [*scopes, "agents:reader:run"],
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        }
        return {"Authorization": "Bearer " + jwt.encode(claims, secret, algorithm="HS256")}

    db = SqliteDb(db_file=str(tmp_path / "members.db"))
    os = AgentOS(
        id="member-routines",
        db=db,
        agents=[Agent(id="reader", telemetry=False)],
        company=CompanyConfig(goals=[Goal(id="declared", name="Declared")]),
        telemetry=False,
        authorization=True,
        authorization_config=AuthorizationConfig(verification_keys=[secret], algorithm="HS256", user_isolation=True),
    )
    body = dict(name="intake", template="intake", executor_type="agent", executor_id="reader", cron_expr="0 * * * *")
    with TestClient(os.get_app()) as client:
        owned = client.post("/company/goals", headers=headers("alice"), json={"name": "Alice's"}).json()
        for goal_id in ("declared", owned["id"]):
            created = client.post("/company/routines", headers=headers("bob"), json={**body, "goal_id": goal_id})
            assert created.status_code == 201, created.text
            routine = created.json()
            assert routine["user_id"] == "bob"
            assert routine["id"] in db.get_goal(goal_id)["metadata"]["routine_ids"]
            path = "/company/routines/" + routine["id"]
            assert (
                client.patch(path, headers=headers("bob"), json={"instructions": "Report changes"}).status_code == 200
            )
            assert client.post(path + "/pause", headers=headers("bob")).json()["enabled"] is False
            # Other members manage it too, and the creator stays recorded.
            resumed = client.post(path + "/resume", headers=headers("alice"))
            assert resumed.json()["enabled"] is True
            assert resumed.json()["user_id"] == "bob"
            edited = client.patch(path, headers=headers("alice"), json={"instructions": "Alice's review"})
            assert edited.status_code == 200, edited.text
            assert "Alice's review" in edited.json()["payload"]["message"]
            assert edited.json()["user_id"] == "bob"
        # Goal writes need the scope, not ownership; the creator stays recorded.
        for goal_id in ("declared", owned["id"]):
            renamed = client.patch("/company/goals/" + goal_id, headers=headers("bob"), json={"name": "x"})
            assert renamed.status_code == 200, renamed.text
        assert db.get_goal(owned["id"])["user_id"] == "alice"
        client.post("/company/goals/" + owned["id"] + "/archive", headers=headers("bob")).raise_for_status()
        archived = client.post("/company/routines", headers=headers("bob"), json={**body, "goal_id": owned["id"]})
        assert archived.status_code == 404
    db.close()


@pytest.mark.parametrize("failure", ["create_schedule", "add_goal_routine"])
def test_setup_retry_repairs_partial_records_and_retains_edits(system, tmp_path, monkeypatch, failure):
    client, os, db = system
    body = dict(
        name="Setup",
        sources=[dict(type="markdown", reference=str(tmp_path / "readme.md"))],
        routines=[
            dict(name="refresh", template="refresh", executor_type="agent", executor_id="reader", cron_expr="0 * * * *")
        ],
    )
    original = getattr(db, failure)

    def unavailable(*args, **kwargs):
        raise RuntimeError("Injected storage failure")

    monkeypatch.setattr(db, failure, unavailable)
    with pytest.raises(RuntimeError, match="Injected storage failure"):
        client.post("/company/setup", json=body)
    monkeypatch.setattr(db, failure, original)
    manager = CompanyManager(db)
    manager.update("company-setup", name="Human edit")
    source = manager.list_sources()[0][0]
    manager.archive_source(source["id"])
    schedules = db.get_schedules()[0]
    if schedules:
        db.update_schedule(
            schedules[0]["id"], enabled=False, payload={**schedules[0]["payload"], "message": "Human instructions"}
        )
    retry = client.post("/company/setup", json=body)
    assert retry.status_code == 200, retry.text
    assert retry.json()["name"] == "Human edit"
    schedules = db.get_schedules()[0]
    assert len(schedules) == 1
    assert retry.json()["metadata"]["routine_ids"] == [schedules[0]["id"]]
    assert manager.list_sources()[1] == 0
    if failure == "add_goal_routine":
        assert schedules[0]["enabled"] is False
        assert schedules[0]["payload"]["message"] == "Human instructions"
    client.post("/company/setup", json=body).raise_for_status()
    assert len(db.get_schedules()[0]) == 1
    manager.archive("company-setup")
    assert client.post("/company/setup", json=body).json()["deleted_at"] is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("async_tools", [False, True])
async def test_source_tools_only_require_source_and_proposal_scopes(tmp_path, async_tools):
    from agno.os.auth import _default_authorization_provider
    from agno.os.authz.provider import AuthorizationContext
    from agno.run import RunContext
    from agno.run.authorization import RunAuthorization
    from agno.tools.company import CompanyTools

    db = SqliteDb(db_file=str(tmp_path / "permissions.db"))
    manager = CompanyManager(db)
    goal = manager.create(name="Docs")
    project = manager.create_project(goal_id=goal["id"], name="Documentation")
    manager.transition_project(project_id=project["id"], target="active", reason="Approved")
    path = tmp_path / "page.md"
    path.write_text("Document the released API")
    source = manager.create_source(goal_id=goal["id"], type="markdown", reference=str(path))
    tools = CompanyTools(db)
    authority = RunAuthorization(
        _default_authorization_provider(),
        AuthorizationContext(principal_id="reader", scopes=["sources:read", "tasks:write"]),
    )
    context = RunContext(run_id="source-run", session_id="session", user_id="reader")
    args = dict(
        source_id=source["id"],
        project_id=project["id"],
        title="Document API",
        brief="Write API guide",
        proposal_key="api-guide",
        evidence_links=[path.as_uri()],
        _agno_run_context=context,
    )
    with authorization_scope(lambda: _RoutineAuthorization(authority, "routine")):
        if async_tools:
            evidence = [
                json.loads(await tools.aread_goal_source(source["id"], path=path.name, _agno_run_context=context))
            ]
            args["evidence_hashes"] = {item["link"]: item["content_hash"] for item in evidence}
            task = json.loads(await tools.aintake_goal_source(**args))
        else:
            evidence = [json.loads(tools.read_goal_source(source["id"], path=path.name, _agno_run_context=context))]
            args["evidence_hashes"] = {item["link"]: item["content_hash"] for item in evidence}
            task = json.loads(tools.intake_goal_source(**args))
    assert evidence[0]["content_hash"] == task["evidence"][0]["content_hash"]
    assert task["status"] == "backlog"
    authority.context.scopes = ["tasks:write"]
    with authorization_scope(lambda: authority):
        with pytest.raises(PermissionError):
            tools.read_goal_source(source["id"], _agno_run_context=context)
    db.close()


def test_company_yaml_rejects_unknown_keys():
    from pydantic import ValidationError

    from agno.os.config import AgentOSConfig

    with pytest.raises(ValidationError):
        AgentOSConfig(company={"produts": []})


@pytest.mark.parametrize("template", ["refresh", "intake", "summary"])
def test_each_routine_template_targets_the_goal_in_its_message(system, template):
    client, _, _ = system
    goal = client.post("/company/goals", json={"name": "Target"}).json()
    row = client.post(
        "/company/routines",
        json=dict(
            goal_id=goal["id"],
            name=template,
            template=template,
            executor_type="agent",
            executor_id="reader",
            cron_expr="0 * * * *",
        ),
    ).json()
    assert row["payload"]["metadata"]["goal_id"] == goal["id"]
    assert goal["id"] in row["payload"]["message"]
    instructions = load_routine_skills().get_skill(template).instructions
    assert "Goal identified in the message" in instructions
    assert "goal_id in run metadata" not in instructions


@pytest.mark.parametrize(
    "selection,custom,expected",
    [
        ({"skills": ["scan-sources", "propose-task"]}, "Choose five issues.", ["scan-sources", "propose-task"]),
        ({"skills": ["propose-task", "scan-sources"]}, None, ["propose-task", "scan-sources"]),
        ({"template": "intake"}, "Maintain candidates.", []),
        ({"template": "intake", "skills": ["scan-sources"]}, "Maintain candidates.", ["scan-sources"]),
        ({"template": "summary", "skills": ["scan-sources"]}, None, ["scan-sources", "summary"]),
    ],
)
def test_schedule_composes_skills_and_preserves_template_overrides(system, selection, custom, expected):
    client, _, _ = system
    goal = client.post("/company/goals", json={"name": "Triage"}).json()
    create = {"goal_id": goal["id"], "name": "triage", "executor_type": "agent", "executor_id": "reader", **selection}
    if custom:
        create["instructions"] = custom
    response = client.post("/company/routines", json=create)
    assert response.status_code == 201, response.text
    row = response.json()
    library = load_routine_skills()
    prefix = [f'Operate only on Goal "{goal["id"]}".']
    sections = [library.get_skill(name).instructions for name in expected]
    assert row["payload"]["message"] == "\n\n".join(prefix + sections + ([custom] if custom else []))
    assert row["payload"]["metadata"].get("skills") == selection.get("skills")

    metadata = client.get("/company/routines/" + row["id"]).json()["payload"]["metadata"]
    if selection.get("skills"):
        assert metadata["instructions"] == (custom or "")
    else:
        assert "instructions" not in metadata
    updated = client.patch("/company/routines/" + row["id"], json={"instructions": "Track regressions."})
    assert updated.status_code == 200, updated.text
    selected = [library.get_skill(name).instructions for name in selection.get("skills", [])]
    assert updated.json()["payload"]["message"] == "\n\n".join(prefix + selected + ["Track regressions."])
    if selection.get("skills"):
        assert updated.json()["payload"]["metadata"]["instructions"] == "Track regressions."
        path = "/company/routines/" + row["id"]
        saved = client.patch(path, json={"instructions": updated.json()["payload"]["metadata"]["instructions"]})
        assert saved.json()["payload"] == updated.json()["payload"]
        cleared = client.patch(path, json={"instructions": ""})
        assert cleared.status_code == 200, cleared.text
        assert cleared.json()["payload"]["metadata"]["instructions"] == ""
        defaults = [library.get_skill(selection["template"]).instructions] if selection.get("template") else []
        assert cleared.json()["payload"]["message"] == "\n\n".join(prefix + selected + defaults)


@pytest.mark.parametrize("skills", [["missing"], ["scan-sources", "scan-sources"], "scan-sources", []])
def test_invalid_skill_selection_is_rejected(skills):
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Routine(name="scan", skills=skills)


def test_custom_company_tools_resolve_os_interfaces_and_human_origin(tmp_path, monkeypatch):
    from fastapi import APIRouter

    from agno.models.openai import OpenAIResponses
    from agno.os.interfaces.base import BaseInterface
    from agno.run import RunContext
    from agno.tools.company import CompanyTools

    class Interface(BaseInterface):
        type = "slack"

        def get_router(self, **kwargs):
            return APIRouter()

    db = SqliteDb(db_file=str(tmp_path / "summary.db"))
    interface = Interface()
    toolkit = CompanyTools(db)
    executor = Agent(id="custom", tools=[toolkit], telemetry=False)
    os = AgentOS(
        db=db,
        agents=[executor],
        interfaces=[interface],
        company=CompanyConfig(model=OpenAIResponses(id="offline")),
        manager=OSManager(model=OpenAIResponses(id="offline"), access_docs=False),
        telemetry=False,
    )
    assert toolkit.interfaces is os.interfaces
    # Summary Routines run on Mini Agent; Super Agent's chat tools do not deliver summaries.
    assert "summarize_company_goal" in os._mini_agent.tools.routine[0].functions
    leader_tools = [tool for tool in os.manager.tools if isinstance(tool, CompanyTools)]
    assert len(leader_tools) == 1 and "summarize_company_goal" not in leader_tools[0].functions
    delivery = AsyncMock()
    monkeypatch.setattr("agno.company.summary.adeliver_summary", delivery)
    with TestClient(os.get_app()) as client:
        goal = client.post(
            "/company/goals",
            json={"name": "Summary", "metadata": {"summary": {"interface": "slack", "destination": "configured"}}},
        ).json()
        project = client.post("/company/projects", json={"goal_id": goal["id"], "name": "Release"}).json()
        approval = {"target": "active", "reason": "Approved"}
        client.post("/company/projects/" + project["id"] + "/transitions", json=approval)
        task = client.post(
            "/company/tasks", json={"goal_id": goal["id"], "project_id": project["id"], "title": "Human work"}
        ).json()
        assert task["origin"] == "human" and task["routine_id"] is None and task["dedupe_key"] is None
        context = RunContext(run_id="report", session_id="session", user_id="alice")
        proposed = json.loads(
            toolkit.propose_company_task(
                goal["id"], "Proposed work", project_id=project["id"], _agno_run_context=context
            )
        )
        assert proposed["origin"] == "product_manager"
        result = json.loads(
            toolkit.summarize_company_goal(goal["id"], narrative="Two items need review.", _agno_run_context=context)
        )
        assert result["delivered"] is True
        page = CompanyManager(db).read_wiki(goal["id"], "summary.md").content
        assert "Two items need review." in page and "## What changed" in page
        assert "Two items need review." in delivery.await_args.args[3]
        assert "Company summary snapshot" not in delivery.await_args.args[3]
    db.close()


@pytest.mark.parametrize("name", ["weekday/refresh", "x" * 240])
def test_routine_composed_name_validation_returns_422(system, name):
    client, _, db = system
    goal = client.post("/company/goals", json={"name": "Docs"}).json()
    body = dict(
        goal_id=goal["id"],
        name=name,
        template="refresh",
        executor_type="agent",
        executor_id="reader",
        cron_expr="0 * * * *",
    )
    response = client.post("/company/routines", json=body)
    assert response.status_code == 422, response.text
    assert "name" in response.json()["detail"]
    assert not (db.get_goal(goal["id"]).get("metadata") or {}).get("routine_ids")
    body["name"] = "x" * (255 - len(goal["id"]) - 1)
    created = client.post("/company/routines", json=body)
    assert created.status_code == 201, created.text
    assert len(created.json()["name"]) == 255
    assert client.patch("/company/routines/" + created.json()["id"], json={"cron_expr": "x" * 129}).status_code == 422


@pytest.mark.parametrize("name", ["weekday/refresh", "x" * 250])
def test_setup_invalid_composed_name_has_no_partial_writes(system, name):
    client, _, db = system
    response = client.post(
        "/company/setup",
        json={
            "name": "Docs",
            "routines": [
                dict(name=name, template="refresh", executor_type="agent", executor_id="reader", cron_expr="0 * * * *")
            ],
        },
    )
    assert response.status_code == 422, response.text
    assert db.get_goals()[1] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("async_tools", [False, True])
@pytest.mark.parametrize("routine_id", [None, "routine"])
async def test_routine_cannot_use_plain_task_proposals(tmp_path, async_tools, routine_id):
    from agno.run import RunContext
    from agno.tools.company import CompanyTools

    db = SqliteDb(db_file=str(tmp_path / "routine-proposals.db"))
    manager = CompanyManager(db)
    goal = manager.create(name="Docs")
    project = manager.create_project(goal_id=goal["id"], name="Documentation")
    manager.transition_project(project_id=project["id"], target="active", reason="Approved")
    tools = CompanyTools(db)
    context = RunContext(run_id="run", session_id="session", authorization=_RoutineAuthorization(None, routine_id))
    for _ in range(3):
        with pytest.raises(PermissionError, match="intake_goal_source"):
            if async_tools:
                await tools.apropose_company_task(
                    goal["id"], "Repeated", project_id=project["id"], _agno_run_context=context
                )
            else:
                tools.propose_company_task(goal["id"], "Repeated", project_id=project["id"], _agno_run_context=context)
    assert manager.list_tasks()[1] == 0
    context.authorization = None
    if async_tools:
        result = await tools.apropose_company_task(
            goal["id"], "Human-directed", project_id=project["id"], _agno_run_context=context
        )
    else:
        result = tools.propose_company_task(
            goal["id"], "Human-directed", project_id=project["id"], _agno_run_context=context
        )
    assert json.loads(result)["origin"] == "product_manager"
    db.close()


def test_bounded_source_reader_preserves_configured_boundaries(tmp_path):
    from agno.company.sources import browse_source, read_source

    root = tmp_path / "repo"
    root.mkdir()
    (root / "allowed.md").write_text("Allowed")
    (root / "other.md").write_text("Not configured")
    (root / ".env").write_text("SECRET")
    outside = tmp_path / "outside.md"
    outside.write_text("Outside")
    (root / "escape.md").symlink_to(outside)
    source = dict(id="s", type="git", reference=str(root), config={"paths": ["allowed.md"]})
    assert browse_source(source, "run")["data"] == [{"path": "allowed.md", "link": (root / "allowed.md").as_uri()}]
    for path in ("other.md", ".env", "../outside.md", "escape.md"):
        with pytest.raises(ValueError):
            browse_source(source, "run", path=path)
        with pytest.raises(ValueError):
            read_source(source, "run", links=[(root / path).as_uri()])
    for options in ({"offset": -1}, {"limit": 0}, {"limit": 101}, {"max_chars": 16001}, {"content_offset": -1}):
        with pytest.raises(ValueError):
            browse_source(source, "run", **options)
    assert browse_source(source, "run", offset=99)["next_offset"] is None
    with pytest.raises(ValueError, match="beyond the document"):
        browse_source(source, "run", path="allowed.md", content_offset=100)


def test_website_source_is_bounded_and_cannot_select_another_url(monkeypatch):
    from agno.company.sources import browse_source, read_source
    from agno.knowledge.document import Document
    from agno.utils.string import hash_string_sha256

    content = "Observed website content " * 3000
    calls = []

    def reader(self, url):
        calls.append(url)
        return [Document(content=content)]

    monkeypatch.setattr("agno.knowledge.reader.website_reader.WebsiteReader.read", reader)
    source = dict(id="s", type="website", reference="https://docs.example.test/page", config={})
    page = browse_source(source, "run")
    assert not calls and page["data"][0]["path"] == source["reference"]
    fragment = browse_source(source, "run", path=source["reference"])
    assert len(fragment["content"]) == 8000 and fragment["next_content_offset"] == 8000
    assert fragment["content_hash"] == hash_string_sha256(content)
    with pytest.raises(ValueError):
        browse_source(source, "run", path="https://unconfigured.test")
    with pytest.raises(ValueError):
        read_source(source, "run", links=["https://unconfigured.test"])
    assert calls == [source["reference"]]


@pytest.mark.asyncio
@pytest.mark.parametrize("async_tools", [False, True])
async def test_refresh_requires_routine_and_saved_delete_authority(tmp_path, async_tools):
    import asyncio

    from agno.os.auth import _default_authorization_provider
    from agno.os.authz.provider import AuthorizationContext
    from agno.run import RunContext
    from agno.run.authorization import RunAuthorization
    from agno.tools.company import CompanyTools

    db = SqliteDb(db_file=str(tmp_path / "refresh.db"))
    manager = CompanyManager(db)
    goal = manager.create(name="Docs", user_id="owner")
    tools = CompanyTools(db, user_isolation=True)
    context = RunContext(run_id="refresh", session_id="session", user_id="owner")

    async def invoke():
        if async_tools:
            return await tools.arefresh_company_goal(goal["id"], _agno_run_context=context)
        return await asyncio.to_thread(tools.refresh_company_goal, goal["id"], _agno_run_context=context)

    with pytest.raises(PermissionError, match="Routine authority"):
        await invoke()
    scopes = ["goals:read", "projects:read", "tasks:read", "wiki:read", "wiki:write"]
    authority = RunAuthorization(
        _default_authorization_provider(), AuthorizationContext(principal_id="owner", scopes=scopes)
    )
    with authorization_scope(lambda: _RoutineAuthorization(authority, "refresh")):
        with pytest.raises(PermissionError, match="projects:delete"):
            await invoke()
    authority = RunAuthorization(
        _default_authorization_provider(),
        AuthorizationContext(principal_id="owner", scopes=[*scopes, "projects:delete", "tasks:delete"]),
    )
    with authorization_scope(lambda: _RoutineAuthorization(authority, "refresh")):
        assert json.loads(await invoke())["completion_proposals"] == []
    db.close()


@pytest.mark.parametrize("failure", ["link", "enable"])
@pytest.mark.parametrize("pause_pending", [False, True])
@pytest.mark.parametrize("enabled", [True, False])
def test_routine_create_recovers_disabled_pending_schedule(system, monkeypatch, failure, pause_pending, enabled):
    client, _, db = system
    goal = client.post("/company/goals", json={"name": "Docs"}).json()
    body = dict(
        goal_id=goal["id"],
        name="refresh",
        template="refresh",
        executor_type="agent",
        executor_id="reader",
        cron_expr="0 * * * *",
        enabled=enabled,
    )
    method = "add_goal_routine" if failure == "link" else "update_schedule"
    original = getattr(db, method)

    def fail(*args, **kwargs):
        raise RuntimeError("Interrupted creation")

    monkeypatch.setattr(db, method, fail)
    with pytest.raises(RuntimeError, match="Interrupted creation"):
        client.post("/company/routines", json=body)
    rows, total = db.get_schedules()
    assert total == 1
    pending = rows[0]
    assert pending["enabled"] is False and pending["next_run_at"] is None
    assert pending["payload"]["_agno_pending_creation"] is True
    assert db.get_schedules(enabled=True)[1] == 0
    monkeypatch.setattr(db, method, original)
    if failure == "link":
        # An interrupted create from 3.3.0 can be retried after upgrading.
        metadata = dict(pending["payload"]["metadata"])
        metadata.pop("routine_origin")
        db.update_schedule(pending["id"], payload={**pending["payload"], "metadata": metadata})
    # A changed request must not repurpose an interrupted creation.
    assert client.post("/company/routines", json={**body, "cron_expr": "30 * * * *"}).status_code == 409
    assert client.post("/company/routines", json={**body, "enabled": not enabled}).status_code == 409
    assert db.get_schedule(pending["id"])["enabled"] is False
    if pause_pending:
        assert client.post("/company/routines/" + pending["id"] + "/pause").status_code == 200
        assert client.post("/company/routines", json=body).status_code == 409
        assert db.get_schedule(pending["id"])["enabled"] is False
        assert client.post("/company/routines/" + pending["id"] + "/resume").status_code == 200
        assert db.get_goal(goal["id"])["metadata"]["routine_ids"] == [pending["id"]]
        return
    result = client.post("/company/routines", json=body)
    assert result.status_code == 201, result.text
    assert result.json()["id"] == pending["id"] and result.json()["enabled"] is enabled
    assert "_agno_pending_creation" not in result.json()["payload"]
    assert db.get_goal(goal["id"])["metadata"]["routine_ids"] == [pending["id"]]
    assert db.get_schedules()[1] == 1
    # A later duplicate POST must not reactivate a deliberate pause.
    assert client.post("/company/routines/" + pending["id"] + "/pause").status_code == 200
    assert client.post("/company/routines", json=body).status_code == 409
    assert db.get_schedule(pending["id"])["enabled"] is False


@pytest.mark.parametrize("isolation", [False, True])
def test_pending_routine_creation_cannot_be_recovered_by_another_creator(tmp_path, monkeypatch, isolation):
    from datetime import datetime, timedelta, timezone

    import jwt

    from agno.os.config import AuthorizationConfig

    secret = "pending-routine-test-secret"
    db = SqliteDb(db_file=str(tmp_path / "pending.db"))
    os = AgentOS(
        id="pending-routines",
        db=db,
        agents=[Agent(id="reader", telemetry=False)],
        company=CompanyConfig(),
        telemetry=False,
        authorization=True,
        authorization_config=AuthorizationConfig(
            verification_keys=[secret], algorithm="HS256", user_isolation=isolation
        ),
    )

    def headers(user):
        return {
            "Authorization": "Bearer "
            + jwt.encode(
                {
                    "sub": user,
                    "aud": "pending-routines",
                    "scopes": ["goals:write", "routines:write", "schedules:write", "agents:reader:run"],
                    "exp": datetime.now(timezone.utc) + timedelta(hours=1),
                },
                secret,
                algorithm="HS256",
            )
        }

    original = db.add_goal_routine

    def fail(*args, **kwargs):
        raise RuntimeError("Link interrupted")

    with TestClient(os.get_app()) as client:
        goal = client.post("/company/goals", json={"name": "Docs"}, headers=headers("alice")).json()
        body = dict(
            goal_id=goal["id"],
            name="refresh",
            template="refresh",
            executor_type="agent",
            executor_id="reader",
            cron_expr="0 * * * *",
        )
        monkeypatch.setattr(db, "add_goal_routine", fail)
        with pytest.raises(RuntimeError, match="Link interrupted"):
            client.post("/company/routines", json=body, headers=headers("alice"))
        pending = db.get_schedules()[0][0]
        assert pending["user_id"] == "alice"
        monkeypatch.setattr(db, "add_goal_routine", original)
        bob = client.post("/company/routines", json=body, headers=headers("bob"))
        # Scheduler names are per creator: Bob can create his own, but cannot recover Alice's.
        assert bob.status_code == 201, bob.text
        assert bob.json()["id"] != pending["id"] and bob.json()["user_id"] == "bob"
        assert db.get_schedule(pending["id"])["enabled"] is False
        alice = client.post("/company/routines", json=body, headers=headers("alice"))
        assert alice.status_code == 201, alice.text
        assert alice.json()["id"] == pending["id"] and alice.json()["enabled"] is True
    db.close()


@pytest.mark.parametrize("instructions", [None, "", "  "])
def test_custom_routine_requires_instructions(system, instructions):
    client, _, _ = system
    goal = client.post("/company/goals", json={"name": "Custom"}).json()
    response = client.post(
        "/company/routines",
        json=dict(
            goal_id=goal["id"],
            name="custom",
            executor_type="agent",
            executor_id="reader",
            cron_expr="0 * * * *",
            instructions=instructions,
        ),
    )
    assert response.status_code == 422, response.text


def test_custom_routine_edits_and_frozen_template(system, monkeypatch):
    client, _, db = system
    goal = client.post("/company/goals", json={"name": "Custom"}).json()
    response = client.post(
        "/company/routines",
        json=dict(
            goal_id=goal["id"],
            name="custom",
            executor_type="agent",
            executor_id="reader",
            cron_expr="0 * * * *",
            instructions="Check quietly",
        ),
    )
    assert response.status_code == 201, response.text
    routine = response.json()
    assert routine["payload"]["metadata"]["template"] is None
    path = "/company/routines/" + routine["id"]
    changed = client.patch(path, json={"name": "renamed", "instructions": "New instructions", "cron_expr": "0 9 * * *"})
    assert changed.status_code == 200, changed.text
    assert changed.json()["name"] == goal["id"] + ".renamed"
    assert changed.json()["payload"]["message"].endswith("New instructions")
    assert client.patch(path, json={"instructions": " "}).status_code == 422
    assert client.patch(path, json={"name": "!"}).status_code == 422
    assert client.patch(path, json={"name": ""}).status_code == 422
    assert client.patch(path, json={"executor_id": "missing"}).status_code == 422
    assert db.get_schedule(routine["id"])["payload"]["metadata"]["auto_accept"] is False
    templated = client.post(
        "/company/routines",
        json=dict(
            goal_id=goal["id"],
            name="template",
            template="summary",
            executor_type="agent",
            executor_id="reader",
            cron_expr="0 * * * *",
        ),
    ).json()
    monkeypatch.setattr(
        "agno.company.routines.load_routine_skills", lambda: pytest.fail("Existing instructions must not reload Skills")
    )
    edited = client.patch("/company/routines/" + templated["id"], json={"name": "saved-template"})
    assert edited.status_code == 200
    assert edited.json()["payload"]["message"] == templated["payload"]["message"]
    edited = client.patch("/company/routines/" + templated["id"], json={"instructions": "Human-edited summary"})
    assert edited.status_code == 200
    assert edited.json()["payload"]["metadata"] == templated["payload"]["metadata"]
    assert "instructions" not in edited.json()["payload"]["metadata"]


def test_isolated_company_reads_require_subject_and_executor_edits_require_run_scope(tmp_path):
    import jwt

    from agno.os.config import AuthorizationConfig

    secret = "company-contract-secret"
    db = SqliteDb(db_file=str(tmp_path / "identity.db"))
    os = AgentOS(
        id="contract",
        db=db,
        agents=[Agent(id="reader", telemetry=False), Agent(id="other", telemetry=False)],
        company=CompanyConfig(),
        telemetry=False,
        authorization=True,
        authorization_config=AuthorizationConfig(verification_keys=[secret], algorithm="HS256", user_isolation=True),
    )
    scopes = [
        "goals:read",
        "goals:write",
        "projects:read",
        "tasks:read",
        "sources:read",
        "routines:read",
        "routines:write",
        "schedules:write",
        "schedules:read",
        "agents:reader:run",
        "wiki:read",
    ]

    def headers(subject):
        claims = {"aud": "contract", "scopes": scopes}
        if subject:
            claims["sub"] = subject
        return {"Authorization": "Bearer " + jwt.encode(claims, secret, algorithm="HS256")}

    with TestClient(os.get_app()) as client:
        goal = client.post("/company/goals", json={"name": "Identity"}, headers=headers("owner")).json()
        routine = client.post(
            "/company/routines",
            json=dict(
                goal_id=goal["id"],
                name="custom",
                instructions="Quiet",
                executor_type="agent",
                executor_id="reader",
                cron_expr="0 * * * *",
            ),
            headers=headers("owner"),
        )
        assert routine.status_code == 201, routine.text
        path = "/company/routines/" + routine.json()["id"]
        for route in [
            "/company/goals",
            "/company/goals/" + goal["id"],
            "/company/projects",
            "/company/tasks",
            "/company/sources",
            "/company/routines",
            path + "/runs",
            "/company/attention",
        ]:
            result = client.get(route, headers=headers(None))
            assert result.status_code == 403, (route, result.text)
        refused = client.patch(path, json={"executor_id": "other"}, headers=headers("owner"))
        assert refused.status_code == 403, refused.text
        assert db.get_schedule(routine.json()["id"])["target_id"] == "reader"
    db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("async_tools", [False, True])
async def test_source_tool_requires_write_scope_and_hides_injected_identity(tmp_path, async_tools):
    from types import SimpleNamespace

    from agno.os.auth import _default_authorization_provider
    from agno.os.authz.provider import AuthorizationContext
    from agno.run.authorization import RunAuthorization
    from agno.run.base import RunContext
    from agno.tools.company import CompanyTools

    db = SqliteDb(db_file=str(tmp_path / "scoped-source.db"))
    goal = CompanyManager(db).create(name="Owned", user_id="owner")
    toolkit = CompanyTools(db, user_isolation=True)
    authority = RunAuthorization(
        _default_authorization_provider(), AuthorizationContext(principal_id="owner", scopes=["sources:read"])
    )
    context = RunContext(run_id="run", session_id="session", authorization=authority)
    fn = toolkit.aadd_goal_source if async_tools else toolkit.add_goal_source
    arguments = dict(
        goal_id=goal["id"],
        reference="https://example.test/page",
        _agno_run_context=context,
        _agno_agent=SimpleNamespace(id="finder"),
    )
    with pytest.raises(PermissionError):
        if async_tools:
            await fn(**arguments)
        else:
            fn(**arguments)
    authority.context.scopes = ["sources:write"]
    result = json.loads(await fn(**arguments) if async_tools else fn(**arguments))
    assert result["config"]["metadata"] == {"agent_id": "finder", "run_id": "run"}
    function = (toolkit.get_async_functions() if async_tools else toolkit.functions)["add_goal_source"]
    function.process_entrypoint()
    assert not any(key.startswith("_agno") for key in function.parameters["properties"])
    # The type an agent names is checked: local Sources still need a human.
    with pytest.raises(PermissionError, match="require a human"):
        if async_tools:
            await fn(**{**arguments, "reference": str(tmp_path), "type": "markdown"})
        else:
            fn(**{**arguments, "reference": str(tmp_path), "type": "markdown"})
    db.close()


@pytest.mark.parametrize("task_status", ["backlog", "ready", "in_progress", "in_review", "done", "cancelled"])
@pytest.mark.parametrize("run_status", ["ERROR", "CANCELLED", "FAILED", "error", "COMPLETED"])
def test_summary_failure_predicate_matches_attention(task_status, run_status):
    from agno.company.summary import _summary_report

    report = _summary_report(
        {"name": "Goal"},
        {},
        [
            {
                "id": "task",
                "title": "Work",
                "status": task_status,
                "result": {"status": run_status, "error": "Execution detail"},
            }
        ],
        "Observed state",
        "",
    )
    # A failed run moves its Task to review. One stored before that is still In progress.
    unresolved = task_status in {"in_progress", "in_review"} and run_status in {"ERROR", "CANCELLED"}
    assert ("No failed Tasks." not in report) == unresolved


@pytest.mark.parametrize("isolation", [False, True])
def test_executor_edit_reauthorizes_existing_policy_and_restamps_grant(tmp_path, isolation):
    import jwt

    from agno.os.config import AuthorizationConfig

    secret = "company-policy-executor-edit-secret"
    db = SqliteDb(db_file=str(tmp_path / "policy-edit.db"))
    os = AgentOS(
        id="policy-edit",
        db=db,
        agents=[Agent(id="reader", db=db, telemetry=False), Agent(id="other", db=db, telemetry=False)],
        company=CompanyConfig(),
        telemetry=False,
        authorization=True,
        authorization_config=AuthorizationConfig(
            verification_keys=[secret], algorithm="HS256", user_isolation=isolation
        ),
    )

    def headers(scopes):
        return {
            "Authorization": "Bearer "
            + jwt.encode({"sub": "owner", "aud": "policy-edit", "scopes": scopes}, secret, algorithm="HS256")
        }

    admin = headers(["agent_os:admin"])
    with TestClient(os.get_app()) as client:
        goal = client.post("/company/goals", json={"name": "Policy"}, headers=admin).json()
        created = client.post(
            "/company/routines",
            json=dict(
                goal_id=goal["id"],
                name="custom",
                instructions="Inspect",
                executor_type="agent",
                executor_id="reader",
                cron_expr="0 * * * *",
                auto_accept=dict(executor_type="agent", executor_id="reader", limits={"expires_at": 4102444800}),
            ),
            headers=admin,
        )
        assert created.status_code == 201, created.text
        routine_id = created.json()["id"]
        before = db.get_schedule(routine_id)
        scopes = ["goals:read", "routines:write", "schedules:write", "tasks:write", "wiki:read", "agents:other:run"]
        denied = client.patch("/company/routines/" + routine_id, json={"executor_id": "other"}, headers=headers(scopes))
        assert denied.status_code == 403, denied.text
        assert db.get_schedule(routine_id) == before
        generic = client.patch(
            "/schedules/" + routine_id, json={"endpoint": "/agents/other/runs"}, headers=headers(scopes)
        )
        assert generic.status_code == 409, generic.text
        assert db.get_schedule(routine_id) == before
        scopes.append("agents:reader:run")
        changed = client.patch(
            "/company/routines/" + routine_id, json={"executor_id": "other"}, headers=headers(scopes)
        )
        assert changed.status_code == 200, changed.text
        after = db.get_schedule(routine_id)
        assert after["target_id"] == "other"
        assert after["payload"]["metadata"]["auto_accept"] == before["payload"]["metadata"]["auto_accept"]
        assert after["payload"]["_agno_company_acceptance"] != before["payload"]["_agno_company_acceptance"]


def test_managed_schedule_mutations_use_company_routes(system):
    client, os, db = system
    goal = client.post("/company/goals", json={"name": "SDK"}).json()
    created = client.post(
        "/company/routines",
        json=dict(
            goal_id=goal["id"],
            name="check",
            instructions="Check",
            executor_type="agent",
            executor_id="reader",
            cron_expr="0 * * * *",
        ),
    )
    assert created.status_code == 201
    identifier = created.json()["id"]
    assert client.patch("/schedules/" + identifier, json={"payload": {"message": "Break metadata"}}).status_code == 409
    assert client.post("/schedules/" + identifier + "/trigger").status_code == 409
    assert client.post("/company/goals/" + goal["id"] + "/archive").status_code == 200
    assert client.post("/company/routines/" + identifier + "/pause").status_code == 404
    assert client.post("/company/routines/" + identifier + "/resume").status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("automation", [False, True])
async def test_archived_goal_prevents_executor_dispatch(tmp_path, monkeypatch, automation):
    from types import SimpleNamespace

    from agno.company.routines import _CompanyScheduleExecutor
    from agno.company.scheduler import CompanyScheduleExecutor
    from agno.scheduler import ScheduleManager

    db = SqliteDb(db_file=str(tmp_path / "archive-dispatch.db"))
    manager = CompanyManager(db)
    goal = manager.create(name="SDK")
    manager.archive(goal["id"])
    # A scheduler can still encounter a Routine left behind by an older deployment.
    schedule = ScheduleManager(db).create(
        name="check",
        cron="0 * * * *",
        endpoint="/agents/reader/runs",
        payload={"message": "check", "metadata": {"goal_id": goal["id"]}},
        provenance={"managed_by": "company", "target_type": "agent", "target_id": "reader"},
    )
    dispatch = AsyncMock()
    monkeypatch.setattr(ScheduleExecutor, "_call_endpoint", dispatch)
    options = dict(company_db=db, schedule_db=db, base_url="http://test", internal_service_token="internal")
    executor = (
        _CompanyScheduleExecutor(SimpleNamespace(_company_db=db, db=db), None, **options)
        if automation
        else CompanyScheduleExecutor(**options)
    )
    result = await executor.execute(schedule, db)
    assert result["status"] == "failed" and "archived" in result["error"]
    dispatch.assert_not_awaited()
    assert db.get_schedule(schedule.id)["enabled"] is False
    assert db.get_schedule(schedule.id)["disabled_reason"] == "company_goal_archived"
    db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("async_tools", [False, True])
async def test_team_source_uses_injected_team_identity(tmp_path, async_tools):
    from types import SimpleNamespace

    from agno.run.base import RunContext
    from agno.tools.company import CompanyTools

    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    goal = CompanyManager(db).create(name="SDK")
    toolkit = CompanyTools(db)
    fn = toolkit.aadd_goal_source if async_tools else toolkit.add_goal_source
    kwargs = dict(
        goal_id=goal["id"],
        reference="https://example.com",
        _agno_team=SimpleNamespace(id="team-finder"),
        _agno_run_context=RunContext(run_id="team-run", session_id="session"),
    )
    first = json.loads(await fn(**kwargs) if async_tools else fn(**kwargs))
    again = json.loads(await fn(**kwargs) if async_tools else fn(**kwargs))
    assert again["id"] == first["id"]
    assert first["config"]["metadata"] == {"team_id": "team-finder", "run_id": "team-run"}
    db.close()


def test_internal_scheduler_owner_is_provisioned_without_company(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from agno.os.middleware.user_scope import sync_directory_from_request

    provision = Mock()
    monkeypatch.setattr("agno.os.auth.provision_user_with_default_role", provision)
    store = object()
    request = SimpleNamespace(
        state=SimpleNamespace(authenticated=True, is_internal_service=True),
        app=SimpleNamespace(state=SimpleNamespace(user_store=store, user_auto_provision=True)),
    )
    sync_directory_from_request(request, "schedule-owner")
    assert provision.call_args.args[2] == "schedule-owner"
    request.state.is_internal_service = False
    sync_directory_from_request(request, "jwt-user")
    assert provision.call_count == 1


def test_yaml_goals_with_runtime_config_are_not_silently_discarded(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "yaml-runtime.db"))
    config = tmp_path / "config.yaml"
    config.write_text("company:\n  goals:\n    - name: YAML goal\n")
    os = AgentOS(db=db, config=str(config), company=CompanyConfig(db=db), telemetry=False)
    assert os.company.db is db and os.company.goals[0].name == "YAML goal"
    with pytest.raises(ValueError, match="not both"):
        AgentOS(db=db, config=str(config), company=CompanyConfig(goals=[Goal(name="Code goal")]), telemetry=False)
    db.close()


def test_routine_create_racing_with_goal_delete_removes_the_unlinked_schedule(system, monkeypatch):
    client, _, db = system
    goal = client.post("/company/goals", json={"name": "Docs"}).json()["id"]
    create_schedule = db.create_schedule

    def delete_then_insert(fields):
        assert db.delete_goal(goal)
        return create_schedule(fields)

    monkeypatch.setattr(db, "create_schedule", delete_then_insert)
    refused = client.post(
        "/company/routines",
        json=dict(goal_id=goal, name="intake", executor_type="agent", executor_id="reader", instructions="Review"),
    )
    assert refused.status_code == 422 and "archived" in refused.json()["detail"]
    assert db.get_schedules()[1] == 0


def test_deleting_a_goal_archives_its_routines_and_restoring_brings_them_back(system):
    from agno.db.schemas.scheduler import ScheduleRun
    from agno.scheduler import ScheduleManager

    client, _, db = system
    goal = client.post("/company/goals", json={"name": "Docs"}).json()["id"]
    other = client.post("/company/goals", json={"name": "Site"}).json()["id"]

    def routine(parent, name, **fields):
        response = client.post(
            "/company/routines",
            json=dict(
                goal_id=parent, name=name, executor_type="agent", executor_id="reader", instructions="Review", **fields
            ),
        )
        assert response.status_code == 201, response.text
        return response.json()["id"]

    active = routine(goal, "daily", cron="0 9 * * *")
    paused = routine(goal, "paused", cron="0 9 * * *")
    archived = routine(goal, "archived")
    on_demand = routine(goal, "on-demand")
    kept = routine(other, "daily", cron="0 9 * * *")
    ordinary = ScheduleManager(db).create(
        name="ordinary", endpoint="/agents/reader/runs", cron="0 9 * * *", payload={"metadata": {"goal_id": goal}}
    )
    assert client.post(f"/company/routines/{paused}/pause").status_code == 200
    assert client.post(f"/company/routines/{archived}/archive").status_code == 200
    for identifier in (active, archived, kept):
        db.create_schedule_run(
            ScheduleRun(id=identifier, schedule_id=identifier, status="success", triggered_at=1).to_dict()
        )

    before = {identifier: db.get_schedule(identifier) for identifier in (active, paused, archived, on_demand)}
    assert client.post("/company/goals/" + goal + "/archive").status_code == 200
    for identifier in (active, paused, archived, on_demand):
        assert client.get("/company/routines/" + identifier).status_code == 404
        shown = client.get(f"/company/routines/{identifier}?include_deleted=true").json()
        assert shown["deleted_at"] is not None and shown["enabled"] is False and shown["goal_status"] == "archived"
        assert client.post(f"/company/routines/{identifier}/trigger").status_code == 404
    assert client.get("/company/routines", params={"goal_id": goal}).json()["data"] == []
    # Run history is kept, and nothing outside the Goal is touched.
    assert db.get_schedule_runs(active)[1] == 1 and db.get_schedule_runs(archived)[1] == 1
    assert db.get_schedule(archived) == before[archived]
    assert db.get_schedule(kept)["enabled"] and db.get_schedule_runs(kept)[1] == 1
    assert db.get_schedule(ordinary.id)["enabled"]
    assert client.get(f"/company/goals/{goal}?include_deleted=true").json()["metadata"]["routine_ids"] == []

    restored = client.post(f"/company/goals/{goal}/restore").json()
    assert sorted(restored["metadata"]["routine_ids"]) == sorted([active, paused, on_demand])
    assert restored["counts"]["routines"] == 3
    listed = {row["id"]: row for row in client.get("/company/routines", params={"goal_id": goal}).json()["data"]}
    assert set(listed) == {active, paused, on_demand}
    # A paused Routine and an on-demand one return exactly as they were.
    assert db.get_schedule(paused) == before[paused] and db.get_schedule(on_demand) == before[on_demand]
    # A scheduled Routine that was enabled returns paused, with the reason, and is not otherwise edited.
    assert listed[active]["enabled"] is False and listed[active]["disabled_reason"] == "company_goal_archived"
    unchanged = {"enabled": True, "disabled_reason": None}
    assert {**db.get_schedule(active), **unchanged} == {**before[active], **unchanged}
    resumed = client.post(f"/company/routines/{active}/resume")
    assert (
        resumed.status_code == 200 and resumed.json()["enabled"] is True and resumed.json()["disabled_reason"] is None
    )
    # The Routine a person archived stays archived until they restore it.
    assert db.get_schedule(archived) == before[archived]
    assert client.post(f"/company/routines/{archived}/restore").status_code == 200


def test_deployment_rejects_conflicting_goals_before_sync(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "duplicate.db"))
    goal = Goal(id="triage", name="Triage", objective="First", sync_on_deploy=True)
    other = goal.model_copy(update={"objective": "Second"})
    app = AgentOS(db=db, company=CompanyConfig(goals=[goal, other]), telemetry=False).get_app()
    with pytest.raises(ValueError, match="triage.*objective"), TestClient(app):
        pass
    assert db.get_goal("triage") is None
    # A second declaration can still contribute Routines while omitting the objective.
    part = Goal(id="triage", name="Triage", sync_on_deploy=True)
    app = AgentOS(db=db, company=CompanyConfig(goals=[part, goal]), telemetry=False).get_app()
    with TestClient(app):
        assert db.get_goal("triage")["objective"] == "First"
    db.close()


def test_deploy_requires_stable_id_and_valid_name(tmp_path):
    from agno.company.bootstrap import rehydrate_goal

    db = SqliteDb(db_file=str(tmp_path / "names.db"))
    with pytest.raises(ValueError, match="id"):
        rehydrate_goal(db, Goal(name="Triage", sync_on_deploy=True), trusted=True)
    goal = Goal(id="triage", name="Triage", sync_on_deploy=True)
    rehydrate_goal(db, goal, trusted=True)
    with pytest.raises(ValueError, match="name"):
        rehydrate_goal(db, goal.model_copy(update={"name": " "}), trusted=True)
    assert db.get_goal("triage")["name"] == "Triage"
    db.close()


@pytest.mark.parametrize("sync", [False, True])
def test_deploy_seeds_resolved_name_from_goal_subclass(tmp_path, sync):
    from agno.company.bootstrap import rehydrate_goal

    class Triage(Goal):
        name: str = "Triage"

    db = SqliteDb(db_file=str(tmp_path / "seed.db"))
    goal = Triage(id="triage", sync_on_deploy=sync)
    assert rehydrate_goal(db, goal, trusted=True)["name"] == "Triage"
    db.update_goal(goal.id, name="My triage")
    assert rehydrate_goal(db, goal, trusted=True)["name"] == "My triage"
    db.close()


@pytest.mark.parametrize("full_first", [False, True])
@pytest.mark.parametrize("existing", [False, True], ids=["fresh", "first-opt-in"])
def test_split_goal_sync_is_independent_of_declaration_order(tmp_path, mocker, existing, full_first):
    from agno.company import Source

    db = SqliteDb(db_file=str(tmp_path / "split.db"))
    path = "/company/goals/triage"
    if existing:
        old = Goal(id="triage", name="Triage", objective="Old objective")
        app = AgentOS(db=db, company=CompanyConfig(goals=[old]), telemetry=False).get_app()
        with TestClient(app) as client:
            assert client.patch(path, json={"objective": None}).status_code == 200

    part = Goal(id="triage", name="Triage", sync_on_deploy=existing, sources=[Source(type="github", reference="org/a")])
    full = Goal(
        id="triage",
        name="Triage",
        objective="From Git",
        sync_on_deploy=True,
        sources=[Source(type="github", reference="org/b")],
    )
    sync = mocker.spy(db, "sync_goal_declaration")
    goals = [full, part] if full_first else [part, full]
    for startup in (1, 2):
        app = AgentOS(db=db, company=CompanyConfig(goals=goals), telemetry=False).get_app()
        with TestClient(app) as client:
            assert client.get(path).json()["objective"] == "From Git"
            assert {s["reference"] for s in db.get_sources(goal_id="triage")[0]} == {"org/a", "org/b"}
            assert sync.call_count == startup
        goals = list(reversed(goals))
    db.close()


def test_split_goal_keeps_seed_only_field_out_of_sync(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "seed-only-field.db"))
    synced = Goal(id="triage", name="Triage", sync_on_deploy=True)
    seed = Goal(id="triage", name="Triage", objective="Initial")
    for declared in ("Initial", "Changed in Git"):
        goals = [synced, seed.model_copy(update={"objective": declared})]
        app = AgentOS(db=db, company=CompanyConfig(goals=goals), telemetry=False).get_app()
        with TestClient(app) as client:
            assert client.get("/company/goals/triage").json()["objective"] == "Initial"
    db.close()


@pytest.mark.parametrize("existing_table", [False, True])
def test_synced_goal_without_routines_can_use_read_only_scheduler(tmp_path, existing_table):
    import sqlite3

    from sqlalchemy import create_engine

    from agno.company.bootstrap import rehydrate_goal

    path = tmp_path / "scheduler.db"
    sqlite3.connect(path).close()
    if existing_table:
        writable = SqliteDb(db_file=str(path))
        rehydrate_goal(writable, Goal(id="other", name="Other", sync_on_deploy=True), trusted=True)
        writable.close()
    scheduler = SqliteDb(db_engine=create_engine(f"sqlite:///file:{path}?mode=ro&uri=true"))
    company = SqliteDb(db_file=str(tmp_path / "company.db"))
    goal = Goal(id="triage", name="Triage", sync_on_deploy=True)
    app = AgentOS(db=scheduler, company=CompanyConfig(db=company, goals=[goal]), telemetry=False).get_app()
    with TestClient(app) as client:
        assert client.get("/company/goals/triage").json()["name"] == "Triage"
        assert scheduler.table_exists(scheduler.goal_declarations_table_name) == existing_table
        assert client.post("/company/goals/triage/archive").status_code == 200
    scheduler.close()
    company.close()


@pytest.mark.parametrize("explicit_first", [False, True])
def test_first_opt_in_applies_only_explicit_routine_fields_across_goal_parts(tmp_path, explicit_first):
    db = SqliteDb(db_file=str(tmp_path / "opt-in.db"))
    reader = Agent(id="reader", telemetry=False)
    routine = Routine(
        name="triage",
        executor_type="agent",
        executor_id="reader",
        instructions="Read issues.",
        cron="0 * * * *",
        timezone="Europe/London",
    )
    goal = Goal(id="triage", name="Triage", routines=[routine])
    os = AgentOS(db=db, agents=[reader], company=CompanyConfig(goals=[goal]), telemetry=False)
    with TestClient(os.get_app()):
        (sid,) = db.get_goal("triage")["metadata"]["routine_ids"]
    # An omitted cron keeps the hourly cadence. One part explicitly adopts the default timezone.
    routine = Routine(name="triage", executor_type="agent", executor_id="reader", instructions="Review bugs.")
    implicit = goal.model_copy(update={"routines": [routine], "sync_on_deploy": True})
    explicit = implicit.model_copy(update={"routines": [routine.model_copy(update={"timezone": "UTC"})]})
    parts = [explicit, implicit] if explicit_first else [implicit, explicit]
    os = AgentOS(db=db, agents=[reader], company=CompanyConfig(goals=parts), telemetry=False)
    with TestClient(os.get_app()):
        saved = db.get_schedule(sid)
        assert saved["cron_expr"] == "0 * * * *" and saved["timezone"] == "UTC"
        assert saved["payload"]["message"].endswith("Review bugs.")
    db.close()


@pytest.mark.parametrize("use_async", [False, True])
def test_goal_only_deploy_with_scheduler_without_routine_baselines(tmp_path, use_async):
    import asyncio

    from agno.company.execution import _call
    from agno.db.base import AsyncBaseDb, BaseDb
    from agno.db.sqlite import AsyncSqliteDb

    class PlainScheduler(SqliteDb):
        sync_routine_declarations = BaseDb.sync_routine_declarations

    class AsyncPlainScheduler(AsyncSqliteDb):
        sync_routine_declarations = AsyncBaseDb.sync_routine_declarations

    scheduler = (AsyncPlainScheduler if use_async else PlainScheduler)(db_file=str(tmp_path / "schedules.db"))
    company = SqliteDb(db_file=str(tmp_path / "company.db"))
    goal = Goal(id="triage", name="Triage", sync_on_deploy=True)
    app = AgentOS(db=scheduler, company=CompanyConfig(db=company, goals=[goal]), telemetry=False).get_app()
    with TestClient(app) as client:
        assert client.get("/company/goals/triage").json()["name"] == "Triage"
    with pytest.raises(NotImplementedError):
        asyncio.run(_call(scheduler, "sync_routine_declarations", goal.id, {"scan": {}}))
    asyncio.run(_call(scheduler, "close"))
    company.close()
