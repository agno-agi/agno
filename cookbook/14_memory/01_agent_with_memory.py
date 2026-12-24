"""Remember a weekend hobby across sessions, then inspect a correction."""

from argparse import ArgumentParser
from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--without-context",
        action="store_true",
        help="Keep saving facts but omit them from the agent's prompt.",
    )
    args = parser.parse_args()
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_file="tmp/weekend_memory.db"),
        update_memory_on_run=True,
        add_memories_to_context=not args.without_context,
    )

    # Start a separate profile on each run without clearing anyone's memories.
    user_id = f"weekend-{uuid4()}"
    print(f"Profile {user_id}")
    agent.print_response(
        "I go hiking in the mountains every Saturday.",
        user_id=user_id,
        session_id=f"{user_id}-first",
        stream=True,
    )
    agent.print_response(
        "Which activity do I usually do on Saturdays?",
        user_id=user_id,
        session_id=f"{user_id}-second",
        stream=True,
    )
    memories = agent.get_user_memories(user_id=user_id) or []
    print("Before the correction", [item.memory for item in memories])
    agent.print_response(
        "I stopped hiking. I play soccer on Saturdays now.",
        user_id=user_id,
        session_id=f"{user_id}-second",
        stream=True,
    )
    memories = agent.get_user_memories(user_id=user_id) or []
    print("After the correction", [item.memory for item in memories])
