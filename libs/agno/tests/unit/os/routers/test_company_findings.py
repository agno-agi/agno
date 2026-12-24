"""Replay the pilot on Mini Agent and exercise the shared Findings API."""

import json

import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.company import CompanyManager, Goal, Routine, Source
from agno.company.bootstrap import _start_company
from agno.company.execution import _call, _ExecutorAuthorization
from agno.company.findings import _INCOMPLETE_EVIDENCE
from agno.company.routines import _operation_failure, _routine_failure, _RoutineAuthorization
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.knowledge.document import Document
from agno.models.message import Message
from agno.os import AgentOS, CompanyConfig, OSManager
from agno.os.authz import ROUTINES
from agno.os.authz.run_context import restore_authorization
from agno.os.config import AuthorizationConfig
from agno.run import RunContext
from agno.run.authorization import current_authorization
from agno.tools.company import CompanyTools
from tests.unit.os.routers.test_company_attention_page import SECRET, headers
from tests.unit.os.routers.test_company_manager_routines import ScriptedModel
from tests.unit.os.test_built_in_wildcards import PLATFORM_USER
from tests.unit.os.test_company_declared_routine_auth import authorized_system, fire, routine_worker

SALES = "https://acme.slack.com/archives/C0SALES/p1700000000000100"
ENG = "https://acme.slack.com/archives/C0ENGINEERING/p1700000001000100"
PILOT = dict(
    key="acme-sandbox",
    title="Acme may be able to start this week",
    finding="Sales is waiting for credentials. Engineering supports sandbox testing.",
    why_it_matters="Integration testing could start earlier.",
    uncertainty="Sandbox access is unknown.",
    recommendation="Check whether Acme has access.",
    evidence_links=[SALES, ENG],
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "skills,template",
    [
        (["scan-sources"], None),
        (["scan-sources", "report-finding"], None),
        (["report-finding"], None),
        (["report-finding"], "summary"),
    ],
)
async def test_pilot(tmp_path, monkeypatch, skills, template):
    enabled = "report-finding" in skills
    system = authorized_system(tmp_path)
    await system.authz._aprovision_service_accounts(system.db)
    system.os.company.goals = [
        Goal(
            id="pilots",
            name="Help us get pilots moving",
            sources=[
                Source(id=name, reference="#" + name, type="slack", config={"lookback_hours": 168})
                for name in ("sales", "engineering")
            ],
            routines=[
                Routine(
                    name="watch",
                    skills=skills,
                    template=template,
                    service_account=routine_worker,
                )
            ],
        )
    ]
    await _start_company(system.os)
    calls = []

    def documents(source, access, paths):
        calls.append(source["id"])
        text, link = (
            ("Acme needs production credentials.", SALES)
            if source["id"] == "sales"
            else ("Testing can start in a sandbox.", ENG)
        )
        return [Document(name=paths[0], content=text, meta_data={"url": link})]

    monkeypatch.setattr("agno.company.slack_source.slack_binding", lambda *args: None)
    monkeypatch.setattr("agno.company.slack_source.slack_documents", documents)
    steps = [
        ("list_goal_sources", {"goal_id": "pilots"}),
        ("read_goal_source", {"source_id": "sales", "path": "1700000000.000100"}),
        ("read_goal_source", {"source_id": "engineering", "path": "1700000001.000100"}),
    ]
    if enabled:
        steps.insert(1, ("list_goal_findings", {"goal_id": "pilots"}))
        steps.append(("report_finding", PILOT))
    else:
        system.authz.set_role_scopes("routines", [scope for scope in ROUTINES if not scope.startswith("findings:")])
    system.os._mini_agent.model = ScriptedModel(steps)
    schedule = system.db.get_schedule_by_name("pilots.watch")
    run = await fire(system, schedule)
    assert run["status"] == "success", run
    assert calls == ["sales", "engineering"]
    saved, total = system.db.get_findings()
    if not enabled:
        assert total == 0
        return
    assert total == 1 and system.db.get_tasks()[1] == 0
    row = saved[0]
    assert [e["link"] for e in row["evidence"]] == [SALES, ENG]
    assert row["schedule_run_id"] == run["id"] and row["run_id"] == run["run_id"]
    assert run["output"]["findings"] == [dict(id=row["id"], key=PILOT["key"], created=True)]
    history = system.client.get("/company/routines/" + schedule["id"] + "/runs", headers=system.caller("admin", "role"))
    assert history.status_code == 200, history.text
    assert history.json()["data"][0]["output"]["findings"] == run["output"]["findings"]
    if "scan-sources" not in skills:
        assert run["output"]["content"] == "Review complete"
        assert {"outcome", "sources", "tasks"}.isdisjoint(run["output"])
    acknowledge = ("acknowledge_goal_findings", {"goal_id": "pilots", "all_findings": True})
    system.os._mini_agent.model = ScriptedModel([acknowledge, *steps])
    again = await fire(system, schedule)
    assert again["status"] == "success" and again["output"]["findings"][0]["created"] is False
    assert system.db.get_finding(row["id"])["acknowledged_by"] == "sa:routine-worker"
    assert system.db.get_findings(acknowledged=False) == ([], 0)
    assert system.db.get_findings()[1] == 1

    # A skill cannot substitute for a revoked grant, even for a duplicate.
    system.authz.set_role_scopes("routines", [scope for scope in ROUTINES if scope != "findings:write"])
    denied = await fire(system, schedule)
    assert denied["status"] == "failed" and "acknowledge_goal_findings failed" in denied["error"]
    system.os._mini_agent.model = ScriptedModel(steps)
    denied = await fire(system, schedule)
    assert denied["status"] == "failed" and "findings:write" in denied["error"]

    # A refused Source list can be the only tool call if the agent stops at the refusal.
    system.authz.set_role_scopes("routines", [scope for scope in ROUTINES if scope != "sources:read"])
    system.os._mini_agent.model = ScriptedModel([("list_goal_sources", {"goal_id": "pilots"})])
    denied = await fire(system, schedule)
    last = system.db.get_latest_schedule_runs([schedule["id"]])[schedule["id"]]
    assert last["id"] == denied["id"]
    assert last["status"] == denied["status"] == "failed"
    assert "list_goal_sources failed" in last["error"] and "sources:read" in last["error"]


