"""Answer a calendar link in a workflow step without pausing the workflow."""

import asyncio
import os
import re
import sys
from pathlib import Path

from agno.agent import Agent
from agno.run.agent import RunOutput
from agno.tools.mcp import MCPTools
from agno.workflow import Step, Workflow
from fastmcp.client.elicitation import ElicitResult
from mcp import StdioServerParameters
from mcp_types import ElicitRequestURLParams


def ask_continue(url: str) -> bool:
    """Show only this demo server's local page. Let the user open it."""
    port = int(os.getenv("LINK_SERVER_PORT", "8765"))
    if not re.fullmatch(
        rf"http://127\.0\.0\.1:{port}/connect\?token=[A-Za-z0-9_-]+", url
    ):
        print("Declined an unexpected calendar link.")
        return False

    print(f"Open {url} and press Connect.")
    while True:
        choice = input("Type 'continue' when done, or 'decline': ").strip().lower()
        if choice in ("continue", "decline"):
            return choice == "continue"


def open_link(message, response_type, params, context):
    """Return a decision to the server without pausing the run."""
    if not isinstance(params, ElicitRequestURLParams):
        return ElicitResult(action="decline")
    print(message)
    return ElicitResult(action="accept" if ask_continue(str(params.url)) else "decline")


async def main() -> None:
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("link_server.py").resolve())],
        env={"LINK_SERVER_PORT": os.getenv("LINK_SERVER_PORT", "8765")},
    )
    async with MCPTools(
        transport="stdio",
        server_params=server,
        include_tools=["connect_calendar"],
        protocol_mode="auto",
        elicitation_handler=open_link,
        # Allow time for a person to answer in the terminal.
        timeout_seconds=300,
    ) as tools:
        if "connect_calendar" not in tools.functions:
            raise RuntimeError("The local server did not provide connect_calendar.")
        connector = Agent(
            name="Calendar Agent",
            model="openai:gpt-6.1-terra",
            tools=[tools],
            tool_call_limit=1,
            instructions="""\
Call connect_calendar once. Let the tool handle the sign-in link.
Report whether the demo calendar connected or the user declined.""",
        )
        workflow = Workflow(
            name="Calendar Workflow",
            steps=[Step(name="Connect", agent=connector, max_retries=0)],
        )

        response = await workflow.arun("Connect my calendar.")
        response.raise_for_status(expected_steps=["Connect"])
        step_run = (
            response.step_executor_runs[-1] if response.step_executor_runs else None
        )
        if not isinstance(step_run, RunOutput):
            raise RuntimeError("The workflow did not run its step.")
        calls = step_run.tools
        if not calls or calls[-1].tool_call_error or not calls[-1].result:
            raise RuntimeError(
                "No result from connect_calendar. Run the example again."
            )
        print(response.content)


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY to run this example.")
    asyncio.run(main())
