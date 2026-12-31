"""Connect an AgentOS researcher to one search tool on the Agno Docs server."""

import uvicorn
from agno.agent import Agent
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.tools.mcp import MCPTools

    docs = MCPTools(
        url="https://mcp.agno.com",
        include_tools=["search_docs"],
        refresh_connection=True,
    )
    researcher = Agent(
        id="researcher",
        model="openai:gpt-6.1-terra",
        tools=[docs],
        instructions="Search the documentation before answering and cite the source.",
    )
    return AgentOS(agents=[researcher], telemetry=False).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
