"""
Pause a Team's Run on a Link
=============================

Pause a team's run when a member's MCP tool asks the user to open a link, then continue it.

With pause_on_elicitation=True, the member's connect_calendar tool pauses the
member's run with a url_action requirement, and the team lifts it to the team
run, stamped with the member that asked. Show the link, let the user open it,
then call confirm() to have the tool retry, or reject() to decline, and continue
the team: the team routes the reply back to the member. The server decides
whether the step is complete: link_server.py serves a sign-in page on
127.0.0.1:8765 and asks again until the user has pressed Connect there.
"""

import asyncio
import sys
from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.team import Team
from agno.tools.mcp import MCPTools

SERVER = Path(__file__).parent / "link_server.py"

# ---------------------------------------------------------------------------
# Create Team
# ---------------------------------------------------------------------------


def ask_continue_or_decline() -> bool:
    """True to continue, False to decline: the user must choose one explicitly."""
    while True:
        choice = (
            input("  Type 'continue' once you are done, or 'decline': ").strip().lower()
        )
        if choice in ("continue", "decline"):
            return choice == "continue"


async def run_team(message: str) -> None:
    async with MCPTools(
        command=f"{sys.executable} {SERVER}",
        pause_on_elicitation=True,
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
            db=SqliteDb(db_file="tmp/mcp_team_link_run.db"),
        )
        response = await team.arun(message)

        while response.is_paused:
            for requirement in response.active_requirements:
                if not requirement.needs_url_action:
                    continue
                print(f"\n{requirement.member_agent_name or team.name} asks:")
                # Shown, not opened: the user opens the link themselves
                for link in requirement.tool_execution.url_requests or []:
                    print(f"{link['message']}\n  Open: {link['url']}")
                if ask_continue_or_decline():
                    requirement.confirm()
                else:
                    requirement.reject()
            response = await team.acontinue_run(
                run_id=response.run_id,
                session_id=response.session_id,
                requirements=response.requirements,
            )
        print(response.content)


# ---------------------------------------------------------------------------
# Run Team
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    asyncio.run(run_team("Connect my calendar."))
