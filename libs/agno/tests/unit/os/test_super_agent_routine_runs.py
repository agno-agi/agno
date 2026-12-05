"""A Routine run on Super Agent: what it is offered, what it is told, and whose authority it holds
after a person confirms a tool call."""

import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from agno.company import Goal, Routine
from agno.company.bootstrap import rehydrate_goal
from agno.company.manager import CompanyManager
from agno.company.routines import _NOT_ON_SUPER_AGENT, load_routine_skills
from agno.company.scheduler import CompanyScheduleExecutor
from agno.db.sqlite import SqliteDb
from agno.job_queue import QueueConfig
from agno.job_queue.store import InMemoryQueueStore
from agno.os import AgentOS, Authorization, CompanyConfig, OSManager
from agno.os.job_queue import QueueWorker
from agno.os.manager import linked_work
from agno.os.services.runs import continue_paused_run
from agno.registry._reserved import MANAGER_TEAM_ID, MINI_AGENT_ID
from agno.run.authorization import current_authorization
from agno.tools import tool
from tests.unit.os.routers.test_company_manager_routines import (
    PLATFORM_SCOPES,
    SECRET,
    SUPER_AGENT_ENDPOINT,
    SUPER_AGENT_ROUTINE,
    ScriptedModel,
    headers,
)

RUNS = "/teams/" + MANAGER_TEAM_ID + "/runs"
OTHER_SESSIONS = {"search_past_sessions", "read_past_session"}
THIS_SESSION = {"get_chat_history", "search_chat_history"}
PRIVATE = "my salary review is on Friday"


class Recording(ScriptedModel):
    """A scripted model that keeps the tools it is offered and the messages it is sent, per request."""

    def __init__(self, steps=()):
        super().__init__(steps)
        self.offered = []
        self.sent = []

    def invoke(self, messages, *args, **kwargs):
        self.offered.append({item["function"]["name"] for item in kwargs.get("tools") or [] if "function" in item})
        self.sent.append([(message.role, str(message.content)) for message in messages])
        return super().invoke(messages, *args, **kwargs)


def permitted(authority, resource, action):
    try:
        authority.require(resource, action)
    except PermissionError:
        return False
    return True


def tools(seen):
    @tool(requires_confirmation=True)
    def record_reading(value: str) -> str:
        """Record a meter reading."""
        return "recorded " + value

    @tool
    def note_authority() -> str:
        """Note the authority this call runs under."""
        authority = current_authorization()
        seen.append(
            {
                "kind": type(authority).__name__,
                "routine_id": getattr(authority, "routine_id", None),
                "goal_id": getattr(authority, "goal_id", None),
                "endpoint": getattr(authority, "endpoint", None),
                "principal": getattr(getattr(authority, "context", None), "principal_id", None),
                "changes_schedules": authority is None or permitted(authority, "schedules", "write"),
                "writes_goals": authority is None or permitted(authority, "goals", "write"),
                "writes_sources": authority is None or permitted(authority, "sources", "write"),
                "reads_tasks": authority is None or permitted(authority, "tasks", "read"),
            }
        )
        return "noted"

    return [record_reading, note_authority]


@asynccontextmanager
async def system(tmp_path, monkeypatch, *, authorization=True, durable=False, agui=False):
    # The scripted model stands in for a provider that is sent the message before the person's.
    monkeypatch.setattr(linked_work, "_delivers", lambda model: True)
    seen = []
    db = SqliteDb(db_file=str(tmp_path / "company.db"))
    os = AgentOS(
        id="routine-test",
        db=db,
        company=CompanyConfig(model=ScriptedModel()),
        manager=OSManager(model=Recording(), access_docs=False, offload_tool_results=False, tools=tools(seen)),
        authorization=Authorization(verification_keys=[SECRET], algorithm="HS256", audience="routine-test")
        if authorization
        else False,
        user_isolation=authorization,
        telemetry=False,
    )
    if agui:
        from agno.os.interfaces.agui import AGUI

        os.interfaces.append(AGUI(team=os.manager, prefix="/sa"))
    app = os.get_app()
    worker = None
    if durable:
        worker = QueueWorker(
            InMemoryQueueStore(),
            lambda kind, id, scope=None: os.manager if id == MANAGER_TEAM_ID else None,
            QueueConfig(durable=True),
            authorization_app=app,
        )
        app.state.queue_worker = worker
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        executor = CompanyScheduleExecutor(
            company_db=db,
            schedule_db=db,
            base_url="http://test",
            internal_service_token=os._internal_service_token,
            poll_interval=0.01,
            timeout=10,
        )
        s = SimpleNamespace(os=os, db=db, client=client, executor=executor, worker=worker, seen=seen)
        s.authorization = authorization
        s.headers = headers(scopes=PLATFORM_SCOPES) if authorization else {}
        # With authorization off the request names the person.
        s.person = {} if authorization else {"user_id": "alice"}

        async def request_and_work(method, url, **kwargs):
            response = await client.request(method, url, **kwargs)
            if method == "POST" and response.status_code == 202:
                await work(s)
            return response

        executor._get_client = AsyncMock(return_value=SimpleNamespace(request=request_and_work))
        yield s
    db.close()


