"""Send AG-UI attachments to a Gemini agent on /media/agui."""

import os

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.models.google import Gemini
    from agno.os.interfaces.agui import AGUI

    db = SqliteDb(
        id="agui-media-db",
        db_file="tmp/agui_media.db",
    )

    media_agent = Agent(
        id="agui-media-agent",
        name="AG-UI Media Agent",
        model=Gemini(id="gemini-3.5-flash"),
        db=db,
        instructions="""\
Inspect the user's attached image, audio, video, or document.
Answer only from the supplied content and say when a detail is unclear.""",
    )

    agent_os = AgentOS(
        id="agui-media-os",
        description="A Gemini multimodal agent served through AG-UI.",
        agents=[media_agent],
        interfaces=[AGUI(agent=media_agent, prefix="/media")],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    if not os.getenv("GOOGLE_API_KEY"):
        raise SystemExit("Set GOOGLE_API_KEY on the server.")
    uvicorn.run(app(), host="127.0.0.1", port=7777)
