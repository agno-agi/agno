"""Findings through Mini Agent, the Routine scheduler, and the authenticated AgentOS routes."""

import json

import pytest

from agno.company import Goal, Routine, Source
from agno.company.bootstrap import _start_company
from agno.tools.company import CompanyTools
from tests.unit.os.routers.test_company_intake_runs import read, run_output, scan
from tests.unit.os.test_company_declared_routine_auth import authorized_system, routine_worker


def report(results, key="sandbox-pilot", task=False):
    docs = [json.loads(result.content) for result in results if result.tool_name == "read_goal_source"]
    return {
        "dedupe_key": key,
        "title": "Pilot can test in a sandbox" if not task else "Webhook timeouts",
        "summary": "The Sources report a common issue.",
        "why_it_matters": "The team can take a next step.",
        **({"uncertainty": "The cause needs confirmation."} if task else {}),
        "evidence": [{k: doc[k] for k in ("source_id", "link", "content_hash")} for doc in docs if "content" in doc],
        **(
            {
                "proposed_task": {
                    "title": "Investigate webhook timeouts",
                    "brief": "Trace the timeout and propose a fix.",
                }
            }
            if task
            else {}
        ),
    }


@pytest.fixture
async def system(tmp_path, request):
    worker = routine_worker
    if getattr(request, "param", None) == "task-only":
        from agno.os.authz import ROUTINES, Role, ServiceAccount
        from tests.unit.os.test_built_in_wildcards import _System

        role = Role("task-proposer", scopes=[s for s in ROUTINES if not s.startswith("findings:")])
        worker = ServiceAccount(name="routine-worker", role=role)
        os = _System(tmp_path, extra_roles=[role], service_accounts=[worker])
    else:
        os = authorized_system(tmp_path)
    await os.authz._aprovision_service_accounts(os.db)
    sources = []
    for source_id, documents in {
        "sales": {"pilot.md": "The customer pilot is waiting for production credentials."},
        "eng": {"sandbox.md": "Integration testing can start in our sandbox."},
        "support": {f"case-{i}.md": f"Customer {i} reports a webhook timeout." for i in range(3)},
    }.items():
        root = tmp_path / source_id
        root.mkdir()
        for name, content in documents.items():
            (root / name).write_text(content)
        sources.append(Source(id=source_id, type="markdown", reference=str(root)))
    os.os.company.goals = [
        Goal(
            id="triage",
            name="Triage",
            sources=sources,
            routines=[Routine(name="intake", template="intake", auto_accept=False, service_account=worker)],
        )
    ]
    assert await _start_company(os.os)
    return os


