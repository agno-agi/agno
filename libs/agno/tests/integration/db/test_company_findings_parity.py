"""Atomic report, replay and acknowledgement on each Company SQL adapter."""

import asyncio
import json

import pytest

from agno.company.execution import _call
from agno.company.routines import _RoutineAuthorization
from agno.db.base import AsyncBaseDb
from agno.models.message import Message
from agno.run.base import RunContext
from agno.tools.company import CompanyTools
from tests.integration.db.test_company_execution_parity import system  # noqa: F401


@pytest.mark.asyncio
async def test_report_and_acknowledgement_parity(system, tmp_path):  # noqa: F811
    client, db, _, _, _ = system
    goal = (await client.post("/company/goals", json={"name": "Intake"})).json()["id"]
    source = (
        await client.post("/company/sources", json={"goal_id": goal, "type": "markdown", "reference": str(tmp_path)})
    ).json()
    for number in range(5):
        (tmp_path / f"{number}.md").write_text(f"Update number {number}")
    tools = CompanyTools(db)
    context = RunContext(
        run_id="scan", session_id="session", authorization=_RoutineAuthorization(None, "routine", goal)
    )
    context.authorization.schedule_run_id = "shared-invocation"
    context.messages = []

    async def invoke(name, *args, **kwargs):
        fn = getattr(tools, ("a" if isinstance(db, AsyncBaseDb) else "") + name)
        kwargs["_agno_run_context"] = context
        return json.loads(
            await fn(*args, **kwargs) if isinstance(db, AsyncBaseDb) else await asyncio.to_thread(fn, *args, **kwargs)
        )

    evidence = []
    for number in range(5):
        args = {"source_id": source["id"], "path": f"{number}.md"}
        doc = await invoke("read_goal_source", **args)
        context.messages.append(
            Message(role="tool", tool_name="read_goal_source", tool_args=args, content=json.dumps(doc))
        )
        evidence.append({k: doc[k] for k in ("source_id", "content_hash", "link")})

    async def report(key, *indices, task=False):
        return await invoke(
            "report_goal_finding",
            key,
            "Issue",
            "What happened",
            "Why it matters",
            [evidence[i] for i in indices],
            proposed_task={"title": "Investigate", "brief": "Check the cause"} if task else None,
        )

    first = await report("first", 0, 1, task=True)
    assert (await report("new-wording", 1, task=True))["id"] == first["id"]
    assert (await report("first", 2))["id"] == first["id"]
    second = await report("second", 2)
    # The two links occur in separate Findings. Together they support a new connection.
    third, replay = await asyncio.gather(report("third", 1, 2), report("third-retry", 1, 2))
    assert third["id"] == replay["id"] and third["created"] != replay["created"]
    assert len({first["id"], second["id"], third["id"]}) == 3
    assert first["summary"] == "What happened" and first["dedupe_key"] == "first"
    assert first["reported_by_run_id"] == context.run_id and first["uncertainty"] is None
    assert first["task_created"] and not second["task_created"]
    # A different reporting member reads its own evidence under the enclosing schedule run.
    context.run_id = "another-member"
    args = {"source_id": source["id"], "path": "3.md"}
    doc = await invoke("read_goal_source", **args)
    context.messages.append(Message(role="tool", tool_name="read_goal_source", tool_args=args, content=json.dumps(doc)))
    assert (await report("fourth", 3, task=True))["status"] == "finding_limit_reached"
    context.run_id = "scan"
    context.messages.pop()
    assert (await _call(db, "get_tasks", goal_id=goal))[1] == 1
    results = await asyncio.gather(*(_call(db, "acknowledge_finding", first["id"], actor) for actor in ["alex", "sam"]))
    assert results[0] == results[1] and results[0]["acknowledged_by"] in {"alex", "sam"}
    from agno.os.auth import _default_authorization_provider
    from agno.os.authz.provider import AuthorizationContext
    from agno.run.authorization import RunAuthorization

    original = context.authorization

    def scoped(*scopes):
        return _RoutineAuthorization(
            RunAuthorization(_default_authorization_provider(), AuthorizationContext(scopes=list(scopes))),
            "routine",
            goal,
        )

    context.authorization = scoped("findings:write", "sources:read", "goals:read")
    duplicate = await report("first", 0)
    assert duplicate == {"created": False, "task_created": False, "id": first["id"], "goal_id": goal}
    context.authorization = scoped("findings:read", "goals:read")
    assert (await invoke("get_company_finding", first["id"]))["evidence"] == []
    assert all(row["evidence"] == [] for row in (await invoke("list_goal_findings", goal))["data"])
    with pytest.raises(PermissionError):
        await report("first", 0)
    context.authorization = scoped("tasks:read")
    assert (await invoke("list_company_tasks", goal, status="backlog"))["data"][0]["evidence"] == []
    context.authorization = original
    public = await invoke("get_company_finding", first["id"])
    assert public["acknowledgement_interface"] == "api" and public["acknowledgement_location"] is None
    assert public["acknowledged_by"] == results[0]["acknowledged_by"] and public["id"] == first["id"]
    assert (await invoke("list_goal_findings", goal, limit=2))["meta"]["total_count"] == 3
    (tmp_path / "3.md").write_text("Edited after the read.")
    with pytest.raises(ValueError, match="changed"):
        await report("stale", 3)
    context.messages[-1].from_history = True
    with pytest.raises(ValueError, match="read in this run"):
        await report("history", 4)
    context.authorization = _RoutineAuthorization(None, "other-routine", "another-goal")
    with pytest.raises(ValueError, match="Routine's Goal"):
        await report("wrong-goal", 0)


