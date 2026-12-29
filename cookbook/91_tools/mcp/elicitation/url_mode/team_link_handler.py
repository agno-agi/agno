"""
Answer a Link in a Team, in Code
=============================

Answer an MCP tool's request to open a link with elicitation_handler, when the
tool belongs to a member of a team.

The member's connect_calendar tool asks the user to sign in on a web page
(URL elicitation). elicitation_handler shows the link and asks the user to
continue or decline; nothing pauses, the call waits for the answer. The server,
not Agno, decides whether the sign-in is done: link_server.py serves the page on
127.0.0.1:8765 and asks again until the user has pressed Connect there.
"""

import asyncio
import sys
from pathlib import Path

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.team import Team
from agno.tools.mcp import MCPTools
from fastmcp.client.elicitation import ElicitResult
from mcp_types import ElicitRequestURLParams

SERVER = Path(__file__).parent / "link_server.py"

# ---------------------------------------------------------------------------
# Elicitation Handler
# ---------------------------------------------------------------------------


def open_link(message, response_type, params, context):
    """Show the link and let the user continue or decline: Agno never opens it."""
    if not isinstance(params, ElicitRequestURLParams):
        return ElicitResult(action="decline")
    print(f"\n{message}\n  Open: {params.url}")
    while True:
        choice = (
            input("  Type 'continue' once you are done, or 'decline': ").strip().lower()
        )
        if choice in ("continue", "decline"):
            return ElicitResult(action="accept" if choice == "continue" else "decline")


# ---------------------------------------------------------------------------
# Create Team
# ---------------------------------------------------------------------------


async def run_team(message: str) -> None:
    async with MCPTools(
        command=f"{sys.executable} {SERVER}",
        protocol_mode="auto",
        elicitation_handler=open_link,
        # The default 10s would time out the call while the user signs in
        timeout_seconds=300,
    ) as calendar_tools:
        connector = Agent(
            name="Calendar Agent",
            role="Connects the user's calendar with the connect_calendar tool",
            model=OpenAIResponses(id="gpt-5.6-luna"),
            tools=[calendar_tools],
        )
        team = Team(
            name="Assistant Team",
            members=[connector],
            model=OpenAIResponses(id="gpt-5.6-luna"),
            instructions="Delegate calendar connections to the Calendar Agent.",
        )
        # aprint_response's live display redraws over the input() prompt
        response = await team.arun(message)
        print(response.content)


# ---------------------------------------------------------------------------
# Run Team
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    asyncio.run(run_team("Connect my calendar."))
