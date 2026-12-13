import pytest

from agno.workflow.condition import Condition
from agno.workflow.loop import Loop
from agno.workflow.parallel import Parallel
from agno.workflow.router import Router
from agno.workflow.step import Step
from agno.workflow.steps import Steps
from agno.workflow.types import StepInput, StepOutput
from agno.workflow.workflow import Workflow


def _make_reader(name: str, value: str) -> Step:
    def _exec(step_input: StepInput) -> StepOutput:
        return StepOutput(step_name=name, content=value)

    return Step(name=name, executor=_exec)


def _summarize(step_input: StepInput) -> StepOutput:
    venue = step_input.get_step_output("venue")
    time = step_input.get_step_output("time")
    catering = step_input.get_step_output("catering")
    access = step_input.get_step_output("access")
    return StepOutput(
        content=(
            f"venue={venue.content if venue else None};"
            f"time={time.content if time else None};"
            f"catering={catering.content if catering else None};"
            f"access={access.content if access else None}"
        )
    )


def test_two_unnamed_parallel_groups_preserve_outputs_sync():
    workflow = Workflow(
        name="unnamed-parallels-sync",
        steps=[
            Parallel(_make_reader("venue", "Cedar Room"), _make_reader("time", "09:30")),
            Parallel(_make_reader("catering", "Tea and fruit"), _make_reader("access", "Lift access")),
            Step(name="summarize", executor=_summarize),
        ],
    )
    response = workflow.run("plan event")
    assert response.content == "venue=Cedar Room;time=09:30;catering=Tea and fruit;access=Lift access"


def test_two_unnamed_parallel_groups_preserve_outputs_stream():
    workflow = Workflow(
        name="unnamed-parallels-stream",
        steps=[
            Parallel(_make_reader("venue", "Cedar Room"), _make_reader("time", "09:30")),
            Parallel(_make_reader("catering", "Tea and fruit"), _make_reader("access", "Lift access")),
            Step(name="summarize", executor=_summarize),
        ],
    )
    events = list(workflow.run("plan event", stream=True))
    completed = [e for e in events if getattr(e, "content", None) and "venue=" in str(e.content)]
    assert completed
    assert "venue=Cedar Room;time=09:30;catering=Tea and fruit;access=Lift access" in str(completed[-1].content)


@pytest.mark.asyncio
async def test_two_unnamed_parallel_groups_preserve_outputs_async():
    workflow = Workflow(
        name="unnamed-parallels-async",
        steps=[
            Parallel(_make_reader("venue", "Cedar Room"), _make_reader("time", "09:30")),
            Parallel(_make_reader("catering", "Tea and fruit"), _make_reader("access", "Lift access")),
            Step(name="summarize", executor=_summarize),
        ],
    )
    response = await workflow.arun("plan event")
    assert response.content == "venue=Cedar Room;time=09:30;catering=Tea and fruit;access=Lift access"


def test_two_unnamed_parallel_groups_inside_steps_container():
    workflow = Workflow(
        name="unnamed-parallels-in-steps",
        steps=[
            Steps(
                steps=[
                    Parallel(_make_reader("venue", "Cedar Room"), _make_reader("time", "09:30")),
                    Parallel(_make_reader("catering", "Tea and fruit"), _make_reader("access", "Lift access")),
                    Step(name="summarize", executor=_summarize),
                ]
            )
        ],
    )
    response = workflow.run("plan event")
    assert response.content == "venue=Cedar Room;time=09:30;catering=Tea and fruit;access=Lift access"


def test_two_unnamed_parallel_groups_inside_loop():
    workflow = Workflow(
        name="unnamed-parallels-in-loop",
        steps=[
            Loop(
                name="loop",
                max_iterations=1,
                steps=[
                    Parallel(_make_reader("venue", "Cedar Room"), _make_reader("time", "09:30")),
                    Parallel(_make_reader("catering", "Tea and fruit"), _make_reader("access", "Lift access")),
                    Step(name="summarize", executor=_summarize),
                ],
            )
        ],
    )
    response = workflow.run("plan event")
    assert response.content == "venue=Cedar Room;time=09:30;catering=Tea and fruit;access=Lift access"


def test_two_unnamed_parallel_groups_inside_condition():
    workflow = Workflow(
        name="unnamed-parallels-in-condition",
        steps=[
            Condition(
                name="cond",
                evaluator=True,
                steps=[
                    Parallel(_make_reader("venue", "Cedar Room"), _make_reader("time", "09:30")),
                    Parallel(_make_reader("catering", "Tea and fruit"), _make_reader("access", "Lift access")),
                    Step(name="summarize", executor=_summarize),
                ],
            )
        ],
    )
    response = workflow.run("plan event")
    assert response.content == "venue=Cedar Room;time=09:30;catering=Tea and fruit;access=Lift access"


def test_two_unnamed_parallel_groups_inside_router():
    route_steps = [
        Parallel(_make_reader("venue", "Cedar Room"), _make_reader("time", "09:30")),
        Parallel(_make_reader("catering", "Tea and fruit"), _make_reader("access", "Lift access")),
        Step(name="summarize", executor=_summarize),
    ]
    workflow = Workflow(
        name="unnamed-parallels-in-router",
        steps=[
            Router(
                name="router",
                selector=lambda step_input: route_steps,
                choices=route_steps,
            )
        ],
    )
    response = workflow.run("plan event")
    assert response.content == "venue=Cedar Room;time=09:30;catering=Tea and fruit;access=Lift access"
