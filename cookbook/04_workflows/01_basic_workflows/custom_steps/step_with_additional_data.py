"""Pass editorial metadata to a custom planning step alongside the topic."""

import asyncio
from argparse import ArgumentParser
from collections.abc import AsyncIterator

from agno.agent import Agent
from agno.run.agent import RunContentEvent, RunOutputEvent
from agno.run.workflow import StepErrorEvent, StepStartedEvent, WorkflowErrorEvent
from agno.workflow import Step, StepInput, StepOutput, Workflow

planner = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Write an outline for the specified audience using the research notes.
For high priority, identify one section to publish today.
""",
)


def planning_prompt(step_input: StepInput) -> str:
    metadata = step_input.additional_data or {}
    return (
        f"Topic: {step_input.input}\n"
        f"Research: {step_input.previous_step_content}\n"
        f"Audience: {metadata.get('audience', 'general readers')}\n"
        f"Priority: {metadata.get('priority', 'normal')}"
    )


def plan(step_input: StepInput) -> StepOutput:
    response = planner.run(planning_prompt(step_input))
    return StepOutput(content=response.content)


async def stream_plan(step_input: StepInput) -> AsyncIterator[RunOutputEvent]:
    async for event in planner.arun(
        planning_prompt(step_input), stream=True, stream_events=True
    ):
        yield event


async def show_plan(workflow: Workflow, topic: str, metadata: dict[str, str]) -> None:
    async for event in workflow.arun(
        input=topic, additional_data=metadata, stream=True, stream_events=True
    ):
        if isinstance(event, StepStartedEvent):
            print(f"\n{event.step_name}:")
        elif isinstance(event, (StepErrorEvent, WorkflowErrorEvent)):
            raise RuntimeError(event.error)
        elif isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
    print()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async",
        dest="use_async",
        action="store_true",
        help="Stream the plan asynchronously.",
    )
    options = parser.parse_args()
    researcher = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
List two concepts to cover in an introductory article on this topic.
Include a practical example for each.
""",
    )
    workflow = Workflow(
        name="Editorial planning",
        steps=[
            Step(name="Research", agent=researcher),
            Step(name="Plan", executor=stream_plan if options.use_async else plan),
        ],
    )

    topic = "Reading a Python traceback"
    metadata = {"audience": "first-time programmers", "priority": "high"}
    if options.use_async:
        asyncio.run(show_plan(workflow, topic, metadata))
    else:
        workflow.print_response(input=topic, additional_data=metadata)
