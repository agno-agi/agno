"""Replay Intake on Mini Agent through the real guardrail, scheduler and runs API."""

import json

import pytest

from agno.company import Goal, Routine, Source
from agno.company.bootstrap import _start_company
from agno.company.manager import CompanyManager
from agno.run import RunStatus
from tests.unit.os.routers.test_company_github_source import REPOSITORY, github, item  # noqa: F401
from tests.unit.os.routers.test_company_manager_routines import ScriptedModel
from tests.unit.os.test_company_declared_routine_auth import authorized_system, fire, routine_worker


@pytest.fixture
async def intake(tmp_path):
    system = authorized_system(tmp_path)
    await system.authz._aprovision_service_accounts(system.db)
    system.os.company.goals = [
        Goal(
            id="triage",
            name="Issue triage",
            sources=[
                Source(id="repo", type="github", reference=REPOSITORY),
                Source(id="bugs", type="slack", reference="#bugs"),
                Source(id="feedback", type="slack", reference="#feedback"),
            ],
            routines=[Routine(name="intake", template="intake", auto_accept=False, service_account=routine_worker)],
        )
    ]
    assert await _start_company(system.os)
    system.os._mini_agent.tool_call_limit = 80
    return system


def read(source, path=None, **kwargs):
    args = {"source_id": source, **kwargs}
    if path:
        args["path"] = path
    return "read_goal_source", args


def propose(results):
    doc = json.loads(results[-1].content)
    return dict(
        source_id=doc["source_id"],
        title=f"Investigate {doc['path']}",
        brief="Confirm and fix the reported regression.",
        proposal_key=doc["path"],
        evidence_links=[doc["link"]],
        evidence_hashes={doc["link"]: doc["content_hash"]},
    )


async def scan(system, steps, outcome):
    system.os._mini_agent.model = ScriptedModel([("list_goal_sources", {"goal_id": "triage"}), *steps])
    schedule = system.db.get_schedule_by_name("triage.intake")
    result = await fire(system, schedule)
    assert result["user_id"] == "sa:routine-worker"
    assert result["status"] == ("failed" if outcome == "failed" else "success"), result.get("error")
    assert result["output"]["outcome"] == outcome, result["output"]
    agent_run = await system.os._mini_agent.aget_run_output(result["run_id"], result["session_id"])
    assert agent_run.status == (RunStatus.error if outcome == "failed" else RunStatus.completed)
    assert result["output"]["content"] == agent_run.content
    assert result["error"] == (agent_run.content if outcome == "failed" else None)
    saved = system.db.get_schedule_run(result["id"])
    response = system.client.get(f"/company/routines/{schedule['id']}/runs", headers=system.caller("admin", "role"))
    assert response.status_code == 200, response.text
    row = next(row for row in response.json()["data"] if row["id"] == result["id"])
    assert row["output"] == saved["output"] == result["output"]
    assert row["status"] == saved["status"] == result["status"]
    return agent_run


