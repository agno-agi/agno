"""Trace an agent or a team through a LangDB gateway."""

import argparse
import os


def order_status(order_id: str) -> str:
    """Look up the shipping status of a sample order."""
    return {"A42": "Shipped on Tuesday"}.get(order_id, "Unknown order")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--team", action="store_true", help="Add a team leader using Grok."
    )
    args = parser.parse_args()

    for key in ("LANGDB_API_KEY", "LANGDB_PROJECT_ID", "LANGDB_API_BASE_URL"):
        if not os.getenv(key):
            parser.error(f"Set {key} before starting LangDB.")

    from pylangdb.agno import init

    init()

    from agno.agent import Agent
    from agno.models.langdb import LangDB

    support = Agent(
        id="support",
        name="Order support",
        model=LangDB(id="openai/gpt-4.1"),
        tools=[order_status],
    )
    prompt = "When did order A42 ship?"
    if args.team:
        from agno.team import Team

        team = Team(
            name="Help desk",
            members=[support],
            model=LangDB(id="xai/grok-4"),
            instructions="""Delegate shipping questions to Order support.
Use the shipping date in a short reply to the customer.""",
        )

    response = team.run(prompt) if args.team else support.run(prompt)
    response.raise_for_status()
    print(response.content)