@pytest.mark.asyncio
async def test_same_goal_id_in_two_company_tables_is_isolated(system):  # noqa: F811
    client, db, _, _, _ = system
    goal = (await client.post("/company/goals", json={"name": "Triage"})).json()["id"]
    from agno.os.routers.components.components import _resolve_db_in_config

    component = {"id": db.id, "goals_table": "customer_success_operations_triage_goals"}
    config = _resolve_db_in_config({"db": component}, db)["db"]
    explicit = _resolve_db_in_config({"db": {**component, "findings_table": "chosen_findings"}}, db)["db"]
    assert explicit["findings_table"] == "chosen_findings"
    other = type(db).from_dict(config)
    try:
        assert other.findings_table_name != db.findings_table_name
        await _call(other, "create_goal", await _call(db, "get_goal", goal))
        record = dict(
            id="other-finding",
            goal_id=goal,
            routine_id="routine",
            reported_by_run_id="scan",
            dedupe_key="same-matter",
            title="Other company",
            summary="found",
            why_it_matters="why",
            evidence=[{"link": "https://example.org/support"}],
            created_at=1,
        )
        await _call(other, "create_finding", record, [])
        await _call(db, "create_finding", {**record, "id": "my-finding"}, [])
        assert (await _call(db, "get_findings", goal))[1] == 1
        assert await _call(db, "acknowledge_finding", "other-finding", "alex") is None
        assert await _call(other, "get_finding", "my-finding") is None
    finally:
        await _call(other, "close")


async def proposal_records(client):
    goal = (await client.post("/company/goals", json={"name": "Bugs"})).json()["id"]
    project = (await client.post("/company/projects", json={"goal_id": goal, "name": "Triage"})).json()["id"]
    evidence = [{"source_id": "issues", "link": "https://github.com/acme/sdk/issues/12", "content_hash": "read"}]
    finding = dict(
        id="report",
        goal_id=goal,
        routine_id="triage",
        reported_by_run_id="scan",
        dedupe_key="crash",
        title="Crash on launch",
        summary="An issue reports a crash",
        why_it_matters="Blocks users",
        evidence=evidence,
        created_at=1,
        task_id="from-report",
    )
    common = dict(
        goal_id=goal,
        project_id=project,
        title="Investigate",
        brief="Fix the crash",
        status="backlog",
        origin="routine",
        routine_id="triage",
        transitions=[],
        created_at=1,
        evidence=evidence,
        dedupe_key="canonical-issue",
        session_id="session",
    )
    return finding, common


