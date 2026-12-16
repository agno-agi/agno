"""
Slack Message Triggers
======================

A message posted in a Slack channel starts an agent, with no mention needed, and a reply in
that message's thread continues the same session:

    Trigger(
        name="bug-reports",
        on=slack.on("message", channels=["#bugs"]),
        agent=triager,
        input="A bug was reported...",
        continue_on="message.reply",
    )

1. Someone posts in #bugs. The trigger starts a run whose message is the input followed by the
   Slack message, with its channel and thread_ts, marked as information from outside.
2. Bug Triager replies in the thread with SlackTools.
3. Someone replies in the thread. The trigger runs the agent again in the same session.
4. A reply in a thread the trigger never started, a message in another channel, an edit, a
   direct message and any app's message, including the agent's own reply, start nothing.

Slack() has no agent here: it only hands events to triggers. A Slack(agent=...) that already
chats keeps doing so, and messages that mention the bot stay with it.

Check locally, without Slack (sends signed events in process; the agent has no tools):
    export OPENAI_API_KEY=...
    .venvs/demo/bin/python cookbook/05_agent_os/34_triggers/slack_messages.py --check

Serve for a Slack app (see README.md for the app's settings):
    export SLACK_TOKEN=xoxb-...
    export SLACK_SIGNING_SECRET=...
    export SLACK_CHANNEL="#bugs"
    export OPENAI_API_KEY=...
    .venvs/demo/bin/python cookbook/05_agent_os/34_triggers/slack_messages.py
    ngrok http 7777      # in another terminal
"""

import hashlib
import hmac
import json
import sys
import time
from os import getenv
from typing import Any, Dict

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.interfaces.slack import Slack
from agno.tools.slack import SlackTools
from agno.triggers import Trigger

check = "--check" in sys.argv
CHANNEL = "C_BUGS" if check else getenv("SLACK_CHANNEL", "")
SECRET = "local-check-secret" if check else getenv("SLACK_SIGNING_SECRET")
TOKEN = "xoxb-local-check" if check else getenv("SLACK_TOKEN")
if not check and not (CHANNEL and SECRET and TOKEN):
    raise SystemExit(
        "Set SLACK_TOKEN, SLACK_SIGNING_SECRET and SLACK_CHANNEL (a channel id, or a name such as #bugs)."
    )

# ---------------------------------------------------------------------------
# Create the agent
# ---------------------------------------------------------------------------
db = SqliteDb(db_file="tmp/triggers.db")

triager = Agent(
    id="bug-triager",
    name="Bug Triager",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    tools=[] if check else [SlackTools(token=TOKEN)],
    add_history_to_context=True,
    instructions=[
        "You triage bug reports posted in a Slack channel.",
        "For a new report: say how severe it looks and ask for what is missing to reproduce it.",
        "For a reply in a thread you already answered: use what was said before.",
        "Write the triage as your answer."
        if check
        else "Reply exactly once with send_message_thread, using the event's channel and "
        "thread_ts, then say in one line what you sent.",
    ],
    markdown=True,
)

# ---------------------------------------------------------------------------
# Create the trigger
# ---------------------------------------------------------------------------
slack = Slack(token=TOKEN, signing_secret=SECRET)

bug_reports = Trigger(
    name="bug-reports",
    on=slack.on("message", channels=[CHANNEL]),
    agent=triager,
    input="A bug was reported. Triage it.",
    continue_on="message.reply",
)

# ---------------------------------------------------------------------------
# Create AgentOS
# ---------------------------------------------------------------------------
agent_os = AgentOS(
    id="slack-triggers",
    description="A message in a Slack channel starts Bug Triager",
    agents=[triager],
    db=db,
    interfaces=[slack],
    triggers=[bug_reports],
    telemetry=False,
)
app = agent_os.get_app()


def run_check() -> None:
    from unittest.mock import AsyncMock, patch

    from fastapi.testclient import TestClient

    def message(text: str, ts: str, event_id: str, **fields: Any) -> Dict[str, Any]:
        event = {
            "type": "message",
            "channel": CHANNEL,
            "channel_type": "channel",
            "user": "U_PRIYA",
            "text": text,
            "ts": ts,
            **fields,
        }
        return {
            "type": "event_callback",
            "team_id": "T1",
            "event_id": event_id,
            "event": event,
        }

    # The bot's own ids come from one auth.test call; the check answers it without Slack.
    web = AsyncMock()
    web.auth_test = AsyncMock(return_value={"bot_id": "B_SELF", "user_id": "U_SELF"})
    with (
        patch("agno.os.interfaces.slack.context.AsyncWebClient", return_value=web),
        TestClient(app) as client,
    ):

        def send(body: Dict[str, Any]) -> None:
            raw = json.dumps(body).encode()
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

        def sessions() -> list:
            return client.get(
                "/sessions", params={"type": "agent", "component_id": "bug-triager"}
            ).json()["data"]

        def runs() -> list:
            # Slack is answered before the run starts, so the runs are read from the sessions.
            found = []
            for session in sessions():
                found += client.get(
                    f"/sessions/{session['session_id']}/runs", params={"type": "agent"}
                ).json()
            return found

        def wait_for(count: int) -> list:
            for _ in range(120):
                done = [run for run in runs() if run.get("status") == "COMPLETED"]
                if len(done) >= count:
                    return done
                time.sleep(1)
            raise SystemExit(f"Expected {count} finished runs in two minutes.")

        started, known = len(runs()), len(sessions())
        send(message("Checkout returns a 500 on Safari.", "100.1", "Ev1"))
        first = wait_for(started + 1)
        print(f"\nTriage:\n{first[-1].get('content')}\n")
        # A reply in the thread continues the session the trigger started.
        send(
            message(
                "Safari 17.4 on macOS, every time.", "100.2", "Ev2", thread_ts="100.1"
            )
        )
        second = wait_for(started + 2)
        print(f"Reply:\n{second[-1].get('content')}\n")
        assert len(sessions()) == known + 1, sessions()
        # Another channel, a thread the trigger never started, and an app's message.
        send(message("Lunch?", "200.1", "Ev3", channel="C_RANDOM"))
        send(message("Any update?", "300.2", "Ev4", thread_ts="300.1"))
        send(message("Deployed.", "400.1", "Ev5", bot_id="B_DEPLOY"))
        time.sleep(3)
        assert len(runs()) == started + 2, runs()
        print(
            "Two runs in one session for the report. The other channel, the unknown thread "
            "and the app's message started nothing."
        )


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    if check:
        run_check()
    else:
        print(
            f"Request URL for Event Subscriptions: <your public URL>/slack/events ({CHANNEL})"
        )
        agent_os.serve(app="slack_messages:app", port=7777, reload=False)
