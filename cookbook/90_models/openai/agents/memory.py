"""Compare what the agent remembers about a rider with its summary of the trip."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=InMemoryDb(),
        user_id="sam",
        session_id="bike-trip",
        update_memory_on_run=True,
        enable_session_summaries=True,
    )
    for note in (
        "I prefer cycling routes away from busy roads. Suggest a route type.",
        "Today's ride starts at 9 am by the library. Summarize my plan.",
    ):
        reply = agent.run(note)
        reply.raise_for_status()
        print(reply.content)

        memories = agent.get_user_memories(user_id="sam") or []
        print("Rider preferences", [entry.memory for entry in memories])
        summary = agent.get_session_summary(session_id="bike-trip")
        print("Trip summary", summary.summary if summary else "No summary yet.")