async def work(s):
    """Run the one queued job, as the queue worker does."""
    if s.worker is None:
        return
    job = await s.worker.store.claim_job(s.worker.worker_id, s.worker.config.lock_grace_seconds)
    if job is not None:
        await s.worker._execute_claimed(job)


async def chat(s, message, steps=()):
    """One turn of a person's conversation with Super Agent."""
    model = s.os.manager.model = Recording(steps)
    response = await s.client.post(RUNS, headers=s.headers, data={"message": message, "stream": "false", **s.person})
    assert response.status_code == 200, response.text
    return model, response.json()


async def super_agent_routine(s, scopes=None):
    """Alice asks Super Agent for a Routine that Super Agent runs. She owns it, and it is saved with her permissions."""
    goal = CompanyManager(s.db).create(name="Customer renewals", user_id="alice")
    steps = [("create_goal_routine", {"goal_id": goal["id"], **SUPER_AGENT_ROUTINE})]
    asking, s.headers = s.headers, (headers(scopes=scopes) if scopes is not None else s.headers)
    await chat(s, "Watch renewals every Monday", steps)
    s.headers = asking
    row = s.db.get_schedule(s.db.get_goal(goal["id"])["metadata"]["routine_ids"][0])
    assert row["endpoint"] == SUPER_AGENT_ENDPOINT and row["user_id"] == "alice"
    return goal, row


async def run_routine(s, row, steps=()):
    model = s.os.manager.model = Recording(steps)
    result = await s.executor.execute(s.db.get_schedule(row["id"]), s.db, release_schedule=False)
    return model, result


async def approve(s, result, approver=None, stream=False):
    """Confirm the waiting tool call through the team's continue route."""
    requirements = result["requirements"]
    for requirement in requirements:
        requirement["confirmation"] = True
        requirement["tool_execution"]["confirmed"] = True
    form = {"requirements": json.dumps(requirements), "session_id": result["session_id"]}
    form["stream"] = "true" if stream else "false"
    if s.worker is not None:
        form["background"] = "true"
    # A streamed response is read to its end here, so the run has finished when this returns.
    response = await s.client.post(
        f"{RUNS}/{result['run_id']}/continue", headers=approver or s.headers, data={**form, **s.person}
    )
    assert response.status_code == (202 if s.worker is not None else 200), response.text
    await work(s)
    run = await s.client.get(
        f"{RUNS}/{result['run_id']}", headers=approver or s.headers, params={"session_id": result["session_id"]}
    )
    return run.json()


def before_the_input(model, request=0):
    """The message AgentOS sends right before the run's input."""
    return next(
        content for role, content in model.sent[request] if role == "user" and "Who you are talking to" in content
    )


# ----------------------------------------------------------------- the owner's other conversations


@pytest.mark.parametrize("authorization", [True, False])
async def test_a_routine_run_is_not_offered_the_owners_other_conversations(tmp_path, monkeypatch, authorization):
    async with system(tmp_path, monkeypatch, authorization=authorization) as s:
        _, row = await super_agent_routine(s)
        # Alice's own chat is offered her other conversations, before and after the Routine runs.
        model, _ = await chat(s, PRIVATE)
        assert OTHER_SESSIONS | THIS_SESSION <= model.offered[0]
        model, result = await run_routine(s, row, [("record_reading", {"value": "42"}), ("note_authority", {})])
        assert result["status"] == "paused", result
        assert not OTHER_SESSIONS & model.offered[0]
        # The tools that read the run's own conversation stay.
        assert THIS_SESSION <= model.offered[0]
        # The rest of the run, after a person confirms the waiting call, is offered the same.
        run = await approve(s, result)
        assert run["status"] == "COMPLETED", run
        assert len(model.offered) == 3 and not any(OTHER_SESSIONS & offered for offered in model.offered)
        model, _ = await chat(s, "What did I tell you earlier?")
        assert OTHER_SESSIONS <= model.offered[0]