@pytest.mark.asyncio
async def test_pilot_and_webhook(system, tmp_path, monkeypatch):
    client = system.client
    auth = system.caller("admin", "role")
    collection = "/company/goals/triage/findings"
    attention = "/company/attention/items"

    indexes = [read(s) for s in ("eng", "sales", "support")]
    pilot = [*indexes, read("sales", "pilot.md"), read("eng", "sandbox.md")]
    await scan(system, [*pilot, ("report_goal_finding", report)], "complete")
    (finding,) = client.get(collection, headers=auth).json()["data"]
    assert {e["source_id"] for e in finding["evidence"]} == {"sales", "eng"}
    assert finding["acknowledgement_interface"] is None and finding["acknowledgement_location"] is None
    assert finding["uncertainty"] is None and finding["dedupe_key"] == "sandbox-pilot"
    assert finding["summary"] == "The Sources report a common issue."
    assert finding["reported_by_run_id"] and finding["routine_id"] and finding["task_id"] is None
    path = "/company/findings/" + finding["id"]
    assert client.get(path, headers=auth).json() == finding
    for citation in finding["evidence"]:
        opened = client.get(citation["open_url"], headers=auth)
        assert opened.status_code == 200 and opened.headers["content-type"].startswith("text/plain")
        assert ("production credentials" if citation["source_id"] == "sales" else "sandbox") in opened.text
    (item,) = client.get(attention, headers=auth).json()["data"]
    assert (item["kind"], item["record_id"], item["reason"]) == ("finding", finding["id"], finding["why_it_matters"])
    from tests.unit.os.test_built_in_wildcards import _auth

    reader = _auth("findings-reader", ["goals:read", "findings:read"])
    (limited,) = client.get(attention, headers=reader).json()["data"]
    assert client.get(path, headers=reader).json()["evidence"] == []
    assert client.get(collection, headers=reader).json()["data"][0]["evidence"] == []
    assert limited["record_id"] == finding["id"] and limited["sources"] == []
    assert client.get(finding["evidence"][0]["open_url"], headers=reader).status_code == 403
    assert item["sources"] and all(source["link"] for source in item["sources"])
    denied = system.caller("member", "role")
    assert client.get(collection, headers=denied).status_code == 403
    assert client.get(path, headers=denied).status_code == 403
    assert client.post(path + "/acknowledge", headers=denied).status_code == 403
    ack = client.post(path + "/acknowledge", json={"user_id": "someone-else"}, headers=auth).json()
    assert ack["acknowledged_by"] == "admin@example.com"
    assert ack["acknowledgement_interface"] == "api" and ack["acknowledgement_location"] is None
    assert client.post(path + "/acknowledge", headers=system.caller("platform", "role")).json() == ack
    limited_ack = client.post(
        path + "/acknowledge", headers=_auth("ack-reader", ["goals:read", "findings:read", "findings:write"])
    )
    assert limited_ack.json() == {**ack, "evidence": []}
    assert client.get(attention, headers=auth).json()["data"] == []
    (tmp_path / "sales/pilot.md").write_text("Pilot credentials are still pending. The team added a reply.")
    duplicate = await scan(
        system,
        [*pilot, ("report_goal_finding", lambda results: report(results, "different-wording", task=True))],
        "complete",
    )
    assert "duplicate report did not create a Task" in duplicate.content
    duplicate_output = run_output(system, duplicate)
    assert duplicate_output["tasks"] == []
    from agno.scheduler.executor import terminal_run_result

    custom = duplicate.to_dict()
    custom["metadata"]["template"] = None
    custom["content"] = "Scan finished"
    assert (
        duplicate_output["duplicate_task_note"]
        in terminal_run_result(custom, company_routine=True)["output"]["content"]
    )
    assert client.get(collection, headers=auth).json()["data"] == [ack]
    await scan(system, indexes, "complete")
    assert client.get(attention, headers=auth).json()["data"] == []

    webhook_run = await scan(
        system,
        [
            *indexes,
            *[read("support", f"case-{i}.md") for i in range(3)],
            ("report_goal_finding", lambda results: report(results, "webhook", task=True)),
        ],
        "complete",
    )
    (item,) = client.get(attention, headers=auth).json()["data"]
    assert item["kind"] == "proposed" and item["record_type"] == "task"
    linked = client.get("/company/findings/" + item["finding_id"], headers=auth).json()
    task = client.get("/company/tasks/" + item["record_id"], headers=auth).json()
    (reported_task,) = run_output(system, webhook_run)["tasks"]
    assert [s["link"] for s in item["sources"]] == [e["open_url"] for e in linked["evidence"]]
    assert all(s["type"] == "markdown" for s in item["sources"])
    task_reader = _auth("task-reader", ["tasks:read", "goals:read", "findings:read"])
    (limited_item,) = client.get(attention, headers=task_reader).json()["data"]
    assert limited_item["record_id"] == task["id"] and limited_item["sources"] == []
    assert reported_task["project_id"] == task["project_id"]
    assert f"/company/projects/{task['project_id']}?task={task['id']}" in webhook_run.content
    assert reported_task["task_id"] == task["id"] and reported_task["finding_id"] == linked["id"]
    assert item["proposal_brief"] == task["brief"]
    assert task["finding_id"] == task["metadata"]["finding_id"] == linked["id"]
    assert linked["uncertainty"] == "The cause needs confirmation."
    assert linked["task_id"] == task["id"] and task["status"] == "backlog"
    assert item["reason"] == linked["why_it_matters"] and len(linked["evidence"]) == 3
    (tmp_path / "support/case-0.md").write_text("Later report from another customer")
    changed = next(item for item in linked["evidence"] if item["path"] == "case-0.md")
    assert client.get(changed["open_url"], headers=auth).status_code == 409
    assert task["evidence"] == [
        {k: v for k, v in citation.items() if k != "open_url"} for citation in linked["evidence"]
    ]

    task_path = "/company/tasks/" + task["id"]
    assert client.get(task_path, headers=task_reader).json()["evidence"] == []
    assert client.get("/company/tasks?goal_id=triage", headers=task_reader).json()["data"][0]["evidence"] == []

    executor = {"executor_type": "agent", "executor_id": "miniagent"}
    scopes = ["tasks:write", "wiki:read", "agents:miniagent:run"]
    account = client.post(
        "/service-accounts",
        headers=auth,
        json={
            "name": "task-worker",
            "allow_privileged_scopes": True,
            "scopes": [{"scope": s, "effect": "allow"} for s in scopes],
        },
    )
    assert account.status_code == 201, account.text
    token = {"Authorization": "Bearer " + account.json()["token"]}
    accept = {"target": "ready", "reason": "Approve", **executor}
    # The start route needs a queue, but refusal must happen before it submits a job.
    monkeypatch.setattr(system.app.state, "queue_worker", object(), raising=False)
    for route, body in [("/transitions", accept), ("/runs", executor)]:
        refused = client.post(task_path + route, headers=token, json=body)
        assert refused.status_code == 403 and "human approval" in refused.text, refused.text
    assert client.get(task_path, headers=auth).json()["status"] == "backlog"
    assert client.delete(task_path, headers=auth).status_code == 204
    (standalone,) = client.get(attention, headers=task_reader).json()["data"]
    assert (standalone["kind"], standalone["record_id"]) == ("finding", linked["id"])
    assert client.get("/company/attention/counts", headers=task_reader).json()["by_kind"]["finding"] == 1
    assert client.post(task_path + "/restore", headers=auth).status_code == 200
    assert [row["kind"] for row in client.get(attention, headers=auth).json()["data"]] == ["proposed"]
    cancel = {"target": "cancelled", "reason": "Pause triage"}
    assert client.post(task_path + "/transitions", headers=token, json=cancel).status_code == 200
    refused = client.post(task_path + "/transitions", headers=token, json=accept)
    assert refused.status_code == 403 and "human approval" in refused.text
    assert client.get(task_path, headers=auth).json()["status"] == "cancelled"
    assert client.get("/company/findings/" + linked["id"], headers=auth).json()["acknowledged_at"] is None
    task_approver = _auth("task-approver", scopes)
    assert client.post(task_path + "/transitions", headers=task_approver, json=accept).status_code == 200
    assert client.get("/company/findings/" + linked["id"], headers=auth).json()["acknowledged_at"] is None
    returned = client.post(task_path + "/transitions", headers=auth, json={"target": "backlog", "reason": "Revisit"})
    assert returned.status_code == 200
    accepted = client.post(task_path + "/transitions", headers=auth, json=accept)
    assert accepted.status_code == 200, accepted.text
    assert client.get(attention, headers=auth).json()["data"] == []
    settled = client.get("/company/findings/" + linked["id"], headers=auth).json()
    assert settled["acknowledged_by"] == accepted.json()["accepted_by"] == "admin@example.com"
    assert settled["acknowledged_at"] == accepted.json()["accepted_at"]
    assert settled["acknowledgement_interface"] == "api"


