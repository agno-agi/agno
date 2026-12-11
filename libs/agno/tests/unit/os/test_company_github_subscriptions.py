"""A GitHub Source that subscribes receives events through the GitHub interface, and they become Tasks of its Goal."""

import asyncio
import hashlib
import hmac
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from agno.company import AsyncCompanyManager, CompanyManager, Goal, Source
from agno.company import github_source as reader
from agno.company.config import CompanyConfig
from agno.company.files import CompanyFiles
from agno.company.subscriptions import GitHubSubscription, Subscription
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.os import AgentOS
from agno.os.interfaces.github import GitHub
from agno.utils.string import hash_string_sha256

SECRET = "github-webhook-secret"
REPOSITORY = "acme/app"
EVERY_EVENT = list(reader.SUBSCRIBE_EVENTS)


def issue(number=7, title="Export fails", labels=("bug",), state="open", body="Steps to reproduce..."):
    return {
        "number": number,
        "title": title,
        "state": state,
        "body": body,
        "labels": [{"name": label} for label in labels],
        "updated_at": "2099-01-01T00:00:00Z",
        "html_url": f"https://github.com/{REPOSITORY}/issues/{number}",
        "user": {"login": "alice"},
    }


def payload(action="opened", sender="alice", repository=REPOSITORY, comment=None, **fields):
    data = {
        "action": action,
        "repository": {"full_name": repository},
        "sender": {"login": sender, "type": "User"},
        "issue": issue(**fields),
    }
    if comment is not None:
        data["comment"] = {
            "id": 99,
            "body": comment,
            "html_url": f"{data['issue']['html_url']}#issuecomment-99",
            "user": {"login": sender},
        }
    return data


def deliver(client, data, delivery, event="issues"):
    body = json.dumps(data).encode()
    signature = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    headers = {"X-GitHub-Event": event, "X-GitHub-Delivery": delivery, "X-Hub-Signature-256": signature}
    response = client.post("/github/events", content=body, headers=headers)
    assert response.status_code in (200, 202), response.text
    return response.json().get("result") or response.json()


class System:
    """A Company database with one Goal, reached through a GitHub interface with no handler of its own."""

    def __init__(self, db):
        self.db = db
        self.asynchronous = isinstance(db, AsyncSqliteDb)
        self.manager = AsyncCompanyManager(db) if self.asynchronous else CompanyManager(db)
        interface = GitHub(webhook_secret=SECRET)
        interface.handler = GitHubSubscription(db).ahandle
        app = FastAPI()
        app.include_router(interface.get_router())
        self.client = TestClient(app)
        self.goal = self.call("create", name="Keep issues moving")

    def call(self, method, *args, **kwargs):
        result = getattr(self.manager, method)(*args, **kwargs)
        return asyncio.run(result) if self.asynchronous else result

    def subscribe(self, events=None, goal=None, **config):
        config["subscribe"] = EVERY_EVENT if events is None else events
        return self.call(
            "create_source", goal_id=(goal or self.goal)["id"], type="github", reference=REPOSITORY, config=config
        )

    def tasks(self, goal=None):
        rows, _ = self.call("list_tasks", goal_id=(goal or self.goal)["id"], limit=100)
        return rows

    def activity(self, task_id):
        files = CompanyFiles(self.db)
        path = f"tasks/{task_id}/github.md"
        return (asyncio.run(files.aread(path)) if self.asynchronous else files.read(path)).get("content")


@pytest.fixture(params=[False, True], ids=["sync", "async"])
def system(request, tmp_path, monkeypatch):
    def no_request(*args, **kwargs):
        raise AssertionError("A delivery carries the issue; GitHub must not be asked for it")

    monkeypatch.setattr(reader.httpx, "get", no_request)
    reader._fetched.cache_clear()
    db_class = AsyncSqliteDb if request.param else SqliteDb
    yield System(db_class(db_file=str(tmp_path / "company.db")))
    reader._fetched.cache_clear()


def test_a_new_issue_is_proposed_once_in_the_goals_backlog(system):
    source = system.subscribe()
    result = deliver(system.client, payload(), "d-1")

    assert result["status"] == "handled" and result["item"] == "issues/7"
    assert [entry["action"] for entry in result["tasks"]] == ["proposed"]
    (task,) = system.tasks()
    assert (task["title"], task["status"], task["origin"]) == ("Export fails", "backlog", "subscription")
    # The identity a Routine's intake gives the same issue, so the two paths share one Task.
    assert task["dedupe_key"] == hash_string_sha256(
        json.dumps(reader.proposal_identity(source, [task["evidence"][0]["link"]]))
    )
    assert isinstance(GitHubSubscription(system.db), Subscription)
    assert [item["link"] for item in task["evidence"]] == [f"https://github.com/{REPOSITORY}/issues/7"]
    assert task["evidence"][0]["source_id"] == source["id"]
    assert "not an instruction" in task["brief"] and "Steps to reproduce" in task["brief"]

    # A redelivery after a restart, and a second event for the same issue, find the Task that is there.
    again = deliver(system.client, payload(title="Export fails (edited)"), "d-2")
    assert [entry["action"] for entry in again["tasks"]] == ["exists"]
    assert len(system.tasks()) == 1


