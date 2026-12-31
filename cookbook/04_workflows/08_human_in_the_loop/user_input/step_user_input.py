"""Collect content preferences on a Step and compare agent and local executors."""

from argparse import ArgumentParser
from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.workflow import (
    HumanReview,
    Step,
    StepInput,
    StepOutput,
    Workflow,
)


def local_copy(step_input: StepInput) -> StepOutput:
    settings = (step_input.additional_data or {})["user_input"]
    return StepOutput(
        content=f"{settings['tone']} {settings['length']} explanation. Include examples: {settings['include_examples']}."
    )


def report(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Draft: {step_input.previous_step_content}")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--local", action="store_true", help="Print the brief without a model call."
    )
    args = parser.parse_args()
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        preferences = HumanReview(
            requires_user_input=True,
            user_input_schema=[
                {
                    "name": "tone",
                    "field_type": "str",
                    "allowed_values": ["formal", "casual", "technical"],
                },
                {
                    "name": "length",
                    "field_type": "str",
                    "allowed_values": ["short", "medium", "long"],
                },
                {"name": "include_examples", "field_type": "bool"},
            ],
        )
        if args.local:
            draft = Step(
                name="Local brief", executor=local_copy, human_review=preferences
            )
        else:
            writer = Agent(
                name="Writer",
                model="openai:gpt-6.1-terra",
                instructions="""\
Use the requested tone and include examples only if requested.
Write one, two or three paragraphs for short, medium or long.
""",
            )
            draft = Step(
                name="Write", agent=writer, human_review=preferences, max_retries=0
            )
        workflow = Workflow(
            name="Explain Python",
            db=db,
            steps=[draft, Step(name="Report", executor=report)],
        )
        result = workflow.run("Explain Python async functions.")
        if result.is_paused:
            for review in result.steps_requiring_user_input:
                tone = (
                    input("Tone (formal, casual or technical, blank to stop): ")
                    .strip()
                    .lower()
                )
                if not tone:
                    raise SystemExit("Draft cancelled.")
                length = input("Length (short, medium or long): ").strip().lower()
                examples = input("Include examples? [y/N] ").strip().lower() in {
                    "y",
                    "yes",
                }
                try:
                    review.set_user_input(
                        tone=tone, length=length, include_examples=examples
                    )
                except ValueError as exc:
                    raise SystemExit(str(exc)) from exc
            result = workflow.continue_run(result)
        result.raise_for_status()
        print(result.content)
