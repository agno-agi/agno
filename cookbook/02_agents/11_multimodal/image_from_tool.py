"""Read a picture returned by a tool and optionally ask a follow-up question."""

from argparse import ArgumentParser
from pathlib import Path

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.media import Image
from agno.tools import ToolResult


def load_receipt() -> ToolResult:
    """Return the example receipt for visual inspection."""
    receipt = (
        Path(__file__).resolve().parents[2]
        / "11_knowledge/testing_resources/restaurant_invoice.jpeg"
    )
    return ToolResult(
        content="Read the attached restaurant receipt.",
        images=[Image(filepath=receipt)],
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--follow-up", action="store_true", help="Ask about the same receipt again."
    )
    args = parser.parse_args()
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[load_receipt],
        db=InMemoryDb(),
        add_history_to_context=True,
        instructions="""\
Read amounts directly from the receipt. Flag any amount you cannot read.
Use the receipt already in the conversation for follow-up questions.
""",
    )
    first = agent.run("Call load_receipt and list the items, prices and total.")
    first.raise_for_status()
    if not first.images:
        raise RuntimeError("The tool did not return a receipt.")
    print(first.content)

    if args.follow_up:
        second = agent.run(
            "Which item cost the most? Refer to your previous answer.",
            session_id=first.session_id,
        )
        second.raise_for_status()
        print(second.content)
