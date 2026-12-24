"""Read structured findings in Python and pass a typed report to the next step."""

from agno.agent import Agent
from agno.workflow import Step, StepInput, StepOutput, Workflow
from pydantic import BaseModel


class ResearchFindings(BaseModel):
    recurring_question: str
    evidence: list[str]


class AnalysisReport(BaseModel):
    question: str
    supporting_comments: int


def analyze(step_input: StepInput) -> StepOutput:
    findings: ResearchFindings = step_input.previous_step_content
    report = AnalysisReport(
        question=findings.recurring_question,
        supporting_comments=len(set(findings.evidence)),
    )
    return StepOutput(content=report)


def summarize(step_input: StepInput) -> StepOutput:
    report: AnalysisReport = step_input.previous_step_content
    return StepOutput(
        content=f"{report.question}\nDistinct supporting comments: {report.supporting_comments}"
    )


if __name__ == "__main__":
    researcher = Agent(
        model="openai:gpt-6.1-terra",
        output_schema=ResearchFindings,
        instructions="""\
Identify a common question in these reader comments.
Quote each comment that supports your finding.
""",
    )
    workflow = Workflow(
        name="Reader survey",
        steps=[
            Step(name="Research", agent=researcher),
            Step(name="Count comments", executor=analyze),
            Step(name="Summarize", executor=summarize),
        ],
    )

    result = workflow.run(
        "Reader A: How do I undo a commit? Reader B: Can I undo a commit and keep my edits?"
    )
    print(result.content)
