"""Super Agent gives work that changes a repository to a coding agent, and knows which agents those are."""

import asyncio
import inspect
import json

import pytest

from agno.agent import Agent
from agno.agents.claude import ClaudeAgent
from agno.agents.codex import CodexAgent
from agno.db.postgres import PostgresDb
from agno.os.manager.company_tasks import CompanyTaskTools
from agno.os.manager.prompts import COMPANY_INSTRUCTIONS
from agno.sandbox import Repository
from agno.sandbox.checkpoint import FileCheckpointStore
from tests.unit.os.test_manager_catalog import RecordingModel, build, catalog
from tests.unit.os.test_super_agent_sandbox_changes import GoneSandbox

pytestmark = pytest.mark.usefixtures("unavailable_manager_docs")

URL = "https://github.com/acme/platform"
READY = "in a sandbox with acme/platform ready, clones any other repository"


def agents(tmp_path):
    sandbox = GoneSandbox(FileCheckpointStore(tmp_path / "objects"))
    # A sandboxed agent keeps its runs in PostgreSQL. Nothing connects.
    db = PostgresDb(db_url="postgresql+psycopg://ai:ai@localhost:1/ai")
    return [
        ClaudeAgent(id="claude-1", name="Claude 1", db=db, sandbox=sandbox, repository=Repository(url=URL)),
        # Works in a sandbox with no repository listed: it clones what the work names.
        ClaudeAgent(id="claude-2", name="Claude 2", db=db, sandbox=sandbox),
        # Works on the API host: Mini Agent can run it.
        ClaudeAgent(id="claude-3", name="Claude 3", description="Local helper."),
        # Plan mode reads files and changes none.
        ClaudeAgent(id="claude-4", name="Claude 4", permission_mode="plan"),
        CodexAgent(
            id="codex-1",
            name="Codex 1",
            db=db,
            sandbox=sandbox,
            repositories=[Repository(url=URL), Repository(url="https://github.com/acme/website", branch="dev")],
            sandbox_mode="full-access",
        ),
        # No sandbox mode: Codex uses the policy where it runs, so its write access is not known.
        CodexAgent(id="codex-2", name="Codex 2", db=db, sandbox=sandbox),
        Agent(id="notes", name="Notes", model=RecordingModel()),
    ]


@pytest.mark.parametrize("use_async", [False, True])
def test_catalog_says_which_agents_are_coding_agents_and_what_each_has_ready(tmp_path, use_async):
    os, model = build(tmp_path, agents=agents(tmp_path), company=True)
    if use_async:
        asyncio.run(os.manager.arun("hello"))
    else:
        os.manager.run("hello")
    assert catalog(model.system[0]) == [
        # No branch is named for this one: the repository's own default branch is cloned.
        f"- Claude 1 (coding agent {READY}, id claude-1)",
        "- Claude 2 (coding agent in a sandbox, clones any repository, id claude-2)",
        "- Claude 3 (coding agent on the API host, id claude-3): Local helper.",
        "- Claude 4 (read-only agent on the API host, id claude-4)",
        "- Codex 1 (coding agent in a sandbox with acme/platform, acme/website (dev) ready, clones any other "
        "repository, id codex-1)",
        "- Codex 2 (agent in a sandbox, clones any repository, write access not set, id codex-2)",
        "- Notes (agent, id notes)",
    ]


def test_published_and_code_defined_repositories_reach_both_catalogs(tmp_path, monkeypatch):
    from agno.registry import Registry
    from agno.sandbox.docker import DockerSandbox

    sandbox = DockerSandbox("unused", id="shared", network="isolated")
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
    assert any(f"read-only agent {READY}, id reviewer" in line for line in lines), lines
    assert any(f"coding agent {READY}, id published" in line for line in lines), lines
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
        ({"config": {"sandbox_mode": "read-only"}}, "read-only"),
        ({"thread_options": {"config": {"sandbox_mode": "read-only"}}}, "read-only"),
        # An explicit sandbox overrides the native config's sandbox_mode.
        ({"sandbox_mode": "workspace-write", "config": {"sandbox_mode": "read-only"}}, "edit"),
        ({"sandbox_mode": "full-access"}, "edit"),
        # With no mode set, Codex uses the policy where it runs: not advertised as a coding agent.
        ({}, "unknown"),
    ],
)
def test_codex_sandbox_options_reach_both_catalogs(tmp_path, settings, access):
    from agno.registry import Registry
    from agno.sandbox.docker import DockerSandbox

    sandbox = DockerSandbox("unused", id="shared", network="isolated")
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
    # Code-defined and published agents read the same.
    label = {
        "read-only": f"read-only agent {READY}",
        "edit": f"coding agent {READY}",
        "unknown": f"agent {READY}, write access not set",
    }[access]
    for agent_id in ("registered", "published"):
        assert rows[agent_id]["repository_access"] == access
        assert any(f"({label}, id {agent_id})" in line for line in lines), lines


