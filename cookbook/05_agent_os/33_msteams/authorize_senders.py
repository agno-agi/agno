"""Apply each Teams sender's current AgentOS role and disabled status.

Members use their user principal name. Guests and other tenants keep their
tenant and object IDs and start disabled until an admin enables them.
"""

import os
from functools import cache

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.os.authz import READ, RUN, Authorization, Role, UserDirectory
from fastapi import FastAPI
from starlette.types import Receive, Scope, Send


def build_agent_os() -> AgentOS:
    from agno.os.interfaces.msteams import MSTeams

    key = os.getenv("JWT_VERIFICATION_KEY", "").strip()
    algorithm = "RS256" if "BEGIN PUBLIC KEY" in key else "HS256"
    if algorithm == "HS256" and (len(key.encode()) < 32 or "-----BEGIN" in key):
        raise ValueError(
            "Set JWT_VERIFICATION_KEY to a public key or a secret of at least 32 bytes."
        )
    if os.getenv("MICROSOFT_APP_SKIP_JWT_VALIDATION", "").lower() == "true":
        raise ValueError(
            "Enable Bot Framework JWT validation for sender authorization."
        )

    db = SqliteDb(id="teams-senders-db", db_file="tmp/teams_senders.db")

    assistant = Agent(
        id="teams-assistant",
        name="Teams Assistant",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="Keep replies to your colleague on Microsoft Teams short.",
    )

    member = Role("member", scopes=[*READ, *RUN])
    authorization = Authorization(
        roles=[member], verification_keys=[key], algorithm=algorithm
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
    return agent_os


@cache
def create_app() -> FastAPI:
    return build_agent_os().get_app()


async def app(scope: Scope, receive: Receive, send: Send) -> None:
    """Build the server once, when the ASGI server starts."""
    await create_app()(scope, receive, send)


if __name__ == "__main__":
    agent_os = build_agent_os()
    agent_os.serve(app=agent_os.get_app(), port=7777)
