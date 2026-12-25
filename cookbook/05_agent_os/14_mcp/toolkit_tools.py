"""
Serve Memory Tools over MCP
==========================

AgentOS exposes four memory operations from one toolkit. It supplies the
RunContext and rejects attempts to pass that argument from a client.

This local server has no authentication. All clients share the same memory.
Use synthetic data. See secure_mcp.py before sharing a deployment.

Prerequisites: agno[mcp,os,sqlite], OPENAI_API_KEY only for model calls
Run: .venvs/demo/bin/python cookbook/05_agent_os/14_mcp/toolkit_tools.py
Try: Connect an MCP client to http://127.0.0.1:7777/mcp and list the tools.
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, MCPConfig
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.tools.memory import MemoryTools

    db = SqliteDb(
        id="mcp-toolkit-db",
        db_file="tmp/mcp_toolkit.db",
    )

    # MCP tool calls have no agent session state for think or analyze.
    memory_tools = MemoryTools(
        db=db,
        enable_think=False,
        enable_analyze=False,
    )

    memory_agent = Agent(
        id="memory-agent",
        name="Memory Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[memory_tools],
        instructions="Remember what the user tells you, and recall it on request.",
        add_history_to_context=True,
    )

    agent_os = AgentOS(
        id="mcp-toolkit-os",
        description="AgentOS serving a memory toolkit as individual MCP tools.",
        db=db,
        agents=[memory_agent],
        mcp=MCPConfig(
            tools=[memory_tools],
        ),
    )

    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
