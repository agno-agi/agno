"""Route a reader's question to a specialist before editing the answer."""

import re
from argparse import ArgumentParser

from agno.agent import Agent
from agno.workflow import Router, Step, StepInput, Workflow
from agno.workflow.router import WorkflowSteps


def specialist(name: str, instructions: str) -> Step:
    agent = Agent(model="openai:gpt-6.1-terra", instructions=instructions)
    return Step(name=name, agent=agent)


technology = specialist("Technology", "Explain the technology with a small example.")
history = specialist("History", "Explain the historical setting and its significance.")
general = specialist("General", "Give a concise answer for a curious reader.")


def choose_desk(step_input: StepInput) -> WorkflowSteps:
    words = set(re.findall(r"\w+", str(step_input.input).lower()))
    if words & {"api", "apis", "code", "software"}:
        desk = technology
    elif words & {"history", "ancient", "century"}:
        desk = history
    else:
        desk = general
    print("Selected:", desk.name)
    return [desk]


answers = Workflow(
    name="Reader questions",
    steps=[
        Router(
            name="Desk", selector=choose_desk, choices=[technology, history, general]
        )
    ],
)
editor = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""Edit the specialist's answer for a newsletter.
Keep the key facts and use at most three sentences.""",
)
newsletter = Workflow(
    name="Newsletter",
    steps=[Step(name="Answer", workflow=answers), Step(name="Edit", agent=editor)],
)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("question", nargs="?", default="How do REST APIs work?")
    args = parser.parse_args()
    result = newsletter.run(args.question)
    result.raise_for_status()
    print(result.content)