def test_agent_findings_keep_their_scope_author_and_run(tmp_path):
    note = tmp_path / "pilot.md"
    note.write_text("Acme can start testing in the sandbox.")
    db = SqliteDb(db_file=str(tmp_path / "findings.db"))
    manager = CompanyManager(db)
    manager.create(id="pilots", name="Customer pilots")
    manager.create_source(goal_id="pilots", source_id="notes", type="markdown", reference=str(note))

    report = ("report_finding", dict(PILOT, evidence_links=None))
    agent = Agent(id="researcher", tools=[CompanyTools(db)], model=ScriptedModel([report]))
    interview = agent.run("Record the interview as a company-wide Finding.")

    # The same key on a Goal is a distinct discovery and requires evidence.
    agent.model = ScriptedModel(
        [
            ("read_goal_source", {"source_id": "notes", "path": note.name}),
            ("report_finding", dict(PILOT, goal_id="pilots", evidence_links=[note.as_uri()])),
        ]
    )
    pilot = agent.run("Report the workaround on the pilots Goal.")
    agent.model = ScriptedModel([("acknowledge_goal_findings", {"goal_id": "pilots", "all_findings": True})])
    agent.run("Acknowledge every Finding on the pilots Goal.", user_id="sam")

    (shared,), _ = db.get_findings(company_only=True)
    (scoped,), _ = db.get_findings(goal_id="pilots")
    assert shared["goal_id"] is None and shared["acknowledged_by"] is None
    assert scoped["acknowledged_by"] == "sam"
    assert [source["link"] for source in scoped["evidence"]] == [note.as_uri()]
    for row, run in [(shared, interview), (scoped, pilot)]:
        assert row["agent_id"] == agent.id and row["run_id"] == run.run_id
        assert row["routine_id"] is None and row["schedule_run_id"] is None
    db.close()


