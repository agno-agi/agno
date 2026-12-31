"""Compare a note stored directly with facts extracted from a conversation."""

from argparse import ArgumentParser

from _store import memory_store
from agno.memory import MemoryManager, UserMemory
from agno.models.message import Message

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--server",
        action="store_true",
        help="Write to a disposable SurrealDB server on port 8000.",
    )
    args = parser.parse_args()

    with memory_store(server=args.server) as db:
        manager = MemoryManager(model="openai:gpt-6.1-terra", db=db)
        manager.add_user_memory(
            memory=UserMemory(
                memory="John photographs landscapes.", topics=["photography"]
            ),
            user_id="john",
        )
        manager.create_user_memories(
            messages=[
                Message(role="user", content="I joined a chess club."),
                Message(role="assistant", content="When do you play?"),
                Message(role="user", content="Every Saturday morning at the library."),
            ],
            user_id="jane",
        )
        for user in ("john", "jane"):
            notes = manager.get_user_memories(user_id=user)
            if not notes:
                raise SystemExit(
                    f"No memories were saved for {user}. Check the database and model output."
                )
            print(user, [note.memory for note in notes])
