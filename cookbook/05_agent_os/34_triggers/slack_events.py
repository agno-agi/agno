"""
Slack Event Triggers
====================

Beside channel messages, three of Slack's own events can start a run:

    slack.on("reaction_added", reactions=["rotating_light"])   # someone flags a message
    slack.on("app_mention")                                     # someone mentions the bot
    slack.on("member_joined_channel")                           # someone joins a channel

1. Someone adds the rotating_light emoji to a message. Escalator is given that message and
   replies in its thread. Any other emoji starts nothing.
2. Someone mentions the bot in a channel. Helper answers in the thread, and a reply there
   continues the same session.
3. Someone joins the channel. Greeter posts a welcome. Each join is its own session.

Slack() has no agent here, so mentions are events. A Slack(agent=...) answers mentions itself.

Check locally, without Slack (sends signed events in process; the agents have no tools):
    export OPENAI_API_KEY=...
    .venv/bin/python cookbook/05_agent_os/34_triggers/slack_events.py --check

Serve for a Slack app (see README.md; subscribe the app to reaction_added, app_mention and
member_joined_channel, and add the reactions:read scope):
    export SLACK_TOKEN=xoxb-...
    export SLACK_SIGNING_SECRET=...
    export OPENAI_API_KEY=...
    .venv/bin/python cookbook/05_agent_os/34_triggers/slack_events.py
    ngrok http 7777      # in another terminal
"""

import hashlib
import hmac
import json
import sys
import time
from os import getenv
from typing import Any, Dict, List

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.interfaces.slack import Slack
from agno.tools.slack import SlackTools
from agno.triggers import Trigger

check = "--check" in sys.argv
SECRET = "local-check-secret" if check else getenv("SLACK_SIGNING_SECRET")
TOKEN = "xoxb-local-check" if check else getenv("SLACK_TOKEN")
if not check and not (SECRET and TOKEN):
    raise SystemExit("Set SLACK_TOKEN and SLACK_SIGNING_SECRET.")

# ---------------------------------------------------------------------------
# Create the agents
# ---------------------------------------------------------------------------
db = SqliteDb(db_file="tmp/triggers.db")
tools: List[Any] = [] if check else [SlackTools(token=TOKEN)]
how_to_answer = (
    "Write your answer."
    if check
    else "Answer exactly once with send_message_thread, using the event's channel and "
    "thread_ts, then say in one line what you sent."
)


def agent(id: str, name: str, role: str, answer: str = how_to_answer) -> Agent:
    return Agent(
        id=id,
        name=name,
        model=OpenAIResponses(id="gpt-5.6-luna"),
        db=db,
        tools=tools,
        add_history_to_context=True,
        instructions=[role, answer],
        markdown=True,
    )


escalator = agent(
    "escalator",
    "Escalator",
    "A message was flagged as urgent. Say in two lines what the problem is and who should look at it.",
)
helper = agent(
    "helper", "Helper", "Answer the question you were mentioned in, briefly."
)
greeter = agent(
    "greeter",
    "Greeter",
    "Someone joined the channel. Welcome them in one line and say what the channel is for.",
    "Write your answer."
    if check
    else "Post exactly once with send_message to the event's channel, then say in one line what you sent.",
)

# ---------------------------------------------------------------------------
# Create the triggers
# ---------------------------------------------------------------------------
slack = Slack(token=TOKEN, signing_secret=SECRET)

triggers = [
    Trigger(
        name="escalate-flagged",
        on=slack.on("reaction_added", reactions=["rotating_light"]),
        agent=escalator,
        input="This message was flagged. Escalate it.",
    ),
    Trigger(
        name="answer-mentions",
        on=slack.on("app_mention"),
        agent=helper,
        input="You were mentioned. Answer.",
        continue_on="message.reply",
    ),
    Trigger(
        name="welcome-members",
        on=slack.on("member_joined_channel"),
        agent=greeter,
        input="Welcome the person who joined.",
    ),
]

