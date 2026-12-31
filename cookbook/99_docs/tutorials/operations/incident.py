"""Hand a fictional checkout incident from triage to an action planner."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.workflow import Step, Workflow
from agno.workflow.types import HumanReview, OnError, StepOutput

if __name__ == "__main__":
    triage = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Summarize the failure and its likely impact. Distinguish reports from hypotheses.
Suggest a severity and a team to investigate.
""",
    )
    planner = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Turn the triage notes into three checks for the incident lead.
Flag decisions that need approval. Do not claim to have taken any action.
""",
    )
    # Stop if triage fails so the planner never receives an error as its briefing.
    stop_on_error = HumanReview(on_error=OnError.fail)
    with TemporaryDirectory() as folder:
        workflow = Workflow(
            name="Incident review",
            db=SqliteDb(db_file=str(Path(folder) / "incidents.db")),
            steps=[
                Step(name="Triage", agent=triage, human_review=stop_on_error),
                Step(name="Plan", agent=planner, human_review=stop_on_error),
            ],
        )
        result = workflow.run(
            "Checkout requests return HTTP 500 after the latest deployment."
        )
        result.raise_for_status()
        for step in result.step_results or []:
            if isinstance(step, StepOutput):
                print(step.step_name, step.content)
