"""Serve one support agent over AG-UI, Slack and the AgentOS REST API."""

from os import getenv

import uvicorn
from agno.agent import Agent
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.os.interfaces.agui import AGUI
    from agno.os.interfaces.slack import Slack

    for name in ("SLACK_TOKEN", "SLACK_SIGNING_SECRET"):
        if not getenv(name, "").strip():
            raise ValueError(f"Set {name} before starting the support server.")

    agent = Agent(
        id="support",
        model="openai:gpt-6.1-terra",
        instructions="Suggest one troubleshooting step and ask what happened.",
    )
    return AgentOS(
        agents=[agent],
        interfaces=[AGUI(agent=agent), Slack(agent=agent)],
        telemetry=False,
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
