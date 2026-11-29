"""A Task for an executor that works in a sandbox is filed under the Goal that has its repository."""

import asyncio
import json

import pytest

from agno.db.schemas.projects import DEFAULT_PROJECT_ID
from agno.os import OSManager
from agno.os.manager import company_tasks
from agno.registry._reserved import MINI_AGENT_ID
from agno.sandbox import Repository
from agno.sandbox.docker import DockerSandbox
from agno.sandbox.fixture import FixtureAgent
from tests.unit.os.test_company_decision_tools import SCOPES, accept, build, call, context, finish, headers
from tests.unit.os.test_mini_agent_tasks import ScriptedModel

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
    client, db, agent_os, queue = build(
        tmp_path, user_isolation=request.param, manager=OSManager(model=ScriptedModel())
    )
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


def test_an_existing_proposal_takes_its_goal_only_on_confirmation(system):
    client, db, agent_os, _ = system
    platform = goal(client, "Platform")
    locked = goal(client, "Private", reference=None)
    locked_source(db, locked["id"])
    response = client.post("/company/tasks", json={"title": "Fix the README"}, headers=headers(ENGINEER_SCOPES))
    assert response.status_code == 201
    proposal = response.json()
    caller = context([*ENGINEER_SCOPES, "sources:read"])
    executor = ("agent", "engineer")
    refusal = accept(agent_os, caller, proposal, executor=executor)
    assert "get_company_task_status and sandbox_executor_id engineer" in refusal
    query = {"task_id": proposal["id"], "sandbox_executor_id": "engineer"}
    assert "Cannot read" in call(agent_os, "get_company_task_status", context(ENGINEER_SCOPES), **query)
    status = json.loads(call(agent_os, "get_company_task_status", caller, **query))
    assert status["goal_id"] is None and status["default_project"] is True
    assert status["matching_goals"] == [{"id": platform["id"], "name": "Platform"}]
    # Reading the eligible Goals or declining the confirmation leaves the original unfiled.
    assert db.get_task(proposal["id"])["goal_id"] is None
    named = {
        "task_id": proposal["id"],
        "title": proposal["title"],
        "updated_at": status["updated_at"],
        "proposal_version": status["proposal_version"],
        "filing_goal_id": platform["id"],
    }
    assert "Accepted" in call(agent_os, "accept_company_task", caller, tasks=[named], **ENGINEER)
    (saved,) = tasks(db)
    assert (saved["id"], saved["status"], saved["executor_id"], saved["goal_id"]) == (
        proposal["id"],
        "ready",
        "engineer",
        platform["id"],
    )
    move, acceptance = saved["transitions"]
    assert move["goal"]["to"] == platform["id"] and acceptance["target"] == "ready"


def test_declining_the_filing_confirmation_keeps_the_original_proposal(system):
    from agno.run.authorization import authorization_scope
    from tests.unit.os.test_company_decision_tools import person

    client, db, agent_os, _ = system
    platform = goal(client, "Platform")
    task = client.post("/company/tasks", json={"title": "Fix README"}, headers=headers(ENGINEER_SCOPES)).json()
    original = db.get_task(task["id"])
    caller = context([*ENGINEER_SCOPES, "sources:read"])
    status = json.loads(
        call(agent_os, "get_company_task_status", caller, task_id=task["id"], sandbox_executor_id="engineer")
    )
    named = {
        "task_id": task["id"],
        "title": task["title"],
        "updated_at": status["updated_at"],
        "proposal_version": status["proposal_version"],
        "filing_goal_id": platform["id"],
    }
    agent_os.manager.model = ScriptedModel([("accept_company_task", {"tasks": [named], **ENGINEER})])

    def authority():
        return person([*ENGINEER_SCOPES, "sources:read"])

    with authorization_scope(authority):
        paused = asyncio.run(
            agent_os.manager.arun("Accept the repository proposal", user_id="alice", session_id="decline")
        )
        assert paused.is_paused
        requirement = paused.requirements[0]
        assert requirement.tool_execution.tool_args["tasks"][0]["filing_goal_id"] == platform["id"]
        requirement.reject("Decline")
        asyncio.run(agent_os.manager.acontinue_run(run_response=paused, user_id="alice"))
    assert db.get_task(task["id"]) == original


