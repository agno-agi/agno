"""Compare two independent contact labels and adjudicate disputed fields.

Every step requires a validated result. Runs persist in tmp/labeling.db.
"""

from typing import List, Optional, TypeVar

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.base import RunStatus
from agno.workflow import Step, Workflow
from agno.workflow.condition import Condition
from agno.workflow.parallel import Parallel
from agno.workflow.types import HumanReview, StepInput, StepOutput
from pydantic import BaseModel, Field
from rich.pretty import pprint


class Contact(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    company: Optional[str] = None
    title: Optional[str] = None


class FieldDisagreement(BaseModel):
    field: str = Field(..., description="Top-level Contact field name")
    value_a: Optional[str] = None
    value_b: Optional[str] = None
    reason: str = Field(..., description="Why this field needs adjudication")


class DisagreementReport(BaseModel):
    disagreements: List[FieldDisagreement] = Field(default_factory=list)
    needs_adjudication: bool = Field(..., description="True if any field disagrees")


class FinalLabel(BaseModel):
    contact: Contact
    notes: Optional[str] = None


LABELER_INSTRUCTIONS = """\
Extract contact information from the input. Use exactly what the text
shows. If a field is missing, leave it null. Do not guess.
"""

labeler_a = Agent(
    name="Labeler A",
    model="google:gemini-3.5-flash",
    instructions=LABELER_INSTRUCTIONS,
    output_schema=Contact,
)

labeler_b = Agent(
    name="Labeler B",
    model="anthropic:claude-opus-4-7",
    instructions=LABELER_INSTRUCTIONS,
    output_schema=Contact,
)

reviewer = Agent(
    name="Reviewer",
    model="anthropic:claude-opus-4-7",
    instructions="""\
You are given two labelers' Contact outputs. Compare them field by field.
A field needs adjudication when both labelers report non-null but
different values. Emit one FieldDisagreement per such field. Set
needs_adjudication=true if any field needs adjudication.
""",
    output_schema=DisagreementReport,
)

adjudicator = Agent(
    name="Adjudicator",
    model="anthropic:claude-opus-4-7",
    instructions="""\
Re-read the original input text and resolve every reported disagreement.
Return a FinalLabel.contact populated with the correct values for all
fields (use the agreed values for fields not in dispute).
""",
    output_schema=FinalLabel,
)

Schema = TypeVar("Schema", bound=BaseModel)


def checked_run(agent: Agent, prompt: str, schema: type[Schema]) -> Schema:
    run = agent.run(prompt)
    if run.status != RunStatus.completed or not isinstance(run.content, schema):
        raise RuntimeError(f"{agent.name} did not return a validated {schema.__name__}")
    return run.content


def checked_step(step_input: StepInput, name: str, schema: type[Schema]) -> Schema:
    output = step_input.get_step_output(name)
    if output is None or not output.success or not isinstance(output.content, schema):
        raise RuntimeError(f"{name} has no successful {schema.__name__} output")
    return output.content


def run_labeler_a(step_input: StepInput) -> StepOutput:
    return StepOutput(content=checked_run(labeler_a, str(step_input.input), Contact))


def run_labeler_b(step_input: StepInput) -> StepOutput:
    return StepOutput(content=checked_run(labeler_b, str(step_input.input), Contact))


def run_reviewer(step_input: StepInput) -> StepOutput:
    a = checked_step(step_input, "Labeler A", Contact)
    b = checked_step(step_input, "Labeler B", Contact)
    prompt = (
        f"Labeler A:\n{a.model_dump_json(indent=2)}\n\n"
        f"Labeler B:\n{b.model_dump_json(indent=2)}"
    )
    return StepOutput(content=checked_run(reviewer, prompt, DisagreementReport))


def has_disagreement(step_input: StepInput) -> bool:
    report = checked_step(step_input, "Reviewer", DisagreementReport)
    return report.needs_adjudication


def run_adjudicator(step_input: StepInput) -> StepOutput:
    a = checked_step(step_input, "Labeler A", Contact)
    b = checked_step(step_input, "Labeler B", Contact)
    report = checked_step(step_input, "Reviewer", DisagreementReport)
    prompt = (
        f"Original input:\n{step_input.input}\n\n"
        f"Labeler A:\n{a.model_dump_json(indent=2)}\n\n"
        f"Labeler B:\n{b.model_dump_json(indent=2)}\n\n"
        f"Reviewer report:\n{report.model_dump_json(indent=2)}"
    )
    return StepOutput(content=checked_run(adjudicator, prompt, FinalLabel))


def print_step_outputs(step_results) -> None:
    """Walk the step trail, descending into Parallel / Condition children."""
    for step in step_results:
        if step.steps:
            print_step_outputs(step.steps)
        elif step.content is not None:
            pprint({"step": step.step_name, "output": step.content})


if __name__ == "__main__":
    first = Step(
        name="Labeler A",
        executor=run_labeler_a,
        max_retries=0,
        human_review=HumanReview(on_error="fail"),
    )
    second = Step(
        name="Labeler B",
        executor=run_labeler_b,
        max_retries=0,
        human_review=HumanReview(on_error="fail"),
    )
    workflow = Workflow(
        name="Quality review labeling",
        db=SqliteDb(db_file="tmp/labeling.db"),
        steps=[
            # Parallel takes individual steps at runtime, but its annotation expects lists.
            Parallel(first, second, name="Label"),  # type: ignore[arg-type]
            Step(
                name="Reviewer",
                executor=run_reviewer,
                max_retries=0,
                human_review=HumanReview(on_error="fail"),
            ),
            Condition(
                name="Adjudicate",
                evaluator=has_disagreement,
                human_review=HumanReview(on_error="fail"),
                steps=[
                    Step(
                        name="Adjudicator",
                        executor=run_adjudicator,
                        max_retries=0,
                        human_review=HumanReview(on_error="fail"),
                    ),
                ],
            ),
        ],
    )

    clean = (
        "Liam Ortega is a Support Engineer at Meadow and can be reached "
        "at liam@meadow.io."
    )
    # These details give the two labelers a chance to disagree.
    conflicting = (
        "Forwarded note: you can reach Dr. Sarah Chen-Watanabe (she goes "
        "by Sarah Chen) about the platform work. Sarah is Principal "
        "Scientist and acting Head of Platform at NovaLabs, which recently "
        "rebranded from Nova Biotech. Email s.chen@nova-labs.io. The "
        "555-0123 number on the website is stale; her direct line is "
        "+1-415-555-0177."
    )

    for label, text in (("Clean input", clean), ("Conflicting details", conflicting)):
        print(label)
        result = workflow.run(input=text)
        if result.status != RunStatus.completed:
            raise RuntimeError("Labeling failed. Send the input to a human reviewer.")
        print_step_outputs(result.step_results)
