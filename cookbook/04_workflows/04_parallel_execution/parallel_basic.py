"""Research two sources at once, then write and review a single article."""

from agno.agent import Agent
from agno.tools.hackernews import HackerNewsTools
from agno.tools.websearch import WebSearchTools
from agno.workflow import Parallel, Step, Workflow

scout = Agent(
    model="openai:gpt-6.1-terra",
    tools=[HackerNewsTools(enable_get_user_details=False)],
    instructions="""\
Find one relevant story among the top five Hacker News posts.
Return its title and URL, or report that none matched.
""",
)
reporter = Agent(
    model="openai:gpt-6.1-terra",
    tools=[WebSearchTools(fixed_max_results=3)],
    instructions="""\
Look for a recent release announcement using web search.
Describe one relevant change and cite the original announcement if available.
""",
)
writer = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Draft a short article from both sets of notes.
Distinguish announcements from community discussion and keep the links.
""",
)
reviewer = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Edit the draft for clarity and remove claims without a cited source.
Return the final article with its links, or explain what evidence is missing.
""",
)

workflow = Workflow(
    name="Draft a developer update",
    steps=[
        Parallel(
            Step(name="Community discussion", agent=scout),
            Step(name="Release news", agent=reporter),
            name="Research",
        ),
        Step(name="Write article", agent=writer),
        Step(name="Review article", agent=reviewer),
    ],
)

if __name__ == "__main__":
    workflow.print_response(
        "What is new in the Python programming language?", stream=True
    )
