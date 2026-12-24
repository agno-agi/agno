"""
Drive the AgentOS MCP run lifecycle
===================================

Start basic.py first. Run this file to approve one simulated billing restart
and read its session history. Use --cancel to cancel the paused run instead.
"""

import argparse
import asyncio
import os
from typing import Any

from fastmcp import Client

MCP_URL = os.getenv("AGENTOS_MCP_URL", "http://127.0.0.1:7777/mcp")
AGENT_ID = "operations-agent"


def payload(result: Any) -> Any:
    """FastMCP wraps list results in a result field."""
    data = result.structured_content or {}
    return data.get("result", data)


def approve_restart(requirements: list[dict[str, Any]]) -> None:
    """Approve only the simulated action we requested."""
    if len(requirements) != 1:
        raise ValueError("Expected a single request for confirmation.")
    execution = requirements[0].get("tool_execution") or {}
    if execution.get("tool_name") != "restart_service" or execution.get(
        "tool_args"
    ) != {"service": "billing"}:
        raise ValueError("Only the simulated billing restart can be approved.")
    requirements[0]["confirmation"] = True
    execution["confirmed"] = True


async def main(cancel: bool) -> None:
    async with Client(MCP_URL, timeout=120) as client:
        print("Tools:", ", ".join(tool.name for tool in await client.list_tools()))
        config = payload(await client.call_tool("get_agentos_config", {}))
        print("Agents:", ", ".join(agent["id"] for agent in config["agents"]))

        run = payload(
            await client.call_tool(
                "run_agent",
                {"agent_id": AGENT_ID, "message": "Restart the billing service."},
            )
        )
        print("Run:", run["run_id"], run["status"])
        if run["status"] != "PAUSED":
            print(run.get("content"))
            return

        ids = {
            "agent_id": AGENT_ID,
            "run_id": run["run_id"],
            "session_id": run["session_id"],
        }
        if cancel:
            result = await client.call_tool("cancel_run", ids)
            for part in result.content:
                if part.type == "text":
                    print(part.text)
            return

        requirements = run["requirements"]
        approve_restart(requirements)
        continued = payload(
            await client.call_tool(
                "continue_run", {**ids, "requirements": requirements}
            )
        )
        print(continued["status"], continued.get("content"))
        history = payload(
            await client.call_tool(
                "get_session_runs", {"session_id": run["session_id"]}
            )
        )
        print("Saved runs:", len(history))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cancel", action="store_true", help="Cancel the paused restart."
    )
    asyncio.run(main(parser.parse_args().cancel))