@pytest.mark.parametrize("authorization", [True, False])
async def test_a_routine_run_cannot_read_the_owners_private_chat(tmp_path, monkeypatch, authorization):
    async with system(tmp_path, monkeypatch, authorization=authorization) as s:
        _, row = await super_agent_routine(s)
        await chat(s, PRIVATE)
        # Her own next conversation reads it back.
        model, _ = await chat(s, "What did I tell you earlier?", [("search_past_sessions", {})])
        assert PRIVATE in str(model.sent[-1])
        model, _ = await run_routine(s, row, [("search_past_sessions", {})])
        assert len(model.sent) == 2 and PRIVATE not in str(model.sent)


# ----------------------------------------------------------------- authority after a confirmation


def without(*scopes):
    return [scope for scope in PLATFORM_SCOPES if scope not in scopes]


@pytest.mark.parametrize("door", ["inline", "inline-stream", "durable"])
async def test_a_confirmed_routine_run_keeps_the_routines_limits(tmp_path, monkeypatch, door):
    async with system(tmp_path, monkeypatch, durable=door == "durable") as s:
        # The Routine is saved by someone who may not write Sources.
        goal, row = await super_agent_routine(s, scopes=without("sources:write"))
        model, result = await run_routine(s, row, [("record_reading", {"value": "42"}), ("note_authority", {})])
        assert result["status"] == "paused", result
        # Alice confirms with a token that may write Sources and may not write Goals.
        run = await approve(s, result, approver=headers(scopes=without("goals:write")), stream=door == "inline-stream")
        assert run["status"] == "COMPLETED", run
        assert s.seen == [
            {
                "kind": "_RoutineAuthorization",
                "routine_id": row["id"],
                "goal_id": goal["id"],
                "endpoint": SUPER_AGENT_ENDPOINT,
                "principal": "alice",
                # A Routine proposes work and changes no schedule.
                "changes_schedules": False,
                # The person who confirmed may not, so the rest of the run may not.
                "writes_goals": False,
                # The Routine may not, so a confirmation by someone who may does not add it.
                "writes_sources": False,
                # Both may.
                "reads_tasks": True,
            }
        ]
        # The model was sent the confirmed tool's result, so the waiting call ran.
        assert "recorded 42" in str(model.sent[-1])


async def test_a_run_whose_routine_is_gone_cannot_continue(tmp_path, monkeypatch):
    async with system(tmp_path, monkeypatch) as s:
        _, row = await super_agent_routine(s)
        _, result = await run_routine(s, row, [("record_reading", {"value": "42"}), ("note_authority", {})])
        s.db.delete_schedule(row["id"])
        form = {"requirements": json.dumps(result["requirements"]), "session_id": result["session_id"]}
        response = await s.client.post(f"{RUNS}/{result['run_id']}/continue", headers=s.headers, data=form)
        assert response.status_code == 409 and "the Routine cannot be read" in response.text, response.text
        assert s.seen == []


async def trigger(s, row, steps, token=None):
    """A person runs the Routine now, through the Routine API."""
    model = s.os.manager.model = Recording(steps)
    s.client._transport.app.state.scheduler_executor = s.executor
    response = await s.client.post(f"/company/routines/{row['id']}/trigger", headers=token or s.headers, json={})
    assert response.status_code == 200, response.text
    return model, response.json()


@pytest.mark.parametrize("confirms_with_more", [True, False])
async def test_a_run_triggered_by_hand_goes_on_with_the_confirming_tokens_permissions(
    tmp_path, monkeypatch, confirms_with_more
):
    async with system(tmp_path, monkeypatch) as s:
        _, row = await super_agent_routine(s)
        # Alice triggers with one token and confirms with another. One of the two cannot write Sources.
        less, more = headers(scopes=without("sources:write")), s.headers
        first, second = (less, more) if confirms_with_more else (more, less)
        steps = [("note_authority", {}), ("record_reading", {"value": "42"}), ("note_authority", {})]
        _, result = await trigger(s, row, steps, token=first)
        assert result["status"] == "paused", result
        run = await approve(s, result, approver=second)
        assert run["status"] == "COMPLETED", run
        assert [seen["writes_sources"] for seen in s.seen] == [not confirms_with_more, confirms_with_more]
        assert [seen["changes_schedules"] for seen in s.seen] == [False, False]


