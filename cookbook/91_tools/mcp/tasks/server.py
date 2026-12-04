"""
Tasks Server
=============================

A local MCP server with a slow tool that runs as a task.

task=True lets the server run generate_report in the background and hand the
client a task id, which the client polls until the report is ready.
"""

import asyncio

from fastmcp import FastMCP
from fastmcp_tasks import TasksExtension

mcp = FastMCP("reports")
# memory:// backend by default: single process, no Redis needed
mcp.add_extension(TasksExtension())


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


@mcp.tool(task=True)
async def generate_report(topic: str) -> str:
    """Generate a report on a topic. Takes about 20 seconds."""
    await asyncio.sleep(20)
    return f"Report on {topic}: demand is up 12% quarter over quarter, led by enterprise customers."


# ---------------------------------------------------------------------------
# Run Server
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    mcp.run(show_banner=False)
