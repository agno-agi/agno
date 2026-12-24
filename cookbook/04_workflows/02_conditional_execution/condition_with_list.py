"""Run a three-step investigation only when the reader asks for a deep dive."""

import re

from agno.agent import Agent
from agno.tools.exa import ExaTools
from agno.tools.hackernews import HackerNewsTools
from agno.workflow import Condition, Parallel, Step, Workflow


def create_workflow() -> Workflow:
    news = Agent(
        model="openai:gpt-6.1-terra",
        tools=[HackerNewsTools(enable_get_user_details=False)],
        instructions="""\
Check the top five Hacker News stories for the topic.
Return one relevant headline and link, or say there was no match.
""",
    )
    researcher = Agent(
        model="openai:gpt-6.1-terra",
        tools=[ExaTools(include_tools=["search_exa"], num_results=3)],
        instructions="""\
Search Exa for two primary sources about the topic.
Return a finding and a URL for each source you find.
""",
    )
    analyst = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Compare the findings and identify a possible trend.
Preserve each finding and link alongside your interpretation.
""",
    )
    reviewer = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Review the trend against the supplied findings.
Remove unsupported conclusions and return the evidence with its links.
""",
    )
    writer = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Write a short briefing from the available evidence and cite its links.
Ignore skipped branches. If neither branch found evidence, say so.
""",
    )

    return Workflow(
        name="Prepare a briefing",
        steps=[
            Parallel(
                Condition(
                    name="Technology headlines",
                    evaluator=lambda request: bool(
                        re.search(r"\bai\b", request.input, re.IGNORECASE)
                    ),
                    steps=[Step(name="Read headlines", agent=news)],
                ),
                Condition(
                    name="Deep dive",
                    evaluator=lambda request: request.input.lower().startswith(
                        "deep dive:"
                    ),
                    steps=[
                        Step(name="Collect sources", agent=researcher),
                        Step(name="Compare findings", agent=analyst),
                        Step(name="Review conclusions", agent=reviewer),
                    ],
                ),
                name="Gather evidence",
            ),
            Step(name="Write briefing", agent=writer),
        ],
    )


if __name__ == "__main__":
    workflow = create_workflow()
    workflow.print_response("Deep dive: AI tools for code review", stream=True)
