"""
Serve an Agent on Microsoft Teams
=================================

Mount one Agent on AgentOS's Microsoft Teams interface. The interface verifies
the inbound Bot Framework JWT, keeps one session per personal chat (`/new`
starts a fresh one), and posts the Agent's response back through the Bot Connector API.

Prerequisites: OPENAI_API_KEY and the MICROSOFT_APP_* credentials in README.md
Run: .venvs/demo/bin/python cookbook/05_agent_os/33_msteams/basic.py
Try: Message the bot, paste an image, or upload a PDF in a personal chat and
ask for a summary. Set `supportsFiles: true` in the Teams app manifest for uploads.
Streaming is enabled by default: the reply grows in one message as it is written.
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.interfaces.msteams import MSTeams

# ---------------------------------------------------------------------------
# Create the Teams AgentOS
# ---------------------------------------------------------------------------

db = SqliteDb(
    id="msteams-basic-db",
    db_file="tmp/teams_basic.db",
)

assistant = Agent(
    id="msteams-assistant",
    name="Teams Assistant",
    model=OpenAIResponses(id="gpt-5.5"),
    db=db,
    add_history_to_context=True,
    num_history_runs=3,
    instructions=[
        "You are chatting with the user on Microsoft Teams.",
        "Keep responses conversational and concise; markdown is supported.",
    ],
)

agent_os = AgentOS(
    id="msteams-basic-os",
    description="A minimal AgentOS exposed through the Microsoft Teams interface.",
    agents=[assistant],
    interfaces=[MSTeams(agent=assistant)],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run the Teams Server
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
