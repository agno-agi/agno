"""A Task for an executor that works in a sandbox is recorded like any other: it needs no Goal and no git Source."""

import pytest

from agno.db.schemas.projects import DEFAULT_PROJECT_ID
from agno.os.manager import company_tasks
from agno.registry._reserved import MINI_AGENT_ID
from agno.sandbox.docker import DockerSandbox
from agno.sandbox.fixture import FixtureAgent
from tests.unit.os.test_company_decision_tools import SCOPES, accept, build, call, context, headers

pytestmark = pytest.mark.usefixtures("unavailable_manager_docs")

URL = "https://github.com/a/b"
ENGINEER = {"executor_type": "agent", "executor_id": "engineer"}
ENGINEER_SCOPES = [*SCOPES, "agents:engineer:run", "sources:write"]


@pytest.fixture(autouse=True)
def fresh_run_counts():
    company_tasks._accepted_in_run.clear()
    yield
    company_tasks._accepted_in_run.clear()


@pytest.fixture(params=[False, True], ids=["shared", "isolated"])
def system(request, tmp_path):
    """An AgentOS that serves a sandboxed coding agent, with no repository listed, next to the writer."""
    client, db, agent_os, queue = build(tmp_path, user_isolation=request.param)
    engineer = FixtureAgent(
        id="engineer",
        name="Engineer",
        sandbox=DockerSandbox("unused", env={"AGNO_SANDBOX_TEST_RUNTIME": "1"}),
    )
    agent_os.agents.append(engineer)
    agent_os.registry.agents.append(engineer)
    yield client, db, agent_os, queue
    db.close()


def goal(client, name, reference=URL, user="alice"):
    """A Goal, with a git Source for the reference when one is given."""
    created = client.post("/company/goals", json={"name": name}, headers=headers(ENGINEER_SCOPES, user=user))
    assert created.status_code == 201, created.text
    if reference is not None:
        source = client.post(
            "/company/sources",
            json={"goal_id": created.json()["id"], "type": "git", "reference": reference},
            headers=headers(ENGINEER_SCOPES, user=user),
        )
        assert source.status_code == 201, source.text
    return created.json()


def writer_pushes_code(monkeypatch, client, agent_os, goal_id=None):
    """Make the plain writer count as an agent that works in a sandbox, and return a Goal for its work."""
    monkeypatch.setattr(
        "agno.company.sandbox._is_sandboxed", lambda component: getattr(component, "id", "") == "writer"
    )
    return goal_id or goal(client, "Platform", reference=None)["id"]


def add(agent_os, **arguments):
    arguments = {"title": "Fix the typo", "brief": "Fix the typo in the README.", "start": True, **arguments}
    return call(agent_os, "add_company_task", context(ENGINEER_SCOPES), **arguments)


def tasks(db):
    return db.get_tasks(limit=100)[0]


def test_with_no_goal_and_no_repository_the_task_is_recorded_and_accepted(system):
    client, db, agent_os, queue = system
    reply = add(agent_os, **ENGINEER)
    (task,) = tasks(db)
    # An executor that can push code waits for the person's confirmation; nothing else is asked of it.
    assert reply.startswith("Recorded") and "runs in a sandbox and can push code" in reply, reply
    assert "git Source" not in reply and "filed under" not in reply, reply
    assert (task["goal_id"], task["project_id"], task["status"]) == (None, DEFAULT_PROJECT_ID, "backlog")
    assert accept(agent_os, context(ENGINEER_SCOPES), task, executor=("agent", "engineer")).startswith("Accepted")
    assert db.get_task(task["id"])["status"] == "ready"


def test_accepting_an_unassigned_repository_edit_uses_the_existing_proposal(system):
    client, db, agent_os, _ = system
    response = client.post(
        "/company/tasks",
        json={"title": "Update README", "brief": "Edit the platform README."},
        headers=headers(ENGINEER_SCOPES),
    )
    assert response.status_code == 201, response.text
    task = response.json()
    person = context(ENGINEER_SCOPES)
    retry = accept(agent_os, person, task, executor=(None, None))
    assert "choose a coding agent that can edit the repository" in retry
    assert db.get_task(task["id"])["status"] == "backlog"
    reply = accept(agent_os, person, task, executor=("agent", "engineer"))
    assert "Accepted 'Update README'" in reply, reply
    (saved,) = tasks(db)
    assert (saved["id"], saved["status"], saved["executor_id"]) == (task["id"], "ready", "engineer")


def test_a_goal_with_no_git_source_takes_the_task(system):
    client, db, agent_os, queue = system
    named = goal(client, "Maintenance", reference=None)
    reply = add(agent_os, goal_id=named["id"], **ENGINEER)
    (task,) = tasks(db)
    assert reply.startswith("Recorded"), reply
    assert task["goal_id"] == named["id"]
    assert accept(agent_os, context(ENGINEER_SCOPES), task, executor=("agent", "engineer")).startswith("Accepted")


def test_a_goal_with_another_repository_as_its_source_takes_the_task(system):
    client, db, agent_os, queue = system
    named = goal(client, "Docs", reference="https://github.com/a/other")
    reply = add(agent_os, goal_id=named["id"], **ENGINEER)
    (task,) = tasks(db)
    assert reply.startswith("Recorded"), reply
    assert accept(agent_os, context(ENGINEER_SCOPES), task, executor=("agent", "engineer")).startswith("Accepted")
    assert db.get_task(task["id"])["status"] == "ready"


def test_work_for_an_executor_with_no_sandbox_still_has_no_goal(system):
    client, db, agent_os, queue = system
    goal(client, "Platform")
    assert add(agent_os, start=False).startswith("Added")
    assert add(agent_os, start=False, executor_type="agent", executor_id="writer").startswith("Added")
    assert [(row["goal_id"], row["project_id"], row["status"]) for row in tasks(db)] == [
        (None, DEFAULT_PROJECT_ID, "ready")
    ] * 2
    assert {row["executor_id"] for row in tasks(db)} == {MINI_AGENT_ID, "writer"}


def test_the_manager_no_longer_matches_goals_to_a_repository(system):
    client, db, agent_os, queue = system
    from agno.os.routers.company.runs import _TaskStarter

    assert not hasattr(_TaskStarter(agent_os).manager, "sandbox_goals")
