"""Pass one function to Workflow and let it choose how to schedule the posts."""

import asyncio
from argparse import ArgumentParser

from agno.run.workflow import WorkflowErrorEvent
from agno.workflow import StepOutput, Workflow, WorkflowExecutionInput


def schedule(workflow: Workflow, execution_input: WorkflowExecutionInput) -> str:
    topics = [
        name.strip() for name in str(execution_input.input).split(",") if name.strip()
    ]
    if not topics:
        return "Add at least one topic."

    lines = [f"{workflow.name} · two posts per week"]
    for index, topic in enumerate(topics):
        week = index // 2 + 1
        day = "Tuesday" if index % 2 == 0 else "Thursday"
        lines.append(f"Week {week}, {day}: {topic}")
    return "\n".join(lines)


def stream_schedule(workflow: Workflow, execution_input: WorkflowExecutionInput):
    for line in schedule(workflow, execution_input).splitlines(keepends=True):
        yield StepOutput(content=line)


def display(event):
    if isinstance(event, WorkflowErrorEvent):
        raise RuntimeError(event.error)
    if isinstance(event, StepOutput):
        print(event.content, end="", flush=True)


async def watch(workflow: Workflow, topics: str):
    async for event in workflow.arun(topics, stream=True, stream_events=True):
        display(event)
    print()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    parser.add_argument("--stream", action="store_true")
    options = parser.parse_args()
    workflow = Workflow(
        name="Python newsletter",
        steps=stream_schedule if options.stream else schedule,
    )
    topics = "Read a CSV, Filter rows, Group by date, Export totals"
    if options.stream:
        if options.use_async:
            asyncio.run(watch(workflow, topics))
        else:
            for event in workflow.run(topics, stream=True, stream_events=True):
                display(event)
            print()
    else:
        result = (
            asyncio.run(workflow.arun(topics))
            if options.use_async
            else workflow.run(topics)
        )
        result.raise_for_status()
        print(result.content)
