"""An agent's own comment starts nothing, however it was posted; a person's comment still does."""

import asyncio
import threading
import time
from datetime import datetime, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.os.interfaces.github import GitHub
from agno.os.interfaces.github.events import parse_event
from agno.triggers import Trigger
from agno.triggers.runtime import UNFINISHED_RUN_SECONDS, _was_going

from .conftest import (
    REPOSITORY,
    SECRET,
    RecordingModel,
    comment_payload,
    deliver,
    issue_payload,
    outcomes,
    wait_for_runs,
)

# The account of the access token: a person whose token the agent posts with.
OWNER = "alice"


class HeldModel(RecordingModel):
    """A model whose calls do not return until they are let go."""

    def __init__(self):
        super().__init__()
        self.release = threading.Event()

    async def ainvoke(self, *args, **kwargs):
        self._record(args, kwargs)
        while not self.release.is_set():
            await asyncio.sleep(0.01)
        return self._resp()


@pytest.fixture(autouse=True)
def account(monkeypatch):
    """Answers GitHub's "whose token is this"; set status or error to make it answer otherwise."""

    class Account:
        status = 200
        error = None
        calls = 0

    async def get(self, url, **kwargs):
        assert url == "https://api.github.com/user"
        Account.calls += 1
        if Account.error:
            raise Account.error
        return httpx.Response(Account.status, json={"login": "Alice"}, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    monkeypatch.delenv("GITHUB_ACCESS_TOKEN", raising=False)
    return Account


def serve(tmp_path, model, names=("triage-issues",), token="owner-token", **options):
    db = SqliteDb(db_file=str(tmp_path / "triggers.db"))
    agent = Agent(id="triager", model=model, db=db, telemetry=False)
    github = GitHub(repositories=REPOSITORY, webhook_secret=SECRET, access_token=token)
    triggers = [
        Trigger(
            name=name,
            on=github.on("issues.opened"),
            agent=agent,
            input="Triage this issue.",
            continue_on="issue_comment.created",
            **options,
        )
        for name in names
    ]
    return TestClient(AgentOS(agents=[agent], db=db, interfaces=[github], triggers=triggers, telemetry=False).get_app())


def comment_by(sender, seconds_from_now=0, **kwargs):
    payload = comment_payload(sender=sender, **kwargs)
    made = datetime.fromtimestamp(time.time() + seconds_from_now, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    payload["comment"].update(created_at=made, updated_at=made)
    return payload


def wait_until_stored(client, count=1):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        runs = client.get("/triggers/events").json()["data"]
        done = [
            client.get(f"/agents/triager/runs/{run['run_id']}", params={"session_id": run["session_id"]}).json()
            for run in runs
            if run["run_id"]
        ]
        if len(done) >= count and all(run.get("status") == "COMPLETED" for run in done):
            return
        time.sleep(0.02)
    raise AssertionError("the runs did not finish")


def test_the_agents_comment_starts_nothing_and_is_not_recorded(tmp_path, model):
    with serve(tmp_path, model) as client:
        deliver(client, issue_payload(), delivery="d-1")
        wait_until_stored(client)

        own = deliver(client, comment_by(OWNER), event="issue_comment", delivery="d-2")

        assert own.status_code == 202
        assert outcomes(own) == [
            {"trigger": "triage-issues", "status": "ignored", "reason": "made by the agent's own run"}
        ]
        assert len(model.inputs) == 1
        assert [event["kind"] for event in client.get("/triggers/events").json()["data"]] == ["issues.opened"]


def test_the_agents_comment_is_recognized_while_its_run_is_still_going(tmp_path):
    model = HeldModel()
    with serve(tmp_path, model) as client:
        deliver(client, issue_payload(), delivery="d-1")
        wait_for_runs(model, 1)
        try:
            own = deliver(client, comment_by(OWNER), event="issue_comment", delivery="d-2")
        finally:
            model.release.set()

        assert outcomes(own)[0]["reason"] == "made by the agent's own run"
        wait_until_stored(client)
        assert len(model.inputs) == 1


def test_the_token_owners_own_reply_continues_once_the_run_is_over(tmp_path, model):
    with serve(tmp_path, model) as client:
        deliver(client, issue_payload(), delivery="d-1")
        wait_until_stored(client)

        reply = deliver(client, comment_by(OWNER, seconds_from_now=60), event="issue_comment", delivery="d-2")

        assert outcomes(reply)[0]["status"] == "continued"
        wait_for_runs(model, 2)


def test_somebody_elses_reply_during_the_run_continues(tmp_path, model, account):
    with serve(tmp_path, model) as client:
        deliver(client, issue_payload(), delivery="d-1")
        wait_until_stored(client)

        for number in (2, 3):
            reply = deliver(client, comment_by("bob"), event="issue_comment", delivery=f"d-{number}")
            assert outcomes(reply)[0]["status"] == "continued"
        wait_for_runs(model, 3)
        # The account is looked up once.
        assert account.calls == 1


def test_two_triggers_on_one_issue_do_not_answer_each_other(tmp_path, model):
    with serve(tmp_path, model, names=("triage", "label")) as client:
        deliver(client, issue_payload(), delivery="d-1")
        wait_until_stored(client, 2)

        own = deliver(client, comment_by(OWNER), event="issue_comment", delivery="d-2")

        assert [outcome["status"] for outcome in outcomes(own)] == ["ignored", "ignored"]
        assert len(model.inputs) == 2


def test_the_flag_turned_off_lets_the_agents_comment_continue(tmp_path, model, account):
    with serve(tmp_path, model, ignore_own_events=False) as client:
        deliver(client, issue_payload(), delivery="d-1")
        wait_until_stored(client)

        own = deliver(client, comment_by(OWNER), event="issue_comment", delivery="d-2")

        assert outcomes(own)[0]["status"] == "continued"
        wait_for_runs(model, 2)
        assert account.calls == 0


def test_a_failed_account_lookup_skips_the_comment_and_is_tried_again(tmp_path, model, account):
    with serve(tmp_path, model) as client:
        deliver(client, issue_payload(), delivery="d-1")
        wait_until_stored(client)

        account.error = httpx.ConnectError("no network")
        during = deliver(client, comment_by("bob"), event="issue_comment", delivery="d-2")
        account.error = None
        after = deliver(client, comment_by("bob"), event="issue_comment", delivery="d-3")

        assert outcomes(during)[0]["status"] == "ignored"
        assert outcomes(after)[0]["status"] == "continued"
        wait_for_runs(model, 2)


@pytest.mark.parametrize("token, status", [(None, 200), ("app-token", 403), ("expired", 401)])
def test_without_an_account_to_compare_with_a_reply_continues(tmp_path, model, account, token, status):
    account.status = status
    with serve(tmp_path, model, token=token) as client:
        deliver(client, issue_payload(), delivery="d-1")
        wait_until_stored(client)

        reply = deliver(client, comment_by("bob"), event="issue_comment", delivery="d-2")

        assert outcomes(reply)[0]["status"] == "continued"
        wait_for_runs(model, 2)


@pytest.mark.parametrize(
    "run, when, going",
    [
        ({"created_at": 1000, "updated_at": 1010, "status": "COMPLETED"}, 1008, True),
        ({"created_at": 1000, "updated_at": 1010, "status": "COMPLETED"}, 1013, False),
        ({"created_at": 1000, "updated_at": 1010, "status": "COMPLETED"}, 1012, True),
        # Two quick replies: the second was written just before the first one's run began.
        ({"created_at": 1000, "updated_at": 1010, "status": "COMPLETED"}, 999, False),
        ({"created_at": 1000, "updated_at": 1001, "status": "RUNNING"}, 1300, True),
        # Left unfinished by a crash: it stops nothing for good.
        ({"created_at": 1000, "updated_at": 1001, "status": "RUNNING"}, 1010 + UNFINISHED_RUN_SECONDS, False),
        # An adapter that keeps no update time.
        ({"created_at": 1000, "status": "COMPLETED", "metrics": {"duration": 8.5}}, 1008, True),
        ({"created_at": 1000, "status": "COMPLETED"}, 1030, False),
        ({"status": "COMPLETED"}, 1000, False),
    ],
)
def test_when_a_run_was_going(run, when, going):
    assert _was_going(run, when) is going


def test_the_time_of_an_event_is_read_from_what_was_written():
    github = GitHub(repositories=REPOSITORY, webhook_secret=SECRET)
    stamp = "2026-12-16T21:59:26Z"
    expected = datetime(2026, 12, 16, 21, 59, 26, tzinfo=timezone.utc).timestamp()

    comment = comment_payload()
    comment["issue"]["updated_at"] = "2020-01-01T00:00:00Z"
    comment["comment"]["created_at"] = stamp
    labeled = issue_payload(action="labeled")
    labeled["issue"]["updated_at"] = stamp

    assert github.made_at(parse_event("issue_comment", "d", comment)) == expected
    assert github.made_at(parse_event("issues", "d", labeled)) == expected
    assert github.made_at(parse_event("issues", "d", issue_payload())) is None
