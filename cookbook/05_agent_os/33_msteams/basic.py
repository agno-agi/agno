"""
Serve an Agent on Microsoft Teams
=================================

Mount one Agent on AgentOS's Microsoft Teams interface. The interface verifies
the inbound Bot Framework token, keeps one session per personal chat, group
chat, or channel thread (`/new` starts a fresh one in a personal chat), and
posts the Agent's response back to the chat.

Prerequisites: OPENAI_API_KEY and the MICROSOFT_APP_* credentials in README.md
Run: .venvs/demo/bin/python cookbook/05_agent_os/33_msteams/basic.py
Try in Teams: Paste an image or upload a PDF in a personal chat and ask "Summarize this."
Teams manifest: set `supportsFiles: true` for file uploads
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
    db_file="tmp/msteams_basic.db",
)

assistant = Agent(
    id="msteams-assistant",
    name="Teams Assistant",
    model=OpenAIResponses(id="gpt-5.5"),
    db=db,
    instructions=[
        "You are chatting with the user on Microsoft Teams.",
        "Keep responses conversational and concise; markdown is supported.",
    ],
    add_history_to_context=True,
    num_history_runs=3,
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
