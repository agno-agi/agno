"""Read the memories and summary delivered by a streaming agent run."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.run.agent import (
    MemoryUpdateCompletedEvent,
    RunContentEvent,
    RunErrorEvent,
    SessionSummaryCompletedEvent,
)

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=InMemoryDb(),
        user_id="riley",
        update_memory_on_run=True,
        enable_session_summaries=True,
    )
    for event in agent.run(
        "I prefer train journeys with no transfers. What should I check before booking?",
        stream=True,
        stream_events=True,
    ):
        if isinstance(event, RunErrorEvent):
            raise SystemExit(event.content or "The request failed.")
        if isinstance(event, RunContentEvent):
            print(event.content or "", end="", flush=True)
        elif isinstance(event, MemoryUpdateCompletedEvent):
            print("\nSaved memories", [entry.memory for entry in event.memories or []])
        elif isinstance(event, SessionSummaryCompletedEvent) and event.session_summary:
            print("\nSession summary", event.session_summary.summary)
    print()
