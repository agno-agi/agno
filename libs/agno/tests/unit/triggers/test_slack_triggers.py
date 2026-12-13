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
from agno.os.interfaces.slack.triggers import channel_refusal, parse_message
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


@pytest.fixture
def client(tmp_path, model):
    db = SqliteDb(db_file=str(tmp_path / "triggers.db"))
    agent = Agent(id="triager", name="Triager", model=model, db=db, add_history_to_context=True, telemetry=False)
    slack = Slack(token="xoxb-test", signing_secret=SIGNING_SECRET)
    trigger = Trigger(
        name="bug-reports",
        on=slack.on("message", channels=["C_BUGS"]),
        agent=agent,
        input="A bug was reported. Triage it.",
        continue_on="message.reply",
    )
    agent_os = AgentOS(id="test-os", agents=[agent], db=db, interfaces=[slack], triggers=[trigger], telemetry=False)
    # The bot's own ids come from one auth.test call; no request leaves the test.
    web = AsyncMock()
    web.auth_test = AsyncMock(return_value={"bot_id": "B_SELF", "user_id": "U_SELF"})
    with patch("agno.os.interfaces.slack.context.AsyncWebClient", return_value=web):
        with TestClient(agent_os.get_app()) as test_client:
            yield test_client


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


def test_slack_retrying_an_event_starts_no_second_run(client, model):
    send(client, message())
    send(client, message())

    wait_for_runs(model, 1)
    time.sleep(0.2)
    assert len(model.inputs) == 1


def test_a_channel_filter_matches_an_id_or_a_name():
    event = parse_message(message())
    named = type(event)(**{**event.__dict__, "channel_name": "bugs"})

    assert event.kind == "message" and event.key == "T1:C_BUGS:100.1"
    assert channel_refusal(event, ["C_BUGS"]) is None
    assert channel_refusal(named, ["#bugs"]) is None
    assert "is not one of" in channel_refusal(named, ["#support"])


def test_slack_needs_an_entity_or_a_trigger():
    slack = Slack(token="xoxb-test", signing_secret=SIGNING_SECRET)

    with pytest.raises(ValueError, match="or a trigger that listens to it"):
        slack.get_router()
    with pytest.raises(ValueError, match="event kinds from"):
        slack.on("reaction_added")
