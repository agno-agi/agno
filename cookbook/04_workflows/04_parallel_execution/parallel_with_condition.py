"""Run two searches together only when the request asks for research."""

import re

from agno.agent import Agent
from agno.tools.exa import ExaTools
from agno.tools.hackernews import HackerNewsTools
from agno.tools.websearch import WebSearchTools
from agno.workflow import Condition, Parallel, Step, StepInput, StepOutput, Workflow


def keep_notes(step_input: StepInput) -> StepOutput:
    return StepOutput(content=step_input.get_last_step_content() or step_input.input)


def create_workflow() -> Workflow:
    scout = Agent(
        model="openai:gpt-6.1-terra",
        tools=[HackerNewsTools(enable_get_user_details=False)],
        instructions="""\
Check the top five Hacker News posts and return a relevant story with a link.
Keep the original topic even if no story matches.
""",
    )
    reporter = Agent(
        model="openai:gpt-6.1-terra",
        tools=[WebSearchTools(fixed_max_results=3)],
        instructions="""\
Find an article about the topic with web search.
Return its main finding and link, or say none matched.
""",
    )
    researcher = Agent(
        model="openai:gpt-6.1-terra",
        tools=[ExaTools(include_tools=["search_exa"], num_results=3)],
        instructions="""\
Search Exa for primary evidence that supports or challenges these reports.
Return a combined set of notes with all relevant links.
""",
    )
    analyst = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Explain one technical implication for developers using AI.
Retain the original notes and links. Flag speculation.
""",
    )
    writer = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Turn the notes into a short briefing.
Keep any links and avoid unsupported claims.
""",
    )

    return Workflow(
        name="Prepare a briefing on request",
        steps=[
            Condition(
                name="Request research",
                evaluator=lambda request: request.input.lower().startswith("research:"),
                steps=[
                    Parallel(
                        Step(name="Check discussion", agent=scout),
                        Step(name="Search web", agent=reporter),
                        name="Gather reports",
                    ),
                    Step(name="Compare sources", agent=researcher),
                ],
                else_steps=[Step(name="Use supplied notes", executor=keep_notes)],
            ),
            Condition(
                name="AI topic",
                evaluator=lambda request: bool(
                    re.search(r"\bai\b", request.input, re.IGNORECASE)
                ),
                steps=[Step(name="Explain the technology", agent=analyst)],
                else_steps=[Step(name="Keep notes", executor=keep_notes)],
            ),
            Step(name="Write briefing", agent=writer),
        ],
    )


if __name__ == "__main__":
    workflow = create_workflow()
    workflow.print_response("Research: AI tools for code review", stream=True)