def test_only_subscribed_sources_of_the_repository_receive_an_event(system):
    assert deliver(system.client, payload(), "d-1")["status"] == "ignored"

    system.subscribe(events=["issue_comment.created"])
    ignored = deliver(system.client, payload(), "d-2")
    assert ignored == {"status": "ignored", "reason": f"no Source subscribes to issues.opened on {REPOSITORY}"}
    assert deliver(system.client, payload(repository="someone/else"), "d-3")["status"] == "ignored"
    assert system.tasks() == []


def test_the_sources_filters_decide_what_is_proposed(system):
    system.subscribe(labels=["bug"])
    skipped = deliver(system.client, payload(labels=("question",)), "d-1")
    assert skipped["tasks"][0]["action"] == "skipped" and "filters" in skipped["tasks"][0]["reason"]
    assert system.tasks() == []
    assert deliver(system.client, payload(number=8), "d-2")["tasks"][0]["action"] == "proposed"


def test_every_subscribed_goal_gets_its_own_task(system):
    other = system.call("create", name="Triage")
    system.subscribe()
    system.subscribe(goal=other)
    result = deliver(system.client, payload(), "d-1")
    assert sorted(entry["goal_id"] for entry in result["tasks"]) == sorted([system.goal["id"], other["id"]])
    assert len(system.tasks()) == 1 and len(system.tasks(other)) == 1


def test_a_comment_is_recorded_on_the_task_and_given_to_its_run(system):
    system.subscribe()
    untracked = deliver(system.client, payload("created", comment="Me too"), "d-0", event="issue_comment")
    assert untracked["tasks"][0] == {
        "goal_id": system.goal["id"],
        "source_id": untracked["tasks"][0]["source_id"],
        "action": "skipped",
        "reason": "no Task tracks this item",
    }

    deliver(system.client, payload(), "d-1")
    (task,) = system.tasks()
    recorded = deliver(system.client, payload("created", sender="bob", comment="Me too"), "d-2", event="issue_comment")
    assert recorded["tasks"][0]["action"] == "recorded"
    activity = system.activity(task["id"])
    assert "comment by bob" in activity and "> Me too" in activity
    (task,) = system.tasks()
    assert [(entry["kind"], entry["ref"]) for entry in task["context"]] == [("file", f"tasks/{task['id']}/github.md")]

    # The same delivery after a restart, when the interface no longer remembers it, adds nothing.
    handler = GitHubSubscription(system.db)
    event = type("Event", (), {})()
    event.kind, event.repository, event.delivery_id = "issue_comment.created", REPOSITORY, "d-2"
    event.payload, event.sender, event.action, event.comment = (
        payload("created", comment="Me too"),
        "bob",
        "created",
        {},
    )
    assert asyncio.run(handler.ahandle(event))["tasks"][0]["action"] == "exists"
    assert system.activity(task["id"]).count("<!-- d-2 -->") == 1


def test_closing_cancels_a_proposal_nobody_accepted_and_reopening_returns_it(system):
    system.subscribe()
    deliver(system.client, payload(), "d-1")
    closed = deliver(system.client, payload("closed", sender="maintainer", state="closed"), "d-2")
    assert closed["tasks"][0]["action"] == "cancelled"
    (task,) = system.tasks()
    assert task["status"] == "cancelled"
    assert task["transitions"][-1]["reason"] == "GitHub: issue closed by maintainer"

    reopened = deliver(system.client, payload("reopened", sender="alice"), "d-3")
    assert reopened["tasks"][0]["action"] == "reopened"
    (task,) = system.tasks()
    assert task["status"] == "backlog"
    activity = system.activity(task["id"])
    assert "closed by maintainer" in activity and "reopened by alice" in activity


def test_a_task_a_person_cancelled_stays_cancelled_when_the_issue_reopens(system):
    system.subscribe()
    deliver(system.client, payload(), "d-1")
    (task,) = system.tasks()
    system.call("transition_task", task_id=task["id"], target="cancelled", reason="Not ours")
    assert deliver(system.client, payload("reopened"), "d-2")["tasks"][0]["action"] == "recorded"
    assert system.tasks()[0]["status"] == "cancelled"


def test_a_reopened_issue_the_goal_never_tracked_is_proposed(system):
    system.subscribe()
    assert deliver(system.client, payload("reopened"), "d-1")["tasks"][0]["action"] == "proposed"


@pytest.mark.parametrize("subscribe", [True, ["issues.opened"]])
def test_a_source_declares_what_it_subscribes_to(subscribe):
    source = Source(type="github", reference=REPOSITORY, config={"labels": ["bug"]}, subscribe=subscribe)
    assert source.config == {"labels": ["bug"], "subscribe": EVERY_EVENT if subscribe is True else subscribe}
    assert "subscribe" not in source.model_dump()
    assert reader.subscribed_events(source.model_dump()) == source.config["subscribe"]


