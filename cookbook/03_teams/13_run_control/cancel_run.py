"""Request cancellation from a timer and read the parent team's terminal event."""

from threading import Timer
from uuid import uuid4

from agno.agent import Agent
from agno.team import Team, TeamRunEvent

writer = Agent(
    name="Writer",
    id="writer",
    model="openai:gpt-6.1-terra",
    role="Write a short story with a surprise ending.",
)
editor = Agent(
    name="Editor",
    id="editor",
    model="openai:gpt-6.1-terra",
    role="Suggest a stronger ending for the draft.",
)
team = Team(
    model="openai:gpt-6.1-terra",
    members=[writer, editor],
    instructions="Ask Writer for a draft and Editor for feedback. Return the revised story.",
)


def request_stop(run_id: str) -> None:
    print("Cancellation request accepted", team.cancel_run(run_id))


if __name__ == "__main__":
    run_id = str(uuid4())
    timer = Timer(2, request_stop, args=(run_id,))
    outcome: str | None = None
    try:
        for event in team.run(
            "Tell a story about a dragon learning to code.",
            run_id=run_id,
            stream=True,
            stream_events=True,
        ):
            if event.run_id != run_id:
                continue
            if event.event == TeamRunEvent.run_started:
                timer.start()
            # A cancellation can be followed by a completion event during cleanup.
            elif outcome is None and event.event in (
                TeamRunEvent.run_cancelled,
                TeamRunEvent.run_completed,
                TeamRunEvent.run_error,
                TeamRunEvent.run_paused,
            ):
                outcome = event.event
    finally:
        timer.cancel()
    print("Team outcome", outcome or "No terminal event received")
