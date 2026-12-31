"""Request cancellation from a timer while a story streams to the console."""

from threading import Timer
from uuid import uuid4

from agno.agent import Agent
from agno.run.agent import (
    RunCancelledEvent,
    RunCompletedEvent,
    RunContentEvent,
    RunErrorEvent,
)


def tell_story(agent: Agent, run_id: str) -> None:
    outcome = None
    for event in agent.run(
        "Write a short story about a dragon learning to code.",
        run_id=run_id,
        stream=True,
        stream_events=True,
    ):
        if isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
        elif isinstance(event, RunCancelledEvent):
            outcome = "The run was cancelled."
        # A cancelled run also emits RunCompleted to close the stream.
        elif isinstance(event, RunCompletedEvent) and outcome is None:
            outcome = "The story finished before cancellation took effect."
        elif isinstance(event, RunErrorEvent):
            raise RuntimeError(f"Story generation failed: {event.content}")

    if not outcome:
        raise RuntimeError("The stream ended without a final event.")
    print("\n" + outcome)


if __name__ == "__main__":
    agent = Agent(model="openai:gpt-6.1-terra")
    run_id = str(uuid4())
    print("Requesting cancellation in three seconds for run", run_id)

    timer = Timer(3, agent.cancel_run, args=(run_id,))
    timer.start()
    try:
        tell_story(agent, run_id)
    finally:
        # A quick response can finish before the timer fires.
        timer.cancel()
        timer.join()
