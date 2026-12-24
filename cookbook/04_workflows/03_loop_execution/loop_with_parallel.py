"""Search two sources together on each pass, then decide whether to try again."""

from agno.agent import Agent
from agno.tools.hackernews import HackerNewsTools
from agno.tools.websearch import WebSearchTools
from agno.workflow import Loop, Parallel, Step, StepOutput, Workflow
from pydantic import BaseModel


class Analysis(BaseModel):
    ready: bool
    notes: str


def ready_to_write(outputs: list[StepOutput]) -> bool:
    analysis = outputs[-1].content
    return isinstance(analysis, Analysis) and analysis.ready


scout = Agent(
    model="openai:gpt-6.1-terra",
    tools=[HackerNewsTools(enable_get_user_details=False)],
    instructions="""\
Look at the top five Hacker News stories.
Return a relevant discussion with its URL, or say none matched.
""",
)
reporter = Agent(
    model="openai:gpt-6.1-terra",
    tools=[WebSearchTools(fixed_max_results=3)],
    instructions="""\
Search the web for recent articles on the topic.
List two relevant findings with URLs if available.
""",
)
analyst = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Compare the reports and describe the trend and any conflicting opinions.
Set ready to true only when two distinct sources support a finding.
Include the evidence and links in the notes.
""",
    output_schema=Analysis,
)
writer = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Write a short, sourced trend report from the final analysis.
If ready is false, explain the evidence gap instead.
""",
)

workflow = Workflow(
    name="Investigate a trend",
    steps=[
        Loop(
            name="Check for agreement",
            steps=[
                Parallel(
                    Step(name="Check discussions", agent=scout),
                    Step(name="Search articles", agent=reporter),
                    name="Research",
                ),
                Step(name="Assess the evidence", agent=analyst),
            ],
            end_condition=ready_to_write,
            max_iterations=3,
        ),
        Step(name="Report", agent=writer),
    ],
)

if __name__ == "__main__":
    workflow.print_response(
        "Are developers adopting AI code review tools?", stream=True
    )