async def test_a_triggered_run_continued_with_no_caller_keeps_the_saved_authority(tmp_path, monkeypatch):
    pytest.importorskip("fastmcp")
    from fastmcp import Client

    from agno.os.mcp import build_mcp_server

    async with system(tmp_path, monkeypatch) as s:
        _, row = await super_agent_routine(s, scopes=without("sources:write"))
        steps = [("record_reading", {"value": "42"}), ("note_authority", {})]
        model, result = await trigger(s, row, steps)
        assert result["status"] == "paused", result
        arguments = {
            "team_id": MANAGER_TEAM_ID,
            "run_id": result["run_id"],
            "session_id": result["session_id"],
            "requirements": confirmed(result),
            "user_id": "alice",
        }
        # The in-process MCP client carries no request, so the continuation has no caller.
        async with Client(build_mcp_server(s.os)) as client:
            await client.call_tool("continue_run", arguments)
        assert "recorded 42" in str(model.sent[-1])
        assert len(s.seen) == 1 and s.seen[0]["kind"] == "_RoutineAuthorization"
        assert (s.seen[0]["principal"], s.seen[0]["writes_sources"]) == ("alice", False)


async def test_a_run_triggered_by_hand_keeps_that_persons_permissions_after_confirmation(tmp_path, monkeypatch):
    async with system(tmp_path, monkeypatch) as s:
        # The Routine is saved without sources:write. Alice triggers and confirms it with a token that holds it.
        goal, row = await super_agent_routine(s, scopes=without("sources:write"))
        steps = [("note_authority", {}), ("record_reading", {"value": "42"}), ("note_authority", {})]
        _, result = await trigger(s, row, steps)
        assert result["status"] == "paused", result
        run = await approve(s, result)
        assert run["status"] == "COMPLETED", run
        before, after = s.seen
        assert before == after
        assert after["kind"] == "_RoutineAuthorization" and after["goal_id"] == goal["id"]
        assert (after["writes_sources"], after["changes_schedules"], after["principal"]) == (True, False, "alice")


# ----------------------------------------------------------------- the service behind MCP and A2A


def confirmed(result):
    requirements = result["requirements"]
    for requirement in requirements:
        requirement["confirmation"] = True
        requirement["tool_execution"]["confirmed"] = True
    return requirements


async def test_the_continue_service_refuses_a_routine_run_without_the_routines_authority(tmp_path, monkeypatch):
    async with system(tmp_path, monkeypatch, authorization=False) as s:
        _, row = await super_agent_routine(s)
        _, result = await run_routine(s, row, [("record_reading", {"value": "42"}), ("note_authority", {})])
        with pytest.raises(PermissionError, match="A Company Routine started this run"):
            await continue_paused_run(
                s.os.manager,
                run_id=result["run_id"],
                session_id=result["session_id"],
                user_id="alice",
                requirements=confirmed(result),
            )
        assert s.seen == []


async def test_the_mcp_continue_tool_keeps_the_routines_limits(tmp_path, monkeypatch):
    pytest.importorskip("fastmcp")
    from fastmcp import Client

    from agno.os.mcp import build_mcp_server

    async with system(tmp_path, monkeypatch, authorization=False) as s:
        goal, row = await super_agent_routine(s)
        model, result = await run_routine(s, row, [("record_reading", {"value": "42"}), ("note_authority", {})])
        assert result["status"] == "paused", result
        arguments = {
            "team_id": MANAGER_TEAM_ID,
            "run_id": result["run_id"],
            "session_id": result["session_id"],
            "requirements": confirmed(result),
            "user_id": "alice",
        }
        async with Client(build_mcp_server(s.os)) as client:
            await client.call_tool("continue_run", arguments)
        assert "recorded 42" in str(model.sent[-1])
        assert len(s.seen) == 1 and s.seen[0]["kind"] == "_RoutineAuthorization"
        assert (s.seen[0]["routine_id"], s.seen[0]["goal_id"]) == (row["id"], goal["id"])
        assert s.seen[0]["changes_schedules"] is False
        assert len(model.offered) == 3 and not any(OTHER_SESSIONS & offered for offered in model.offered)


