"""Pass a source URL from a web search task to a summarizer."""

from agno.agent import Agent
from agno.team import Team, TeamMode
from agno.tools.websearch import WebSearchTools

researcher = Agent(
    name="Web researcher",
    id="researcher",
    model="openai:gpt-6.1-terra",
    role="Use web search for the official Python documentation. Return a quote and URL.",
    tools=[WebSearchTools(enable_news=False, fixed_max_results=3)],
)
summarizer = Agent(
    name="Summarizer",
    id="summarizer",
    model="openai:gpt-6.1-terra",
    role="Use only the supplied findings. Keep the link with your explanation.",
)

team = Team(
    mode=TeamMode.tasks,
    model="openai:gpt-6.1-terra",
    members=[researcher, summarizer],
    max_iterations=6,
    instructions="""\
Create and execute a lookup task for Web researcher.
Once it finishes, put its ID in depends_on and copy the findings into a new task for Summarizer.
Execute that task and return the summary, noting any missing evidence.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    team.print_response(
        "What does Python's asyncio.TaskGroup do when a child raises an exception? "
        "Include the documentation URL.",
        stream=True,
    )