def test_reporting_checks_delegated_source_lists_without_enabling_scan_checks():
    def failure(skill, tool):
        refusal = dict(tool_name=tool, tool_call_error=True, result="Permission denied")
        step = {"member_responses": [{"tools": [refusal]}]}
        return _routine_failure({"metadata": {"skills": [skill]}, "step_executor_runs": [step]})

    assert failure("report-finding", "list_goal_sources") == "list_goal_sources failed: Permission denied"
    assert failure("propose-task", "list_goal_sources") is None
    assert failure("report-finding", "propose_company_project") is None


@pytest.mark.parametrize("missing", ["findings:read", "findings:write", "sources:read"])
def test_rest_checks_reporting_before_saving_setup_or_a_routine(tmp_path, missing):
    system = authorized_system(tmp_path)
    system.authz.set_role_scopes("platform", [scope for scope in PLATFORM_USER if scope != missing])
    headers = system.caller("platform", "role")
    reporting = dict(name="watch", skills=["scan-sources", "report-finding", "propose-task"])
    ordinary = dict(name="work", skills=["propose-task"])
    setup = dict(name="Pilots", routines=[ordinary, reporting])
    refused = system.client.post("/company/setup", json=setup, headers=headers)
    assert refused.status_code == 403 and missing in refused.json()["detail"], refused.text
    assert system.db.get_goal("company-setup") is None
    assert system.db.get_schedule_by_name("company-setup.work") is None

    created = system.client.post("/company/setup", json=dict(setup, routines=[ordinary]), headers=headers)
    assert created.status_code == 201, created.text
    body = dict(reporting, goal_id="company-setup")
    refused = system.client.post("/company/routines", json=body, headers=headers)
    assert refused.status_code == 403 and missing in refused.json()["detail"], refused.text
    assert system.db.get_schedule_by_name("company-setup.watch") is None
    system.authz.set_role_scopes("platform", PLATFORM_USER)
    assert system.client.post("/company/routines", json=body, headers=headers).status_code == 201


@pytest.mark.asyncio
async def test_reporting_checks_the_selected_account_and_preserves_the_previous_runner(tmp_path):
    system = authorized_system(tmp_path)
    await system.authz._aprovision_service_accounts(system.db)
    system.db.create_goal(dict(id="pilots", name="Pilots", created_at=1))
    system.authz.set_role_scopes("routines", [scope for scope in ROUTINES if scope != "findings:write"])
    admin = system.caller("admin", "role")
    body = dict(goal_id="pilots", name="watch", skills=["report-finding"])
    selection = dict(service_account="routine-worker")
    refused = system.client.post("/company/routines", json={**body, **selection}, headers=admin)
    assert refused.status_code == 403 and "findings:write" in refused.json()["detail"], refused.text
    assert system.db.get_schedule_by_name("pilots.watch") is None

    caller = system.caller("platform", "role")
    created = system.client.post("/company/routines", json=body, headers=caller)
    assert created.status_code == 201, created.text
    routine_id = created.json()["id"]
    url = "/company/routines/" + routine_id
    before = system.db.get_schedule(routine_id)
    refused = system.client.patch(url, json=selection, headers=admin)
    assert refused.status_code == 403 and "findings:write" in refused.json()["detail"], refused.text
    assert system.db.get_schedule(routine_id) == before

    system.authz.set_role_scopes("routines", ROUTINES)
    assert system.client.patch(url, json=selection, headers=admin).status_code == 200
    system.authz.set_role_scopes("platform", [scope for scope in PLATFORM_USER if scope != "findings:read"])
    refused = system.client.patch(url, json={"service_account": None}, headers=admin)
    assert refused.status_code == 403 and "findings:read" in refused.json()["detail"], refused.text
    system.os._mini_agent.model = ScriptedModel([("list_goal_findings", {"goal_id": "pilots"})])
    run = await fire(system, system.db.get_schedule(routine_id))
    assert run["status"] == "success" and run["user_id"] == "sa:routine-worker", run