async def test_agui_does_not_continue_a_routine_run(tmp_path, monkeypatch):
    async with system(tmp_path, monkeypatch, authorization=False, agui=True) as s:
        _, row = await super_agent_routine(s)
        _, result = await run_routine(s, row, [("record_reading", {"value": "42"}), ("note_authority", {})])
        assert result["status"] == "paused", result
        call_id = result["requirements"][0]["tool_execution"]["tool_call_id"]
        answer = {"id": "m1", "role": "tool", "toolCallId": call_id, "content": json.dumps({"accepted": True})}
        body = {"threadId": result["session_id"], "runId": "r1", "state": {}, "messages": [answer], "tools": []}
        forwarded = {"forwardedProps": {"user_id": "alice"}, "context": []}
        response = await s.client.post("/sa/agui", json={**body, **forwarded})
        assert response.status_code == 200, response.text
        assert "A Company Routine started this run" in response.text
        assert s.seen == []


async def test_the_continue_service_leaves_a_persons_own_chat_alone(tmp_path, monkeypatch):
    async with system(tmp_path, monkeypatch, authorization=False) as s:
        _, paused = await chat(s, "Record 42", [("record_reading", {"value": "42"}), ("note_authority", {})])
        assert paused["status"] == "PAUSED", paused
        run = await continue_paused_run(
            s.os.manager,
            run_id=paused["run_id"],
            session_id=paused["session_id"],
            user_id="alice",
            requirements=confirmed(paused),
        )
        assert run.status.value == "COMPLETED"
        assert len(s.seen) == 1 and s.seen[0]["kind"] == "NoneType"


@pytest.mark.parametrize("durable", [False, True])
async def test_a_confirmed_routine_run_keeps_its_limits_with_authorization_off(tmp_path, monkeypatch, durable):
    async with system(tmp_path, monkeypatch, authorization=False, durable=durable) as s:
        goal, row = await super_agent_routine(s)
        _, result = await run_routine(s, row, [("record_reading", {"value": "42"}), ("note_authority", {})])
        assert result["status"] == "paused", result
        run = await approve(s, result)
        assert run["status"] == "COMPLETED", run
        assert len(s.seen) == 1
        seen = s.seen[0]
        assert seen["kind"] == "_RoutineAuthorization"
        assert (seen["routine_id"], seen["goal_id"], seen["endpoint"]) == (row["id"], goal["id"], SUPER_AGENT_ENDPOINT)
        assert seen["changes_schedules"] is False and seen["reads_tasks"] is True


async def test_a_routine_run_names_its_routine_in_metadata_a_request_cannot_set(tmp_path, monkeypatch):
    async with system(tmp_path, monkeypatch) as s:
        goal, row = await super_agent_routine(s)
        _, result = await run_routine(s, row, [("record_reading", {"value": "42"})])
        run = await s.client.get(
            f"{RUNS}/{result['run_id']}", headers=s.headers, params={"session_id": result["session_id"]}
        )
        assert run.json()["metadata"]["agno_company_routine"] == {"id": row["id"], "endpoint": SUPER_AGENT_ENDPOINT}
        # A person's own run cannot claim to be a Routine's.
        forged = json.dumps({"agno_company_routine": {"id": "other"}})
        response = await s.client.post(
            RUNS, headers=s.headers, data={"message": "hello", "stream": "false", "metadata": forged}
        )
        assert response.status_code == 200, response.text
        assert "agno_company_routine" not in (response.json().get("metadata") or {})


@pytest.mark.parametrize("authorization", [True, False])
async def test_a_person_confirming_their_own_chat_keeps_their_own_authority(tmp_path, monkeypatch, authorization):
    async with system(tmp_path, monkeypatch, authorization=authorization) as s:
        _, paused = await chat(s, "Record 42", [("record_reading", {"value": "42"}), ("note_authority", {})])
        assert paused["status"] == "PAUSED", paused
        run = await approve(s, paused)
        assert run["status"] == "COMPLETED", run
        assert len(s.seen) == 1
        if authorization:
            assert s.seen[0]["kind"] == "RunAuthorization" and s.seen[0]["principal"] == "alice"
            assert s.seen[0]["writes_goals"] is True and s.seen[0]["writes_sources"] is True
        else:
            assert s.seen[0]["kind"] == "NoneType"


