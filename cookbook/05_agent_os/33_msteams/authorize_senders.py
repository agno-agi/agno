"""
Run Teams Messages as Their Senders
===================================

Each Teams message runs as its sender's own AgentOS user, so the user directory
and authorization decide who may run the agent.

- A member of your tenant runs as their user principal name (UPN), so they are the
  same user as a web sign-in with that UPN. The user is created in the directory
  on their first message, with the directory's default role ("member" here).
- Without `resolve_user_identity=True` a member runs as "<tenant-id>:<object-id>".
  Choose before the first message: a sender whose id changes becomes a new user.
- Roles and the disabled switch are read on every message.
- Guests and users of other tenants run as "<tenant-id>:<object-id>" and start
  disabled, for an admin to enable.
- A refused sender is told why: in the chat, or in a group chat or channel in a
  message only they see.

Prerequisites: OPENAI_API_KEY and the MICROSOFT_APP_* credentials in README.md.
To manage users and roles from os.agno.com, set JWT_VERIFICATION_KEY to the
public key shown there.
Run: python cookbook/05_agent_os/33_msteams/authorize_senders.py
Try: Message the bot in a personal chat, or @mention it in a channel, then
disable your user and message it again. Removing your role is not enough here:
a user with no role runs under the default role, "member".
"""

import os

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.authz import READ, RUN, Authorization, Role, UserDirectory
from agno.os.interfaces.msteams import MSTeams

# Key that verifies tokens for the AgentOS REST API (use an environment variable in production)
JWT_KEY = os.getenv("JWT_VERIFICATION_KEY", "your-secret-key-at-least-256-bits-long")
# os.agno.com signs its tokens with a key pair (RS256); a local shared secret uses HS256
JWT_ALGORITHM = "RS256" if "BEGIN PUBLIC KEY" in JWT_KEY else "HS256"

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
    roles=[member], verification_keys=[JWT_KEY], algorithm=JWT_ALGORITHM
)

agent_os = AgentOS(
    id="teams-senders-os",
    description="AgentOS whose Teams senders are users in its user directory.",
    db=db,
    agents=[assistant],
    authorization=authorization,
    # The role a sender gets when their user is created on their first message
    user_directory=UserDirectory(default_role=member),
    interfaces=[
        MSTeams(
            agent=assistant,
            # On by default; spelled out here for the example
            authorize_senders=True,
            # A member of your tenant runs as their UPN, as on a web sign-in
            resolve_user_identity=True,
        )
    ],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run the Teams Server
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
