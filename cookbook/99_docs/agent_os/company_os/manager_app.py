"""Delegate a release note edit to an Editor through Super Agent.

Set OPENAI_API_KEY. Start this server and send a team run to
http://127.0.0.1:7777/teams/superagent/runs. See README.md before
enabling real Slack posts with --slack-channel.
"""

from argparse import ArgumentParser
from functools import partial
from os import getenv

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, Authorization, GoalsConfig, OSManager, Proactive
from fastapi import FastAPI


def app(*, slack_channel: str | None = None) -> FastAPI:
    manager = OSManager(
        model="openai:gpt-6.1-terra",
        access_docs=False,
        instructions="Delegate release note edits to the Editor agent.",
    )
    editor = Agent(
        id="editor",
        name="Editor",
        model="openai:gpt-6.1-terra",
        instructions="Revise release notes. Preserve every version number and date.",
    )

    if slack_channel is None:
        return AgentOS(
            agents=[editor],
            db=SqliteDb(db_file="team.db"),
            manager=manager,
            goals=False,
            tracing=True,
            telemetry=False,
        ).get_app()

    from agno.os.interfaces.slack import Slack

    channel = slack_channel.strip()
    if not channel:
        raise ValueError("Choose a Slack channel whose members may see all decisions.")
    for variable in ("SLACK_TOKEN", "SLACK_SIGNING_SECRET"):
        if not getenv(variable, "").strip():
            raise ValueError(f"Set {variable} for Slack.")
    secret = getenv("JWT_VERIFICATION_KEY", "").strip()
    if len(secret.encode()) < 32 or "-----BEGIN" in secret:
        raise ValueError(
            "Set JWT_VERIFICATION_KEY to a random HS256 secret of at least 32 bytes."
        )

    manager.proactive = Proactive(channel=channel, cron="*/15 * * * *", timezone="UTC")
    agent_os = AgentOS(
        agents=[editor],
        db=SqliteDb(db_file="review.db"),
        manager=manager,
        goals=GoalsConfig(),
        scheduler=True,
        scheduler_base_url="http://127.0.0.1:7777",
        authorization=Authorization(verification_keys=[secret], algorithm="HS256"),
        user_directory=True,
        tracing=True,
        telemetry=False,
    )
    agent_os.interfaces.append(Slack(team=agent_os.manager, authorize_senders=True))
    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--slack-channel", help="Enable scheduled posts to this Slack channel."
    )
    args = parser.parse_args()
    uvicorn.run(
        partial(app, slack_channel=args.slack_channel),
        factory=True,
        host="127.0.0.1",
        port=7777,
    )