# ----------------------------------------------------------------- what the run is told


@pytest.mark.parametrize("authorization", [True, False])
async def test_a_routine_run_is_told_nobody_is_present(tmp_path, monkeypatch, authorization):
    async with system(tmp_path, monkeypatch, authorization=authorization) as s:
        goal, row = await super_agent_routine(s)
        # Work waits on a person somewhere in the company.
        CompanyManager(s.db).create_task(title="Renew Acme", goal_id=goal["id"], brief="Call them", user_id="alice")
        model, _ = await chat(s, "hello")
        told = before_the_input(model)
        assert "user id alice" in told and "nobody" not in told
        assert "Needs attention" in told and "Renew Acme" in told
        model, result = await run_routine(s, row)
        assert result["status"] == "success", result
        told = before_the_input(model)
        assert "nobody. A schedule started this run for user id alice." in told
        assert "verified" not in told and "Needs attention" not in told and "Renew Acme" not in told
        # The message sits right before the Routine's instructions, which say the same.
        roles = [role for role, _ in model.sent[0]]
        assert roles[-2:] == ["user", "user"] and "Operate only on Goal" in model.sent[0][-1][1]
        assert "This run is a Routine." in model.sent[0][0][1]


# ----------------------------------------------------------------- templates Super Agent cannot run


def routine(template=None, instructions=None, executor=("team", MANAGER_TEAM_ID), name="routine"):
    body = {"name": name, "executor_type": executor[0], "executor_id": executor[1], "cron_expr": "0 9 * * 1"}
    if template is not None:
        body["template"] = template
    if instructions is not None:
        body["instructions"] = instructions
    return body


def test_super_agent_holds_no_tool_these_templates_call(tmp_path):
    os = AgentOS(
        db=SqliteDb(db_file=str(tmp_path / "os.db")),
        company=CompanyConfig(model=ScriptedModel()),
        manager=OSManager(model=ScriptedModel(), access_docs=False),
        telemetry=False,
    )
    held = set()
    for toolkit in os.manager.tools:
        held |= set(getattr(toolkit, "functions", None) or {})
    skills = load_routine_skills()
    assert set(_NOT_ON_SUPER_AGENT) == {"refresh", "summary"}
    for template, name in _NOT_ON_SUPER_AGENT.items():
        assert name not in held
        assert name in skills.get_skill(template).instructions
    # The intake template calls only tools Super Agent holds.
    assert {"intake_goal_source", "read_goal_source", "propose_company_project"} <= held
    os.db.close()


@pytest.mark.parametrize("template", ["refresh", "summary"])
async def test_api_refuses_a_template_super_agent_cannot_run(tmp_path, monkeypatch, template):
    async with system(tmp_path, monkeypatch) as s:
        goal = CompanyManager(s.db).create(name="Customer renewals", user_id="alice")
        body = {"goal_id": goal["id"], **routine(template)}
        response = await s.client.post("/company/routines", headers=s.headers, json=body)
        assert response.status_code == 422, response.text
        assert f"Super Agent cannot run the {template} template" in response.text
        assert "Run this Routine on Mini Agent, or give it instructions of its own" in response.text
        assert s.db.get_schedules()[1] == 0
        # The same template runs on Mini Agent, and Super Agent runs the Routine's own instructions.
        mini = {"goal_id": goal["id"], **routine(template, executor=("agent", MINI_AGENT_ID), name="on-mini-agent")}
        response = await s.client.post("/company/routines", headers=s.headers, json=mini)
        assert response.status_code == 201, response.text
        # Its own instructions may name the tool it is told to leave alone.
        said = f"Write a paragraph here. Skip the {_NOT_ON_SUPER_AGENT[template]} tool."
        own = {"goal_id": goal["id"], **routine(template, said, name="own-instructions")}
        response = await s.client.post("/company/routines", headers=s.headers, json=own)
        assert response.status_code == 201 and response.json()["endpoint"] == SUPER_AGENT_ENDPOINT, response.text
        # Setup creates Routines through the same check.
        setup = {"name": "Customer renewals", "routines": [routine(template)]}
        response = await s.client.post("/company/setup", headers=s.headers, json=setup)
        assert response.status_code == 422 and "Super Agent cannot run" in response.text, response.text


