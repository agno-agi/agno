"""
MCP Tasks in a Team
=============================

Wait for a slow MCP tool that the server runs as a task, when the tool belongs
to a member of a team.

The team delegates to a member whose generate_report tool runs as a task. With
enable_tasks=True the member's call is awaited for up to task_timeout_seconds,
while timeout_seconds still bounds ordinary requests. Cancelling the team's run
cancels the member's run, and so the task on the server too.

Tasks exist only on the 2026-07-28 protocol: enable_tasks=True uses protocol_mode="auto" for you.

Requires: pip install 'agno[mcp-tasks]'
"""

import asyncio
import sys
from pathlib import Path

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.team import Team
from agno.tools.mcp import MCPTools

SERVER = Path(__file__).parent / "server.py"

# ---------------------------------------------------------------------------
# Create Team
# ---------------------------------------------------------------------------


async def run_team(message: str) -> None:
    async with MCPTools(
        command=f"{sys.executable} {SERVER}",
        enable_tasks=True,
        # Only this example's tool: quarterly_report asks for input, which needs an elicitation_handler
        include_tools=["generate_report"],
        # The report takes about 20s: longer than a request, shorter than the task limit
        timeout_seconds=10,
        task_timeout_seconds=120,
    ) as report_tools:
        analyst = Agent(
            name="Report Analyst",
            role="Generates reports with the generate_report tool",
            model=OpenAIResponses(id="gpt-5.6-luna"),
            tools=[report_tools],
        )
        team = Team(
            name="Research Team",
            members=[analyst],
            model=OpenAIResponses(id="gpt-5.6-luna"),
            instructions="Delegate report generation to the Report Analyst, then summarize its report.",
            markdown=True,
        )
        await team.aprint_response(message, stream=True)


# ---------------------------------------------------------------------------
# Run Team
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    asyncio.run(run_team("Generate a report on cloud storage demand and summarize it."))
