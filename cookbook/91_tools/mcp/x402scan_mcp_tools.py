"""Inspect the tools offered by an installed x402scan server without calling them."""

import asyncio
import os
from argparse import ArgumentParser


async def list_tools() -> None:
    from agno.tools.mcp import MCPTools
    from mcp import StdioServerParameters

    # Use the package installed in your project. Startup can create a local wallet.
    params = StdioServerParameters(
        command="npx.cmd" if os.name == "nt" else "npx",
        args=["--offline", "--no-install", "@x402scan/mcp"],
    )
    async with MCPTools(transport="stdio", server_params=params) as server:
        print(f"Discovered {len(server.functions)} tools")
        for name in sorted(server.functions):
            print(name)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--connect",
        action="store_true",
        help="Start the server, which may create a wallet",
    )
    if parser.parse_args().connect:
        asyncio.run(list_tools())
    else:
        print("Use --connect to list tools. Server startup may create a local wallet.")