async def test_api_accepts_the_intake_template_on_super_agent(tmp_path, monkeypatch):
    async with system(tmp_path, monkeypatch) as s:
        goal = CompanyManager(s.db).create(name="Customer renewals", user_id="alice")
        response = await s.client.post(
            "/company/routines", headers=s.headers, json={"goal_id": goal["id"], **routine("intake")}
        )
        assert response.status_code == 201 and response.json()["endpoint"] == SUPER_AGENT_ENDPOINT, response.text


@pytest.mark.parametrize("template", ["refresh", "summary"])
async def test_api_refuses_to_move_a_template_routine_to_super_agent(tmp_path, monkeypatch, template):
    async with system(tmp_path, monkeypatch) as s:
        goal = CompanyManager(s.db).create(name="Customer renewals", user_id="alice")
        body = {"goal_id": goal["id"], **routine(template, executor=("agent", MINI_AGENT_ID))}
        row = (await s.client.post("/company/routines", headers=s.headers, json=body)).json()
        path = "/company/routines/" + row["id"]
        move = {"executor_type": "team", "executor_id": MANAGER_TEAM_ID}
        response = await s.client.patch(path, headers=s.headers, json=move)
        assert response.status_code == 422, response.text
        assert f"Super Agent cannot run the {template} template" in response.text
        assert s.db.get_schedule(row["id"])["endpoint"] == "/agents/" + MINI_AGENT_ID + "/runs"
        # The move goes through with instructions of the Routine's own, whatever they name.
        said = f"Say what changed. Skip the {_NOT_ON_SUPER_AGENT[template]} tool."
        response = await s.client.patch(path, headers=s.headers, json={**move, "instructions": said})
        assert response.status_code == 200 and response.json()["endpoint"] == SUPER_AGENT_ENDPOINT, response.text
        # Stored instructions that name the tool are sent again with a later move.
        back = {"executor_type": "agent", "executor_id": MINI_AGENT_ID}
        assert (await s.client.patch(path, headers=s.headers, json=back)).status_code == 200
        assert (await s.client.patch(path, headers=s.headers, json=move)).status_code == 422
        # Instructions that do not name it move back and forth.
        plain = {**move, "instructions": "Say what changed."}
        assert (await s.client.patch(path, headers=s.headers, json=plain)).status_code == 200
        assert (await s.client.patch(path, headers=s.headers, json=back)).status_code == 200
        assert (await s.client.patch(path, headers=s.headers, json=move)).status_code == 200


@pytest.mark.parametrize("template", ["refresh", "summary"])
async def test_api_edits_a_super_agent_routine_whose_own_instructions_name_the_tool(tmp_path, monkeypatch, template):
    async with system(tmp_path, monkeypatch) as s:
        goal = CompanyManager(s.db).create(name="Customer renewals", user_id="alice")
        said = f"Write a paragraph here. Skip the {_NOT_ON_SUPER_AGENT[template]} tool."
        row = (
            await s.client.post(
                "/company/routines", headers=s.headers, json={"goal_id": goal["id"], **routine(template, said)}
            )
        ).json()
        path = "/company/routines/" + row["id"]
        # An edit form sends every field, the unchanged executor included.
        same = {"executor_type": "team", "executor_id": MANAGER_TEAM_ID}
        assert (await s.client.patch(path, headers=s.headers, json=same)).status_code == 200
        response = await s.client.patch(path, headers=s.headers, json={**same, "cron_expr": "0 10 * * 2"})
        assert response.status_code == 200 and response.json()["cron_expr"] == "0 10 * * 2", response.text


