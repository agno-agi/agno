"""Turn local research notes into a lesson plan and optionally stream the writer's output."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.run.agent import RunContentEvent, RunErrorEvent
from agno.run.workflow import StepErrorEvent, WorkflowErrorEvent
from agno.workflow import Step, StepInput, StepOutput, Workflow


def research(step_input: StepInput) -> StepOutput:
    return StepOutput(
        content="Use the date and total columns from a sample orders file."
    )


writer = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Write a three-part lesson plan for a beginner.
Include one exercise that uses the supplied data.
""",
)


def prompt(step_input: StepInput) -> str:
    return f"Topic: {step_input.input}\nNotes: {step_input.previous_step_content}"


def plan(step_input: StepInput) -> StepOutput:
    response = writer.run(prompt(step_input))
    response.raise_for_status()
    return StepOutput(content=response.content)


def stream_plan(step_input: StepInput):
    yield from writer.run(prompt(step_input), stream=True, stream_events=True)


async def async_plan(step_input: StepInput):
    async for event in writer.arun(prompt(step_input), stream=True, stream_events=True):
        yield event


def display(event):
    if isinstance(event, RunErrorEvent):
        raise RuntimeError(event.content)
    if isinstance(event, (StepErrorEvent, WorkflowErrorEvent)):
        raise RuntimeError(event.error)
    if isinstance(event, RunContentEvent) and event.content:
        print(event.content, end="", flush=True)


async def watch(workflow: Workflow, topic: str):
    async for event in workflow.arun(topic, stream=True, stream_events=True):
        display(event)
    print()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("sync", "stream", "async"), default="sync")
    mode = parser.parse_args().mode
    executor = {"sync": plan, "stream": stream_plan, "async": async_plan}[mode]
    workflow = Workflow(
        name="Teaching plan",
        steps=[research, Step(name="Plan", executor=executor, max_retries=0)],
    )
    topic = "Summarize a CSV file in Python"
    if mode == "async":
        asyncio.run(watch(workflow, topic))
    elif mode == "stream":
        for event in workflow.run(topic, stream=True, stream_events=True):
            display(event)
        print()
    else:
        result = workflow.run(topic)
        result.raise_for_status()
        print(result.content)
