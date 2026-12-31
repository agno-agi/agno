"""
MCP Tasks in AgentOS
=============================

Serve an agent whose MCP tool runs as a task, to see the task in the AgentOS UI.

With enable_tasks=True, the server answers generate_report with a task id and
MCPTools polls it for about 20 seconds until the report is ready. The tool call
shows as running in the chat for that time.

Tasks exist only on the 2026-07-28 protocol: enable_tasks=True uses protocol_mode="auto" for you.

Prerequisites: OPENAI_API_KEY, and pip install 'agno[mcp-tasks]'
Run: python cookbook/91_tools/mcp/tasks/agentos.py
Try: connect http://localhost:7777 at https://os.agno.com, open Report Agent,
and ask "Generate a report on cloud storage demand and summarize it."
"""

import sys
from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools.mcp import MCPTools
from fastapi import FastAPI
from mcp import StdioServerParameters


def create_app() -> FastAPI:
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("server.py").resolve())],
    )
    report_agent = Agent(
        id="report-agent",
        name="Report Agent",
        model="openai:gpt-6.1-terra",
        db=SqliteDb(id="mcp-tasks-agentos-db", db_file="tmp/mcp_tasks_agentos.db"),
        tools=[
            MCPTools(
                transport="stdio",
                server_params=server,
                enable_tasks=True,
                # quarterly_report needs an elicitation handler.
                include_tools=["generate_report"],
                timeout_seconds=10,
                task_timeout_seconds=120,
            )
        ],
        instructions="Generate reports with generate_report, then summarize them.",
    )
    agent_os = AgentOS(
        id="mcp-tasks-agentos",
        description="An agent whose MCP tool runs as a task.",
        agents=[report_agent],
        telemetry=False,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
