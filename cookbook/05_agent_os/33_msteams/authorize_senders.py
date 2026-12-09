"""
Run Teams Messages as Their Senders
===================================

Each Teams sender runs as their own AgentOS user, so their roles decide what they can run.
Prerequisites: OPENAI_API_KEY, JWT_VERIFICATION_KEY and the MICROSOFT_APP_* credentials in README.md
Run: python cookbook/05_agent_os/33_msteams/authorize_senders.py
Try: Replace the sample users= mapping with your own "<tenant-id>:<object-id>" and message the bot.
"""

import os
from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.authz import Authorization, Role
from agno.os.interfaces.msteams import MSTeams

# ---------------------------------------------------------------------------
# Create the Teams AgentOS
# ---------------------------------------------------------------------------

Path("tmp").mkdir(exist_ok=True)
db = SqliteDb(db_file="tmp/teams_senders.db")
assistant = Agent(id="teams-assistant", model=OpenAIResponses(id="gpt-5.5"), db=db)
authorization = Authorization(
    roles=[Role("member", scopes=["agents:teams-assistant:run"])],
    verification_keys=[os.environ["JWT_VERIFICATION_KEY"]],
    algorithm="HS256",
)
# A mapped principal uses only its own permissions; assign the role explicitly.
authorization.assign("operator@example.com", "member")
agent_os = AgentOS(
    id="teams-senders",
    db=db,
    agents=[assistant],
    authorization=authorization,
    user_directory=True,
    interfaces=[
        MSTeams(
            agent=assistant,
            default_role="member",
            users={"<tenant-id>:<object-id>": "operator@example.com"},
        )
    ],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run the Teams Server
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app, port=7777)