@pytest.mark.asyncio
@pytest.mark.parametrize("already_acknowledged", [False, True])
async def test_intake_and_finding_race_to_propose_one_task(system, already_acknowledged):  # noqa: F811
    client, db, _, _, _ = system
    finding, common = await proposal_records(client)
    intake, saved = await asyncio.gather(
        _call(db, "create_task", {**common, "id": "from-intake"}),
        _call(db, "create_finding", finding, [], {**common, "id": "from-report", "metadata": {"finding_id": "report"}}),
    )
    (task,), total = await _call(db, "get_tasks", goal_id=finding["goal_id"])
    assert total == 1
    assert saved["task_id"] == intake["id"] == task["id"]
    assert task["metadata"]["finding_id"] == saved["id"]

    project = common["project_id"]
    await client.post(f"/company/projects/{project}/transitions", json={"target": "active", "reason": "Triage"})
    accept = dict(executor_type="agent", executor_id="writer", accepted_by="alex", acknowledge_finding_id=saved["id"])
    if already_acknowledged:
        await _call(db, "acknowledge_finding", saved["id"], "sam")
    prior = await _call(db, "get_finding", saved["id"])
    assert (
        await _call(db, "transition_task", task["id"], "ready", "Stale", expected_status="cancelled", **accept) is None
    )
    assert await _call(db, "get_finding", saved["id"]) == prior
    ready = await _call(db, "transition_task", task["id"], "ready", "Approved", **accept)
    assert ready["accepted_by"] == "alex"
    settled = await _call(db, "get_finding", saved["id"])
    if already_acknowledged:
        assert settled == prior
    else:
        assert settled["acknowledged_by"] == "alex" and settled["acknowledged_at"] == ready["accepted_at"]
        assert settled["acknowledgement_interface"] == "api"


@pytest.mark.asyncio
async def test_transition_observes_finding_linked_before_parent_lock(system, monkeypatch):  # noqa: F811
    from agno.db.postgres import PostgresDb
    from agno.db.sql import company
    from agno.db.sqlite import AsyncSqliteDb, SqliteDb

    client, db, _, _, _ = system
    finding, common = await proposal_records(client)
    await _call(db, "create_task", {**common, "id": "from-intake"})
    lock_parent = company.lock_parent
    peer = (
        SqliteDb(db_file=db.db_file)
        if isinstance(db, (AsyncSqliteDb, SqliteDb))
        else PostgresDb(db_url=db.db_url, db_schema=db.db_schema)
    )

    # Commit a real report from a second connection in the gap between observing the parent and locking it.
    def link_then_lock(*args):
        peer.create_finding(finding, [], {**common, "id": "from-report", "metadata": {"finding_id": finding["id"]}})
        lock_parent(*args)

    monkeypatch.setattr(company, "lock_parent", link_then_lock)
    try:
        with pytest.raises(PermissionError, match="human approval"):
            await _call(
                db,
                "transition_task",
                "from-intake",
                "ready",
                "Triage",
                executor_type="agent",
                executor_id="writer",
                accepted_by="sa:worker",
            )
        pending = await _call(db, "get_task", "from-intake")
        assert pending["status"] == "backlog" and pending["metadata"]["finding_id"] == finding["id"]
    finally:
        peer.close()


@pytest.mark.asyncio
async def test_run_reservation_acknowledges_the_confirmed_finding(system):  # noqa: F811
    client, db, _, _, _ = system
    finding, common = await proposal_records(client)
    task_id = finding["task_id"]
    await _call(db, "create_finding", finding, [], {**common, "id": task_id, "metadata": {"finding_id": finding["id"]}})
    await client.post(
        f"/company/projects/{common['project_id']}/transitions", json={"target": "active", "reason": "Triage"}
    )
    ready = await _call(
        db,
        "transition_task",
        task_id,
        "ready",
        "Start",
        accepted_by="alex",
        executor_type="agent",
        executor_id="writer",
        acknowledge_finding_on_start=finding["id"],
    )
    assert (await _call(db, "get_finding", finding["id"]))["acknowledged_at"] is None
    assert await _call(db, "start_task_run", task_id, 1, [], user_id="worker") is None
    started = await _call(db, "start_task_run", task_id, 1, ready["transitions"], user_id="worker")
    assert started["status"] == "in_progress"
    settled = await _call(db, "get_finding", finding["id"])
    assert settled["acknowledged_by"] == "alex" and settled["acknowledged_at"] == ready["accepted_at"]


