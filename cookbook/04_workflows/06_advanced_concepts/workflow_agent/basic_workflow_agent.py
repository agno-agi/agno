"""Write a new story, then ask a follow-up in the same workflow session."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.openai import OpenAIResponses
from agno.run.agent import RunErrorEvent
from agno.run.workflow import StepErrorEvent, WorkflowCompletedEvent, WorkflowErrorEvent
from agno.workflow import Step, StepInput, StepOutput, Workflow, WorkflowAgent


def format_story(step_input: StepInput) -> StepOutput:
    print("Formatting a new story.")
    return StepOutput(content=f"Story time\n{step_input.previous_step_content}")


writer = Agent(
    model="openai:gpt-6.1-terra",
    instructions="Write a three-sentence story with a memorable detail about the main character.",
)
workflow = Workflow(
    name="Story time",
    description="Write and format a new short story.",
    agent=WorkflowAgent(model=OpenAIResponses(id="gpt-6.1-terra"), num_history_runs=4),
    db=InMemoryDb(),
    steps=[Step(name="Write", agent=writer, max_retries=0), format_story],
)

questions = (
    "Tell a story about a husky named Max.",
    "What was Max like in that story?",
)


def show_result(response):
    response.raise_for_status()
    # An agent failure can be attached to a completed workflow.
    if response.workflow_agent_run:
        response.workflow_agent_run.raise_for_status()
    print(response.content)


def show_event(event):
    if isinstance(event, RunErrorEvent):
        raise RuntimeError(event.content)
    if isinstance(event, (StepErrorEvent, WorkflowErrorEvent)):
        raise RuntimeError(event.error)
    if isinstance(event, WorkflowCompletedEvent):
        if not event.content:
            raise RuntimeError("The workflow returned no story or answer.")
        print(event.content)


async def ask_async(stream: bool):
    for question in questions:
        print(question)
        if stream:
            async for event in workflow.arun(
                question, session_id="story", stream=True, stream_events=True
            ):
                show_event(event)
        else:
            response = await workflow.arun(question, session_id="story")
            show_result(response)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    parser.add_argument("--stream", action="store_true")
    options = parser.parse_args()
    if options.use_async:
        asyncio.run(ask_async(options.stream))
    else:
        for question in questions:
            print(question)
            if options.stream:
                for event in workflow.run(
                    question, session_id="story", stream=True, stream_events=True
                ):
                    show_event(event)
            else:
                response = workflow.run(question, session_id="story")
                show_result(response)
