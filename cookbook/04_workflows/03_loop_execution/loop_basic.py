"""Repeat a research pass until the notes contain two distinct links."""

import re

from agno.agent import Agent
from agno.tools.hackernews import HackerNewsTools
from agno.tools.websearch import WebSearchTools
from agno.workflow import Loop, Step, StepOutput, Workflow


def has_two_links(outputs: list[StepOutput]) -> bool:
    notes = outputs[-1].content or ""
    links = {url.rstrip(".,") for url in re.findall(r"https?://[^\s)\]]+", notes)}
    print(f"Found {len(links)} distinct links this pass.")
    return len(links) >= 2


scout = Agent(
    model="openai:gpt-6.1-terra",
    tools=[HackerNewsTools(enable_get_user_details=False)],
    instructions="""\
Inspect the top five Hacker News stories for the requested topic.
Repeat the topic and include one relevant link if you find a match.
""",
)
researcher = Agent(
    model="openai:gpt-6.1-terra",
    tools=[WebSearchTools(fixed_max_results=3)],
    instructions="""\
Search the web to supplement the scout's notes.
Return two distinct findings if available, each with its source URL on a separate line.
Include a relevant Hacker News link if supplied. Never invent a URL.
""",
)
writer = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Write a short update from the final research notes with links.
Explicitly mention if fewer than two sources were available.
""",
)

workflow = Workflow(
    name="Write a sourced update",
    steps=[
        Loop(
            name="Gather sources",
            steps=[
                Step(name="Check headlines", agent=scout),
                Step(name="Find supporting links", agent=researcher),
            ],
            end_condition=has_two_links,
            max_iterations=3,
        ),
        Step(name="Write update", agent=writer),
    ],
)

if __name__ == "__main__":
    workflow.print_response("How are developers using AI for code review?", stream=True)
