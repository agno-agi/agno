"""Follow a streaming workflow as it collects preferences for a short explanation."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.agent import RunErrorEvent
from agno.run.workflow import StepErrorEvent, WorkflowErrorEvent
from agno.workflow import (
    HumanReview,
    Step,
    StepInput,
    StepOutput,
    Workflow,
)


def report(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Draft: {step_input.previous_step_content}")


def read_stream(workflow: Workflow, events):
    run_id = session_id = None
    for event in events:
        print(event.event)
        if isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)
        if isinstance(event, (StepErrorEvent, WorkflowErrorEvent)):
            raise RuntimeError(event.error)
        run_id, session_id = event.run_id, event.session_id
    result = workflow.get_run_output(run_id, session_id=session_id) if run_id else None
    if not result:
        raise RuntimeError("Could not load the streamed run.")
    return result


if __name__ == "__main__":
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
        events = workflow.run(
            "Explain Python async functions.", stream=True, stream_events=True
        )
        result = read_stream(workflow, events)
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
            events = workflow.continue_run(result, stream=True, stream_events=True)
            result = read_stream(workflow, events)
        result.raise_for_status()
        print(result.content)
