"""
Send a Proactive Alert to a Teams User
======================================

Push a message into Teams without an inbound trigger, using the conversation
reference stored on the user's session by a prior personal-chat message. Call
`teams.asend_alert(user_id, text)` from a coroutine, or `teams.send_alert(...)`
from a script. This example serves the bot and schedules one alert after 30s:

  1. Start this file
  2. Message the bot personally in Teams; its conversation reference is saved
  3. Wait for the scheduled alert to arrive as a proactive message

Prerequisites: ALERT_USER_ID (see README.md), plus the credentials basic.py needs
Run: .venvs/demo/bin/python cookbook/05_agent_os/33_msteams/proactive_alert.py
"""

import asyncio
import os
from contextlib import asynccontextmanager, suppress
from typing import AsyncIterator

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.interfaces.msteams import MSTeams, MSTeamsAlertError
from fastapi import FastAPI

# ---------------------------------------------------------------------------
# Create the Teams AgentOS
# ---------------------------------------------------------------------------

db = SqliteDb(
    id="msteams-alerts-db",
    db_file="tmp/teams_alerts.db",
)

assistant = Agent(
    id="msteams-alerts-agent",
    name="Alerts Assistant",
    model=OpenAIResponses(id="gpt-5.5"),
    db=db,
    add_history_to_context=True,
    instructions=[
        "You are a background monitor that also chats with users.",
        "Keep replies short.",
    ],
)

teams = MSTeams(agent=assistant)


async def _send_demo_alert() -> None:
    # The run's user_id: "<tenant-id>:<object-id>" with credentials (see README.md)
    target_user_id = os.getenv("ALERT_USER_ID")
    if not target_user_id:
        print(
            "ALERT_USER_ID not set, skipping the proactive alert. "
            "Message the bot personally, find user_id as described in README.md, then export ALERT_USER_ID and restart."
        )
        return

    print("Scheduling a proactive alert in 30s")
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
            print("Proactive alert delivered")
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
    description="AgentOS that also emits scheduled proactive alerts to Teams.",
    agents=[assistant],
    interfaces=[teams],
    lifespan=lifespan,
)
app = agent_os.get_app()


# ---------------------------------------------------------------------------
# Run the Teams Server
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
