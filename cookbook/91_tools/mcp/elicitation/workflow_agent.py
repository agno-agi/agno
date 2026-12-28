"""
MCP Elicitation in a Workflow
=============================

Answer an MCP server's request for user input with elicitation_handler, when
the tool belongs to the agent of a workflow step.

The step's agent calls book_table, which asks the user mid-call. MCPTools passes
the question to elicitation_handler, which returns the answer (accept), or an
ElicitResult to decline. The workflow never pauses. A handler that takes a
run_context argument gets the workflow's: a step's agent runs with it.

The handler may be sync or async. A sync handler runs off the event loop, so it
can block on input() as this one does. The tool call stays open while the user
answers, so timeout_seconds must cover the time they take.
"""

import asyncio
import sys
from pathlib import Path

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools.mcp import MCPTools
from agno.workflow import Step, Workflow
from fastmcp.client.elicitation import ElicitResult
from mcp_types import ElicitRequestFormParams

SERVER = Path(__file__).parent / "server.py"

# ---------------------------------------------------------------------------
# Elicitation Handler
# ---------------------------------------------------------------------------


def ask_user(message, response_type, params, context):
    """Ask on the console for each field the server requested."""
    # A URL elicitation sends the user to a page and has no form to fill in
    if not isinstance(params, ElicitRequestFormParams):
        return ElicitResult(action="decline")
    print(f"\nThe server asks: {message}")
    answers = {}
    for field, spec in params.requested_schema.get("properties", {}).items():
        while True:
            value = input(f"  {field} (leave empty to decline): ").strip()
            if not value:
                return ElicitResult(action="decline")
            if spec.get("type") != "integer":
                answers[field] = value
                break
            if value.isdigit():
                answers[field] = int(value)
                break
            print("  Please enter a whole number.")
    return answers


# ---------------------------------------------------------------------------
# Create Workflow
# ---------------------------------------------------------------------------


async def run_workflow(message: str) -> None:
    async with MCPTools(
        command=f"{sys.executable} {SERVER}",
        elicitation_handler=ask_user,
        # The default 10s would time out the call while the user is still typing
        timeout_seconds=300,
    ) as restaurant_tools:
        booker = Agent(
            name="Booking Agent",
            role="Books restaurant tables with the book_table tool",
            model=OpenAIResponses(id="gpt-5.6-luna"),
            instructions="Call book_table with the restaurant name: the tool asks the user for the rest.",
            tools=[restaurant_tools],
        )
        workflow = Workflow(
            name="Booking Workflow", steps=[Step(name="Book", agent=booker)]
        )
        # aprint_response's live display redraws over the input() prompt
        response = await workflow.arun(message)
        print(response.content)


# ---------------------------------------------------------------------------
# Run Workflow
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    asyncio.run(run_workflow("Book me a table at Luigi's."))