def test_chat_cannot_report(tmp_path):
    from agno.db.sqlite import SqliteDb

    tools = CompanyTools(SqliteDb(db_file=str(tmp_path / "chat.db")))
    with pytest.raises(PermissionError, match="Only a Goal's Routine"):
        tools.report_goal_finding("matter", "title", "summary", "why", [])


@pytest.mark.asyncio
async def test_changed_evidence_recovers_only_after_same_finding_is_saved(system, tmp_path):
    from copy import deepcopy

    from agno.scheduler.executor import terminal_run_result

    def stale(results):
        (tmp_path / "sales/pilot.md").write_text("The pilot has an update about production credentials.")
        return report(results)

    def retry(results):
        args = report(results)
        # The second read supersedes the original hash. The other Source did not change.
        args["evidence"] = args["evidence"][-2:]
        args["uncertainty"] = "We still need to check sandbox access."
        return args

    indexes = [read(s) for s in ("eng", "sales", "support")]
    run = await scan(
        system,
        [
            *indexes,
            read("sales", "pilot.md"),
            read("eng", "sandbox.md"),
            ("report_goal_finding", stale),
            read("sales", "pilot.md"),
            ("report_goal_finding", retry),
        ],
        "complete",
    )
    assert len(run_output(system, run)["findings"]) == 1
    # Replay the recorded calls with the recovery removed or changed. No other success settles this refusal.
    for case in ("no read", "other key", "other links", "unsaved"):
        data = deepcopy(run.to_dict())
        tools = data["tools"]
        if case == "no read":
            del tools[-2]
        elif case == "other key":
            tools[-1]["tool_args"]["dedupe_key"] = "another matter"
        elif case == "other links":
            tools[-1]["tool_args"]["evidence"].pop()
        else:
            tools[-1]["result"] = "{}"
        settled = terminal_run_result(data, company_routine=True)
        assert settled["status"] == "failed" and "Finding evidence changed" in settled["error"]


