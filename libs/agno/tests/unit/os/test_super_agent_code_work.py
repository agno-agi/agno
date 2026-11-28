"""Super Agent gives work that changes a repository to a coding agent, and knows which agents those are."""

import asyncio
import inspect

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
    assert (
        "When a Task is with an executor that cannot do it, or the person asks for another, check it with "
        "get_company_task_status. While it is queued or running, add no Task: say it is still running and "
        "that a second Task would do the work twice, and ask. Otherwise add a new Task for the right "
        "executor, which is no duplicate, and say the old Task is unchanged."
    ) in said


def test_add_company_task_describes_the_executor_the_same_way():
    described = " ".join(inspect.getdoc(CompanyTaskTools.aadd_company_task).split())
    assert "only when the person named a component" not in described
    assert "or a coding agent for work that changes files in a repository" in described
    assert "It cannot change a repository or run an agent that works in a sandbox." in described
    assert (
        "start that Task instead of adding another, unless its executor cannot do the work or is not the "
        "one the person asked for: then add this one and tell the person the old Task is unchanged. While "
        "that Task is queued or running, ask the person before adding this one."
    ) in described


def test_accept_company_task_describes_the_executor_the_same_way():
    described = " ".join(inspect.getdoc(CompanyTaskTools.aaccept_company_task).split())
    assert "When it suggests none, pass agent and miniagent" not in described
    assert (
        "When it suggests none, pass a coding agent for that repository when the work changes files in "
        "one, and agent and miniagent for other work"
    ) in described
    assert "It cannot change a repository or run an agent that works in a sandbox." in described