@pytest.mark.parametrize("indexed", [False, True], ids=["unrelated-later-read", "corrected-id"])
async def test_render_typo_followed_by_saved_task(intake, github, monkeypatch, indexed):  # noqa: F811
    calls = []
    browse = CompanyManager.browse_source
    list_sources = CompanyManager.list_sources

    def observed_read(manager, source_id, *selection):
        calls.append(("read", source_id, selection))
        return browse(manager, source_id, *selection)

    def observed_list(manager, *args, **kwargs):
        calls.append(("list", kwargs["goal_id"]))
        return list_sources(manager, *args, **kwargs)

    monkeypatch.setattr(CompanyManager, "browse_source", observed_read)
    monkeypatch.setattr(CompanyManager, "list_sources", observed_list)
    monkeypatch.setattr("agno.company.slack_source.slack_binding", lambda *args: None)
    monkeypatch.setattr("agno.company.slack_source.slack_index", lambda *args: [])
    github.pages = [[item(7), *([item(12039)] if indexed else [])]]
    steps = [
        read("repo"),
        read("bugs"),
        read("feedback"),
        read("mistyped", "issues/12039", content_offset=1, max_chars=17),
    ]
    if not indexed:
        steps.append(read("repo", "issues/7"))
    steps.append(("intake_goal_source", propose))
    run = await scan(intake, steps, "complete" if indexed else "partial")
    (task,) = intake.db.get_tasks(goal_id="triage")[0]
    assert task["evidence"][0]["link"].endswith("/issues/12039" if indexed else "/issues/7")
    assert f"/company/tasks/{task['id']}" in run.content
    assert "1 Task proposed from GitHub." in run.content
    assert ("Source not found" in run.content and "issues/12039" in run.content) == (not indexed)
    assert len(github.requests) == 1
    typo = next(i for i, call in enumerate(calls) if call[:2] == ("read", "mistyped"))
    assert calls[typo + 1] == ("list", "triage")
    if indexed:
        assert calls[typo + 2 :] == [("read", "repo", calls[typo][2])]
    else:
        assert [call[2][1] for call in calls[typo + 2 :] if call[0] == "read"] == ["issues/7"]


async def test_github_proposals_and_disconnected_slack(intake, github):  # noqa: F811
    github.pages = [[item(i) for i in range(1, 23)]]
    steps = [read("repo", limit=30), read("bugs"), read("feedback")]
    for number in range(1, 23):
        steps.extend([read("repo", f"issues/{number}"), ("intake_goal_source", propose)])
    run = await scan(intake, steps, "partial")
    assert (
        "22 Tasks proposed from GitHub. Slack skipped for #bugs and #feedback because Slack isn’t connected."
        in run.content
    )
    tasks, total = intake.db.get_tasks(goal_id="triage", limit=30)
    assert total == 22
    assert all(task["status"] == "backlog" and f"/company/tasks/{task['id']}" in run.content for task in tasks)
    repeated = await scan(intake, steps[:5], "partial")
    assert "0 new Tasks proposed. 1 proposal matched an existing Task from GitHub." in repeated.content
    assert intake.db.get_tasks(goal_id="triage")[1] == 22


@pytest.mark.parametrize("available", [True, False], ids=["empty-github", "all-unavailable"])
async def test_unavailable_sources_with_no_proposals(intake, github, available):  # noqa: F811
    import httpx

    github.pages = [[]]
    if not available:
        github.handler = lambda request: httpx.Response(503)
    run = await scan(intake, [read("repo"), read("bugs"), read("feedback")], "partial" if available else "failed")
    assert "0 new Tasks proposed." in run.content
    assert "Slack skipped for #bugs and #feedback because Slack isn’t connected." in run.content
    assert ("No Source could be read." in run.content) == (not available)


async def test_ambiguous_source_and_foreign_goal(intake, github):  # noqa: F811
    manager = CompanyManager(intake.db)
    manager.create_source(goal_id="triage", type="github", reference="acme/other", source_id="other")
    github.pages = [[item(7)]]
    run = await scan(intake, [read("repo"), read("other"), read("typo", "issues/7")], "partial")
    assert "Source not found" in run.content
    assert len(github.requests) == 2
    goal = manager.create(name="Other Goal")
    foreign = manager.create_source(goal_id=goal["id"], type="github", reference=REPOSITORY)
    run = await scan(intake, [read("repo"), read(foreign["id"], "issues/7")], "failed")
    assert "restricted to its configured Goal" in run.content
    assert intake.db.get_tasks(goal_id="triage")[1] == 0


async def test_explicit_relist_and_corrected_document(intake, github):  # noqa: F811
    github.pages = [[item(12039)]]
    steps = [
        read("typo", "issues/12039"),
        ("list_goal_sources", {"goal_id": "triage"}),
        read("repo"),
        read("repo", "issues/12039"),
        ("intake_goal_source", propose),
        read("bugs"),
        read("feedback"),
    ]
    run = await scan(intake, steps, "partial")
    assert "Source not found" not in run.content
    assert "1 Task proposed from GitHub. Slack skipped" in run.content