@pytest.mark.parametrize(
    ("settings", "access"),
    [
        ({"tools": ["Read", "Grep"]}, "read-only"),
        ({"permission_mode": "plan"}, "read-only"),
        ({"allowed_tools": ["Read"]}, "edit"),
        ({"tools": ["Read", "Edit"], "disallowed_tools": ["Edit"]}, "read-only"),
        ({"disallowed_tools": ["Bash", "Edit", "MultiEdit", "NotebookEdit", "Write"]}, "read-only"),
        ({"disallowed_tools": ["Edit"]}, "edit"),
    ],
)
def test_claude_repository_access_uses_tool_availability_and_permission_mode(tmp_path, settings, access):
    from agno.registry import Registry
    from agno.sandbox.docker import DockerSandbox

    sandbox = DockerSandbox("unused", id="shared", network="isolated")
    os, model = build(tmp_path, company=True, registry=Registry(sandboxes=[sandbox]))
    ClaudeAgent(id="published", sandbox=sandbox, repository=Repository(URL), **settings).save(db=os.db)
    os.manager.run("hello")
    role = "coding agent" if access == "edit" else "read-only agent"
    assert any(f"{role} {READY}, id published" in line for line in catalog(model.system[0]))


def test_published_coding_agents_with_no_or_several_repositories_are_coding_agents(tmp_path):
    from agno.registry import Registry
    from agno.sandbox.docker import DockerSandbox

    sandbox = DockerSandbox("unused", id="shared", network="isolated")
    unserved = DockerSandbox("unused", id="elsewhere", network="isolated")
    os, model = build(tmp_path, company=True, registry=Registry(sandboxes=[sandbox]))
    website = Repository("https://github.com/acme/website", branch="dev")
    ClaudeAgent(id="empty", sandbox=sandbox).save(db=os.db)
    ClaudeAgent(id="plural", sandbox=sandbox, repositories=[Repository(URL), website]).save(db=os.db)
    CodexAgent(id="host", sandbox_mode="workspace-write").save(db=os.db)
    # A sandbox this AgentOS does not serve cannot run the agent.
    ClaudeAgent(id="unserved", sandbox=unserved).save(db=os.db)
    os.manager.run("hello")
    lines = catalog(model.system[0])
    assert "- empty (coding agent in a sandbox, clones any repository, id empty)" in lines, lines
    assert (
        "- plural (coding agent in a sandbox with acme/platform, acme/website (dev) ready, clones any other "
        "repository, id plural)"
    ) in lines, lines
    assert "- host (coding agent on the API host, id host)" in lines, lines
    assert "- unserved (agent, id unserved)" in lines, lines
    rows = {row["id"]: row for row in json.loads(os.manager.instructions.runner.list_agents())["agents"]}
    assert rows["empty"]["coding_agent"] == {"sandbox": True, "repositories": []}
    assert "repository_url" not in rows["empty"]
    assert rows["plural"]["repository_url"] == URL
    assert [item["url"] for item in rows["plural"]["coding_agent"]["repositories"]] == [URL, website.url]
    assert rows["host"]["coding_agent"]["sandbox"] is False
    assert "coding_agent" not in rows["unserved"]


@pytest.mark.parametrize(
    ("settings", "label"),
    [
        ({"options_kwargs": {"permission_mode": "plan"}}, "read-only agent on the API host"),
        ({"options_kwargs": {"tools": ["Read"]}}, "read-only agent on the API host"),
        # options_kwargs keeps its legacy precedence over the named setting, as a run does.
        (
            {"permission_mode": "plan", "options_kwargs": {"permission_mode": "acceptEdits"}},
            "coding agent on the API host",
        ),
        (
            {"permission_mode": "acceptEdits", "options_kwargs": {"permission_mode": "plan"}},
            "read-only agent on the API host",
        ),
    ],
)
def test_claude_on_the_api_host_uses_the_options_a_run_uses(tmp_path, settings, label):
    with pytest.warns(DeprecationWarning):
        agent = ClaudeAgent(id="host", **settings)
    os, model = build(tmp_path, agents=[agent], company=True)
    os.manager.run("hello")
    assert f"- host ({label}, id host)" in catalog(model.system[0])