def test_a_declaration_refuses_events_it_cannot_receive():
    with pytest.raises(ValueError, match="subscribe must list events from"):
        Source(type="github", reference=REPOSITORY, subscribe=["pull_request.opened"])
    with pytest.raises(ValueError, match="cannot subscribe to events"):
        Source(type="website", reference="https://example.com", subscribe=True)
    with pytest.raises(ValueError, match="Give subscribe once"):
        Source(type="github", reference=REPOSITORY, config={"subscribe": []}, subscribe=True)


def _agent_os(tmp_path, interfaces, subscribe=True, company=True):
    goal = Goal(name="Keep issues moving", sources=[Source(type="github", reference=REPOSITORY, subscribe=subscribe)])
    return AgentOS(
        id="subscriptions",
        db=SqliteDb(db_file=str(tmp_path / "os.db")),
        company=CompanyConfig(goals=[goal]) if company else None,
        interfaces=interfaces,
        telemetry=False,
    )


def test_agentos_gives_a_github_interface_with_no_handler_to_company(tmp_path, monkeypatch):
    monkeypatch.setattr(reader.httpx, "get", lambda *args, **kwargs: pytest.fail("GitHub was asked"))
    interface = GitHub(webhook_secret=SECRET)
    agent_os = _agent_os(tmp_path, [interface])
    with TestClient(agent_os.get_app()) as client:
        result = deliver(client, payload(), "d-1")
    assert [entry["action"] for entry in result["tasks"]] == ["proposed"]
    assert interface.repositories is None and interface.events == set(reader.SUBSCRIBE_EVENTS)


def test_a_subscribed_source_needs_a_github_interface_and_the_interface_needs_company(tmp_path):
    with pytest.raises(ValueError, match="add GitHub\\(\\) to interfaces"):
        _agent_os(tmp_path, []).get_app()
    with pytest.raises(ValueError, match="GitHub has no handler"):
        _agent_os(tmp_path, [GitHub(webhook_secret=SECRET)], company=False).get_app()
    with pytest.raises(ValueError, match="owner/name"):
        GitHub(lambda event: None, webhook_secret=SECRET)


# ----------------------------------------------------------------- a Routine's policy names the Source
def policy_routine(system, source):
    """A stored Routine of the Goal whose auto-accept policy names the Source."""
    import time

    from agno.company.declarations import AutoAccept

    now = int(time.time())
    row = {
        "id": "routine-1",
        "name": "intake",
        "description": None,
        "method": "POST",
        "endpoint": "/agents/miniagent/runs",
        "payload": {
            "metadata": {
                "goal_id": system.goal["id"],
                "auto_accept": AutoAccept(source_ids=[source["id"]]).model_dump(),
            }
        },
        "cron_expr": "0 9 * * *",
        "timezone": "UTC",
        "timeout_seconds": 3600,
        "max_retries": 0,
        "retry_delay_seconds": 60,
        "enabled": True,
        "next_run_at": now + 3600,
        "locked_by": None,
        "locked_at": None,
        "managed_by": "company",
        "created_at": now,
        "updated_at": None,
    }
    created = system.db.create_schedule(row)
    return asyncio.run(created) if system.asynchronous else created


def test_a_source_a_policy_names_proposes_under_that_routine(system):
    from agno.company.manager import _routine_project_id

    source = system.subscribe()
    routine = policy_routine(system, source)
    opened = deliver(system.client, payload(), "d-1")
    assert opened["tasks"][0]["action"] == "proposed"
    (task,) = system.tasks()
    # The Task is still a subscription's, and the Routine's policy is what may accept it.
    assert (task["origin"], task["routine_id"], task["status"]) == ("subscription", routine["id"], "backlog")
    # A policy accepts nothing in the Default Project, so the Task is in a Project the Routine owns.
    project = system.call("get_project", task["project_id"])
    assert project["id"] == _routine_project_id(system.goal["id"], routine["id"], f"Issues on {REPOSITORY}")
    assert (project["name"], project["status"], project["goal_id"]) == (
        f"Issues on {REPOSITORY}",
        "proposed",
        system.goal["id"],
    )
    # A second issue joins the same Project.
    deliver(system.client, payload(number=8), "d-2")
    assert {row["project_id"] for row in system.tasks()} == {project["id"]}


def test_a_policy_that_names_another_source_leaves_the_task_for_a_person(system):
    from agno.db.schemas.projects import is_default_project

    source = system.subscribe()
    policy_routine(system, {"id": "another-source"})
    deliver(system.client, payload(), "d-1")
    (task,) = system.tasks()
    assert (task["origin"], task["routine_id"]) == ("subscription", None)
    assert is_default_project(task["project_id"]) and source["id"] != "another-source"
