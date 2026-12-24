"""Check quantitative claims before turning research into a short article."""

import re

from agno.agent import Agent
from agno.tools.websearch import WebSearchTools
from agno.workflow import Condition, Step, StepInput, StepOutput, Workflow


def needs_fact_checking(step_input: StepInput) -> bool:
    summary = step_input.previous_step_content or ""
    return bool(re.search(r"\d\s*(?:%|percent\b|qubits?\b)", summary, re.IGNORECASE))


def keep_summary(step_input: StepInput) -> StepOutput:
    return StepOutput(content=step_input.previous_step_content)


researcher = Agent(
    model="openai:gpt-6.1-terra",
    tools=[WebSearchTools(fixed_max_results=3)],
    instructions="""\
Find the manufacturer's announcement using web search.
Report the chip name, qubit count and source URL if available.
""",
)
summarizer = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Summarize the announcement in two sentences.
Keep the numbers, units and source URL. Do not fill in missing details.
""",
)
fact_checker = Agent(
    model="openai:gpt-6.1-terra",
    tools=[WebSearchTools(fixed_max_results=3)],
    instructions="""\
Check the numbers in the summary against a second source using web search.
Return the summary with links and identify anything you could not confirm.
""",
)
writer = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Write a short article for a general audience.
Keep the links and caveats. Only include claims supported by the supplied notes.
""",
)

workflow = Workflow(
    name="Write a chip announcement",
    steps=[
        Step(name="Research", agent=researcher),
        Step(name="Summarize", agent=summarizer),
        Condition(
            name="Check numbers",
            evaluator=needs_fact_checking,
            steps=[Step(name="Verify claims", agent=fact_checker)],
            else_steps=[Step(name="Keep summary", executor=keep_summary)],
        ),
        Step(name="Write article", agent=writer),
    ],
)

if __name__ == "__main__":
    workflow.print_response(
        "What did Google announce about its Willow quantum chip?", stream=True
    )
