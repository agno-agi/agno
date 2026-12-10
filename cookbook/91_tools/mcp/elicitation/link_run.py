"""
Pause the Run on a Link
=============================

Pause the agent's run when an MCP tool asks the user to open a link, then continue it.

With pause_on_elicitation=True, a tool that asks the user to finish a step on a
web page (URL elicitation) pauses the run with a url_action requirement. Show
the link, let the user open it, then call continue_url_action() to have the
tool retry, or reject() to decline. The server decides whether the
step is complete: link_server.py serves a sign-in page on 127.0.0.1:8765 and
asks again until the user has pressed Connect there.

Leaving the requirement unanswered keeps the run paused, so it can be continued
later, while the server still accepts its request state.
"""

import asyncio
import sys
from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.tools.mcp import MCPTools

SERVER = Path(__file__).parent / "link_server.py"

# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------


def ask_continue_or_decline() -> bool:
    """True to continue, False to decline: the user must choose one explicitly."""
    while True:
        choice = (
            input("  Type 'continue' once you are done, or 'decline': ").strip().lower()
        )
        if choice in ("continue", "decline"):
            return choice == "continue"


async def run_agent(message: str) -> None:
    async with MCPTools(
        command=f"{sys.executable} {SERVER}",
        pause_on_elicitation=True,
    ) as calendar_tools:
        agent = Agent(
            model=OpenAIResponses(id="gpt-5.6-luna"),
            tools=[calendar_tools],
            db=SqliteDb(db_file="tmp/mcp_link_run.db"),
        )
        response = await agent.arun(message)

        while response.is_paused:
            for requirement in response.active_requirements:
                if not requirement.needs_url_action:
                    continue
                # Shown, not opened: the user opens the link themselves
                for link in requirement.tool_execution.url_requests or []:
                    print(f"\n{link['message']}\n  Open: {link['url']}")
                if ask_continue_or_decline():
                    requirement.continue_url_action()
                else:
                    requirement.reject()
            response = await agent.acontinue_run(
                run_id=response.run_id,
                session_id=response.session_id,
                requirements=response.requirements,
            )
        print(response.content)


# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    asyncio.run(run_agent("Connect my calendar."))
