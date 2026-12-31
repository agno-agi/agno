"""Stream an original movie pitch using a Pydantic output schema."""

import os

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI
from pydantic import BaseModel, Field


class MoviePitch(BaseModel):
    title: str = Field(description="A short movie title.")
    genre: str = Field(description="The movie genre.")
    setting: str = Field(description="Where and when the story takes place.")
    characters: list[str] = Field(description="The main character names.")
    storyline: str = Field(description="A three-sentence storyline.")


def app() -> FastAPI:
    from agno.os.interfaces.agui import AGUI

    db = SqliteDb(
        id="agui-structured-output-db",
        db_file="tmp/agui_structured_output.db",
    )

    script_writer = Agent(
        id="agui-script-writer",
        name="AG-UI Script Writer",
        model="openai:gpt-6.1-terra",
        db=db,
        output_schema=MoviePitch,
        instructions="""\
Create an original movie pitch that matches the request.
Use the named characters in a three-sentence storyline.""",
    )

    agent_os = AgentOS(
        telemetry=False,
        id="agui-structured-output-os",
        description="AG-UI streaming a Pydantic-validated response.",
        agents=[script_writer],
        interfaces=[AGUI(agent=script_writer, prefix="/structured-output")],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY on the server.")
    uvicorn.run(app(), host="127.0.0.1", port=7777)
