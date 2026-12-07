"""
MCP Task With User Input
=============================

A task that stops to ask the user a question, then carries on.

quarterly_report runs as a task. Before it starts, the task asks which
quarter to cover. MCPTools passes the question to elicitation_handler, sends
the answer back to the task, and keeps waiting until the report is ready.

The same elicitation_handler answers questions from ordinary tool calls and
from tasks.

Requires: pip install 'agno[mcp-tasks]'
"""

import asyncio
import sys
from pathlib import Path

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools.mcp import MCPTools
from fastmcp.client.elicitation import ElicitResult
from mcp_types import ElicitRequestFormParams

SERVER = Path(__file__).parent / "server.py"

# ---------------------------------------------------------------------------
# Elicitation Handler
# ---------------------------------------------------------------------------


def ask_user(message, response_type, params, context):
    """Ask on the console for each field the task requested."""
    # A URL elicitation sends the user to a page and has no form to fill in
    if not isinstance(params, ElicitRequestFormParams):
        return ElicitResult(action="decline")
    print(f"\nThe task asks: {message}")
    answers = {}
    for field, spec in params.requested_schema.get("properties", {}).items():
        choices = spec.get("enum")
        hint = f" ({'/'.join(choices)})" if choices else ""
        while True:
            value = input(f"  {field}{hint}, leave empty to decline: ").strip()
            if not value:
                return ElicitResult(action="decline")
            if choices and value not in choices:
                print(f"  Please choose one of {', '.join(choices)}.")
                continue
            answers[field] = value
            break
    return answers


# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------


async def run_agent(message: str) -> None:
    async with MCPTools(
        command=f"{sys.executable} {SERVER}",
        protocol_mode="auto",
        enable_tasks=True,
        # Only this example's tool, so the model cannot skip the question by picking generate_report
        include_tools=["quarterly_report"],
        elicitation_handler=ask_user,
        task_timeout_seconds=300,
    ) as report_tools:
        agent = Agent(
            model=OpenAIResponses(id="gpt-5.6-luna"),
            tools=[report_tools],
        )
        # aprint_response's live display redraws over the input() prompt
        response = await agent.arun(message)
        print(response.content)


# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    asyncio.run(run_agent("Get me the quarterly sales report and summarize it."))
