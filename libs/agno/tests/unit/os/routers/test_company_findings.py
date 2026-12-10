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
        "finding_key": key,
        "title": "Pilot can test in a sandbox" if not task else "Webhook timeouts",
        "found": "The Sources report a common issue.",
        "why_it_matters": "The team can take a next step.",
        "uncertainty": "The cause needs confirmation.",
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
async def system(tmp_path):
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
            routines=[Routine(name="intake", template="intake", auto_accept=False, service_account=routine_worker)],
        )
    ]
    assert await _start_company(os.os)
    return os


@pytest.mark.asyncio
async def test_pilot_and_webhook(system, tmp_path):
    client = system.client
    auth = system.caller("admin", "role")
    collection = "/company/goals/triage/findings"
    attention = "/company/attention/items"

    indexes = [read(s) for s in ("eng", "sales", "support")]
    pilot = [*indexes, read("sales", "pilot.md"), read("eng", "sandbox.md")]
    await scan(system, [*pilot, ("report_goal_finding", report)], "complete")
    (finding,) = client.get(collection, headers=auth).json()["data"]
    assert {e["source_id"] for e in finding["evidence"]} == {"sales", "eng"}
    assert finding["run_id"] and finding["routine_id"] and finding["task_id"] is None
    path = "/company/findings/" + finding["id"]
    assert client.get(path, headers=auth).json() == finding
    for citation in finding["evidence"]:
        opened = client.get(citation["open_url"], headers=auth)
        assert opened.status_code == 200 and opened.headers["content-type"].startswith("text/plain")
        assert ("production credentials" if citation["source_id"] == "sales" else "sandbox") in opened.text
    (item,) = client.get(attention, headers=auth).json()["data"]
    assert (item["kind"], item["record_id"], item["reason"]) == ("finding", finding["id"], finding["why_it_matters"])
    denied = system.caller("member", "role")
    assert client.get(collection, headers=denied).status_code == 403
    assert client.get(path, headers=denied).status_code == 403
    assert client.post(path + "/acknowledge", headers=denied).status_code == 403
    ack = client.post(path + "/acknowledge", json={"user_id": "someone-else"}, headers=auth).json()
    assert ack["acknowledged_by"] == "admin@example.com" and ack["acknowledged_via"] == "agentos"
    assert client.post(path + "/acknowledge", headers=system.caller("platform", "role")).json() == ack
    assert client.get(attention, headers=auth).json()["data"] == []
    await scan(
        system, [*pilot, ("report_goal_finding", lambda results: report(results, "different-wording"))], "complete"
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
    assert reported_task["task_id"] == task["id"] and reported_task["finding_id"] == linked["id"]
    assert item["proposal_brief"] == task["brief"]
    assert task["finding_id"] == task["metadata"]["finding_id"] == linked["id"]
    assert linked["task_id"] == task["id"] and task["status"] == "backlog"
    assert item["reason"] == linked["why_it_matters"] and len(linked["evidence"]) == 3
    (tmp_path / "support/case-0.md").write_text("Later report from another customer")
    changed = next(item for item in linked["evidence"] if item["path"] == "case-0.md")
    assert client.get(changed["open_url"], headers=auth).status_code == 409
    assert task["evidence"] == [
        {k: v for k, v in citation.items() if k != "open_url"} for citation in linked["evidence"]
    ]


def test_chat_cannot_report(tmp_path):
    from agno.db.sqlite import SqliteDb

    tools = CompanyTools(SqliteDb(db_file=str(tmp_path / "chat.db")))
    with pytest.raises(PermissionError, match="Only a Goal's Routine"):
        tools.report_goal_finding("matter", "title", "found", "why", "", [])
