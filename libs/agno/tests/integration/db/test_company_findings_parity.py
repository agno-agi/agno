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
            "Still unknown",
            [evidence[i] for i in indices],
            {"title": "Investigate", "brief": "Check the cause"} if task else None,
        )

    first = await report("first", 0, 1, task=True)
    assert (await report("new-wording", 1, task=True))["id"] == first["id"]
    assert (await report("first", 2))["id"] == first["id"]
    second = await report("second", 2)
    # The two links occur in separate Findings. Together they support a new connection.
    third, replay = await asyncio.gather(report("third", 1, 2), report("third-retry", 1, 2))
    assert third == replay and len({first["id"], second["id"], third["id"]}) == 3
    with pytest.raises(ValueError, match="at most three"):
        await report("fourth", 3, task=True)
    assert (await _call(db, "get_tasks", goal_id=goal))[1] == 1
    results = await asyncio.gather(*(_call(db, "acknowledge_finding", first["id"], actor) for actor in ["alex", "sam"]))
    assert results[0] == results[1] and results[0]["acknowledged_by"] in {"alex", "sam"}
    public = await invoke("get_company_finding", first["id"])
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
