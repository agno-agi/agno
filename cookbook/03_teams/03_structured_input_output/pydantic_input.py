"""Pass a Pydantic research request directly to a Hacker News researcher."""

from agno.agent import Agent
from agno.team import Team
from agno.tools.hackernews import HackerNewsTools
from pydantic import BaseModel, Field


class ResearchTopic(BaseModel):
    topic: str
    focus_areas: list[str]
    target_audience: str
    sources_required: int = Field(default=3, ge=1)


researcher = Agent(
    name="Researcher",
    model="openai:gpt-6.1-terra",
    tools=[HackerNewsTools()],
    role="Look for relevant links among the top Hacker News stories.",
)
team = Team(
    model="openai:gpt-6.1-terra",
    members=[researcher],
    determine_input_for_members=False,
    show_members_responses=True,
    instructions="""\
Give the request to the researcher, then write a digest for the target audience.
Include links. If there are too few matches, say how many you found.
""",
)

if __name__ == "__main__":
    request = ResearchTopic(
        topic="Developer tools",
        focus_areas=["Open source", "Testing"],
        target_audience="Python developers",
    )
    team.print_response(request, stream=True)