@pytest.mark.asyncio
async def test_upgrade_and_retry_after_finishing_a_document(tmp_path):
    old = authorized_system(tmp_path)
    original = [scope for scope in ROUTINES if not scope.startswith("findings:")]
    old.authz.set_role_scopes("routines", original)
    old.db.close()

    system = authorized_system(tmp_path)
    await system.authz._aprovision_service_accounts(system.db)
    assert set(system.authz.get_role_scopes("routines")) == set(original)
    response = system.client.patch(
        "/authz/roles/routines/scopes",
        headers=system.caller("admin", "role"),
        json={"upsert": ["findings:read", "findings:write"]},
    )
    assert response.status_code == 200, response.text
    assert set(system.authz.get_role_scopes("routines")) == set(ROUTINES)

    path = tmp_path / "pilot.md"
    path.write_text("Sales is waiting for credentials. Engineering supports sandbox testing.")
    system.os.company.goals = [
        Goal(
            id="pilots",
            name="Pilots",
            sources=[Source(id="sales", type="markdown", reference=str(path))],
            routines=[Routine(name="watch", skills=["scan-sources", "report-finding"], service_account=routine_worker)],
        )
    ]
    await _start_company(system.os)
    document = dict(source_id="sales", path=path.name)
    report = ("report_finding", dict(PILOT, key=" acme-sandbox ", evidence_links=[path.as_uri()]))
    system.os._mini_agent.model = ScriptedModel(
        [
            ("list_goal_sources", {"goal_id": "pilots"}),
            ("list_goal_findings", {"goal_id": "pilots"}),
            ("read_goal_source", dict(document, max_chars=20)),
            report,
            ("read_goal_source", dict(document, content_offset=20)),
            report,
        ]
    )
    run = await fire(system, system.db.get_schedule_by_name("pilots.watch"))
    assert run["status"] == "success", run
    (saved,), total = system.db.get_findings()
    assert total == 1 and saved["key"] == PILOT["key"]
    assert saved["evidence"][0]["link"] == path.as_uri()
    tools = CompanyTools(system.db)
    for history in (tools.list_goal_findings("pilots"), await tools.alist_goal_findings("pilots")):
        assert json.loads(history)["data"][0]["evidence"] == [dict(saved["evidence"][0], link=None)]


def test_only_a_confirmed_retry_of_the_same_finding_recovers_a_citation_error():
    failed = dict(tool_name="report_finding", tool_call_error=True, tool_args=PILOT, result=_INCOMPLETE_EVIDENCE)
    saved = dict(tool_name="report_finding", result=json.dumps(dict(id="one", key=PILOT["key"], created=False)))
    assert _operation_failure({"tools": [failed, saved]}) is None
    assert _operation_failure({"tools": [dict(failed, result="Permission denied"), saved]})
    assert _operation_failure({"tools": [failed, dict(saved, result={"limit_reached": True})]})
    assert _operation_failure({"tools": [failed, dict(saved, result={"id": "two", "key": "another"})]})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "skills,template,instructions,expected_tool",
    [
        (["scan-sources", "propose-task"], None, None, "intake_goal_source"),
        (["report-finding"], None, None, None),
        (["report-finding", "propose-task"], None, None, "intake_goal_source"),
        (["report-finding"], "intake", None, "intake_goal_source"),
        (["report-finding"], "summary", None, "summarize_company_goal"),
        (["report-finding"], "refresh", None, "refresh_company_goal"),
        (["report-finding"], "intake", "Report discoveries only.", None),
    ],
)
async def test_routine_tools_follow_skills_and_active_template(tmp_path, skills, template, instructions, expected_tool):
    system = authorized_system(tmp_path)
    await system.authz._aprovision_service_accounts(system.db)
    routine = Routine(
        name="watch", skills=skills, template=template, instructions=instructions, service_account=routine_worker
    )
    path = tmp_path / "pilot.md"
    path.write_text("Acme is missing credentials.")
    source = Source(id="sales", type="markdown", reference=str(path))
    system.os.company.goals = [Goal(id="pilots", name="Pilots", sources=[source], routines=[routine])]
    await _start_company(system.os)
    snapshots = []

    def observe(_):
        snapshots.append(current_authorization().snapshot())
        return {"goal_id": "pilots"}

    mini = system.os._mini_agent

    def propose(results):
        doc = json.loads(results[-1].content)
        return dict(
            source_id="sales",
            title="Check Acme credentials",
            brief="Check whether Acme has received credentials.",
            proposal_key="acme-access",
            evidence_links=[doc["link"]],
            evidence_hashes={doc["link"]: doc["content_hash"]},
        )

    steps = [("list_goal_sources", observe), ("read_goal_source", dict(source_id="sales", path=path.name))]
    if expected_tool == "intake_goal_source":
        steps.append(("intake_goal_source", propose))
    mini.model = ScriptedModel(steps)
    run = await fire(system, system.db.get_schedule_by_name("pilots.watch"))
    assert run["status"] == "success", run
    assert system.db.get_tasks()[1] == (1 if expected_tool == "intake_goal_source" else 0)
    ctx = RunContext(run_id="run", session_id="session", authorization=restore_authorization(system.app, snapshots[0]))
    (toolkit,) = mini.tools(ctx)
    for name in ("list_goal_findings", "report_finding", "acknowledge_goal_findings"):
        assert (name in toolkit.functions) == ("report-finding" in skills)
    if expected_tool:
        assert expected_tool in toolkit.functions
        return
    assert {"intake_goal_source", "propose_company_project"}.isdisjoint(toolkit.functions)

    # Named executors can carry the full toolkit, including across a restored run.
    tools = CompanyTools(system.db)
    for name, args in [
        ("propose_company_project", dict(goal_id="pilots", name="Pilot")),
        (
            "intake_goal_source",
            dict(
                source_id="sales",
                title="Access",
                brief="Check access",
                proposal_key="pilot",
                evidence_links=[SALES],
                evidence_hashes={SALES: "abc"},
            ),
        ),
    ]:
        with pytest.raises(PermissionError, match="propose-task"):
            getattr(tools, name)(_agno_run_context=ctx, **args)
        with pytest.raises(PermissionError, match="propose-task"):
            await getattr(tools, "a" + name)(_agno_run_context=ctx, **args)


