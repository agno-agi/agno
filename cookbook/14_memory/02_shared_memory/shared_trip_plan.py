"""Let a second agent continue a session using both history and saved preferences."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/shared_trip.db")
    planner = Agent(
        name="Planner",
        model="openai:gpt-6.1-terra",
        instructions="""\
Suggest two activities that fit the traveler's preferences.
""",
        db=db,
        add_history_to_context=True,
        update_memory_on_run=True,
    )
    editor = Agent(
        name="Editor",
        model="openai:gpt-6.1-terra",
        instructions="""\
Turn earlier suggestions into a concise plan.
""",
        db=db,
        add_history_to_context=True,
        update_memory_on_run=True,
    )

    user_id = f"traveler-{uuid4()}"
    session_id = str(uuid4())
    planner.print_response(
        "I love short mountain hikes. Suggest two activities near Denver.",
        session_id=session_id,
        user_id=user_id,
        stream=True,
    )
    editor.print_response(
        "Which of those two suggestions best fits my hobby? Give me a morning plan.",
        session_id=session_id,
        user_id=user_id,
        stream=True,
    )
    planner.print_response(
        "Summarize the plan we settled on.",
        session_id=session_id,
        user_id=user_id,
        stream=True,
    )
    memories = planner.get_user_memories(user_id=user_id) or []
    print("Saved preferences", [item.memory for item in memories])
