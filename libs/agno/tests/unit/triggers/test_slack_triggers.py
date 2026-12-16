"""A message in a Slack channel starts a trigger's run, and a reply in its thread continues it."""

import hashlib
import hmac
import json
import time
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.os.interfaces.slack import Slack
from agno.os.interfaces.slack.triggers import parse_event, refusal
from agno.triggers import Trigger

from .conftest import wait_for_runs

SIGNING_SECRET = "slack-signing-secret"


def message(text="Checkout returns 500 on Safari", ts="100.1", channel="C_BUGS", event_id="Ev1", **fields):
    event = {
        "type": "message",
        "channel": channel,
        "channel_type": "channel",
        "user": "U_PRIYA",
        "text": text,
        "ts": ts,
    }
    event.update(fields)
    return {"type": "event_callback", "team_id": "T1", "event_id": event_id, "event": event}


def send(client, body):
    raw = json.dumps(body).encode()
    timestamp = str(int(time.time()))
    signature = (
        "v0=" + hmac.new(SIGNING_SECRET.encode(), f"v0:{timestamp}:{raw.decode()}".encode(), hashlib.sha256).hexdigest()
    )
    return client.post(
        "/slack/events",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-Slack-Request-Timestamp": timestamp,
            "X-Slack-Signature": signature,
        },
    )


def reaction(name="rotating_light", ts="100.1", channel="C_BUGS", event_id="EvR", user="U_ARJUN"):
    event = {
        "type": "reaction_added",
        "user": user,
        "reaction": name,
        "item": {"type": "message", "channel": channel, "ts": ts},
        "item_user": "U_PRIYA",
    }
    return {"type": "event_callback", "team_id": "T1", "event_id": event_id, "event": event}


def joined(user="U_NEW", channel="C_BUGS", event_id="EvJ"):
    event = {"type": "member_joined_channel", "user": user, "channel": channel, "channel_type": "C", "team": "T1"}
    return {"type": "event_callback", "team_id": "T1", "event_id": event_id, "event": event}


def serve(tmp_path, model, triggers):
    """An AgentOS whose Slack serves no agent, with the triggers the function builds from it."""
    db = SqliteDb(db_file=str(tmp_path / "triggers.db"))
    agent = Agent(id="triager", name="Triager", model=model, db=db, add_history_to_context=True, telemetry=False)
    slack = Slack(token="xoxb-test", signing_secret=SIGNING_SECRET)
    agent_os = AgentOS(
        id="test-os", agents=[agent], db=db, interfaces=[slack], triggers=triggers(slack, agent), telemetry=False
    )
    # The bot's own ids come from one auth.test call, and a reaction reads its message: no request leaves the test.
    web = AsyncMock()
    web.auth_test = AsyncMock(return_value={"bot_id": "B_SELF", "user_id": "U_SELF"})
    replies = AsyncMock(return_value={"messages": [{"text": "Checkout returns 500 on Safari", "ts": "100.1"}]})
    with (
        patch("agno.os.interfaces.slack.context.AsyncWebClient", return_value=web),
        patch("slack_sdk.web.async_client.AsyncWebClient.conversations_replies", replies),
    ):
        with TestClient(agent_os.get_app()) as test_client:
            yield test_client


@pytest.fixture
def client(tmp_path, model):
    def triggers(slack, agent):
        return [
            Trigger(
                name="bug-reports",
                on=slack.on("message", channels=["C_BUGS"]),
                agent=agent,
                input="A bug was reported. Triage it.",
                continue_on="message.reply",
            )
        ]

    yield from serve(tmp_path, model, triggers)


@pytest.fixture
def events_client(tmp_path, model):
    def triggers(slack, agent):
        return [
            Trigger(
                name="escalate",
                on=slack.on("reaction_added", reactions=[":rotating_light:"]),
                agent=agent,
                input="This message was flagged. Escalate it.",
            ),
            Trigger(name="ask", on=slack.on("app_mention", "message"), agent=agent, input="Answer this."),
            Trigger(name="welcome", on=slack.on("member_joined_channel"), agent=agent, input="Welcome them."),
        ]

    yield from serve(tmp_path, model, triggers)


def test_a_message_in_the_channel_starts_a_run_with_what_a_reply_needs(client, model):
    assert send(client, message()).status_code == 200

    wait_for_runs(model, 1)
    sent = model.inputs[0]
    assert sent.startswith('A bug was reported. Triage it.\n\n<event source="slack" kind="message">')
    assert "channel: C_BUGS" in sent and "thread_ts: 100.1" in sent
    assert "Checkout returns 500 on Safari" in sent


def test_a_reply_in_the_thread_continues_the_same_session(client, model):
    send(client, message())
    wait_for_runs(model, 1)

    send(client, message(text="Safari 17.4", ts="100.2", thread_ts="100.1", event_id="Ev2"))

    wait_for_runs(model, 2)
    assert "Safari 17.4" in model.inputs[1] and 'kind="message.reply"' in model.inputs[1]
    # The second turn was given the first one: it is the same conversation.
    assert any("Checkout returns 500 on Safari" in seen for seen in model.histories[1][:-1])