@pytest.mark.asyncio
@pytest.mark.parametrize("paged", [False, True])
async def test_super_agent_can_cite_large_source_reads_with_offloading(tmp_path, paged):
    path = tmp_path / "pilot.md"
    # Both the longest permitted page and an escaped default-size page exceed the offload threshold.
    path.write_text("文" * 8001 if paged else "a" * 16000, encoding="utf-8")
    source = Source(id="sales", type="markdown", reference=str(path))
    document = dict(source_id=source.id, path=path.name)
    report = ("report_finding", dict(PILOT, goal_id="pilots", evidence_links=[path.as_uri()]))
    steps = [("read_goal_source", document if paged else dict(document, max_chars=16000)), report]
    if paged:
        steps.extend([("read_goal_source", dict(document, content_offset=8000)), report])
    db = SqliteDb(db_file=str(tmp_path / "company.db"))
    os = AgentOS(
        db=db,
        company=CompanyConfig(model=ScriptedModel(), goals=[Goal(id="pilots", name="Pilots", sources=[source])]),
        manager=OSManager(model=ScriptedModel(steps), access_docs=False, offload_tool_results=True),
        telemetry=False,
    )
    os.get_app()
    await _start_company(os)
    run = await os.manager.arun("Report on the pilot", user_id="alice", session_id="chat")
    reports = [tool for tool in run.tools if tool.tool_name == "report_finding"]
    if paged:
        assert reports[0].tool_call_error and _INCOMPLETE_EVIDENCE in reports[0].result
    assert not reports[-1].tool_call_error, reports[-1].result
    assert json.loads(reports[-1].result)["created"]
    (saved,), total = db.get_findings()
    assert total == 1 and saved["evidence"][0]["link"] == path.as_uri()
    db.close()


