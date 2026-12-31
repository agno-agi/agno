"""Serve Agno Assist with documentation search, session history and tracing."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools.mcp import MCPTools
from fastapi import FastAPI


def create_app() -> FastAPI:
    db = SqliteDb(id="hello-agent-os-db", db_file="tmp/agent_os.db")
    agno_assist = Agent(
        id="agno-assist",
        name="Agno Assist",
        model="openai:gpt-6.1-terra",
        tools=[MCPTools(url="https://docs.agno.com/mcp")],
        instructions="""\
Search the Agno docs before answering questions about Agno.
Include a short code example when useful and link to the docs you used.
""",
        db=db,
        add_history_to_context=True,
        num_history_runs=3,
    )
    return AgentOS(
        id="hello-agent-os", agents=[agno_assist], db=db, tracing=True
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