def test_messages_the_trigger_does_not_take_start_nothing(client, model):
    send(client, message(channel="C_RANDOM", event_id="Ev1"))
    # A reply in a thread the trigger never started.
    send(client, message(ts="200.2", thread_ts="200.1", event_id="Ev2"))
    # Another app's message, an edit, and a direct message.
    send(client, message(bot_id="B_OTHER", event_id="Ev3"))
    send(client, message(subtype="message_changed", event_id="Ev4"))
    send(client, message(channel="D1", channel_type="im", event_id="Ev5"))
    # One message that is taken, so the ones before it have been through.
    send(client, message(ts="300.1", event_id="Ev6"))

    wait_for_runs(model, 1)
    time.sleep(0.2)
    assert len(model.inputs) == 1 and "thread_ts: 300.1" in model.inputs[0]


def test_the_stored_event_does_not_hold_slacks_verification_token(client, model):
    send(client, {**message(), "token": "slack-verification-token"})
    wait_for_runs(model, 1)

    (recorded,) = client.get("/triggers/events").json()["data"]
    stored = client.get(f"/triggers/events/{recorded['id']}")

    assert stored.json()["event"]["text"] == "Checkout returns 500 on Safari"
    assert "slack-verification-token" not in stored.text


def test_slack_retrying_an_event_starts_no_second_run(client, model):
    send(client, message())
    send(client, message())

    wait_for_runs(model, 1)
    time.sleep(0.2)
    assert len(model.inputs) == 1


def test_a_chosen_reaction_starts_a_run_with_the_message_it_was_added_to(events_client, model):
    send(events_client, reaction(name="thumbsup", event_id="Ev1"))
    send(events_client, reaction(name="rotating_light", event_id="Ev2"))

    wait_for_runs(model, 1)
    time.sleep(0.2)
    assert len(model.inputs) == 1
    sent = model.inputs[0]
    assert sent.startswith('This message was flagged. Escalate it.\n\n<event source="slack" kind="reaction_added">')
    assert "reaction: rotating_light" in sent and "reacted by: U_ARJUN" in sent
    assert "thread_ts: 100.1" in sent and "Checkout returns 500 on Safari" in sent


def test_a_mention_is_one_event_though_slack_sends_it_twice(events_client, model):
    text = "<@U_SELF> what is the status of the export bug?"
    send(events_client, message(text=text, event_id="Ev1"))
    send(
        events_client,
        message(text=text, event_id="Ev2") | {"event": {**message(text=text)["event"], "type": "app_mention"}},
    )

    wait_for_runs(model, 1)
    time.sleep(0.2)
    assert len(model.inputs) == 1 and 'kind="app_mention"' in model.inputs[0]


def test_someone_joining_a_channel_starts_a_run_in_its_own_session(events_client, model):
    send(events_client, joined(user="U_SELF", event_id="Ev1"))
    send(events_client, joined(user="U_NEW", event_id="Ev2"))

    wait_for_runs(model, 1)
    time.sleep(0.2)
    assert len(model.inputs) == 1
    assert "user who joined: U_NEW" in model.inputs[0] and "thread_ts" not in model.inputs[0]


def test_a_channel_filter_matches_an_id_or_a_name():
    event = parse_event(message())
    named = type(event)(**{**event.__dict__, "channel_name": "bugs"})

    assert event.kind == "message" and event.key == "T1:C_BUGS:100.1"
    assert refusal(event, {"channels": ["C_BUGS"]}) is None
    assert refusal(named, {"channels": ["#bugs"]}) is None
    assert "is not one of" in refusal(named, {"channels": ["#support"]})
    assert parse_event(joined()).key is None


def test_slack_needs_an_entity_or_a_trigger():
    slack = Slack(token="xoxb-test", signing_secret=SIGNING_SECRET)

    with pytest.raises(ValueError, match="or a trigger that listens to it"):
        slack.get_router()
    with pytest.raises(ValueError, match="event kinds from"):
        slack.on("file_shared")
    with pytest.raises(ValueError, match='filters the "reaction_added" event'):
        slack.on("message", reactions=["eyes"])


def test_users_takes_only_events_from_those_people():
    slack = Slack(token="xoxb-test", signing_secret=SIGNING_SECRET)
    filters = slack.on("reaction_added", users="U0ALICE").filters

    assert slack.check(parse_event(reaction(user="U0ALICE")), filters) is None
    assert "U0GUEST is not one of" in slack.check(parse_event(reaction(user="U0GUEST")), filters)
    with pytest.raises(ValueError, match="member ids"):
        slack.on("message", users="alice@example.com")
    with pytest.raises(ValueError, match="empty value"):
        slack.on("message", channels="")


def test_an_unknown_continue_on_event_is_refused():
    slack = Slack(token="xoxb-test", signing_secret=SIGNING_SECRET)
    with pytest.raises(ValueError, match="no trigger event"):
        Trigger(name="t", on=slack.on("message"), agent="a", input="Go.", continue_on="mesage.reply")
