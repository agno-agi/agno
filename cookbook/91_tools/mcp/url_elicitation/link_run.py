"""Pause an agent on a local calendar link and let the MCP server verify completion."""

import asyncio
import os
import sys
from pathlib import Path

from _calendar_link import answer_link
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools.mcp import MCPTools
from mcp import StdioServerParameters


async def main() -> None:
    Path("tmp").mkdir(exist_ok=True)
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("link_server.py").resolve())],
        env={"LINK_SERVER_PORT": os.getenv("LINK_SERVER_PORT", "8765")},
    )
    async with MCPTools(
        transport="stdio",
        server_params=server,
        include_tools=["connect_calendar"],
        pause_on_elicitation=True,
    ) as tools:
        if "connect_calendar" not in tools.functions:
            raise RuntimeError("The local server did not provide connect_calendar.")
        connector = Agent(
            model="openai:gpt-6.1-terra",
            tools=[tools],
            tool_call_limit=1,
            db=SqliteDb(db_file="tmp/mcp_link_run.db"),
            instructions="""\
Call connect_calendar once. Let the tool handle the sign-in link.
Report whether the demo calendar connected or the user declined.""",
        )

        response = await connector.arun("Connect my calendar.")
        while response.is_paused:
            for requirement in response.active_requirements:
                answer_link(requirement)
            response = await connector.acontinue_run(
                run_id=response.run_id,
                session_id=response.session_id,
                requirements=response.requirements,
            )
        response.raise_for_status()
        calls = response.tools
        if not calls or calls[-1].tool_call_error or not calls[-1].result:
            raise RuntimeError(
                "No result from connect_calendar. Run the example again."
            )
        print(response.content)


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY to run this example.")
    asyncio.run(main())
