"""Compress a team leader’s tool results while comparing two quotes."""

import asyncio
from argparse import ArgumentParser
from typing import Literal

from agno.agent import Agent
from agno.team import Team


def quote(vendor: Literal["Atlas", "Beacon"]) -> str:
    """Read a fictional vendor's monthly quote for ten seats."""
    if vendor == "Atlas":
        return "Atlas quoted $40 on May 3. The quote includes training and onboarding."
    return "Beacon quoted $35 on May 8. Training and onboarding cost another $20."


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    args = parser.parse_args()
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
        compress_tool_results=True,
    )

    question = "Which quote costs less with training for the first month?"
    if args.use_async:
        answer = asyncio.run(team.arun(question))
    else:
        answer = team.run(question)
    answer.raise_for_status()
    print(answer.content)
    manager = team.compression_manager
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
