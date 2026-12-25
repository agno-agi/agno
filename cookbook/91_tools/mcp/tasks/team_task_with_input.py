"""Delegate a report to a team member and answer the task’s question in the terminal."""

import asyncio
import os
import sys
from pathlib import Path

from agno.agent import Agent
from agno.team import Team
from agno.tools.mcp import MCPTools
from fastmcp.client.elicitation import ElicitResult
from mcp import StdioServerParameters
from mcp_types import ElicitRequestFormParams


def ask_user(message, response_type, params, context):
    """Accept a quarter or decline the request."""
    if not isinstance(params, ElicitRequestFormParams):
        return ElicitResult(action="decline")
    print(message)
    while True:
        quarter = input("Q1, Q2, Q3 or Q4 (Enter to decline): ").strip().upper()
        if not quarter:
            return ElicitResult(action="decline")
        if quarter in {"Q1", "Q2", "Q3", "Q4"}:
            return {"quarter": quarter}
        print("Choose a quarter from Q1 to Q4.")


async def main() -> None:
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("server.py").resolve())],
    )
    async with MCPTools(
        transport="stdio",
        server_params=server,
        enable_tasks=True,
        include_tools=["quarterly_report"],
        elicitation_handler=ask_user,
        timeout_seconds=10,
        task_timeout_seconds=300,
    ) as reports:
        if not reports.functions:
            raise SystemExit("Report tool unavailable. Check the MCP task server.")
        analyst = Agent(
            name="Sales Analyst",
            model="openai:gpt-6.1-terra",
            tools=[reports],
            tool_call_limit=1,
            instructions="""\
Call quarterly_report once. Summarize the sample data in one sentence.
If the user declines, say no report was generated.""",
        )
        team = Team(
            name="Finance Team",
            members=[analyst],
            model="openai:gpt-6.1-terra",
            store_member_responses=True,
            instructions="""\
Delegate the report to the Sales Analyst once.
Relay the analyst's answer without inventing figures.""",
        )
        result = await team.arun("Get the quarterly sales report.")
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