# ---------------------------------------------------------------------------
# Create AgentOS
# ---------------------------------------------------------------------------
agent_os = AgentOS(
    id="slack-event-triggers",
    description="Slack reactions, mentions and joins start agents",
    agents=[escalator, helper, greeter],
    db=db,
    interfaces=[slack],
    triggers=triggers,
    telemetry=False,
)
app = agent_os.get_app()


def run_check() -> None:
    from unittest.mock import AsyncMock, patch

    from fastapi.testclient import TestClient

    def body(event_id: str, event: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "type": "event_callback",
            "team_id": "T1",
            "event_id": event_id,
            "event": event,
        }

    flagged = {"type": "message", "channel": "C_BUGS", "ts": "100.1"}
    # The bot's own ids, and the message a reaction was added to, are answered without Slack.
    web = AsyncMock()
    web.auth_test = AsyncMock(return_value={"bot_id": "B_SELF", "user_id": "U_SELF"})
    replies = AsyncMock(
        return_value={
            "messages": [
                {"text": "Payments are failing for every EU card.", "ts": "100.1"}
            ]
        }
    )
    with (
        patch("agno.os.interfaces.slack.context.AsyncWebClient", return_value=web),
        patch(
            "slack_sdk.web.async_client.AsyncWebClient.conversations_replies", replies
        ),
        TestClient(app) as client,
    ):

        def send(payload: Dict[str, Any]) -> None:
            raw = json.dumps(payload).encode()
            timestamp = str(int(time.time()))
            signature = (
                "v0="
                + hmac.new(
                    str(SECRET).encode(),
                    f"v0:{timestamp}:{raw.decode()}".encode(),
                    hashlib.sha256,
                ).hexdigest()
            )
            response = client.post(
                "/slack/events",
                content=raw,
                headers={
                    "Content-Type": "application/json",
                    "X-Slack-Request-Timestamp": timestamp,
                    "X-Slack-Signature": signature,
                },
            )
            assert response.status_code == 200, response.text

        def finished(agent_id: str) -> List[Dict[str, Any]]:
            # Slack is answered before the run starts, so the runs are read from the sessions.
            sessions = client.get(
                "/sessions", params={"type": "agent", "component_id": agent_id}
            ).json()["data"]
            runs: List[Dict[str, Any]] = []
            for session in sessions:
                runs += client.get(
                    f"/sessions/{session['session_id']}/runs", params={"type": "agent"}
                ).json()
            return [run for run in runs if run.get("status") == "COMPLETED"]

        def answer(agent_id: str, before: int) -> str:
            for _ in range(120):
                runs = finished(agent_id)
                if len(runs) > before:
                    return str(runs[-1].get("content"))
                time.sleep(1)
            raise SystemExit(f"{agent_id} did not finish a run in two minutes.")

        before = {
            name: len(finished(name)) for name in ("escalator", "helper", "greeter")
        }

        def reaction(name: str, event_id: str) -> Dict[str, Any]:
            event = {
                "type": "reaction_added",
                "user": "U_ARJUN",
                "reaction": name,
                "item": flagged,
                "item_user": "U_PRIYA",
            }
            return body(event_id, event)

        send(reaction("thumbsup", "Ev1"))
        send(reaction("rotating_light", "Ev2"))
        print(f"\nEscalator:\n{answer('escalator', before['escalator'])}\n")

        mention = {
            "type": "app_mention",
            "channel": "C_BUGS",
            "user": "U_PRIYA",
            "ts": "200.1",
            "text": "<@U_SELF> what does a 502 from the gateway usually mean?",
        }
        send(body("Ev3", mention))
        print(f"Helper:\n{answer('helper', before['helper'])}\n")

        join = {
            "type": "member_joined_channel",
            "user": "U_NEW",
            "channel": "C_BUGS",
            "channel_type": "C",
        }
        send(body("Ev4", join))
        print(f"Greeter:\n{answer('greeter', before['greeter'])}\n")

        time.sleep(2)
        assert len(finished("escalator")) == before["escalator"] + 1
        print(
            "One run each for the flagged message, the mention and the join. "
            "The thumbsup reaction started nothing."
        )


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    if check:
        run_check()
    else:
        print("Request URL for Event Subscriptions: <your public URL>/slack/events")
        agent_os.serve(app="slack_events:app", port=7777, reload=False)