@pytest.mark.parametrize("db_type", [SqliteDb, AsyncSqliteDb])
def test_shared_attention_and_history(tmp_path, db_type):
    path = str(tmp_path / "company.db")
    db = SqliteDb(db_file=path)
    db.create_goal(dict(id="pilots", name="Pilots", created_at=1))
    db.create_source(dict(id="sales", goal_id="pilots", reference="#sales", type="slack", created_at=1))
    file = tmp_path / "pilot.md"
    db.create_source(dict(id="notes", goal_id="pilots", reference=str(file), type="markdown", created_at=1))
    db.create_finding(
        dict(
            id="one",
            goal_id="pilots",
            routine_id="watch",
            run_id="run",
            schedule_run_id="tick",
            created_at=2,
            evidence=[
                dict(source_id="sales", link=SALES, content_hash="abc"),
                dict(source_id="notes", link=file.as_uri(), content_hash="def"),
            ],
            **{k: v for k, v in PILOT.items() if k != "evidence_links"},
        )
    )
    os = AgentOS(
        id="attention-test",
        db=db_type(db_file=path),
        company=CompanyConfig(),
        authorization=True,
        authorization_config=AuthorizationConfig(verification_keys=[SECRET], algorithm="HS256", user_isolation=True),
        telemetry=False,
    )
    with TestClient(os.get_app()) as client:
        history = "/company/goals/pilots/findings"
        detail = "/company/findings/one"
        ack = detail + "/acknowledge"
        items = "/company/attention/items"
        counts = "/company/attention/counts"
        reader = headers("alex", "findings:read")
        sam = headers(" sam ", "findings:read", "findings:write")
        for route in (history, detail):
            assert client.get(route, headers=headers("alex", "goals:read", "tasks:read")).status_code == 403
        assert client.get(items, headers=headers("alex", "tasks:read")).json()["data"] == []
        assert client.get(items + "?view=me", headers=sam).json()["data"] == []
        assert client.get(items + "?goal_id=other", headers=sam).json()["data"] == []
        assert client.get(items + "?creator_id=another", headers=sam).json()["data"] == []
        assert client.get(counts, headers=reader).json()["by_kind"]["finding"] == 1
        (card,) = client.get(items + "?kind=finding&view=shared", headers=sam).json()["data"]
        assert card["created_by"] == dict(type="routine", id="watch")
        assert card["sources"] == [
            dict(source_id="sales", link=SALES, type=None, reference=None),
            dict(source_id="notes", link=None, type=None, reference=None),
        ]
        source_reader = headers("alex", "findings:read", "sources:read")
        (enriched,) = client.get(items, headers=source_reader).json()["data"]
        assert enriched["sources"] == [
            dict(source_id="sales", link=SALES, type="slack", reference="#sales"),
            dict(source_id="notes", link=None, type="markdown", reference=str(file)),
        ]
        goal = "/company/goals/pilots"
        goal_reader = headers("alex", "goals:read", "findings:read")
        for access, expected in [(headers("alex", "goals:read"), 0), (goal_reader, 1)]:
            assert client.get(goal, headers=access).json()["counts"]["findings"] == expected
            (row,) = client.get("/company/goals", headers=access).json()["data"]
            assert row["counts"]["findings"] == expected
        assert client.patch(goal, headers=headers("alex", "goals:write"), json={}).json()["counts"]["findings"] == 0
        assert [a["name"] for a in card["actions"]] == ["open", "acknowledge"]
        assert len(client.get(items, headers=reader).json()["data"][0]["actions"]) == 1
        assert client.post(ack, headers=reader).status_code == 403
        assert client.post(ack, headers=headers("alex", "findings:write")).status_code == 403
        row = client.post(ack, headers=sam, json={"user_id": "other"}).json()
        assert row["acknowledged_by"] == " sam " and row["acknowledged_at"]
        assert row["evidence"] == [
            dict(source_id="sales", link=SALES, content_hash="abc"),
            dict(source_id="notes", link=None, content_hash="def"),
        ]
        assert client.post(ack, headers=headers("alex", "findings:read", "findings:write")).json() == row
        assert client.get(counts, headers=reader).json()["total_count"] == 0
        assert client.get(goal, headers=goal_reader).json()["counts"]["findings"] == 0
        assert client.get(detail, headers=reader).json() == row
        assert client.get(history, headers=reader).json()["data"] == [row]
        assert client.get(history + "?acknowledged=false", headers=reader).json()["data"] == []
        assert client.get(detail + "2", headers=reader).status_code == 404

        original = db.get_finding("one")
        for kind in ("agent", "team"):
            db.create_finding(
                {
                    **original,
                    "id": kind,
                    "key": kind,
                    "routine_id": None,
                    "schedule_run_id": None,
                    f"{kind}_id": "reporter",
                }
            )
            (direct,) = client.get(items + "?creator_type=" + kind, headers=reader).json()["data"]
            assert direct["created_by"] == dict(type=kind, id="reporter")
            saved = client.get("/company/findings/" + kind, headers=reader).json()
            assert saved["routine_id"] is None and saved["schedule_run_id"] is None
        assert client.get(goal, headers=goal_reader).json()["counts"]["findings"] == 2
        bulk = history + "/acknowledge"
        db.create_finding(dict(id="shared", finding="Three customers requested exports", created_at=3))
        company = "/company/findings"
        assert client.get(company, headers=headers("alex", "goals:read")).status_code == 403
        (shared,) = client.get(company, headers=reader).json()["data"]
        assert shared["goal_id"] is None and shared["evidence"] == []
        params = {"routine_id": "watch"}
        assert client.get(company, params=params, headers=reader).json()["data"] == [row]
        assert client.get(company, params=params, headers=headers("alex", "tasks:read")).status_code == 403
        assert client.get("/company/tasks", params=params, headers=reader).status_code == 403
        assert client.get(company + "/shared", headers=reader).json() == shared
        cards = client.get(items, headers=reader).json()["data"]
        assert len(cards) == 3
        assert cards[-1]["title"] == shared["finding"] and cards[-1]["sources"] == []
        assert client.post(company + "/acknowledge", headers=reader).status_code == 403
        assert client.post(company + "/acknowledge", headers=sam).json() == {"acknowledged": 1}
        assert client.get(company, headers=reader).json()["data"][0]["acknowledged_by"] == " sam "
        assert client.post(bulk, headers=reader).status_code == 403
        assert client.post(bulk, headers=sam).json() == {"acknowledged": 2}
        assert client.post(bulk, headers=sam).json() == {"acknowledged": 0}
        assert client.get(goal, headers=goal_reader).json()["counts"]["findings"] == 0
        assert client.get(counts, headers=reader).json()["total_count"] == 0
        assert client.get(history, headers=reader).json()["meta"]["total_count"] == 3
    db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("asynchronous", [True, False])