def test_a_pre_filing_confirmation_cannot_accept_a_same_second_move(system, monkeypatch):
    import time

    client, db, agent_os, _ = system
    platform = goal(client, "Platform")
    caller = context(ENGINEER_SCOPES)
    task = client.post("/company/tasks", json={"title": "Fix README"}, headers=headers(ENGINEER_SCOPES)).json()
    now = int(time.time())
    monkeypatch.setattr(time, "time", lambda: now)
    edited = db.update_task(task["id"], brief="Fix README links")
    seen = json.loads(call(agent_os, "get_company_task_status", caller, task_id=task["id"]))
    call(agent_os, "move_company_task", caller, task_id=task["id"], project_id=None, goal_id=platform["id"])
    filed = db.get_task(task["id"])
    assert filed["goal_id"] == platform["id"] and filed["updated_at"] == edited["updated_at"]
    for old in [edited, {**edited, "proposal_version": seen["proposal_version"]}]:
        assert "changed since" in accept(agent_os, caller, old, executor=("agent", "engineer"))
    assert db.get_task(task["id"]) == filed


def test_backlog_under_an_incompatible_goal_can_be_replaced(system):
    client, db, agent_os, _ = system
    wrong = goal(client, "Release", reference=None)
    right = goal(client, "Platform")
    response = client.post(
        "/company/tasks", json={"title": "Fix README", "goal_id": wrong["id"]}, headers=headers(ENGINEER_SCOPES)
    )
    proposal = response.json()
    reply = add(agent_os, replaces_task_id=proposal["id"], goal_id=right["id"], **ENGINEER)
    assert reply.startswith("Recorded"), reply
    original = db.get_task(proposal["id"])
    replacement = db.get_task(original["metadata"]["replacement_task_id"])
    assert original["goal_id"] == wrong["id"] and replacement["goal_id"] == right["id"]
    assert accept(agent_os, context(ENGINEER_SCOPES), replacement, executor=("agent", "engineer")).startswith(
        "Accepted"
    )
    assert "was replaced" in accept(
        agent_os, context(ENGINEER_SCOPES), db.get_task(proposal["id"]), executor=("agent", "writer")
    )
    row = client.get(f"/company/tasks/{original['id']}", headers=headers(ENGINEER_SCOPES)).json()
    actions = {action["target"]: action for action in row["allowed_transitions"]}
    for target in ("ready", "in_progress"):
        assert not actions[target]["allowed"] and replacement["id"] in actions[target]["reason"]
    assert db.get_tasks(limit=10)[1] == 2


def test_starting_the_original_while_its_replacement_waits_blocks_acceptance(system):
    client, db, agent_os, queue = system
    goal(client, "Platform")
    add(agent_os, start=False, executor_type="agent", executor_id="writer")
    (original,) = tasks(db)
    assert add(agent_os, replaces_task_id=original["id"], **ENGINEER).startswith("Recorded")
    successor = db.get_task(db.get_task(original["id"])["metadata"]["replacement_task_id"])
    assert client.post(f"/company/tasks/{original['id']}/runs", headers=headers(ENGINEER_SCOPES)).status_code == 202
    answer = accept(agent_os, context(ENGINEER_SCOPES), successor, executor=("agent", "engineer"))
    assert "started another attempt" in answer and successor["id"] in answer
    assert db.get_task(successor["id"])["status"] == "backlog" and db.get_task(successor["id"])["job_id"] is None

    finish(db, queue, original["id"])
    repeated = add(agent_os, replaces_task_id=original["id"], **ENGINEER)
    assert f"Cancel the stale replacement proposal {successor['id']}" in repeated and original["id"] in repeated
    assert len(tasks(db)) == 2
    cancelled = client.post(
        f"/company/tasks/{successor['id']}/transitions",
        json={"target": "cancelled", "reason": "Withdraw the stale proposal"},
        headers=headers(ENGINEER_SCOPES),
    )
    assert cancelled.status_code == 200, cancelled.text
    assert add(agent_os, replaces_task_id=original["id"], **ENGINEER).startswith("Recorded")
    fresh = db.get_task(db.get_task(original["id"])["metadata"]["replacement_task_id"])
    assert fresh["id"] != successor["id"]
    assert accept(agent_os, context(ENGINEER_SCOPES), fresh, executor=("agent", "engineer")).startswith("Accepted")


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
