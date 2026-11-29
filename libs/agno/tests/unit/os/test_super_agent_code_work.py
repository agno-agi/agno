"""Super Agent gives work that changes a repository to a coding agent, and knows which agents those are."""

import asyncio
import inspect
import json

import pytest

from agno.agent import Agent
from agno.agents.claude import ClaudeAgent
from agno.db.postgres import PostgresDb
from agno.os.manager.company_tasks import CompanyTaskTools
from agno.os.manager.prompts import COMPANY_INSTRUCTIONS
from agno.sandbox import Repository
from agno.sandbox.checkpoint import FileCheckpointStore
from tests.unit.os.test_manager_catalog import RecordingModel, build, catalog
from tests.unit.os.test_super_agent_sandbox_changes import GoneSandbox

pytestmark = pytest.mark.usefixtures("unavailable_manager_docs")

URL = "https://github.com/acme/platform"


def agents(tmp_path):
    sandbox = GoneSandbox(FileCheckpointStore(tmp_path / "objects"))
    # A sandboxed agent keeps its runs in PostgreSQL. Nothing connects.
    db = PostgresDb(db_url="postgresql+psycopg://ai:ai@localhost:1/ai")
    return [
        ClaudeAgent(id="claude-1", name="Claude 1", db=db, sandbox=sandbox, repository=Repository(url=URL)),
        # Works in a sandbox with no repository: it has no checkout to change.
        ClaudeAgent(id="claude-2", name="Claude 2", db=db, sandbox=sandbox),
        # Works on the API host: Mini Agent can run it.
        ClaudeAgent(id="claude-3", name="Claude 3", description="Local helper."),
        Agent(id="notes", name="Notes", model=RecordingModel()),
    ]


@pytest.mark.parametrize("use_async", [False, True])
def test_catalog_says_which_agents_are_coding_agents_and_for_which_repository(tmp_path, use_async):
    os, model = build(tmp_path, agents=agents(tmp_path), company=True)
    if use_async:
        asyncio.run(os.manager.arun("hello"))
    else:
        os.manager.run("hello")
    assert catalog(model.system[0]) == [
        f"- Claude 1 (coding agent for {URL}, id claude-1)",
        "- Claude 2 (agent, id claude-2)",
        "- Claude 3 (agent, id claude-3): Local helper.",
        "- Notes (agent, id notes)",
    ]


def test_published_and_code_defined_repositories_reach_both_catalogs(tmp_path, monkeypatch):
    from agno.agents.codex import CodexAgent
    from agno.registry import Registry
    from agno.sandbox.docker import DockerSandbox

    sandbox = DockerSandbox("unused", id="shared")
    reviewer = CodexAgent(
        id="reviewer",
        sandbox=sandbox,
        repository=Repository(URL),
        sandbox_mode="read-only",
        approval_policy="never",
        db=PostgresDb(db_url="postgresql+psycopg://ai:ai@localhost:1/ai"),
    )
    os, model = build(tmp_path, agents=[reviewer], company=True, registry=Registry(sandboxes=[sandbox]))
    stored = ClaudeAgent(id="published", sandbox=sandbox, repository=Repository(URL))
    stored.save(db=os.db)
    stored.repository = Repository("https://github.com/acme/draft-only")
    stored.save(db=os.db, stage="draft")
    os.manager.run("hello")
    lines = catalog(model.system[0])
    assert any(f"read-only agent for {URL}, id reviewer" in line for line in lines)
    assert any(f"coding agent for {URL}, id published" in line for line in lines)
    runner = os.manager.instructions.runner
    rows = {row["id"]: row for row in json.loads(runner.list_agents())["agents"]}
    assert rows["reviewer"]["repository_access"] == "read-only"
    assert (rows["published"]["repository_access"], rows["published"]["repository_url"]) == ("edit", URL)
    monkeypatch.setattr("agno.os.manager.manager._CATALOG_LIMIT", 1)
    os.manager.run("Which agents can run?")
    assert any("call list_agents" in line for line in catalog(model.system[-1]))
    assert all("id published" not in line for line in catalog(model.system[-1]))
    full = json.loads(asyncio.run(runner.alist_agents()))["agents"]
    assert any(row["id"] == "published" and row["repository_url"] == URL for row in full)


