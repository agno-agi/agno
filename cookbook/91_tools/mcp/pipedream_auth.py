"""Discover Pipedream tools for one connected app."""

import argparse
import asyncio
import os

from agno.tools.mcp import MCPTools


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "app",
        choices=["slack", "google_calendar", "linkedin"],
        nargs="?",
        default="slack",
    )
    args = parser.parse_args()
    async with MCPTools(
        url="https://remote.mcp.pipedream.net/v3",
        headers={
            "Authorization": f"Bearer {os.environ['MCP_ACCESS_TOKEN']}",
            "x-pd-project-id": os.environ["PIPEDREAM_PROJECT_ID"],
            "x-pd-environment": "development",
            "x-pd-external-user-id": os.environ["PIPEDREAM_EXTERNAL_USER_ID"],
            "x-pd-app-slug": args.app,
        },
        timeout_seconds=20,
    ) as tools:
        for name, function in sorted(tools.functions.items()):
            print(name, function.description or "")


if __name__ == "__main__":
    for key in [
        "MCP_ACCESS_TOKEN",
        "PIPEDREAM_PROJECT_ID",
        "PIPEDREAM_EXTERNAL_USER_ID",
    ]:
        if not os.getenv(key):
            raise SystemExit(f"Set {key} before running this example.")
    asyncio.run(main())
