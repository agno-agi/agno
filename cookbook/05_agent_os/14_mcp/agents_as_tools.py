"""Expose one agent by ID and give a second agent a custom MCP tool name."""

import os

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, MCPConfig
from fastapi import FastAPI


def create_app() -> FastAPI:
    db = SqliteDb(id="mcp-agents-as-tools-db", db_file="tmp/mcp_agents_as_tools.db")

    chief = Agent(
        id="chief",
        name="Chief",
        model="openai:gpt-6.1-terra",
        db=db,
        description="Turn a project update into an executive decision brief.",
        instructions="""\
Identify the decision, the trade-off and one next step.
Ask for missing evidence before recommending a course of action.""",
        add_history_to_context=True,
    )
    researcher = Agent(
        id="researcher",
        name="Researcher",
        model="openai:gpt-6.1-terra",
        db=db,
        description="Compare evidence from supplied sources.",
        instructions="""\
Compare the supplied notes and cite each finding by source label.
If a claim lacks evidence, say what is missing.""",
        add_history_to_context=True,
    )

    agent_os = AgentOS(
        telemetry=False,
        id="mcp-agents-as-tools-os",
        db=db,
        agents=[chief, researcher],
        mcp=MCPConfig(
            tools=[
                chief,
                researcher.as_tool(
                    name="deep_research",
                    title="Deep Research",
                    description="Compare labeled sources and highlight disagreements.",
                    # Each call appends a session entry, even for a repeated question.
                    annotations={"destructiveHint": False, "idempotentHint": False},
                ),
            ],
        ),
    )
    return agent_os.get_app()


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY to run this server.")
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
