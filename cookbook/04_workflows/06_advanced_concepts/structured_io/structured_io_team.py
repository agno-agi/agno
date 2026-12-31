"""Pass validated reader insights from a research team to an editorial team."""

from agno.agent import Agent
from agno.team import Team
from agno.workflow import Step, Workflow
from pydantic import BaseModel


class ResearchFindings(BaseModel):
    recurring_question: str
    evidence: list[str]


class FinalContentPlan(BaseModel):
    title: str
    sections: list[str]
    success_metric: str


if __name__ == "__main__":
    analyst = Agent(
        id="analyst",
        name="Analyst",
        model="openai:gpt-6.1-terra",
        role="Identify questions that several readers share.",
    )
    editor = Agent(
        id="editor",
        name="Editor",
        model="openai:gpt-6.1-terra",
        role="Outline a tutorial for beginners.",
    )
    research = Team(
        name="Research",
        model="openai:gpt-6.1-terra",
        members=[analyst],
        output_schema=ResearchFindings,
        instructions="""\
Ask the analyst for the common question.
Quote the supporting comments in your findings.
""",
    )
    publishing = Team(
        name="Publishing",
        model="openai:gpt-6.1-terra",
        members=[editor],
        output_schema=FinalContentPlan,
        instructions="""\
Ask the editor to outline a tutorial answering the research question.
Include a way to measure whether readers learned the skill.
""",
    )
    workflow = Workflow(
        name="Editorial review",
        steps=[
            Step(name="Findings", team=research),
            Step(name="Plan", team=publishing),
        ],
    )

    workflow.print_response(
        "Reader A: How do I undo a commit? Reader B: Can I undo a commit and keep my edits?"
    )
