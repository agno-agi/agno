"""Compare museum opening hours using Seltz results."""

from os import environ

from agno.agent import Agent

if __name__ == "__main__":
    from agno.tools.seltz import SeltzTools

    if not environ.get("SELTZ_API_KEY"):
        raise SystemExit("Set SELTZ_API_KEY before running this example.")

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[SeltzTools(max_results=5, show_results=True)],
        instructions="""\
Search for official museum pages. Give each museum's Saturday hours and source URL.
Flag missing or ambiguous hours instead of guessing.
""",
    )
    agent.print_response(
        "Can I visit both the Science Museum and the V&A in London on Saturday afternoon?",
        stream=True,
    )