async def test_api_refuses_to_move_a_routine_stored_with_an_earlier_template_text(tmp_path, monkeypatch):
    async with system(tmp_path, monkeypatch) as s:
        goal = CompanyManager(s.db).create(name="Customer renewals", user_id="alice")
        body = {"goal_id": goal["id"], **routine("refresh", executor=("agent", MINI_AGENT_ID))}
        row = (await s.client.post("/company/routines", headers=s.headers, json=body)).json()
        # As a Routine created on 3.3.0 is stored: the template's text had these lines then.
        stored = s.db.get_schedule(row["id"])["payload"]
        earlier = stored["message"].replace(
            "Maintenance only deletes recognized generated pages older than the\nwindow.",
            "Keep brief.md and status.md; maintenance only deletes recognized generated\npages older than the window.",
        )
        assert earlier != stored["message"] and "refresh_company_goal" in earlier
        s.db.update_schedule(row["id"], payload={**stored, "message": earlier})
        move = {"executor_type": "team", "executor_id": MANAGER_TEAM_ID}
        response = await s.client.patch("/company/routines/" + row["id"], headers=s.headers, json=move)
        assert response.status_code == 422, response.text
        assert "Super Agent cannot run the refresh template" in response.text
        assert s.db.get_schedule(row["id"])["endpoint"] == "/agents/" + MINI_AGENT_ID + "/runs"


async def test_api_moves_an_intake_routine_to_super_agent(tmp_path, monkeypatch):
    async with system(tmp_path, monkeypatch) as s:
        goal = CompanyManager(s.db).create(name="Customer renewals", user_id="alice")
        body = {"goal_id": goal["id"], **routine("intake", executor=("agent", MINI_AGENT_ID))}
        row = (await s.client.post("/company/routines", headers=s.headers, json=body)).json()
        move = {"executor_type": "team", "executor_id": MANAGER_TEAM_ID}
        response = await s.client.patch("/company/routines/" + row["id"], headers=s.headers, json=move)
        assert response.status_code == 200 and response.json()["endpoint"] == SUPER_AGENT_ENDPOINT, response.text


@pytest.mark.parametrize("template", ["refresh", "summary"])
async def test_chat_refuses_a_template_super_agent_cannot_run(tmp_path, monkeypatch, template):
    async with system(tmp_path, monkeypatch) as s:
        goal = CompanyManager(s.db).create(name="Customer renewals", user_id="alice")
        steps = [("create_goal_routine", {"goal_id": goal["id"], **routine(template)})]
        model, _ = await chat(s, f"Have Super Agent run the {template} template every Monday", steps)
        assert f"Super Agent cannot run the {template} template" in str(model.sent[-1])
        assert s.db.get_schedules()[1] == 0


@pytest.mark.parametrize("template", ["refresh", "summary"])
def test_a_declaration_refuses_a_template_super_agent_cannot_run(tmp_path, template):
    db = SqliteDb(db_file=str(tmp_path / "declared.db"))
    os = AgentOS(
        db=db,
        company=CompanyConfig(model=ScriptedModel()),
        manager=OSManager(model=ScriptedModel(), access_docs=False),
        telemetry=False,
    )
    declared = Routine(name="weekly", template=template, executor_type="team", executor_id=MANAGER_TEAM_ID)
    with pytest.raises(ValueError, match=f"Super Agent cannot run the {template} template"):
        rehydrate_goal(db, Goal(name="Customer renewals", routines=[declared]), os.registry, agent_os=os)
    assert db.get_goals()[1] == 0
    on_mini_agent = Routine(name="weekly", template=template)
    rehydrate_goal(db, Goal(name="Customer renewals", routines=[on_mini_agent]), os.registry, agent_os=os)
    assert db.get_goals()[1] == 1
    db.close()


@pytest.mark.parametrize("use_async", [False, True])
async def test_a_confirmed_routine_authority_needs_both_permissions(use_async):
    from agno.company.routines import _RoutineAuthorization
    from agno.os.authz.provider import AuthorizationContext
    from agno.os.authz.run_context import restore_authorization
    from agno.os.authz.scope_provider import ScopeAuthorizationProvider
    from agno.run.authorization import RunAuthorization

    def holder(*scopes):
        return RunAuthorization(
            ScopeAuthorizationProvider(), AuthorizationContext(principal_id="alice", scopes=[*scopes])
        )

    authority = _RoutineAuthorization(holder("tasks:read", "goals:write"), routine_id="routine", goal_id="goal")
    authority.confirmed_by = holder("tasks:read", "sources:write")
    # The snapshot a queued continuation carries restores the same authority.
    for held in (authority, restore_authorization(None, authority.snapshot())):
        for resource, action, allowed in (
            ("tasks", "read", True),
            ("goals", "write", False),
            ("sources", "write", False),
        ):
            try:
                if use_async:
                    await held.arequire(resource, action)
                else:
                    held.require(resource, action)
                assert allowed, (resource, action)
            except PermissionError:
                assert not allowed, (resource, action)
