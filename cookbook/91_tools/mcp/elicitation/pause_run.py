"""
Pause the Run on Elicitation
=============================

Pause the agent's run when an MCP tool asks the user for input, then continue it.

With pause_on_elicitation=True, a tool's question does not need a handler. The
run pauses with a user input requirement, the same as any human-in-the-loop
tool. Fill in the fields and call acontinue_run: the answers go back to the
server, which may ask again, pausing the run once more. Or call reject() to
decline the question: the server is told, and decides what follows.

Nothing waits while the run is paused, and the paused run is stored, so it can
be continued later or from another process, while the server still accepts
its request state (10 minutes by default).
"""

import asyncio
import sys
from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.tools.mcp import MCPTools

SERVER = Path(__file__).parent / "pause_server.py"

# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------


async def run_agent(message: str) -> None:
    async with MCPTools(
        command=f"{sys.executable} {SERVER}",
        # Questions arrive as InputRequiredResult only on the 2026-07-28 protocol
        protocol_mode="auto",
        pause_on_elicitation=True,
    ) as trip_tools:
        agent = Agent(
            model=OpenAIResponses(id="gpt-5.6-luna"),
            tools=[trip_tools],
            db=SqliteDb(db_file="tmp/mcp_pause_run.db"),
        )
        response = await agent.arun(message)

        # Each question pauses the run; answer it and continue
        while response.is_paused:
            for requirement in response.active_requirements:
                answers = {}
                for field in requirement.user_input_schema or []:
                    prompt = f"\n{field.description}\n  {field.name} (or 'decline'): "
                    answers[field.name] = input(prompt).strip()
                if "decline" in answers.values():
                    requirement.reject()
                else:
                    requirement.provide_user_input(answers)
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
    asyncio.run(run_agent("Plan me a trip to Lisbon."))
