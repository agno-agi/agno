"""Choose whether to show agent events alongside workflow and step events."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.workflow import Step, Workflow

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--include-agent", action="store_true", help="Show the agent's content events."
    )
    options = parser.parse_args()

    explainer = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Explain the concept in one sentence.
Include a short Python example.
""",
    )
    workflow = Workflow(
        name="Python tutor",
        steps=[Step(name="Explain", agent=explainer)],
        stream_executor_events=options.include_agent,
    )

    for event in workflow.run("What is a list?", stream=True, stream_events=True):
        print(event.event)
