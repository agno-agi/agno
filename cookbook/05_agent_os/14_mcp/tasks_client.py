"""
Follow an AgentOS run as an MCP task
====================================

Start run_agent as a task, run_team with "team", or run_workflow with
"workflow", poll its status, answer the question the run asks when it pauses,
and print the result. Pass "cancel" to
cancel the task instead once it is working.

Prerequisites: tasks.py must be listening on http://localhost:7777, and
pip install 'agno[mcp-tasks]' for the tasks client.
Run: python cookbook/05_agent_os/14_mcp/tasks_client.py [cancel] [team|workflow]
"""

import asyncio
import os
import sys

from fastmcp import Client
from fastmcp.client.elicitation import ElicitResult
from fastmcp_tasks import call_tool_task
from mcp_types import ElicitRequestFormParams

MCP_URL = os.getenv("AGENTOS_MCP_URL", "http://localhost:7777/mcp")
AGENT_ID = "report-agent"
TEAM_ID = "report-team"
WORKFLOW_ID = "report-workflow"

# ---------------------------------------------------------------------------
# Elicitation Handler
# ---------------------------------------------------------------------------


async def confirm(message, response_type, params, context):
    """Answer the run's confirmation question on the console."""
    # The tasks client awaits the handler, so it is async; input() runs off the event loop
    if not isinstance(params, ElicitRequestFormParams):
        return ElicitResult(action="decline")
    print(f"\nAgentOS asks: {message}")
    answer = await asyncio.to_thread(input, "  Allow it? (y/n): ")
    return {"confirm": answer.strip().lower().startswith("y")}


# ---------------------------------------------------------------------------
# Run Client
# ---------------------------------------------------------------------------


async def main(cancel: bool, target: str) -> None:
    message = "The MCP tasks extension"
    tool, arguments = {
        "agent": ("run_agent", {"agent_id": AGENT_ID, "message": message}),
        "team": ("run_team", {"team_id": TEAM_ID, "message": message}),
        "workflow": ("run_workflow", {"workflow_id": WORKFLOW_ID, "message": message}),
    }[target]
    # Tasks exist only on the 2026-07-28 protocol, which mode="auto" negotiates
    async with Client(MCP_URL, mode="auto", elicitation_handler=confirm) as client:
        task = await call_tool_task(client, tool, arguments)
        print(f"Started task {task.task_id[:24]}...")
        print(f"Status: {(await task.status()).status}")
        if cancel:
            await task.cancel()
            # The run stops at its next checkpoint, such as the end of the current model call
            status = await task.wait(state="cancelled", timeout=120)
            print(f"Cancelled. Status: {status.status}")
            return
        # result() polls tasks/get, answers any question through the handler, and waits for the end
        result = await task.result()
        print("\n" + result.content[0].text)


if __name__ == "__main__":
    args = sys.argv[1:]
    target = next((name for name in ("team", "workflow") if name in args), "agent")
    asyncio.run(main(cancel="cancel" in args, target=target))
