"""Combine workflow metadata, dependencies and session state in one writing task."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.workflow import Step, StepInput, StepOutput, Workflow


def prepare(step_input: StepInput) -> StepOutput:
    return StepOutput(
        content=f"{step_input.input} Type hints describe expected values for readers and type checkers."
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--beginner",
        action="store_true",
        help="Override the default tone and audience.",
    )
    parser.add_argument(
        "--async-run", action="store_true", help="Use the asynchronous workflow API."
    )
    args = parser.parse_args()
    writer = Agent(
        name="Writer",
        model="openai:gpt-6.1-terra",
        instructions="""\
Write one paragraph for the audience in the supplied settings.
Use the requested tone and word limit. Mention the example in session state.
""",
    )
    workflow = Workflow(
        name="Writing desk",
        steps=[
            Step(name="Prepare", executor=prepare),
            Step(name="Write", agent=writer, max_retries=0),
        ],
        metadata={"project": "tutorials"},
        dependencies={"audience": "developers", "tone": "formal", "max_words": 60},
        session_state={"example": "a function that counts books"},
        add_dependencies_to_context=True,
        add_session_state_to_context=True,
    )
    topic = "Explain type hints in Python."
    style = {"tone": "friendly", "audience": "beginners"} if args.beginner else None
    tags = {"campaign": "onboarding"} if args.beginner else None
    if args.async_run:
        result = asyncio.run(workflow.arun(topic, dependencies=style, metadata=tags))
    else:
        result = workflow.run(topic, dependencies=style, metadata=tags)
    result.raise_for_status()
    print("Run tags", result.metadata)
    print(result.content)
