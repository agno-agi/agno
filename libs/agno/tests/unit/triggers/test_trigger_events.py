"""Each event a trigger is asked about is recorded, read through the API, and can be replayed."""

import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.os import AgentOS
from agno.os.interfaces.github import GitHub
from agno.triggers import Schedule, Trigger
from agno.triggers.runtime import TriggerRuntime

from .conftest import REPOSITORY, SECRET, comment_payload, deliver, issue_payload, outcomes, wait_for_runs


def build(db, model, extra=None):
    agent = Agent(id="triager", name="Triager", model=model, db=db, add_history_to_context=True, telemetry=False)
    github = GitHub(repositories=REPOSITORY, webhook_secret=SECRET)
    trigger = Trigger(
        name="triage-issues",
        on=github.on("issues.opened", continue_on="issue_comment.created"),
        agent=agent,
        input="Triage this issue.",
    )
    triggers = [trigger] + (extra(github, agent) if extra else [])
    # No id or name: the AgentOS gets a new id at each start, and nothing recorded may depend on it.
    return AgentOS(agents=[agent], db=db, interfaces=[github], triggers=triggers, telemetry=False)


@pytest.fixture(params=["sqlite", "async_sqlite"])
def db(request, tmp_path):
    if request.param == "sqlite":
        return SqliteDb(db_file=str(tmp_path / "triggers.db"))
    return AsyncSqliteDb(db_file=str(tmp_path / "triggers_async.db"))


@pytest.fixture
def client(db, model):
    with TestClient(build(db, model).get_app()) as test_client:
        yield test_client


