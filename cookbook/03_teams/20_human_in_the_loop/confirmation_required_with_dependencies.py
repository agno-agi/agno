"""Confirm a change to a sample watchlist and pass its owner back on resume."""

import asyncio

from agno.agent import Agent
from agno.run import RunContext
from agno.team import Team
from agno.tools import tool


async def main() -> None:
    watchlist = ["DEMO", "ACME"]

    @tool(requires_confirmation=True)
    def remove_symbol(symbol: str, run_context: RunContext) -> str:
        """Remove one ticker from the sample watchlist."""
        owner = (run_context.dependencies or {}).get("owner")
        if owner != "Sam":
            return "No change. Missing watchlist owner."
        if symbol not in watchlist:
            return "This symbol is not on the watchlist."
        watchlist.remove(symbol)
        return f"Removed {symbol} from {owner}'s sample watchlist."

    assistant = Agent(
        name="Watchlist Assistant",
        model="openai:gpt-6.1-terra",
        role="Use remove_symbol for a removal. Respect a rejection without retrying.",
        tools=[remove_symbol],
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[assistant],
        instructions="""\
Delegate watchlist changes to the Watchlist Assistant.
Report the result, including any rejection. Never retry a rejected change.
""",
    )
    dependencies = {"owner": "Sam"}
    print("Before:", watchlist)
    result = await team.arun(
        "Remove DEMO from my sample watchlist.", dependencies=dependencies
    )
    if result.is_paused:
        for requirement in result.active_requirements:
            call = requirement.tool_execution
            if not requirement.needs_confirmation or not call:
                raise RuntimeError("Expected a tool confirmation.")
            print(call.tool_name, call.tool_args)
            if input("Approve this change? [y/N] ").strip().lower() == "y":
                requirement.confirm()
            else:
                requirement.reject(note="The owner declined the change.")

        # The member needs the same owner when the tool actually runs.
        result = await team.acontinue_run(result, dependencies=dependencies)
    print("After:", watchlist)
    result.raise_for_status()
    for member in result.member_responses:
        member.raise_for_status()
    print(result.content)


if __name__ == "__main__":
    asyncio.run(main())
