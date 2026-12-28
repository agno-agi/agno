"""
MCP Tasks in a Workflow
=============================

Wait for a slow MCP tool that the server runs as a task, when the tool belongs
to the agent of a workflow step.

The step's agent calls generate_report, which runs as a task. With
enable_tasks=True the call is awaited for up to task_timeout_seconds, while
timeout_seconds still bounds ordinary requests. Cancelling the workflow's run
cancels the task on the server too.

Tasks exist only on the 2026-07-28 protocol: enable_tasks=True uses protocol_mode="auto" for you.

Requires: pip install 'agno[mcp-tasks]'
"""

import asyncio
import sys
from pathlib import Path

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools.mcp import MCPTools
from agno.workflow import Step, Workflow

SERVER = Path(__file__).parent / "server.py"

# ---------------------------------------------------------------------------
# Create Workflow
# ---------------------------------------------------------------------------


async def run_workflow(message: str) -> None:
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
            instructions="Generate the report with generate_report, then summarize it.",
            markdown=True,
            tools=[report_tools],
        )
        workflow = Workflow(
            name="Report Workflow", steps=[Step(name="Report", agent=analyst)]
        )
        await workflow.aprint_response(message, stream=True)


# ---------------------------------------------------------------------------
# Run Workflow
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    asyncio.run(
        run_workflow("Generate a report on cloud storage demand and summarize it.")
    )
