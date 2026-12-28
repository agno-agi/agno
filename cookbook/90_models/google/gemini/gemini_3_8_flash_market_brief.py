"""Research one product or compare two companies with Gemini and Google Search."""

import asyncio
from argparse import ArgumentParser
from typing import Literal, Optional

from agno.agent import Agent
from agno.models.google import Gemini
from agno.run.agent import RunOutput
from pydantic import BaseModel, Field


class Source(BaseModel):
    """A page the brief drew from."""

    title: str = Field(description="Title of the page or article")
    url: str = Field(description="Full URL of the source")
    takeaway: str = Field(description="The single most useful fact from this source")


class Competitor(BaseModel):
    """A rival product or company worth tracking."""

    name: str = Field(description="Competitor name")
    positioning: str = Field(
        description="How the competitor positions itself, in one sentence"
    )
    edge: str = Field(description="Where the competitor is stronger than the subject")
    gap: str = Field(description="Where the competitor is weaker than the subject")


class MarketBrief(BaseModel):
    subject: str = Field(description="The company or product the brief is about")
    one_liner: str = Field(description="What the subject does, in a single sentence")

    momentum: Literal["accelerating", "steady", "slowing", "unclear"] = Field(
        description="Current trajectory of the subject"
    )
    momentum_evidence: str = Field(
        description="The specific, dated evidence behind the momentum rating"
    )

    recent_developments: list[str] = Field(
        description="Notable events from the last few months, newest first"
    )
    competitors: list[Competitor] = Field(
        description="Two to four competitors worth tracking"
    )

    open_questions: list[str] = Field(
        description="What a researcher still needs to find out"
    )
    confidence: Literal["high", "medium", "low"] = Field(
        description="How well sourced this brief is"
    )
    caveat: Optional[str] = Field(
        description="Anything that undercuts the brief, such as thin or dated sourcing",
        default=None,
    )

    sources: list[Source] = Field(description="Pages the brief drew from")


market_analyst = Agent(
    name="Market Analyst",
    model=Gemini(id="gemini-3.8-flash", search=True, url_context=True),
    output_schema=MarketBrief,
    instructions="""\
Search for dated evidence before assessing a company. Read the primary sources
behind each search result, including filings, release notes and documentation.
Date each claim about momentum and recent developments.
Keep each comparison to one sentence. Never invent competitors or events.
If evidence is thin or dated, lower your confidence and explain the limitation.
""",
)


def checked_brief(run: RunOutput) -> MarketBrief:
    run.raise_for_status()
    if not isinstance(run.content, MarketBrief):
        raise ValueError("Expected a market brief matching the schema.")
    return run.content


def print_brief(brief: MarketBrief) -> None:
    print(f"\n{brief.subject} - {brief.one_liner}")
    print(f"Momentum: {brief.momentum} ({brief.confidence} confidence)")
    print(f"  {brief.momentum_evidence}")

    print("\nRecent developments")
    for development in brief.recent_developments:
        print(f"  - {development}")

    print("\nCompetitors")
    for competitor in brief.competitors:
        print(f"  {competitor.name}: {competitor.positioning}")
        print(f"    Edge: {competitor.edge}")
        print(f"    Gap:  {competitor.gap}")

    print("\nOpen questions")
    for question in brief.open_questions:
        print(f"  - {question}")

    if brief.caveat:
        print(f"\nCaveat: {brief.caveat}")

    print("\nSources")
    for source in brief.sources:
        print(f"  - {source.title}: {source.url}")
        print(f"    {source.takeaway}")


async def brief_watchlist(subjects: list[str]) -> list[MarketBrief]:
    """Research a whole watchlist concurrently, reusing the one agent."""
    runs = await asyncio.gather(
        *(
            market_analyst.arun(f"Write a market brief on {subject}.")
            for subject in subjects
        )
    )
    return [checked_brief(run) for run in runs]


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--watchlist",
        action="store_true",
        help="Request two briefs in parallel instead of one.",
    )
    args = parser.parse_args()

    if args.watchlist:
        subjects = [
            "the vector database company Qdrant",
            "the observability company LangSmith",
        ]
        for brief in asyncio.run(brief_watchlist(subjects)):
            print_brief(brief)
    else:
        run = market_analyst.run(
            "Write a market brief on the open-source AI agent framework Agno."
        )
        print_brief(checked_brief(run))
