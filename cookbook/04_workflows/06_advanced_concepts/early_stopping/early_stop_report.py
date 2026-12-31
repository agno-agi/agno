"""Validate registrations before asking a model for a report. Try --guests 24."""

import argparse

from agno.agent import Agent
from agno.workflow import Step, StepInput, StepOutput, Workflow


def validate_registrations(step_input: StepInput) -> StepOutput:
    guests = int(str(step_input.input))
    if guests < 1:
        return StepOutput(content="No registrations to summarize.", stop=True)
    return StepOutput(
        content=f"{guests} guests registered for a workshop with 30 seats."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--guests", type=int, default=0)
    args = parser.parse_args()

    reporter = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Summarize the registration count for the workshop host in a single sentence.
Mention the number of empty seats or the number of extra seats needed.""",
    )
    workflow = Workflow(
        name="Registration report",
        steps=[
            Step(name="Validate", executor=validate_registrations),
            Step(name="Report", agent=reporter),
        ],
    )

    result = workflow.run(str(args.guests))
    print(result.content)
