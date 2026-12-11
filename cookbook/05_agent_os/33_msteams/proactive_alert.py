"""
Send a Proactive Alert on Microsoft Teams
=========================================

Push a message into a Teams personal chat without an inbound trigger, using the
conversation reference saved by the user's earlier message. Call
`teams.asend_alert(user_id, text)` from a coroutine, or `teams.send_alert(...)`
from a script. This example serves the bot and schedules one alert after 30s.

Prerequisites: OPENAI_API_KEY, ALERT_USER_ID, and the MICROSOFT_APP_* credentials in README.md
Run: .venvs/demo/bin/python cookbook/05_agent_os/33_msteams/proactive_alert.py
Try in Teams: Send the bot "hello" in a personal chat, then wait for the Demo alert
"""

import asyncio
from contextlib import asynccontextmanager, suppress
from os import getenv
from typing import AsyncIterator

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.interfaces.msteams import MSTeams, MSTeamsAlertError
from fastapi import FastAPI

# ---------------------------------------------------------------------------
# Create the Alerts Teams AgentOS
# ---------------------------------------------------------------------------

db = SqliteDb(
    id="msteams-alerts-db",
    db_file="tmp/msteams_alerts.db",
)

assistant = Agent(
    id="msteams-alerts-assistant",
    name="Teams Alerts Assistant",
    model=OpenAIResponses(id="gpt-5.5"),
    db=db,
    instructions=[
        "You are a background monitor that also chats with users.",
        "Keep replies short.",
    ],
    add_history_to_context=True,
    num_history_runs=3,
)

teams = MSTeams(agent=assistant)


async def _send_demo_alert() -> None:
    # The run's user_id: "<tenant-id>:<object-id>" with credentials (see README.md)
    target_user_id = getenv("ALERT_USER_ID")
    if not target_user_id:
        print(
            "ALERT_USER_ID not set, skipping the proactive alert. Message the bot, "
            "find user_id as described in README.md, then export ALERT_USER_ID and restart."
        )
        return

    print("Scheduling a proactive alert in 30s.")
    await asyncio.sleep(30)
    while True:
        try:
            sent = await teams.asend_alert(
                user_id=target_user_id,
                text="**Demo alert** from the Teams cookbook: this arrived without you asking.",
            )
        except MSTeamsAlertError as error:
            # Stop either way: an alert that may have arrived must not be sent twice
            if error.maybe_delivered:
                print("Proactive alert may have been delivered; not sending it again.")
            else:
                print("Proactive alert delivery failed; stopping.")
            return
        if sent:
            print("Proactive alert delivered.")
            return
        print("No conversation reference yet; retrying in 15s.")
        await asyncio.sleep(15)


@asynccontextmanager
async def lifespan(app: FastAPI, agent_os: AgentOS) -> AsyncIterator[None]:
    task = asyncio.create_task(_send_demo_alert())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


agent_os = AgentOS(
    id="msteams-alerts-os",
    description="AgentOS sending scheduled proactive alerts through Microsoft Teams.",
    agents=[assistant],
    interfaces=[teams],
    lifespan=lifespan,
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run the Alerts Teams Server
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
