"""Stream two short stories and let a condition decide which draft needs editing."""

import asyncio
import re

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.openai import OpenAIResponses
from agno.run.agent import RunErrorEvent
from agno.run.workflow import StepErrorEvent, WorkflowCompletedEvent, WorkflowErrorEvent
from agno.workflow import (
    Condition,
    Step,
    StepInput,
    StepOutput,
    Workflow,
    WorkflowAgent,
)


def needs_edit(step_input: StepInput) -> bool:
    return "!!" in str(step_input.previous_step_content)


def edit(step_input: StepInput) -> StepOutput:
    print("Trimming extra exclamation marks.")
    return StepOutput(
        content=re.sub(r"!{2,}", "!", str(step_input.previous_step_content))
    )


def keep(step_input: StepInput) -> StepOutput:
    print("Keeping the original punctuation.")
    return StepOutput(content=step_input.previous_step_content)


def format_story(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Story time\n{step_input.previous_step_content}")


async def main():
    writer = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Write a two-sentence story about the requested character.
Keep the exact punctuation requested by the reader.
""",
    )
    workflow = Workflow(
        name="Story editor",
        description="Write a short story, check punctuation and format it.",
        agent=WorkflowAgent(
            model=OpenAIResponses(id="gpt-6.1-terra"), num_history_runs=4
        ),
        db=InMemoryDb(),
        steps=[
            Step(name="Write", agent=writer, max_retries=0),
            Condition(
                name="Check punctuation",
                evaluator=needs_edit,
                steps=[Step(name="Edit", executor=edit)],
                else_steps=[Step(name="Keep", executor=keep)],
            ),
            Step(name="Format", executor=format_story),
        ],
    )
    for question in (
        "Write a story about a knight. End with two exclamation marks.",
        "What was the knight's name?",
        "Write a new story about a cat. Use only periods.",
    ):
        print(question)
        async for event in workflow.arun(
            question, session_id="stories", stream=True, stream_events=True
        ):
            if isinstance(event, RunErrorEvent):
                raise RuntimeError(event.content)
            if isinstance(event, (StepErrorEvent, WorkflowErrorEvent)):
                raise RuntimeError(event.error)
            if isinstance(event, WorkflowCompletedEvent):
                if not event.content:
                    raise RuntimeError("The workflow returned no story or answer.")
                print(event.content)


if __name__ == "__main__":
    asyncio.run(main())
