"""Run independent release checks inside a group and stream each completed step."""

from agno.run.workflow import StepCompletedEvent, StepErrorEvent, WorkflowErrorEvent
from agno.workflow import (
    Condition,
    Parallel,
    Step,
    StepInput,
    StepOutput,
    Steps,
    Workflow,
)


def check_docs(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Update the CSV export guide.")


def check_examples(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Refresh the sample CSV download.")


def checklist(step_input: StepInput) -> StepOutput:
    items = ["Write release notes."]
    for name in ("Docs", "Examples"):
        item = step_input.get_step_content(name)
        if item:
            items.append(str(item))
    return StepOutput(content="\n".join(f"- {item}" for item in items))


checks = Steps(
    name="Release checks",
    steps=[
        # Parallel takes separate branches. Its annotation currently expects lists.
        Parallel(
            Condition(  # type: ignore[arg-type]
                name="Documentation change",
                evaluator=lambda step_input: "guide" in str(step_input.input),
                steps=[Step(name="Docs", executor=check_docs)],
            ),
            Condition(  # type: ignore[arg-type]
                name="Sample file change",
                evaluator=lambda step_input: "example" in str(step_input.input),
                steps=[Step(name="Examples", executor=check_examples)],
            ),
            name="Optional checks",
        ),
        Step(name="Checklist", executor=checklist),
    ],
)
workflow = Workflow(name="Release review", steps=[checks])


if __name__ == "__main__":
    for topic in ("CSV guide and example", "CSV guide", "Internal refactor"):
        print(topic)
        for event in workflow.run(topic, stream=True, stream_events=True):
            if isinstance(event, (StepErrorEvent, WorkflowErrorEvent)):
                raise RuntimeError(event.error)
            if isinstance(event, StepCompletedEvent):
                print(event.step_name, event.content, sep="\n")
