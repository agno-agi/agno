"""Turn reader feedback into a publishing plan with a schema for each step."""

from agno.agent import Agent
from agno.workflow import Step, Workflow
from pydantic import BaseModel


class ResearchFindings(BaseModel):
    recurring_question: str
    evidence: list[str]


class ContentStrategy(BaseModel):
    audience: str
    learning_goal: str


class FinalContentPlan(BaseModel):
    title: str
    sections: list[str]
    success_metric: str


if __name__ == "__main__":
    researcher = Agent(
        model="openai:gpt-6.1-terra",
        output_schema=ResearchFindings,
        instructions="""\
Identify a common question in these reader comments.
Quote the comments that support your finding.
""",
    )
    strategist = Agent(
        model="openai:gpt-6.1-terra",
        output_schema=ContentStrategy,
        instructions="""\
Use the research findings to identify the audience.
Define one skill the reader should gain.
""",
    )
    planner = Agent(
        model="openai:gpt-6.1-terra",
        output_schema=FinalContentPlan,
        instructions="""\
Outline a tutorial that teaches the skill in the strategy.
Suggest a way to measure whether readers learned it.
""",
    )
    workflow = Workflow(
        name="Tutorial planning",
        steps=[
            Step(name="Research", agent=researcher),
            Step(name="Strategy", agent=strategist),
            Step(name="Plan", agent=planner),
        ],
    )

    workflow.print_response(
        input="Reader A: How do I undo a commit? Reader B: Can I undo a commit and keep my edits?"
    )
