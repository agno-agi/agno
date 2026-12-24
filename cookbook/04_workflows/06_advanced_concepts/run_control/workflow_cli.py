"""Start a workflow conversation in a terminal or run once in a pipeline."""

import os
import sys

from agno.agent import Agent
from agno.workflow import Step, Workflow

if __name__ == "__main__":
    planner = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Write a short rollout checklist for the requested change.
Include a step for deciding when to roll back.
""",
    )
    workflow = Workflow(
        name="Release checklist",
        steps=[Step(name="Plan", agent=planner)],
    )

    prompt = os.getenv("WORKFLOW_CLI_PROMPT", "Add dark mode to a dashboard")
    if sys.stdin.isatty():
        print("Enter another change to plan. Type exit or quit to stop.")
        workflow.cli_app(
            input=prompt,
            stream=True,
            user="Developer",
            emoji="",
            exit_on=["exit", "quit"],
        )
    else:
        workflow.print_response(input=prompt, stream=True)
