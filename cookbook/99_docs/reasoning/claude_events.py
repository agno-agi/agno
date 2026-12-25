"""Inspect the events from a Claude reasoning stage and its final answer."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.anthropic import Claude
from agno.run.agent import (
    ReasoningContentDeltaEvent,
    RunCancelledEvent,
    RunContentEvent,
    RunErrorEvent,
)

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--events", action="store_true", help="Count the reasoning characters returned."
    )
    args = parser.parse_args()

    agent = Agent(
        reasoning_model=Claude(
            id="claude-sonnet-4-6", thinking={"type": "enabled", "budget_tokens": 1024}
        ),
        model=Claude(id="claude-sonnet-4-6"),
    )
    prompt = "What is 25 times 37? Include a quick arithmetic check."

    if args.events:
        characters = 0
        for event in agent.run(prompt, stream=True, stream_events=True):
            if isinstance(event, RunErrorEvent):
                raise RuntimeError(event.content)
            if isinstance(event, RunCancelledEvent):
                raise RuntimeError(event.reason)
            if isinstance(event, ReasoningContentDeltaEvent):
                characters += len(event.reasoning_content or "")
            if isinstance(event, RunContentEvent) and event.content:
                print(event.content, end="", flush=True)
        print("\nReasoning characters returned:", characters)
    else:
        agent.print_response(
            prompt, stream=True, stream_events=True, show_full_reasoning=True
        )
