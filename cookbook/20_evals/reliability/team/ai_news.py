"""Check for team delegation and the member’s news search in a single run."""

from agno.agent import Agent
from agno.eval.reliability import ReliabilityEval
from agno.team import Team
from agno.tools.websearch import WebSearchTools

team_member = Agent(
    name="News Searcher",
    model="openai:gpt-6.1-terra",
    role="Searches the web for the latest news.",
    tools=[WebSearchTools(enable_search=False, enable_news=True)],
)
team = Team(
    name="News Research Team",
    model="openai:gpt-6.1-terra",
    members=[team_member],
    show_members_responses=True,
    instructions="Delegate the news search to the News Searcher.",
)
expected_tool_calls = [
    "delegate_task_to_member",
    "search_news",
]


if __name__ == "__main__":
    response = team.run("Search the news for the latest updates on AI.")
    response.raise_for_status()
    evaluation = ReliabilityEval(
        telemetry=False,
        name="Team news search",
        team_response=response,
        expected_tool_calls=expected_tool_calls,
    )
    evaluation.run(print_results=True)