@pytest.mark.asyncio
async def test_slack_acknowledgement_task_link_and_settled_proposals_parity(system):  # noqa: F811
    client, db, _, _, _ = system
    goal = (await client.post("/company/goals", json={"name": "Pilots"})).json()["id"]
    # A Task created with no Project makes the Default Project, where a proposal can be accepted.
    project = (await client.post("/company/tasks", json={"goal_id": goal, "title": "Other work"})).json()["project_id"]

    async def report(key, task_id=None):
        record = dict(
            id=key,
            goal_id=goal,
            routine_id="watch",
            reported_by_run_id="scan-" + key,
            dedupe_key=key,
            title="Found " + key,
            summary="found",
            why_it_matters="why",
            evidence=[{"source_id": "sales", "link": "https://example.org/" + key, "content_hash": "read"}],
            created_at=1,
            task_id=task_id,
        )
        proposal = None
        if task_id is not None:
            proposal = dict(
                id=task_id,
                goal_id=goal,
                project_id=project,
                title="Follow up " + key,
                brief="Do it",
                status="backlog",
                origin="routine",
                routine_id="watch",
                transitions=[],
                created_at=1,
                session_id="session-" + key,
                metadata={"finding_id": key},
            )
        return await _call(db, "create_finding", record, [], proposal)

    async def pending():
        rows = await _call(db, "get_attention_findings")
        return sorted(row["id"] for row in rows)

    # Raised in Slack: acknowledged with no person, through Slack, with the channel and the message. Once.
    await report("raised")
    where = {"channel_id": "C0TEAM", "channel_name": "team", "message_ts": "1796400000.000100"}
    raised = await _call(db, "acknowledge_finding", "raised", None, "slack", where)
    assert (raised["acknowledged_by"], raised["acknowledgement_interface"]) == (None, "slack")
    assert raised["acknowledgement_location"] == where and raised["acknowledged_at"] is not None
    assert await _call(db, "acknowledge_finding", "raised", "alex") == raised

    # A Task asked for from a Finding shows on it. A Finding that shows a Task keeps that one.
    assert (await _call(db, "link_finding_task", "raised", "first"))["task_id"] == "first"
    assert (await _call(db, "link_finding_task", "raised", "second"))["task_id"] == "first"
    assert await _call(db, "link_finding_task", "no-such-finding", "first") is None

    # Rejecting a proposal settles its Finding for the person who rejects it, and only when the caller asks.
    for key in ("rejected", "unasked"):
        await report(key, task_id="task-" + key)
    assert await pending() == ["rejected", "unasked"]
    await _call(db, "transition_task", "task-unasked", "cancelled", "Not now", accepted_by="sam")
    rejected = await _call(
        db, "transition_task", "task-rejected", "cancelled", "No", accepted_by="sam", acknowledge_finding_id="rejected"
    )
    assert await pending() == ["unasked"]
    saved = await _call(db, "get_finding", "rejected")
    assert (saved["acknowledged_by"], saved["acknowledgement_interface"]) == ("sam", "api")
    assert saved["acknowledged_at"] == rejected["updated_at"] and saved["acknowledgement_location"] is None


@pytest.mark.asyncio
async def test_existing_evidence_is_indexed_and_later_writes_remain_visible(system):  # noqa: F811
    client, db, _, _, _ = system
    finding, _ = await proposal_records(client)
    first = {
        **finding,
        "task_id": None,
        "id": "older",
        "dedupe_key": "older",
        "evidence": [{"link": "alpha"}, {"link": "beta"}, {"link": "beta"}],
    }
    second = {**first, "id": "peer", "dedupe_key": "peer", "evidence": [{"link": "gamma"}]}

    async def insert_from_earlier_version(row):
        if isinstance(db, AsyncBaseDb):
            table = await db._get_table(table_type="findings", create_table_if_not_found=True)
            async with db.db_engine.begin() as conn:
                await conn.execute(table.insert().values(**row))
        else:
            table = db._get_table(table_type="findings", create_table_if_not_found=True)
            with db.db_engine.begin() as conn:
                conn.execute(table.insert().values(**row))

    await insert_from_earlier_version(first)

    async def report(key, *links):
        row = {**first, "dedupe_key": key, "id": key, "evidence": [{"link": link} for link in links]}
        return (await _call(db, "create_finding", row, []))["id"]

    assert await report("subset", "beta") == "older"
    await insert_from_earlier_version(second)
    assert await report("peer-report", "gamma") == "peer"
    assert await report("combined", "beta", "gamma") == "combined"
