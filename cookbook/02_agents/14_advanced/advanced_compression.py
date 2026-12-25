"""Compare a tool count threshold with a token threshold on a release feed."""

from argparse import ArgumentParser
from typing import Literal

from agno.agent import Agent
from agno.compression.manager import CompressionManager
from agno.models.openai import OpenAIResponses


def release_note(product: Literal["Atlas", "Beacon", "Cedar"]) -> str:
    """Read one announcement from a fictional release feed."""
    notes = {
        "Atlas": "On May 3, Atlas launched a $40 plan with 10 seats.",
        "Beacon": "On May 8, Beacon cut its 10-seat plan from $50 to $35.",
        "Cedar": "On May 9, Cedar added backups to its $45 plan for 10 seats.",
    }
    return notes[product] + (
        " The launch post also included a company history, a thank-you to beta "
        "testers and an invitation to the next community meetup."
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--count", action="store_true", help="Trigger at two tool results."
    )
    args = parser.parse_args()
    by_count = args.count
    manager = CompressionManager(
        model=OpenAIResponses(id="gpt-5.4-mini"),
        compress_tool_results_limit=2 if by_count else None,
        compress_token_limit=None if by_count else 100,
        compress_tool_call_instructions="""\
Keep the product, date, current price and number of seats.
Omit promotional details. Use one short line per finding.
""",
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[release_note],
        instructions="Read one release_note each for Atlas, Beacon and Cedar before answering.",
        compression_manager=manager,
    )

    answer = agent.run("Rank these plans by the price of ten seats.")
    answer.raise_for_status()
    print(answer.content)
    if manager and manager.stats.get("tool_results_compressed"):
        print("Results compressed:", manager.stats["tool_results_compressed"])
        print(
            "Characters before and after:",
            manager.stats["original_size"],
            manager.stats["compressed_size"],
        )
    else:
        print(
            "No results compressed. Check the number of tool calls and the threshold."
        )
