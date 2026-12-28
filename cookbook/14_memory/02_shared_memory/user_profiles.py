"""Ask three people the same follow-up in new sessions and compare their memories."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_file="tmp/weekend_chat.db"),
        update_memory_on_run=True,
    )

    run_id = uuid4().hex
    profiles = {
        "Mark": "I collect manga and love puzzle games.",
        "John": "I love hiking in the mountains.",
        "Jane": "I enjoy strength training at the gym.",
    }
    for name, preference in profiles.items():
        user_id = f"{run_id}-{name}"
        agent.print_response(
            preference, user_id=user_id, session_id=f"{user_id}-intro", stream=True
        )

    for name in profiles:
        user_id = f"{run_id}-{name}"
        memories = agent.get_user_memories(user_id=user_id) or []
        print(name, [item.memory for item in memories])
        agent.print_response(
            "Suggest a weekend activity that fits my interests.",
            user_id=user_id,
            session_id=f"{user_id}-weekend",
            stream=True,
        )
