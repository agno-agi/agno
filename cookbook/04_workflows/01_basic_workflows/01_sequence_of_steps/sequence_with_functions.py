"""Prepare a release note with Python and an agent, then watch the step events."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.run.agent import RunErrorEvent
from agno.run.workflow import (
    StepCompletedEvent,
    StepErrorEvent,
    StepStartedEvent,
    WorkflowCompletedEvent,
    WorkflowErrorEvent,
    WorkflowStartedEvent,
)
from agno.workflow import Step, StepInput, StepOutput, Workflow


def select_changes(step_input: StepInput) -> StepOutput:
    changes = str(step_input.input).splitlines()
    public = [
        line.removeprefix("public: ") for line in changes if line.startswith("public: ")
    ]
    return StepOutput(content="\n".join(public))


writer = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Write one short release note per public change.
Explain what readers can do now. Omit the heading.
""",
)


def format_notes(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"What's new\n{step_input.previous_step_content}")


workflow = Workflow(
    name="Release notes",
    steps=[
        select_changes,
        Step(name="Write", agent=writer, max_retries=0),
        format_notes,
    ],
)
changes = """\
public: Export reports as CSV
internal: Refresh test fixtures
public: Search for names with accents
"""


def show_event(event):
    if isinstance(event, RunErrorEvent):
        raise RuntimeError(event.content)
    if isinstance(event, (StepErrorEvent, WorkflowErrorEvent)):
        raise RuntimeError(event.error)
    if isinstance(event, (StepStartedEvent, StepCompletedEvent)):
        print(event.event, event.step_name)
    elif isinstance(event, WorkflowStartedEvent):
        print(event.event)
    elif isinstance(event, WorkflowCompletedEvent):
        print(event.event, event.content, sep="\n")


async def watch():
    async for event in workflow.arun(changes, stream=True, stream_events=True):
        show_event(event)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async",
        dest="use_async",
        action="store_true",
        help="Use the asynchronous API.",
    )
    parser.add_argument(
        "--stream", action="store_true", help="Show the workflow and step events."
    )
    options = parser.parse_args()
    if options.stream:
        if options.use_async:
            asyncio.run(watch())
        else:
            for event in workflow.run(changes, stream=True, stream_events=True):
                show_event(event)
    else:
        result = (
            asyncio.run(workflow.arun(changes))
            if options.use_async
            else workflow.run(changes)
        )
        result.raise_for_status()
        print(result.content)