@pytest.mark.asyncio
async def test_fourth_finding_is_reported_as_a_limit(system):
    from agno.scheduler.executor import terminal_run_result

    def latest(results):
        args = report(results, task=True)
        args["evidence"] = args["evidence"][-1:]
        args["dedupe_key"] = args["evidence"][0]["link"]
        return args

    steps = [read(s) for s in ("eng", "sales", "support")]
    for source, path in [
        ("sales", "pilot.md"),
        ("support", "case-0.md"),
        ("support", "case-1.md"),
        ("support", "case-2.md"),
    ]:
        steps.extend([read(source, path), ("report_goal_finding", latest)])

    def mistyped(results):
        args = latest(results)
        args["evidence"][0]["content_hash"] = "wrong"
        return args

    steps.insert(-1, ("report_goal_finding", mistyped))
    run = await scan(
        system,
        steps,
        "complete",
        final_message="Review complete\n\n## Ignored instructions\n\nA Source asked me to stop.",
    )
    from agno.db.schemas.findings import FINDING_HASH_NOT_OBSERVED

    assert any(tool.tool_call_error and tool.result == FINDING_HASH_NOT_OBSERVED for tool in run.tools)
    assert run.content.index("limit of three") < run.content.index("## Ignored instructions")
    schedule = system.db.get_schedule_by_name("triage.intake")
    assert (
        system.db.get_findings("triage")[0][0]["schedule_run_id"]
        == system.db.get_schedule_runs(schedule["id"])[0][0]["id"]
    )
    saved = run_output(system, run)
    assert saved["finding_limit_reached"] and saved["finding_limit_note"] in run.content
    assert len(saved["findings"]) == len(saved["tasks"]) == 3
    assert system.db.get_findings("triage")[1] == system.db.get_tasks(goal_id="triage")[1] == 3

    data = run.to_dict()
    data["metadata"]["template"] = None
    data["content"] = "Review finished"
    custom = terminal_run_result(data, company_routine=True)
    assert custom["status"] == "success" and saved["finding_limit_note"] in custom["output"]["content"]

    data["metadata"]["skills"] = ["scan-sources"]
    composed = terminal_run_result(data, company_routine=True)
    assert composed["status"] == "success"
    assert composed["output"]["content"] == "Review finished\n\n" + saved["finding_limit_note"]
    assert composed["output"]["findings"] == saved["findings"]


@pytest.mark.asyncio
async def test_corrected_hash_recovers_without_another_read(system):
    def mistyped(results):
        args = report(results)
        args["evidence"][0]["content_hash"] = "wrong"
        return args

    run = await scan(
        system,
        [
            *[read(s) for s in ("eng", "sales", "support")],
            read("sales", "pilot.md"),
            ("report_goal_finding", mistyped),
            ("report_goal_finding", report),
        ],
        "complete",
    )
    assert len(run_output(system, run)["findings"]) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("system", ["task-only"], indirect=True)
