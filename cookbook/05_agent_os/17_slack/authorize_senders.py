"""Run Super Agent on Slack with each sender's confirmed email and current role.

A new member gets a private request to ask their admin for platform access.
Grant the platform role and send the same message to see the change.
"""

import os
from functools import cache

from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, OSManager
from agno.os.authz import PLATFORM, READ, RUN, Authorization, Role, UserDirectory
from fastapi import FastAPI
from starlette.types import Receive, Scope, Send


def build_agent_os() -> AgentOS:
    from agno.os.interfaces.slack import Slack

    secret = os.getenv("JWT_VERIFICATION_KEY", "").strip()
    if len(secret.encode()) < 32 or "-----BEGIN" in secret:
        raise ValueError(
            "Set JWT_VERIFICATION_KEY to an HS256 secret of at least 32 bytes."
        )

    db = SqliteDb(db_file="tmp/slack_senders.db")

    member = Role("member", scopes=[*READ, *RUN])
    platform = Role("platform", scopes=[*READ, *RUN, *PLATFORM])

    agent_os = AgentOS(
        id="slack-senders-os",
        description="AgentOS whose Slack senders are users in its user directory.",
        db=db,
        manager=OSManager(model="openai:gpt-6.1-terra", access_docs=False),
        authorization=Authorization(
            roles=[member, platform], verification_keys=[secret], algorithm="HS256"
        ),
        # A new user, from a token or from Slack, starts as a member
        user_directory=UserDirectory(default_role=member),
    )
    # The manager exists only once AgentOS is constructed.
    agent_os.interfaces.append(
        Slack(
            team=agent_os.manager,
            # Each message runs as its sender's own user in the user directory
            authorize_senders=True,
            # The sender's confirmed Slack email is that user's id
            resolve_user_identity=True,
        )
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
