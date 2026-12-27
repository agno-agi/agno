"""Compare a tool count threshold with a token threshold on a purchasing team."""

from argparse import ArgumentParser
from typing import Literal

from agno.agent import Agent
from agno.compression.manager import CompressionManager
from agno.models.openai import OpenAIResponses
from agno.team import Team


def quote(vendor: Literal["Atlas", "Beacon"]) -> str:
    """Read a fictional vendor's monthly quote for ten seats."""
    if vendor == "Atlas":
        return "Atlas quoted $40 on May 3. The quote includes training and onboarding."
    return "Beacon quoted $35 on May 8. Training and onboarding cost another $20."


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tokens", action="store_true", help="Trigger at a low token estimate."
    )
    args = parser.parse_args()
    by_count = not args.tokens
    manager = CompressionManager(
        model=OpenAIResponses(id="gpt-5.4-mini"),
        compress_tool_results_limit=2 if by_count else None,
        compress_token_limit=None if by_count else 100,
        compress_tool_call_instructions="""\
Keep the vendor, date, price, added fees and any cost calculation.
Omit promotional details. Use one short line per finding.
""",
    )
    analyst = Agent(
        name="Analyst",
        model="openai:gpt-6.1-terra",
        role="Calculate first-month costs from both quotes, including any setup fees.",
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[analyst],
        tools=[quote],
        instructions="""\
Call quote once for Atlas and once for Beacon.
Give both quotes to Analyst. Use the calculation to recommend a vendor.
""",
        compression_manager=manager,
    )

    answer = team.run("Which quote costs less with training for the first month?")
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
