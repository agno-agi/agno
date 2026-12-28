"""Measure reasoning content in a run and the final stream event."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.run.agent import (
    RunCancelledEvent,
    RunCompletedEvent,
    RunContentEvent,
    RunErrorEvent,
)
from agno.tools.reasoning import ReasoningTools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--separate-stage",
        action="store_true",
        help="Use a separate reasoning model before GPT-4.1 instead of tools.",
    )
    if parser.parse_args().separate_stage:
        agent = Agent(
            model=OpenAIResponses(id="gpt-4.1"),
            reasoning_model=OpenAIResponses(
                id="gpt-6.1-terra", reasoning_effort="medium", reasoning_summary="auto"
            ),
        )
        question = "Check the sum of the integers from 1 to 10."
    else:
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[ReasoningTools(add_instructions=True)],
        )
        question = "Use the tools to check the sum of the integers from 1 to 10."

    print("Single response")
    response = agent.run(question)
    response.raise_for_status()
    print(response.content)
    print("Reasoning characters returned:", len(response.reasoning_content or ""))

    print("Streamed response")
    for event in agent.run(question, stream=True, stream_events=True):
        if isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)
        if isinstance(event, RunCancelledEvent):
            raise RuntimeError(event.reason)
        if isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
        if isinstance(event, RunCompletedEvent):
            print(
                "\nReasoning characters returned:", len(event.reasoning_content or "")
            )
            break
    else:
        raise RuntimeError("The stream ended without a completion event.")
