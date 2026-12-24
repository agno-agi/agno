"""Choose a research source for a topic, then write a brief from the findings."""

import re

from agno.agent import Agent
from agno.tools.hackernews import HackerNewsTools
from agno.tools.websearch import WebSearchTools
from agno.workflow import Router, Step, StepInput, Workflow

tech = Agent(
    name="Hacker News",
    model="openai:gpt-6.1-terra",
    tools=[HackerNewsTools(enable_get_user_details=False)],
    instructions="""\
Check the top five Hacker News stories. Pick one relevant to the topic.
Give the title and link, or say if none match.
""",
)
web = Agent(
    name="Web search",
    model="openai:gpt-6.1-terra",
    tools=[WebSearchTools(enable_news=False, fixed_max_results=3)],
    instructions="Search the web for one relevant source and give its title and link.",
)
writer = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Write a short brief from the research, including the source link.
If the search found no matching stories, say so.
""",
)


def choose_source(step_input: StepInput) -> str:
    topic = str(step_input.input).lower()
    words = set(re.findall(r"\w+", topic))
    if words & {"ai", "programming", "software", "github", "startups", "tech"}:
        print("Searching Hacker News")
        return "Hacker News"
    print("Searching the web")
    return "Web search"


workflow = Workflow(
    name="News brief",
    steps=[
        Router(name="Choose a source", selector=choose_source, choices=[tech, web]),
        Step(name="Write a brief", agent=writer),
    ],
)

if __name__ == "__main__":
    workflow.print_response("Find a story about software development.", stream=True)
