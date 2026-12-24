"""Select Hacker News, web search and Exa independently for a single briefing."""

import re

from agno.agent import Agent
from agno.tools.exa import ExaTools
from agno.tools.hackernews import HackerNewsTools
from agno.tools.websearch import WebSearchTools
from agno.workflow import Condition, Parallel, Step, Workflow


def mentions(word: str):
    return lambda request: bool(re.search(rf"\b{word}\b", request.input, re.IGNORECASE))


def create_workflow() -> Workflow:
    headlines = Agent(
        model="openai:gpt-6.1-terra",
        tools=[HackerNewsTools(enable_get_user_details=False)],
        instructions="""\
Read the top five Hacker News stories and return relevant headlines with links.
If none match the topic, say so.
""",
    )
    reporter = Agent(
        model="openai:gpt-6.1-terra",
        tools=[WebSearchTools(fixed_max_results=3)],
        instructions="""\
Search the web for recent news on this topic.
Give the date and URL of one relevant story, if available.
""",
    )
    researcher = Agent(
        model="openai:gpt-6.1-terra",
        tools=[ExaTools(include_tools=["search_exa"], num_results=3)],
        instructions="""\
Use Exa to look for a research paper on the topic.
Summarize one finding with a citation, or state that none was found.
""",
    )
    editor = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Organize the available sources by topic and remove duplicate stories.
Keep URLs and dates. Ignore skipped branches and flag missing evidence.
""",
    )
    writer = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Write a three-bullet digest with links from the supplied notes.
Use fewer bullets if necessary. Say so if no sources are available.
""",
    )

    return Workflow(
        name="Build a research digest",
        steps=[
            Parallel(
                Condition(
                    name="AI discussion",
                    evaluator=mentions("ai"),
                    steps=[Step(name="Hacker News", agent=headlines)],
                ),
                Condition(
                    name="Current events",
                    evaluator=mentions("news"),
                    steps=[Step(name="News search", agent=reporter)],
                ),
                Condition(
                    name="Studies",
                    evaluator=mentions("research"),
                    steps=[Step(name="Find paper", agent=researcher)],
                ),
                name="Choose sources",
            ),
            Step(name="Organize sources", agent=editor),
            Step(name="Write digest", agent=writer),
        ],
    )


if __name__ == "__main__":
    workflow = create_workflow()
    workflow.print_response("AI research and news about code review", stream=True)
