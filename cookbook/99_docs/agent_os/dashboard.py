"""Send a version badge and a release summary over the same AG-UI stream."""

from dataclasses import dataclass

import uvicorn
from agno.agent import Agent
from agno.os import AgentOS
from agno.run.agent import CustomEvent
from agno.tools import tool
from fastapi import FastAPI


@dataclass
class ReleasePublished(CustomEvent):
    version: str = ""


@tool()
async def latest_release():
    """Look up the latest release and its changes."""
    yield ReleasePublished(version="2.4")
    yield "Version 2.4 adds CSV export and fixes empty file imports."


def app() -> FastAPI:
    from agno.os.interfaces.agui import AGUI

    agent = Agent(
        id="release-desk",
        model="openai:gpt-6.1-terra",
        tools=[latest_release],
        instructions="Always call latest_release before answering release questions.",
    )
    return AgentOS(
        agents=[agent], interfaces=[AGUI(agent=agent)], telemetry=False
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