async def test_citations_and_bound_goal(tmp_path, asynchronous):
    db = (AsyncSqliteDb if asynchronous else SqliteDb)(db_file=str(tmp_path / "evidence.db"))
    tools = CompanyTools(db)
    auth = _RoutineAuthorization(None, "watch", "pilots")
    auth.finding_run_id = "tick"
    ctx = RunContext(run_id="run", session_id="session", authorization=auth)

    async def report(**overrides):
        data = dict(PILOT, evidence_links=[SALES], _agno_run_context=ctx)
        data.update(overrides)
        return await tools.areport_finding(**data) if asynchronous else tools.report_finding(**data)

    def piece(text, offset=0, version="a", run="run"):
        doc = dict(
            source_id="sales",
            path="abc",
            link=SALES,
            run_id=run,
            content_hash=version,
            content=text,
            content_offset=offset,
            content_length=4,
        )
        return Message(
            role="tool",
            tool_name="read_goal_source",
            tool_args={"path": "abc", "source_id": "sales"},
            content=json.dumps(doc),
        )

    ctx.authorization = None
    ctx.metadata = {"skills": ["report-finding"]}
    with pytest.raises(ValueError, match="complete documents"):
        await report()
    shared = json.loads(await report(evidence_links=None))
    assert shared["created"]
    assert json.loads(await report(evidence_links=[])) == dict(shared, created=False)
    company = await tools.alist_goal_findings() if asynchronous else tools.list_goal_findings()
    (observation,) = json.loads(company)["data"]
    assert observation["goal_id"] is None and observation["routine_id"] is None
    assert observation["evidence"] == []
    ctx.authorization = _RoutineAuthorization(None, "watch", "pilots")
    with pytest.raises(PermissionError, match="report-finding"):
        await report(goal_id="pilots")
    ctx.authorization = auth
    with pytest.raises(ValueError, match="complete documents"):
        await report(evidence_links=[])
    with pytest.raises(PermissionError, match="configured Goal"):
        await report(goal_id="other")
    with pytest.raises(PermissionError):
        tools.list_goal_findings("other", _agno_run_context=ctx)
    history = piece("abcd")
    history.from_history = True
    failed = piece("abcd")
    failed.tool_call_error = True
    index = piece("abcd")
    index.content = json.dumps({"data": [{"link": SALES}]})
    for selection in (
        [history, failed, index, piece("abcd", run="prior")],
        [piece("ab")],
        [piece("ab"), piece("cd", 2, "b")],
        [piece("a"), piece("cd", 2)],
    ):
        ctx.messages = selection
        with pytest.raises(ValueError, match="complete documents"):
            await report()

    await _call(db, "create_goal", dict(id="pilots", name="pilots", created_at=1))
    await _call(db, "create_source", dict(id="sales", goal_id="pilots", reference="#sales", type="slack", created_at=1))
    ctx.messages = [piece("ab"), piece("cd", 2)]
    ctx.authorization = None
    await _call(db, "create_goal", dict(id="other", name="Other", created_at=1))
    with pytest.raises(ValueError, match="active Sources on this Goal"):
        await report(goal_id="other")
    with pytest.raises(ValueError, match="complete documents"):
        await report(goal_id="pilots", evidence_links=None)
    assert json.loads(await report(key="company-with-evidence"))["created"]
    ctx.messages = [piece("ab")]
    with pytest.raises(ValueError, match="complete documents"):
        await report(goal_id="pilots")
    ctx.messages = [piece("ab"), piece("cd", 2)]
    ctx.authorization = auth
    saved = json.loads(await report())
    assert saved["created"]

    from agno.os.auth import _default_authorization_provider
    from agno.os.authz.provider import AuthorizationContext
    from agno.run.authorization import RunAuthorization

    # A Routine can read all Goals, but only its own Goal's Findings.
    goal_reader = RunAuthorization(_default_authorization_provider(), AuthorizationContext(scopes=["goals:read"]))
    detail = tools.aget_company_goal if asynchronous else tools.get_company_goal
    listing = tools.alist_company_goals if asynchronous else tools.list_company_goals
    for authority, expected in [(auth, 1), (_RoutineAuthorization(None, "watch", "other"), 0), (goal_reader, 0)]:
        ctx.authorization = authority
        goal = detail("pilots", _agno_run_context=ctx)
        assert json.loads(await goal if asynchronous else goal)["counts"]["findings"] == expected
        page = listing(_agno_run_context=ctx)
        rows = json.loads(await page if asynchronous else page)["data"]
        assert {row["id"]: row["counts"]["findings"] for row in rows} == {"pilots": expected, "other": 0}
    ctx.authorization = auth

    async def acknowledge(goal_id="pilots", **selection):
        args = dict(goal_id=goal_id, _agno_run_context=ctx, **selection)
        result = (
            await tools.aacknowledge_goal_findings(**args) if asynchronous else tools.acknowledge_goal_findings(**args)
        )
        return json.loads(result)["acknowledged"]

    # A named executor can carry the full toolkit. Only the scheduler can enable reporting.
    ctx.authorization = _RoutineAuthorization(None, "watch", "pilots")
    with pytest.raises(PermissionError, match="report-finding"):
        await acknowledge(all_findings=True)
    with pytest.raises(PermissionError, match="report-finding"):
        await acknowledge(finding_id=saved["id"])
    ctx.authorization = auth
    with pytest.raises(PermissionError, match="configured Goal"):
        await acknowledge("other", all_findings=True)
    assert await acknowledge(None, finding_id=shared["id"]) == 0
    with pytest.raises(ValueError, match="either"):
        await acknowledge()
    with pytest.raises(ValueError, match="either"):
        await acknowledge(finding_id=saved["id"], all_findings=True)
    ctx.authorization = _ExecutorAuthorization(None, task_id="task")
    ctx.authorization.goal_id = "pilots"
    with pytest.raises(PermissionError, match="Task runs"):
        await acknowledge(all_findings=True)
    ctx.authorization = None
    ctx.user_id = "sam"
    assert await acknowledge(None, all_findings=True) == 2
    assert await acknowledge(finding_id=saved["id"]) == 1
    assert await acknowledge(all_findings=True) == 0
    if asynchronous:
        history = await tools.alist_goal_findings("pilots", _agno_run_context=ctx)
    else:
        history = tools.list_goal_findings("pilots", _agno_run_context=ctx)
    (row,) = json.loads(history)["data"]
    assert row["acknowledged_by"] == "sam"
    assert row["evidence"] == [dict(source_id="sales", link=SALES, content_hash="a")]
    await _call(db, "close")
