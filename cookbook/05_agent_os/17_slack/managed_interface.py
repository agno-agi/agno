"""
Connect Slack from AgentOS
==========================

Serve two agents without any Slack code. The Slack interface is created while
AgentOS runs: AgentOS creates the Slack app from one pasted token, stores its
secrets encrypted in the database and answers in Slack without a restart. The
README has the requests, under "Connect Slack from AgentOS".

Prerequisites: OPENAI_API_KEY, OS_SECURITY_KEY, AGNO_ENCRYPTION_KEY and
AGENTOS_URL, the public https:// URL of this server
Run: .venvs/demo/bin/python cookbook/05_agent_os/17_slack/managed_interface.py
Try in Slack: Mention the bot, switch the interface to the other agent, then mention it again
Slack scopes: AgentOS asks for the ones in the shipped manifest
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS

# ---------------------------------------------------------------------------
# Create AgentOS
# ---------------------------------------------------------------------------

# Interfaces are stored here; PostgresDb works as well
db = SqliteDb(
    id="slack-managed-db",
    db_file="tmp/slack_managed.db",
)

support = Agent(
    id="support",
    name="Support",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    instructions="You answer support questions. Keep answers short and easy to scan.",
    add_history_to_context=True,
    markdown=True,
)

release_notes = Agent(
    id="release-notes",
    name="Release Notes",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    instructions="You turn a list of changes into release notes. Write one line per change.",
    add_history_to_context=True,
    markdown=True,
)

agent_os = AgentOS(
    id="slack-managed-os",
    description="AgentOS whose Slack interface is created through its API.",
    agents=[support, release_notes],
    db=db,
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run AgentOS
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
