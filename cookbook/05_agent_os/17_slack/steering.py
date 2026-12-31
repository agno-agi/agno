"""
Steer a Running Agent from Slack
================================

Mount an Agent with a slow research tool on the Slack interface. A message the same
person sends in the thread while the reply is still being worked on stops the tool
call or the answer in progress and is taken in at once, as a message the agent's next
step sees, instead of starting a second reply. A tool declared with
interruptible=False finishes first. The model calls the tool for one city at a
time (parallel_tool_calls=False), so a message sent during the first call stops
it before the other cities are researched.

Steering is on by default; pass Slack(..., steer=False) to turn it off, or
Slack(..., steer_interrupt=False) to take the message in after the current tool call instead.

Prerequisites: SLACK_TOKEN, SLACK_SIGNING_SECRET, OPENAI_API_KEY
Run: .venvs/demo/bin/python cookbook/05_agent_os/17_slack/steering.py
Try in Slack: Mention the bot with "research Paris, Tokyo and Lima", then while it is
working mention it again in the thread with "forget those, research only Lima". In a
direct message, reply in the thread; no mention is needed.
Slack scopes: app_mentions:read, assistant:write, chat:write, im:history
"""

import asyncio

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.interfaces.slack import Slack


async def research_city(city: str) -> str:
    """Research facts about a city.

    Args:
        city: The city to research.
    """
    await asyncio.sleep(8)
    return f"{city}: population, landmarks and history gathered."


# ---------------------------------------------------------------------------
# Create Slack AgentOS
# ---------------------------------------------------------------------------

db = SqliteDb(
    id="slack-steering-db",
    db_file="tmp/slack_steering.db",
)

researcher = Agent(
    id="slack-researcher",
    name="Slack Researcher",
    model=OpenAIResponses(id="gpt-5.6-luna", parallel_tool_calls=False),
    db=db,
    tools=[research_city],
    instructions=[
        "Research each city the user names with the tool, one call per city, then summarize.",
        "Keep answers concise and easy to scan.",
    ],
    markdown=True,
)

agent_os = AgentOS(
    id="slack-steering-os",
    description="AgentOS serving a Slack agent that can be steered mid-run.",
    agents=[researcher],
    interfaces=[
        Slack(
            agent=researcher,
        )
    ],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run Slack AgentOS
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
