"""Save one user's research preferences and recall them in a new session."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb


def build_memory_agent() -> Agent:
    return Agent(
        name="Agent with Memory",
        model="openai:gpt-6.1-terra",
        db=SqliteDb(
            id="quickstart-memory-db", db_file="tmp/quickstart/openai/memory.db"
        ),
        enable_agentic_memory=True,
        instructions="""Remember research preferences when the user asks.
Use their saved preferences to format future reports.""",
    )


if __name__ == "__main__":
    agent = build_memory_agent()
    user = "researcher"
    note = agent.run(
        "Remember that I track semiconductor companies and prefer two bullet points.",
        user_id=user,
        session_id=str(uuid4()),
    )
    note.raise_for_status()
    memories = agent.get_user_memories(user_id=user)
    if not memories:
        raise SystemExit(
            "No preference was saved. Try asking the agent to remember it again."
        )
    for memory in memories:
        print("Saved preference", memory.memory)

    answer = agent.run(
        "Which sector should my next report cover and how should it be formatted?",
        user_id=user,
        session_id=str(uuid4()),
    )
    answer.raise_for_status()
    print(answer.content)
