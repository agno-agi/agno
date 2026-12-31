"""Check for team delegation and the member’s news search in a single run."""

from agno.agent import Agent
from agno.eval.reliability import ReliabilityEval
from agno.team import Team


def search_news(topic: str) -> list[str]:
    """Search the sample newsroom for headlines containing a topic."""
    headlines = [
        "Library opens AI lab for students",
        "City adds a new bike lane",
        "Museum launches AI audio guide",
    ]
    return [title for title in headlines if topic.casefold() in title.casefold()]


team_member = Agent(
    name="News Searcher",
    model="openai:gpt-6.1-terra",
    role="Use search_news to look up the requested topic in the sample newsroom.",
    tools=[search_news],
)
team = Team(
    name="News Research Team",
    model="openai:gpt-6.1-terra",
    members=[team_member],
    show_members_responses=True,
    instructions="Delegate the news search to the News Searcher.",
)


if __name__ == "__main__":
    response = team.run("Find the headlines containing 'AI' in the sample newsroom.")
    response.raise_for_status()
    print("Headlines:", response.content)

    evaluation = ReliabilityEval(
        telemetry=False,
        name="Team news search",
        team_response=response,
        expected_tool_calls=["delegate_task_to_member", "search_news"],
    )
    evaluation.run(print_results=True)
