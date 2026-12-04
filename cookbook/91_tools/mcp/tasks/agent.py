"""
MCP Tasks
=============================

Wait for a slow MCP tool that the server runs as a task.

With enable_tasks=True, a tool call the server turns into a task is awaited
for up to task_timeout_seconds, while timeout_seconds still bounds ordinary
requests. If the wait runs out or the run is cancelled, the task is cancelled
on the server too.

Tasks exist only on the 2026-07-28 protocol, so protocol_mode must be "auto".

Requires: pip install 'agno[mcp-tasks]'
"""

import asyncio
import sys
from pathlib import Path

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools.mcp import MCPTools

SERVER = Path(__file__).parent / "server.py"

# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------


async def run_agent(message: str) -> None:
    async with MCPTools(
        command=f"{sys.executable} {SERVER}",
        protocol_mode="auto",
        enable_tasks=True,
        # Only this example's tool: quarterly_report asks for input, which needs an elicitation_handler
        include_tools=["generate_report"],
        # The report takes about 20s: longer than a request, shorter than the task limit
        timeout_seconds=10,
        task_timeout_seconds=120,
    ) as report_tools:
        agent = Agent(
            model=OpenAIResponses(id="gpt-5.6-luna"),
            tools=[report_tools],
            markdown=True,
        )
        await agent.aprint_response(message, stream=True)


# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    asyncio.run(
        run_agent("Generate a report on cloud storage demand and summarize it.")
    )