def test_codex_sandbox_mode_that_is_not_text_is_unknown():
    from enum import Enum

    class Mode(Enum):
        READ_ONLY = "read-only"

    assert CodexAgent._effective_sandbox_mode({"thread_options": {"sandbox": Mode.READ_ONLY}}) == "read-only"
    assert CodexAgent._effective_sandbox_mode({"thread_options": {"sandbox": 3}}) is None
    assert CodexAgent._effective_sandbox_mode({"config": "not a dict"}) is None


def stored_sandboxed_agent(tmp_path):
    from agno.registry import Registry
    from agno.sandbox.docker import DockerSandbox

    sandbox = DockerSandbox("unused", id="shared", network="isolated")
    os, model = build(tmp_path, company=True, registry=Registry(sandboxes=[sandbox]))
    ClaudeAgent(id="published", sandbox=sandbox, repository=Repository(URL)).save(db=os.db)
    return os, model


def test_a_config_that_cannot_be_read_leaves_the_agent_listed_without_repository_fields(tmp_path, monkeypatch):
    os, model = stored_sandboxed_agent(tmp_path)

    def fail(*args, **kwargs):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(os.db, "get_config", fail)
    os.manager.run("hello")
    assert any("- published (agent, id published)" in line for line in catalog(model.system[0]))
    rows = {row["id"]: row for row in json.loads(os.manager.instructions.runner.list_agents())["agents"]}
    assert "published" in rows and "repository_url" not in rows["published"]


def test_configs_are_read_only_for_listings_that_can_show_repository_agents(tmp_path, monkeypatch):
    os, _ = stored_sandboxed_agent(tmp_path)
    runner = os.manager.instructions.runner
    reads = []
    original = os.db.get_config
    monkeypatch.setattr(os.db, "get_config", lambda *a, **k: reads.append(k) or original(*a, **k))
    runner._list_db_component_rows("agent", repository_fields=False)
    json.loads(runner.list_teams())
    assert reads == []
    runner._list_db_component_rows("agent")
    assert len(reads) == 1
    # An agent that is not Claude Code or Codex has no config to read.
    Agent(id="notes", model=RecordingModel()).save(db=os.db)
    reads.clear()
    runner._list_db_component_rows("agent")
    assert [read["component_id"] for read in reads] == ["published"]


def test_super_agent_is_told_who_gets_work_that_changes_a_repository():
    said = " ".join(COMPANY_INSTRUCTIONS.split())
    # The executor the person names still wins.
    assert "Name the executor they named, and say so once when it cannot change a repository the work changes." in said
    assert "Name an executor only when they did." not in said
    assert (
        "When they named none, work that changes files in a repository (code, docs or configuration kept "
        'there, a pull request) goes to a component that can change it: a coding agent in "Components you '
        'can run", the one with that repository ready when one has it, else one whose description says it '
        "works on it. A read-only agent can review files but cannot take an edit. Name it as the executor "
        "and say which in a phrase, and name the repository, and the branch or pull request when there is "
        "one, in the brief."
    ) in said
    assert (
        "Mini Agent cannot change a repository or run a coding agent that works in a sandbox: with none named "
        "and no such component, say so and add no Task."
    ) in said
    assert "Other work with none named takes no executor." in said


def test_super_agent_is_told_to_report_the_recorded_executor_and_to_give_the_task_to_the_right_one():
    said = " ".join(COMPANY_INSTRUCTIONS.split())
    assert "A Task's executor is the one the tool result names, never one written in its brief" in said
    assert (
        "When a Task is with an executor that cannot do it, or the person asks for another, give that same "
        "Task to the right executor with reassign_company_task: never add a second Task for the same work."
    ) in said
    assert "cancelled in the Company pages" not in said


def test_add_company_task_describes_the_executor_the_same_way():
    described = " ".join(inspect.getdoc(CompanyTaskTools.aadd_company_task).split())
    assert "only when the person named a component" not in described
    assert "or a coding agent for work that changes files in a repository" in described
    assert "It cannot change a repository or run an agent that works in a sandbox." in described
    assert (
        "start that Task instead of adding another. When its executor cannot do the work or is not the "
        "one the person asked for, give that Task to the right executor with reassign_company_task."
    ) in described


def test_accept_and_add_describe_repository_work_consistently():
    add_help = " ".join(inspect.getdoc(CompanyTaskTools.aadd_company_task).split())
    accept_help = " ".join(inspect.getdoc(CompanyTaskTools.aaccept_company_task).split())
    assert "or a coding agent for work that changes files in a repository" in add_help
    assert "choose a coding agent that can edit the repository" in accept_help
    assert "leave the Task in Backlog" in accept_help
    # Accepting a coding agent's Task needs no Goal.
    assert "git Source" not in accept_help