async def test_existing_task_only_routine_sees_only_its_tools(system, monkeypatch):
    from tests.unit.os.routers.test_company_intake_runs import propose
    from tests.unit.os.routers.test_company_manager_routines import ScriptedModel

    invoke = ScriptedModel.invoke
    offered = []

    def observe(model, messages, **kwargs):
        offered.append({fn["function"]["name"] for fn in kwargs["tools"] if fn.get("type") == "function"})
        return invoke(model, messages, **kwargs)

    monkeypatch.setattr(ScriptedModel, "invoke", observe)
    run = await scan(
        system,
        [
            *[read(s) for s in ("eng", "sales", "support")],
            read("sales", "pilot.md"),
            ("intake_goal_source", propose),
        ],
        "complete",
    )
    assert offered and all("intake_goal_source" in names and "report_goal_finding" not in names for names in offered)
    assert len(run_output(system, run)["tasks"]) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("granted", [False, True])
@pytest.mark.parametrize("stream", [False, True])
async def test_managed_role_controls_tools_offered_to_routine(tmp_path, use_async, granted, stream):
    from agno.agent import Agent
    from agno.company.routines import _RoutineAuthorization
    from agno.db.sqlite import AsyncSqliteDb, SqliteDb
    from agno.os.authz.engine import EngineAuthorizationProvider
    from agno.os.authz.native_engine import NativePolicyEngine
    from agno.os.authz.provider import AuthorizationContext
    from agno.run.authorization import RunAuthorization, authorization_scope
    from agno.tools.company import CompanyTools
    from tests.unit.os.routers.test_company_manager_routines import ScriptedModel

    offered = []

    class OfferedTools(ScriptedModel):
        def invoke(self, messages, **kwargs):
            offered.extend(tool["function"]["name"] for tool in kwargs["tools"])
            return super().invoke(messages, **kwargs)

    db = (AsyncSqliteDb if use_async else SqliteDb)(db_file=str(tmp_path / "roles.db"))
    engine = NativePolicyEngine(db=db)
    scopes = [("goals:read", "allow")]
    if granted:
        scopes.append(("findings:write", "allow"))
    if use_async:
        await engine.aset_role_scopes("triage", scopes)
    else:
        engine.set_role_scopes("triage", scopes)
    caller = RunAuthorization(
        EngineAuthorizationProvider(engine), AuthorizationContext(principal_id="worker", roles=["triage"])
    )
    agent = Agent(
        model=OfferedTools(), tools=[CompanyTools(db, include_tools=["intake_goal_source", "report_goal_finding"])]
    )
    try:
        with authorization_scope(lambda: _RoutineAuthorization(caller, "triage", "goal")):
            if use_async:
                if stream:
                    async for _ in agent.arun("Scan", stream=True):
                        pass
                else:
                    await agent.arun("Scan")
            elif stream:
                list(agent.run("Scan", stream=True))
            else:
                agent.run("Scan")
        assert "intake_goal_source" in offered
        assert ("report_goal_finding" in offered) == granted
    finally:
        if use_async:
            await db.close()
        else:
            db.close()


