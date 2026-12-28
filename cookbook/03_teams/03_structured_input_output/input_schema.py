"""Validate a research brief before sharing it with both members of a team."""

from argparse import ArgumentParser
from typing import Literal

from agno.agent import Agent
from agno.team import Team, TeamMode
from pydantic import BaseModel, Field


class ResearchProject(BaseModel):
    project_name: str
    research_topics: list[str] = Field(min_length=1)
    target_audience: str
    depth_level: Literal["basic", "intermediate", "advanced"]
    max_sources: int = Field(ge=3, le=20, default=5)
    include_recent_only: bool = True


def build_team() -> Team:
    from agno.tools.hackernews import HackerNewsTools
    from agno.tools.websearch import WebSearchTools

    community = Agent(
        name="Community",
        model="openai:gpt-6.1-terra",
        tools=[HackerNewsTools()],
        role="Check the top Hacker News stories and report any matching discussions.",
    )
    web = Agent(
        name="Web",
        model="openai:gpt-6.1-terra",
        tools=[WebSearchTools()],
        role="Search for relevant guides from the maintainers of each project.",
    )
    return Team(
        model="openai:gpt-6.1-terra",
        members=[community, web],
        mode=TeamMode.broadcast,
        input_schema=ResearchProject,
        instructions="""\
Ask both researchers for sources matching the brief.
Match the requested depth and audience. Respect the source limit and recency filter.
Include links and flag any gaps in coverage.
""",
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model-input", action="store_true", help="Validate before calling the team."
    )
    parser.add_argument("--max-sources", type=int, default=4)
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Check the brief without contacting any services.",
    )
    args = parser.parse_args()
    brief = {
        "project_name": "Choosing a local database",
        "research_topics": ["SQLite", "DuckDB"],
        "target_audience": "Python developers",
        "depth_level": "intermediate",
        "max_sources": args.max_sources,
    }
    if args.validate_only:
        print(ResearchProject.model_validate(brief).model_dump_json(indent=2))
    else:
        team = build_team()
        team.print_response(
            ResearchProject.model_validate(brief) if args.model_input else brief,
            stream=True,
        )