@pytest.mark.parametrize(
    ("settings", "access"),
    [
        ({"thread_options": {"sandbox": "read-only"}}, "read-only"),
        ({"thread_options": {"sandbox": "workspace-write"}, "turn_options": {"sandbox": "read-only"}}, "read-only"),
        ({"sandbox_mode": "workspace-write", "turn_options": {"sandbox": "read-only"}}, "edit"),
    ],
)
def test_codex_sandbox_options_reach_both_catalogs(tmp_path, settings, access):
    from agno.agents.codex import CodexAgent
    from agno.registry import Registry
    from agno.sandbox.docker import DockerSandbox

    sandbox = DockerSandbox("unused", id="shared")
    agent = CodexAgent(
        id="registered",
        sandbox=sandbox,
        repository=Repository(URL),
        db=PostgresDb(db_url="postgresql+psycopg://ai:ai@localhost:1/ai"),
        **settings,
    )
    os, model = build(tmp_path, agents=[agent], company=True, registry=Registry(sandboxes=[sandbox]))
    CodexAgent(id="published", sandbox=sandbox, repository=Repository(URL), **settings).save(db=os.db)
    os.manager.run("hello")
    lines = catalog(model.system[0])
    rows = {row["id"]: row for row in json.loads(os.manager.instructions.runner.list_agents())["agents"]}
    label = "read-only agent" if access == "read-only" else "coding agent"
    for agent_id in ("registered", "published"):
        assert rows[agent_id]["repository_access"] == access
        assert any(f"{label} for {URL}, id {agent_id}" in line for line in lines)


def test_super_agent_is_told_who_gets_work_that_changes_a_repository():
    said = " ".join(COMPANY_INSTRUCTIONS.split())
    # The executor the person names still wins.
    assert "Name the executor they named, and say so once when it cannot change a repository the work changes." in said
    assert "Name an executor only when they did." not in said
    assert (
        "When they named none, work that changes files in a repository (code, docs or configuration kept "
        "there, a pull request) goes to a component that can change it: a coding agent for that repository "
        'in "Components you can run", else one whose description says it works on it. Name it as the '
        "executor and say which in a phrase."
    ) in said
    assert (
        "Mini Agent cannot change a repository or run a coding agent listed for one: with none named and "
        "no such component, say so and add no Task."
    ) in said
    assert "Other work with none named takes no executor." in said


def test_super_agent_is_told_to_report_the_recorded_executor_and_to_recover_with_a_new_task():
    said = " ".join(COMPANY_INSTRUCTIONS.split())
    assert "A Task's executor is the one the tool result names, never one written in its brief" in said
    assert "start_on_request false can start automatically" in said
    assert "queued, running or paused" in said
    assert "pass the original ID as replaces_task_id" in said


def test_add_company_task_describes_the_executor_the_same_way():
    described = " ".join(inspect.getdoc(CompanyTaskTools.aadd_company_task).split())
    assert "only when the person named a component" not in described
    assert "or a coding agent for work that changes files in a repository" in described
    assert "It cannot change a repository or run an agent that works in a sandbox." in described
    assert "pass the original Task ID in replaces_task_id" in described


def test_accept_company_task_describes_the_executor_the_same_way():
    described = " ".join(inspect.getdoc(CompanyTaskTools.aaccept_company_task).split())
    assert "When it suggests none, pass agent and miniagent" not in described
    assert (
        "When it suggests none, pass a coding agent for that repository when the work changes files in "
        "one, and agent and miniagent for other work"
    ) in described
    assert "It cannot change a repository or run an agent that works in a sandbox." in described
