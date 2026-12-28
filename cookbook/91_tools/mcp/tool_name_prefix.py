"""Compare tool names on an MCP server with the names exposed to an agent."""

import asyncio
import sys
from pathlib import Path

from agno.tools.mcp import MCPTools
from mcp import StdioServerParameters


async def main() -> None:
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).parent / "local_server" / "server.py")],
    )
    async with MCPTools(
        transport="stdio", server_params=server, tool_name_prefix="local"
    ) as weather:
        if weather.session is None or not weather.functions:
            raise RuntimeError("The weather server did not expose any tools.")
        available = await weather.session.list_tools()
        print("Server names:", *sorted(tool.name for tool in available))
        print("Agent names:", *sorted(weather.functions))


if __name__ == "__main__":
    asyncio.run(main())