def test_polling_mixed_version_read_errors():
    from agno.scheduler.executor import terminal_run_result

    data = dict(
        status="COMPLETED",
        metadata={"template": "intake", "goal_id": "triage"},
        tools=[
            dict(
                tool_name="read_goal_source",
                tool_args={"source_id": "typo", "path": "issues/12039"},
                tool_call_error=True,
                result="Source not found",
            ),
            dict(tool_name="read_goal_source", tool_args={"source_id": "repo"}, result='{"data": []}'),
        ],
    )
    result = terminal_run_result(data, company_routine=True)
    assert result["status"] == "success" and result["output"]["outcome"] == "partial"
    assert "issues/12039" in result["output"]["content"]
    data["metadata"]["template"] = "refresh"
    assert terminal_run_result(data, company_routine=True)["status"] == "failed"


async def test_partial_scan_keeps_saved_task_when_next_proposal_fails(intake, github):  # noqa: F811
    def wrong_hash(results):
        proposal = propose(results)
        proposal["evidence_hashes"] = dict.fromkeys(proposal["evidence_links"], "mistyped")
        return proposal

    github.pages = [[item(1), item(2)]]
    run = await scan(
        intake,
        [
            read("repo"),
            read("bugs"),
            read("repo", "issues/1"),
            ("intake_goal_source", propose),
            read("repo", "issues/2"),
            ("intake_goal_source", wrong_hash),
        ],
        "failed",
    )
    assert "Proposal evidence changed" in run.content and "1 Task proposed from GitHub." in run.content
    (task,) = intake.db.get_tasks(goal_id="triage")[0]
    assert f"/company/tasks/{task['id']}" in run.content


@pytest.mark.parametrize("asynchronous", [False, True])
async def test_retry_uses_the_current_goal_index_on_both_database_types(tmp_path, asynchronous):
    from agno.company.manager import AsyncCompanyManager
    from agno.company.routines import _RoutineAuthorization
    from agno.db.sqlite import AsyncSqliteDb, SqliteDb
    from agno.models.message import Message
    from agno.run import RunContext
    from agno.run.authorization import authorization_scope
    from agno.tools.company import CompanyTools

    path = tmp_path / "report.md"
    path.write_text("Report from the current Goal.")
    db = (AsyncSqliteDb if asynchronous else SqliteDb)(db_file=str(tmp_path / "retry.db"))
    if asynchronous:
        manager = AsyncCompanyManager(db)
        goal = await manager.create(name="Triage")
        source = await manager.create_source(goal_id=goal["id"], type="markdown", reference=str(path))
    else:
        manager = CompanyManager(db)
        goal = manager.create(name="Triage")
        source = manager.create_source(goal_id=goal["id"], type="markdown", reference=str(path))

    tools = CompanyTools(db)
    ctx = RunContext(run_id="scan", session_id="routine", metadata={"template": "intake"})

    async def browse(**args):
        if asynchronous:
            return await tools.aread_goal_source(**args, _agno_run_context=ctx)
        return tools.read_goal_source(**args, _agno_run_context=ctx)

    with authorization_scope(lambda: _RoutineAuthorization(None, goal_id=goal["id"])):
        args = {"source_id": source["id"]}
        index = await browse(**args)
        ctx.messages = [Message(role="tool", tool_name="read_goal_source", tool_args=args, content=index)]
        corrected = json.loads(await browse(source_id="typo", path=path.name))
        assert corrected["source_id"] == source["id"] and corrected["content"] == path.read_text()
        ctx.messages[0].from_history = True
        skipped = json.loads(await browse(source_id="typo", path=path.name))
        assert skipped == {"skipped": "Source not found", "source_id": "typo"}
    if asynchronous:
        await db.close()
    else:
        db.close()