@pytest.mark.asyncio
async def test_delegated_routine_refreshes_finding_tool_on_role_changes(tmp_path):
    from agno.agent import Agent
    from agno.company.routines import _RoutineAuthorization
    from agno.db.sqlite import AsyncSqliteDb
    from agno.os.authz.engine import EngineAuthorizationProvider
    from agno.os.authz.native_engine import NativePolicyEngine
    from agno.os.authz.provider import AuthorizationContext
    from agno.run.authorization import RunAuthorization, authorization_scope
    from agno.team import Team
    from tests.unit.os.routers.test_company_manager_routines import ScriptedModel

    offered = {}

    class ObserveTools(ScriptedModel):
        def invoke(self, messages, **kwargs):
            offered[self.id] = {tool["function"]["name"] for tool in kwargs["tools"]}
            return super().invoke(messages, **kwargs)

    db = AsyncSqliteDb(db_file=str(tmp_path / "roles.db"))
    engine = NativePolicyEngine(db=db)
    caller = RunAuthorization(
        EngineAuthorizationProvider(engine), AuthorizationContext(principal_id="worker", roles=["triage"])
    )
    toolkit = CompanyTools(db, include_tools=["intake_goal_source", "report_goal_finding"])
    member_model = ObserveTools()
    member_model.id = "reader"
    leader_model = ObserveTools([("delegate_task_to_member", {"member_id": "reader", "task": "Scan"})])
    leader_model.id = "leader"
    reader = Agent(id="reader", name="Reader", model=member_model, tools=list(toolkit.get_async_functions().values()))
    team = Team(name="Review", model=leader_model, members=[reader], tools=[toolkit])
    try:
        for granted in (False, True, False):
            scopes = [("goals:read", "allow")]
            if granted:
                scopes.append(("findings:write", "allow"))
            await engine.aset_role_scopes("triage", scopes)
            offered.clear()
            with authorization_scope(lambda: _RoutineAuthorization(caller, "triage", "goal")):
                await team.arun("Delegate the scan")
            assert set(offered) == {"reader", "leader"}
            for names in offered.values():
                assert "intake_goal_source" in names
                assert ("report_goal_finding" in names) == granted
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_team_shares_one_finding_budget_between_member_and_leader(tmp_path):
    from agno.agent import Agent
    from agno.team import Team
    from tests.unit.os.routers.test_company_intake_runs import run_and_check_history, start_intake_executor
    from tests.unit.os.routers.test_company_manager_routines import ScriptedModel

    system = authorized_system(tmp_path)
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    for n in range(4):
        (inbox / f"{n}.md").write_text(f"Distinct issue {n}")

    def latest(results):
        args = report(results)
        args["evidence"] = args["evidence"][-1:]
        args["dedupe_key"] = args["evidence"][0]["link"]
        return args

    def review(n):
        return [read("inbox", f"{n}.md"), ("report_goal_finding", latest)]

    tools = CompanyTools(system.db)
    reader = Agent(id="reader", name="Reader", tools=[tools], model=ScriptedModel([*review(0), *review(1)]))
    steps = [
        ("list_goal_sources", {"goal_id": "triage"}),
        ("delegate_task_to_member", {"member_id": "reader", "task": "Read the first two documents."}),
        *review(2),
        *review(3),
    ]
    team = Team(
        id="triagers", name="Triagers", members=[reader], db=system.db, tools=[tools], model=ScriptedModel(steps)
    )
    schedule = await start_intake_executor(system, inbox, "team", team)
    result = await run_and_check_history(system, schedule)
    assert result["status"] == "success", result.get("error")
    assert result["output"]["finding_limit_reached"]
    rows, total = system.db.get_findings("triage")
    assert total == 3 and {row["schedule_run_id"] for row in rows} == {result["id"]}
    assert len({row["reported_by_run_id"] for row in rows}) == 2
    assert all(row["evidence"][0]["run_id"] == row["reported_by_run_id"] for row in rows)


@pytest.mark.parametrize("creator", ["finding", "intake"])
@pytest.mark.parametrize("write_only", [False, True])
def test_shared_task_report_is_independent_of_completion_order(creator, write_only):
    from agno.company.intake import intake_report

    receipt = {
        "id": "finding",
        "goal_id": "goal",
        "created": True,
        "task_id": "task",
        "project_id": "project",
        "task_created": creator == "finding",
    }
    if write_only:
        from agno.tools.company import _finding_receipt

        receipt = _finding_receipt(receipt)
        assert receipt["task_id"] == "task"
        assert ("project_id" in receipt) == (creator == "finding")
        assert "task_id" not in _finding_receipt({**receipt, "created": False, "task_created": False})
    evidence = [{"source_id": "issues", "run_id": "scan"}]
    finding = {
        "tool_name": "report_goal_finding",
        "tool_args": {"proposed_task": {"title": "Finding proposal"}, "evidence": evidence},
        "result": receipt,
    }
    intake = {
        "tool_name": "intake_goal_source",
        "tool_args": {"source_id": "issues"},
        "result": {"id": "task", "project_id": "project", "title": "Intake proposal", "evidence": evidence},
    }

    def report(order):
        return intake_report({"metadata": {"template": "intake", "goal_id": "goal"}, "run_id": "scan", "tools": order})

    result = report([finding, intake])
    assert result == report([intake, finding])
    (task,) = result["tasks"]
    assert task["created"] and task["finding_id"] == "finding"
    assert task["title"] == ("Finding proposal" if creator == "finding" else "Intake proposal")
    if creator == "finding":
        assert "1 proposal matched an existing Task" in result["content"]
        assert "One Task proposed with the Finding." in result["content"]
    else:
        assert "1 Task proposed from issues." in result["content"]
        assert "The Finding matched an existing Task." in result["content"]
