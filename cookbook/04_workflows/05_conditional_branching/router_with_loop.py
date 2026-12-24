"""Choose one web search or repeat a Hacker News review until it includes two links."""

import re

from agno.agent import Agent
from agno.tools.hackernews import HackerNewsTools
from agno.tools.websearch import WebSearchTools
from agno.workflow import Loop, Router, Step, StepInput, StepOutput, Workflow

researcher = Agent(
    model="openai:gpt-6.1-terra",
    tools=[HackerNewsTools(enable_get_user_details=False)],
    instructions="""\
Find two Hacker News stories about developer tools. Start with the top five.
If the previous attempt lacked two stories, check the top ten.
Keep any useful earlier findings. Include each title and its original URL.
""",
)
web = Agent(
    model="openai:gpt-6.1-terra",
    tools=[WebSearchTools(enable_news=False, fixed_max_results=3)],
    instructions="Search the web once and list the most relevant titles and URLs.",
)
writer = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Turn the research into a short reading list. Keep the original links.
Include only stories the researcher found.
""",
)


def has_two_links(outputs: list[StepOutput]) -> bool:
    urls = re.findall(r"https?://[^\s)\]>]+", str(outputs[-1].content))
    links = {url.rstrip(".,") for url in urls}
    print("Distinct links found", len(links))
    return len(links) >= 2


review = Loop(
    name="Review top stories",
    steps=[Step(name="Look for stories", agent=researcher)],
    end_condition=has_two_links,
    max_iterations=2,
    forward_iteration_output=True,
)
search = Step(name="Web search", agent=web)


def choose_research(step_input: StepInput) -> list[Step | Loop]:
    if "developer tools" in str(step_input.input).lower():
        print("Reviewing Hacker News")
        return [review]
    print("Searching the web once")
    return [search]


workflow = Workflow(
    name="Reading list",
    steps=[
        Router(
            name="Choose research", selector=choose_research, choices=[review, search]
        ),
        Step(name="Write a reading list", agent=writer),
    ],
)

if __name__ == "__main__":
    workflow.print_response("Find stories about developer tools.", stream=True)