def events(client, **params):
    response = client.get("/triggers/events", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_a_started_run_and_an_ignored_event_are_both_recorded(client, model):
    started = outcomes(deliver(client, issue_payload(), delivery="d-1"))[0]
    deliver(client, issue_payload(number=8, association="NONE", sender="mallory"), delivery="d-2")
    wait_for_runs(model, 1)

    listed = events(client)

    assert listed["meta"]["total_count"] == 2
    by_status = {row["status"]: row for row in listed["data"]}
    ignored, first = by_status["ignored"], by_status["started"]
    assert first["id"] == started["event_id"] and first["status"] == "started"
    assert first["run_id"] == started["run_id"] and first["event_key"] == f"{REPOSITORY}#7"
    assert first["target_id"] == "triager" and first["kind"] == "issues.opened"
    assert ignored["status"] == "ignored" and "mallory is not shown as a member" in ignored["reason"]
    # What the sender wrote is kept for a run, and not for an event that started nothing.
    assert client.get(f"/triggers/events/{first['id']}").json()["event"]["issue"]["title"] == "Export fails"
    assert client.get(f"/triggers/events/{ignored['id']}").json()["event"] is None
    assert events(client, status="ignored")["meta"]["total_count"] == 1
    assert events(client, status=["started", "ignored"])["meta"]["total_count"] == 2
    assert events(client, status=["failed", "continued"])["meta"]["total_count"] == 0
    assert events(client, event_key=f"{REPOSITORY}#7")["data"][0]["id"] == first["id"]


def test_a_redelivery_after_a_restart_starts_no_second_run(db, model):
    with TestClient(build(db, model).get_app()) as first_process:
        first = outcomes(deliver(first_process, issue_payload(), delivery="d-1"))[0]
        wait_for_runs(model, 1)

    # A new process on the same database: nothing is remembered in memory.
    with TestClient(build(db, model).get_app()) as second_process:
        response = deliver(second_process, issue_payload(), delivery="d-1")

        (again,) = outcomes(response)
        assert again["duplicate"] is True and again["run_id"] == first["run_id"]
        assert events(second_process)["meta"]["total_count"] == 1
    assert len(model.inputs) == 1


def test_a_redelivery_after_a_restart_runs_only_the_trigger_that_failed(db, model, monkeypatch):
    broken = {"now": True}

    start_run = TriggerRuntime._astart_run

    async def refuse_second(self, trigger, *args):
        if broken["now"] and trigger.name == "second":
            raise RuntimeError("the run was refused")
        return await start_run(self, trigger, *args)

    monkeypatch.setattr(TriggerRuntime, "_astart_run", refuse_second)

    def extra(github, agent):
        return [Trigger(name="second", on=github.on("issues.opened"), agent=agent, input="Second.")]

    with TestClient(build(db, model, extra).get_app(), raise_server_exceptions=False) as first_process:
        assert deliver(first_process, issue_payload(), delivery="d-1").status_code == 500
        (failed,) = events(first_process, status="failed")["data"]
        assert failed["trigger_name"] == "second" and failed["reason"] == "the run was refused"
        wait_for_runs(model, 1)

    broken["now"] = False
    with TestClient(build(db, model, extra).get_app()) as second_process:
        first, second = outcomes(deliver(second_process, issue_payload(), delivery="d-1"))
        assert first["duplicate"] is True and "duplicate" not in second
        assert second["status"] == "started" and second["event_id"] == failed["id"]
        wait_for_runs(model, 2)
    assert len(model.inputs) == 2


def test_a_replay_runs_the_event_again_as_a_new_event(client, model):
    first = outcomes(deliver(client, issue_payload(), delivery="d-1"))[0]
    wait_for_runs(model, 1)

    response = client.post(f"/triggers/events/{first['event_id']}/replay")

    assert response.status_code == 202, response.text
    replayed = response.json()
    assert replayed["status"] == "started" and replayed["run_id"] != first["run_id"]
    # The same issue, so the same conversation.
    assert replayed["session_id"] == first["session_id"]
    wait_for_runs(model, 2)
    stored = client.get(f"/triggers/events/{replayed['event_id']}").json()
    assert stored["replay_of"] == first["event_id"] and stored["delivery_id"].startswith("d-1#replay-")


def test_an_ignored_or_unknown_event_cannot_be_replayed(client, model):
    ignored = outcomes(deliver(client, comment_payload(number=99), event="issue_comment"))[0]

    assert client.post(f"/triggers/events/{ignored['event_id']}/replay").status_code == 409
    assert client.post("/triggers/events/tev_missing/replay").status_code == 404
    assert client.get("/triggers/events/tev_missing").status_code == 404
    assert client.get("/triggers/events", params={"status": "nope"}).status_code == 422
    assert model.inputs == []


def test_the_declared_triggers_are_listed(client):
    (listed,) = client.get("/triggers").json()

    assert listed["name"] == "triage-issues" and listed["source_id"] == listed["source_type"] == "github"
    assert listed["events"] == ["issues.opened"] and listed["continue_on"] == ["issue_comment.created"]
    assert listed["target_type"] == "agent" and listed["target_id"] == "triager"
    assert listed["filters"] == {"allow": "members"}
    assert "new event in this conversation" in listed["continue_input"]


def test_a_schedule_trigger_is_listed_with_its_stored_schedule(db, model):
    def extra(github, agent):
        return [Trigger(name="daily-digest", on=Schedule("0 9 * * *"), agent=agent, input="Write the digest.")]

    with TestClient(build(db, model, extra).get_app()) as client:
        listed = client.get("/triggers").json()[1]

        assert listed["source_type"] == "schedule" and listed["source_id"] is None and listed["cron"] == "0 9 * * *"
        assert client.get(f"/schedules/{listed['schedule_id']}").json()["name"] == "daily-digest"


def test_events_stay_readable_after_the_last_trigger_is_removed(db, model):
    with TestClient(build(db, model).get_app()) as first_process:
        recorded = outcomes(deliver(first_process, issue_payload(), delivery="d-1"))[0]
        wait_for_runs(model, 1)

    agent = Agent(id="triager", model=model, db=db, telemetry=False)
    with TestClient(AgentOS(agents=[agent], db=db, telemetry=False).get_app()) as client:
        assert client.get("/triggers").json() == []
        assert events(client)["data"][0]["id"] == recorded["event_id"]
        assert client.post(f"/triggers/events/{recorded['event_id']}/replay").status_code == 409


def test_without_a_database_the_routes_say_what_is_missing(model):
    agent = Agent(id="triager", model=model, telemetry=False)
    with TestClient(AgentOS(agents=[agent], telemetry=False).get_app()) as client:
        response = client.get("/triggers")

        assert response.status_code == 503 and "pass a `db` to AgentOS" in response.json()["detail"]
