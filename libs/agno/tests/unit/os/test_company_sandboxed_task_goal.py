"""A Task for an executor that works in a sandbox is filed under the Goal that has its repository."""

import pytest

from agno.db.schemas.projects import DEFAULT_PROJECT_ID
from agno.os.manager import company_tasks
from agno.registry._reserved import MINI_AGENT_ID
from agno.sandbox import Repository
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
    """An AgentOS that serves a sandboxed engineer next to the writer."""
    client, db, agent_os, queue = build(tmp_path, user_isolation=request.param)
    engineer = FixtureAgent(
        id="engineer",
        name="Engineer",
        sandbox=DockerSandbox("unused", env={"AGNO_SANDBOX_TEST_RUNTIME": "1"}),
        repository=Repository(URL),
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
    """Make the plain writer count as sandboxed on the repository, with a Goal that has it as a git Source."""
    monkeypatch.setattr(
        "agno.company.sandbox._is_sandboxed", lambda component: getattr(component, "id", "") == "writer"
    )
    monkeypatch.setattr(agent_os.registry.get_agent("writer"), "repository", Repository(URL), raising=False)
    goal_id = goal_id or goal(client, "Platform", reference=None)["id"]
    source = client.post(
        "/company/sources",
        json={"goal_id": goal_id, "type": "git", "reference": URL},
        headers=headers(ENGINEER_SCOPES),
    )
    assert source.status_code == 201, source.text
    return goal_id


def add(agent_os, **arguments):
    arguments = {"title": "Fix the typo", "brief": "Fix the typo in the README.", "start": True, **arguments}
    return call(agent_os, "add_company_task", context(ENGINEER_SCOPES), **arguments)


def tasks(db):
    return db.get_tasks(limit=100)[0]


def test_with_no_goal_named_it_is_filed_under_the_one_goal_that_has_the_repository(system):
    client, db, agent_os, queue = system
    goal(client, "Docs", reference="https://github.com/a/other")
    platform = goal(client, "Platform")
    reply = add(agent_os, **ENGINEER)
    (task,) = tasks(db)
    assert reply.startswith("Recorded") and f"filed under Goal 'Platform' ({platform['id']})" in reply, reply
    assert (task["goal_id"], task["project_id"], task["status"]) == (platform["id"], DEFAULT_PROJECT_ID, "backlog")
    # The acceptance the result asks for goes through, where a Task with no Goal is refused.
    assert accept(agent_os, context(ENGINEER_SCOPES), task, executor=("agent", "engineer")).startswith("Accepted")
    assert db.get_task(task["id"])["status"] == "ready"


def test_accepting_an_unassigned_repository_edit_uses_the_existing_proposal(system):
    client, db, agent_os, _ = system
    platform = goal(client, "Platform")
    response = client.post(
        "/company/tasks",
        json={"title": "Update README", "brief": "Edit the platform README.", "goal_id": platform["id"]},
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


def test_accepting_a_task_with_no_goal_for_a_sandboxed_executor_names_the_goal_to_file_it_under(system):
    client, db, agent_os, _ = system
    platform = goal(client, "Platform")
    response = client.post(
        "/company/tasks",
        json={"title": "Update README", "brief": "Edit the platform README."},
        headers=headers(ENGINEER_SCOPES),
    )
    assert response.status_code == 201, response.text
    task = response.json()
    person = context(ENGINEER_SCOPES)
    reply = accept(agent_os, person, task, executor=("agent", "engineer"))
    assert "stays in Backlog" in reply and f"'Platform' ({platform['id']})" in reply, reply
    assert "move_company_task" in reply, reply
    assert db.get_task(task["id"])["status"] == "backlog"
    moved = call(agent_os, "move_company_task", person, task_id=task["id"], project_id=None, goal_id=platform["id"])
    assert "Platform" in moved, moved
    task = db.get_task(task["id"])
    reply = accept(agent_os, person, task, executor=("agent", "engineer"))
    assert reply.startswith("Accepted 'Update README'"), reply
    assert db.get_task(task["id"])["status"] == "ready"


def test_with_no_goal_that_has_the_repository_nothing_is_recorded(system):
    client, db, agent_os, queue = system
    goal(client, "Docs", reference="https://github.com/a/other")
    reply = add(agent_os, **ENGINEER)
    assert reply.startswith("Not done, and nothing was recorded") and URL in reply, reply
    assert "No Goal has one" in reply and "no Goal was named" in reply, reply
    assert tasks(db) == []


def test_with_several_goals_that_have_the_repository_it_names_them_and_records_nothing(system):
    client, db, agent_os, queue = system
    first, second = goal(client, "Platform"), goal(client, "Maintenance")
    reply = add(agent_os, **ENGINEER)
    assert reply.startswith("Not done, and nothing was recorded"), reply
    for row in (first, second):
        assert f"'{row['name']}' ({row['id']})" in reply, reply
    assert tasks(db) == []
    # The person's choice is then used as given.
    assert add(agent_os, goal_id=second["id"], **ENGINEER).startswith("Recorded")
    assert [row["goal_id"] for row in tasks(db)] == [second["id"]]


def test_a_named_goal_is_used_and_is_not_replaced(system):
    client, db, agent_os, queue = system
    goal(client, "Platform")
    named = goal(client, "Maintenance")
    reply = add(agent_os, goal_id=named["id"], **ENGINEER)
    (task,) = tasks(db)
    assert reply.startswith("Recorded") and "filed under" not in reply, reply
    assert task["goal_id"] == named["id"]


def test_a_named_goal_without_the_repository_leaves_no_task_behind(system):
    client, db, agent_os, queue = system
    platform = goal(client, "Platform")
    docs = goal(client, "Docs", reference=None)
    reply = add(agent_os, goal_id=docs["id"], **ENGINEER)
    assert reply.startswith("Not done, and nothing was recorded") and "Goal 'Docs' has none" in reply, reply
    assert f"'Platform' ({platform['id']})" in reply, reply
    assert tasks(db) == []
    assert add(agent_os, goal_id="missing", **ENGINEER) == "Not done: Goal not found"
    # A second try under the Goal that fits is not blocked by anything the first one left.
    assert add(agent_os, goal_id=platform["id"], **ENGINEER).startswith("Recorded")


def test_a_goal_a_teammate_created_is_used_like_any_other(system):
    # Goals are company-wide, with or without user isolation: user_id records who created one.
    client, db, agent_os, queue = system
    theirs = goal(client, "Theirs", user="bob")
    reply = add(agent_os, **ENGINEER)
    assert f"filed under Goal 'Theirs' ({theirs['id']})" in reply, reply
    assert add(agent_os, goal_id=theirs["id"], **ENGINEER).startswith("Recorded")
    assert [row["goal_id"] for row in tasks(db)] == [theirs["id"]] * 2
    # With a Goal of the person's own that also has the repository, the person is asked which one.
    mine = goal(client, "Mine")
    reply = add(agent_os, **ENGINEER)
    assert reply.startswith("Not done, and nothing was recorded"), reply
    assert f"'Theirs' ({theirs['id']})" in reply and f"'Mine' ({mine['id']})" in reply, reply
    assert len(tasks(db)) == 2


def locked_source(db, goal_id):
    """A git Source for the repository that needs a token the engineer's sandbox does not hold."""
    db.create_source(
        {
            "id": "locked-" + goal_id,
            "goal_id": goal_id,
            "type": "git",
            "reference": URL,
            "credential_ref": "GITHUB_READ_TOKEN",
            "user_id": "alice",
            "config": {},
            "created_at": 1,
            "updated_at": None,
            "deleted_at": None,
        }
    )


def test_a_source_the_sandbox_cannot_read_is_reported_with_its_reason(system):
    client, db, agent_os, queue = system
    private = goal(client, "Private", reference=None)
    locked_source(db, private["id"])
    reason = "Sandboxed executor requires GITHUB_READ_TOKEN in Sandbox.env for this git Source"
    for arguments in ({}, {"goal_id": private["id"]}):
        reply = add(agent_os, **arguments, **ENGINEER)
        assert reply.startswith("Not done, and nothing was recorded"), reply
        assert f"Goal 'Private' ({private['id']}) has one that cannot be used: {reason}." in reply, reply
        # The Source is there already: the person is not told to add it again.
        assert "No Goal has one that can be used" in reply and "add " + URL not in reply, reply
    assert "Goal 'Private' has none it can use" in reply, reply
    # Named another Goal, the person is told which Goal the Task goes under once that is fixed.
    docs = goal(client, "Docs", reference=None)
    reply = add(agent_os, goal_id=docs["id"], **ENGINEER)
    assert "Goal 'Docs' has none" in reply and f"Goal 'Private' ({private['id']}) has one" in reply, reply
    assert reply.endswith("fix that, then add the Task under that Goal."), reply
    assert tasks(db) == []
    # A Goal whose Source can be used is still the one the Task is filed under.
    platform = goal(client, "Platform")
    assert f"filed under Goal 'Platform' ({platform['id']})" in add(agent_os, **ENGINEER)


def backlog_task(client, goal_id):
    response = client.post(
        "/company/tasks",
        json={"title": "Update README", "brief": "Edit the platform README.", "goal_id": goal_id},
        headers=headers(ENGINEER_SCOPES),
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_accepting_a_task_under_a_goal_without_the_repository_says_to_fix_that_goal(system):
    client, db, agent_os, _ = system
    goal(client, "Platform")
    docs = goal(client, "Docs", reference=None)
    task = backlog_task(client, docs["id"])
    person = context(ENGINEER_SCOPES)
    reply = accept(agent_os, person, task, executor=("agent", "engineer"))
    assert "stays in Backlog" in reply and f"Goal 'Docs' ({docs['id']})" in reply, reply
    assert "a Task keeps its Goal" in reply and f"add {URL} as a git Source" in reply, reply
    # A move it cannot make is not suggested.
    assert "move_company_task" not in reply, reply
    assert db.get_task(task["id"])["status"] == "backlog"
    source = client.post(
        "/company/sources",
        json={"goal_id": docs["id"], "type": "git", "reference": URL},
        headers=headers(ENGINEER_SCOPES),
    )
    assert source.status_code == 201, source.text
    reply = accept(agent_os, person, db.get_task(task["id"]), executor=("agent", "engineer"))
    assert reply.startswith("Accepted 'Update README'"), reply


def test_accepting_a_task_with_no_goal_when_no_goal_has_the_repository_says_to_choose_one(system):
    client, db, agent_os, _ = system
    task = backlog_task(client, None)
    person = context(ENGINEER_SCOPES)
    reply = accept(agent_os, person, task, executor=("agent", "engineer"))
    assert "stays in Backlog" in reply and "choose or create a Goal" in reply, reply
    assert f"add {URL} as a git Source there, file the Task under it with move_company_task" in reply, reply
    assert "its Goal" not in reply and "fix one above" not in reply, reply
    # Following the message gets the Task accepted.
    platform = goal(client, "Platform")
    call(agent_os, "move_company_task", person, task_id=task["id"], project_id=None, goal_id=platform["id"])
    reply = accept(agent_os, person, db.get_task(task["id"]), executor=("agent", "engineer"))
    assert reply.startswith("Accepted 'Update README'"), reply


def test_accepting_a_task_with_no_goal_names_goals_whose_source_cannot_be_used(system):
    client, db, agent_os, _ = system
    private = goal(client, "Private", reference=None)
    locked_source(db, private["id"])
    reply = accept(agent_os, context(ENGINEER_SCOPES), backlog_task(client, None), executor=("agent", "engineer"))
    reason = "Sandboxed executor requires GITHUB_READ_TOKEN in Sandbox.env for this git Source"
    assert f"Goal 'Private' ({private['id']}) has one that cannot be used: {reason}." in reply, reply
    assert "(or fix one above)" in reply, reply


def test_accepting_a_task_whose_goal_source_cannot_be_used_gives_the_reason(system):
    client, db, agent_os, _ = system
    private = goal(client, "Private", reference=None)
    locked_source(db, private["id"])
    task = backlog_task(client, private["id"])
    reply = accept(agent_os, context(ENGINEER_SCOPES), task, executor=("agent", "engineer"))
    reason = "Sandboxed executor requires GITHUB_READ_TOKEN in Sandbox.env for this git Source"
    assert f"Goal 'Private' ({private['id']}), whose git Source for it cannot be used: {reason}." in reply, reply
    assert "Fix that Source" in reply and "move_company_task" not in reply, reply
    assert db.get_task(task["id"])["status"] == "backlog"


def test_in_a_project_the_projects_goal_decides(system):
    client, db, agent_os, queue = system
    platform, docs = goal(client, "Platform"), goal(client, "Docs", reference=None)
    maintenance = goal(client, "Maintenance")
    projects = {}
    for row in (platform, docs):
        project = client.post(
            "/company/projects", json={"goal_id": row["id"], "name": row["name"]}, headers=headers(ENGINEER_SCOPES)
        ).json()
        client.post(
            f"/company/projects/{project['id']}/transitions",
            json={"target": "active", "reason": "Approved"},
            headers=headers(ENGINEER_SCOPES),
        )
        projects[row["name"]] = project["id"]
    loose = client.post("/company/projects", json={"name": "Loose"}, headers=headers(ENGINEER_SCOPES)).json()
    client.post(
        f"/company/projects/{loose['id']}/transitions",
        json={"target": "active", "reason": "Approved"},
        headers=headers(ENGINEER_SCOPES),
    )
    # Passing another Goal with the same Project is refused the same way, so the result says what works.
    for project_id, has in ((projects["Docs"], "Goal 'Docs' has none"), (loose["id"], "its Project has no Goal")):
        for arguments in ({}, {"goal_id": platform["id"]}):
            reply = add(agent_os, project_id=project_id, **arguments, **ENGINEER)
            assert has in reply, reply
            # The person still chooses among the Goals that fit: the tool does not pick one.
            assert f"'Platform' ({platform['id']})" in reply and f"'Maintenance' ({maintenance['id']})" in reply
            assert (
                "Ask the person which Goal it belongs to, then pass that goal_id and leave project_id out, "
                "or use a Project of that Goal"
            ) in reply, reply
    assert tasks(db) == []
    assert add(agent_os, project_id=projects["Platform"], **ENGINEER).startswith("Recorded")
    assert add(agent_os, goal_id=platform["id"], **ENGINEER).startswith("Recorded")
    assert {(row["goal_id"], row["project_id"]) for row in tasks(db)} == {
        (platform["id"], DEFAULT_PROJECT_ID),
        (platform["id"], projects["Platform"]),
    }
    assert len(tasks(db)) == 2


def test_work_for_an_executor_with_no_sandbox_still_has_no_goal(system):
    client, db, agent_os, queue = system
    goal(client, "Platform")
    assert add(agent_os, start=False).startswith("Added")
    assert add(agent_os, start=False, executor_type="agent", executor_id="writer").startswith("Added")
    assert [(row["goal_id"], row["project_id"], row["status"]) for row in tasks(db)] == [
        (None, DEFAULT_PROJECT_ID, "ready")
    ] * 2
    assert {row["executor_id"] for row in tasks(db)} == {MINI_AGENT_ID, "writer"}


@pytest.mark.parametrize("use_async", [False, True])
def test_the_manager_lists_the_goals_a_sandboxed_executor_accepts_under(system, use_async):
    import asyncio

    from agno.company.manager import AsyncCompanyManager, CompanyManager

    client, db, agent_os, queue = system
    platform = goal(client, "Platform")
    goal(client, "Docs", reference="https://github.com/a/other")
    # A Source whose credential the sandbox does not hold is listed with the reason it cannot be used.
    locked = goal(client, "Locked", reference=None, user="bob")
    locked_source(db, locked["id"])
    if use_async:
        from agno.db.sqlite import AsyncSqliteDb

        manager = AsyncCompanyManager(AsyncSqliteDb(db_file=db.db_file), agent_os.registry)
    else:
        manager = CompanyManager(db, agent_os.registry)

    def read(*arguments):
        result = manager.sandbox_goals(*arguments)
        return asyncio.run(result) if use_async else result

    found = {row["id"]: row["sandbox_refusal"] for row in read("agent", "engineer")}
    assert found == {
        platform["id"]: None,
        locked["id"]: "Sandboxed executor requires GITHUB_READ_TOKEN in Sandbox.env for this git Source",
    }
    assert read("agent", "writer") is None
