"""Build an editorial calendar by saving each new topic in session state."""

from argparse import ArgumentParser
from collections.abc import Iterator

from agno.db.in_memory import InMemoryDb
from agno.run import RunContext
from agno.workflow import Step, StepInput, StepOutput, Workflow


def schedule(step_input: StepInput, run_context: RunContext) -> StepOutput:
    plans = run_context.session_state["plans"]
    entry = f"Week {len(plans) + 1}: {step_input.input}"
    plans.append(entry)
    return StepOutput(content=entry)


def calendar(step_input: StepInput, run_context: RunContext) -> StepOutput:
    return StepOutput(content="\n".join(run_context.session_state["plans"]))


def stream_calendar(step_input: StepInput, run_context: RunContext) -> Iterator[str]:
    for entry in run_context.session_state["plans"]:
        yield f"{entry}\n"


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Yield one calendar entry at a time."
    )
    stream = parser.parse_args().stream
    workflow = Workflow(
        name="Editorial calendar",
        db=InMemoryDb(),
        session_state={"plans": []},
        steps=[
            Step(name="Schedule", executor=schedule),
            Step(name="Calendar", executor=stream_calendar if stream else calendar),
        ],
    )

    for topic in ["Python lists", "List comprehensions"]:
        workflow.print_response(topic, session_id="blog", stream=stream)
