"""
Answer AgentOS questions from an MCP client
===========================================

Call run_agent, run_team with "team", or run_workflow with "workflow", with a
FastMCP client that supports elicitation. When the run pauses, AgentOS asks
here: a yes or no for restart_service, and a number for scale_service. The run
then finishes in the same call. A team's question names the member that asks.
The workflow asks for a version, to confirm its deploy step, and then before
its agent step restarts the service, naming the step.

The same handler works on both protocols: "legacy" asks over the open call,
"auto" (2026-07-28) answers and retries the call.

Prerequisites: elicitation.py must be listening on http://localhost:7777
Run: python cookbook/05_agent_os/14_mcp/elicitation_client.py [legacy|auto] [team|workflow]
"""

import asyncio
import os
import sys

from fastmcp import Client
from fastmcp.client.elicitation import ElicitResult
from mcp_types import ElicitRequestFormParams

MCP_URL = os.getenv("AGENTOS_MCP_URL", "http://localhost:7777/mcp")
AGENT_ID = "operations-agent"
TEAM_ID = "operations-team"
WORKFLOW_ID = "release-workflow"

# ---------------------------------------------------------------------------
# Elicitation Handler
# ---------------------------------------------------------------------------


def ask_user(message, response_type, params, context):
    """Ask on the console for each field AgentOS requested."""
    # A URL elicitation sends the user to a page and has no form to fill in
    if not isinstance(params, ElicitRequestFormParams):
        return ElicitResult(action="decline")
    print(f"\nAgentOS asks: {message}")
    answers = {}
    for field, spec in params.requested_schema.get("properties", {}).items():
        if field == "note":
            continue
        kind = spec.get("type")
        choices = spec.get("enum")
        hint = (
            " or ".join(choices)
            if choices
            else {"boolean": "y/n", "integer": "a whole number"}.get(kind, "text")
        )
        while True:
            value = input(f"  {field} ({hint}), leave empty to decline: ").strip()
            if not value:
                return ElicitResult(action="decline")
            if kind == "boolean" and value.lower() in ("y", "yes", "n", "no"):
                answers[field] = value.lower().startswith("y")
                break
            if kind == "integer" and value.isdigit():
                answers[field] = int(value)
                break
            if kind == "string" and (not choices or value in choices):
                answers[field] = value
                break
            print(f"  Please enter {hint}.")
    return answers


async def _handler(message, response_type, params, context):
    # input() blocks, so it runs off the event loop. A thread cannot be cancelled: if the call
    # times out first, the prompt keeps waiting and the process exits only after Enter.
    return await asyncio.to_thread(ask_user, message, response_type, params, context)


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------


async def run(message: str, mode: str, target: str) -> None:
    tool, arguments = {
        "agent": ("run_agent", {"agent_id": AGENT_ID, "message": message}),
        "team": ("run_team", {"team_id": TEAM_ID, "message": message}),
        "workflow": ("run_workflow", {"workflow_id": WORKFLOW_ID, "message": message}),
    }[target]
    async with Client(
        MCP_URL, timeout=300, mode=mode, elicitation_handler=_handler
    ) as client:
        result = await client.call_tool(tool, arguments)
        print(f"\nStatus: {result.structured_content.get('status')}")
        print(result.content[0].text)


if __name__ == "__main__":
    args = sys.argv[1:]
    protocol_mode = "auto" if "auto" in args else "legacy"
    target = next((name for name in ("team", "workflow") if name in args), "agent")
    if target == "workflow":
        asyncio.run(run("Release the payments service.", protocol_mode, target))
    else:
        asyncio.run(run("Restart the payments service.", protocol_mode, target))
        asyncio.run(run("Scale the payments service.", protocol_mode, target))
