"""Delegate a report to a team member using a background MCP task."""

import asyncio
import os
import sys
from pathlib import Path

from agno.agent import Agent
from agno.team import Team
from agno.tools.mcp import MCPTools
from mcp import StdioServerParameters


async def main() -> None:
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("server.py").resolve())],
    )
    async with MCPTools(
        transport="stdio",
        server_params=server,
        enable_tasks=True,
        include_tools=["generate_report"],
        timeout_seconds=10,
        task_timeout_seconds=120,
    ) as reports:
        if not reports.functions:
            raise SystemExit("Report tool unavailable. Check the MCP task server.")
        analyst = Agent(
            name="Report Analyst",
            model="openai:gpt-6.1-terra",
            tools=[reports],
            tool_call_limit=1,
            instructions="""\
Call generate_report once. Summarize the sample data in one sentence.
Include the reported change in demand and its main driver.""",
        )
        team = Team(
            name="Research Team",
            members=[analyst],
            model="openai:gpt-6.1-terra",
            store_member_responses=True,
            instructions="""\
Delegate the report to the Report Analyst once.
Relay the analyst's answer without inventing figures.""",
        )
        result = await team.arun("Generate a report on cloud storage demand.")
        result.raise_for_status()
        if not result.member_responses:
            raise SystemExit("The team did not delegate the report.")
        report = result.member_responses[-1]
        report.raise_for_status()
        if not report.tools or any(call.tool_call_error for call in report.tools):
            raise SystemExit("The report task failed or was skipped.")
        print(result.content)


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY first.")
    asyncio.run(main())
