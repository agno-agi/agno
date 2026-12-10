"""
Run Teams Messages as Their Senders
===================================

Each Teams message runs as its sender's own AgentOS user, so the user directory
and authorization decide who may run the agent.

- A member of your tenant runs as "<tenant-id>:<object-id>". The user is created in
  the directory on their first message.
- A sender who holds no role runs with `default_role` ("member" here). Roles and
  the disabled switch are read on every message.
- `users=` maps a Teams account to a principal you choose, which runs with the
  roles that principal holds.
- Guests and users of other tenants start disabled, for an admin to enable.
- In group chats and channels the bot answers only @mentions. A refused sender
  gets a private reason that only they can see.

Prerequisites: OPENAI_API_KEY and the MICROSOFT_APP_* credentials in README.md
Run: python cookbook/05_agent_os/33_msteams/authorize_senders.py
Try: Message the bot in a personal chat, then @mention it in a channel. Replace
the sample users= key with your own "<tenant-id>:<object-id>" to run as the operator.
"""

import os

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.authz import READ, RUN, Authorization, Role, UserDirectory
from agno.os.interfaces.msteams import MSTeams

# JWT Secret for the AgentOS REST API (use an environment variable in production)
JWT_SECRET = os.getenv("JWT_VERIFICATION_KEY", "your-secret-key-at-least-256-bits-long")

os.makedirs("tmp", exist_ok=True)
db = SqliteDb(id="teams-senders-db", db_file="tmp/teams_senders.db")

# ---------------------------------------------------------------------------
# Create the Teams AgentOS
# ---------------------------------------------------------------------------

assistant = Agent(
    id="teams-assistant",
    name="Teams Assistant",
    model=OpenAIResponses(id="gpt-5.5"),
    db=db,
    instructions=[
        "You are chatting with a colleague on Microsoft Teams. Keep replies short."
    ],
)

member = Role("member", scopes=READ + RUN)
authorization = Authorization(
    roles=[member], verification_keys=[JWT_SECRET], algorithm="HS256"
)
# A mapped principal runs with the roles it holds, so it gets one here
authorization.assign("operator@example.com", "member")

agent_os = AgentOS(
    id="teams-senders-os",
    description="AgentOS whose Teams senders are users in its user directory.",
    db=db,
    agents=[assistant],
    authorization=authorization,
    user_directory=UserDirectory(),
    interfaces=[
        MSTeams(
            agent=assistant,
            # The role of a sender who holds none
            default_role="member",
            # "<tenant-id>:<object-id>" of a Teams account -> AgentOS principal
            users={"<tenant-id>:<object-id>": "operator@example.com"},
        )
    ],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run the Teams Server
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
