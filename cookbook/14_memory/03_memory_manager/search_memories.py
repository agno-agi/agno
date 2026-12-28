"""Retrieve the oldest and newest facts. Add --agentic to search by meaning."""

from argparse import ArgumentParser
from time import time

from agno.db.sqlite import SqliteDb
from agno.memory import MemoryManager, UserMemory

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--agentic", action="store_true", help="Ask OpenAI to select relevant memories."
    )
    args = parser.parse_args()

    db = SqliteDb(db_url="sqlite:///:memory:")
    manager = MemoryManager(
        model="openai:gpt-6.1-terra" if args.agentic else None, db=db
    )
    now = int(time())
    # Preserve distinct timestamps even when both records are inserted together.
    db.upsert_memories(
        [
            UserMemory(
                user_id="reader",
                memory="The user hikes on weekends.",
                updated_at=now - 60,
            ),
            UserMemory(
                user_id="reader",
                memory="The user reads science fiction at night.",
                updated_at=now,
            ),
        ],
        preserve_updated_at=True,
    )

    for method in ("first_n", "last_n"):
        results = manager.search_user_memories(
            user_id="reader", limit=1, retrieval_method=method
        )
        print(method, [item.memory for item in results])

    if args.agentic:
        relevant = manager.search_user_memories(
            user_id="reader",
            query="What does the user do on weekends?",
            retrieval_method="agentic",
        )
        print("Agentic search", [item.memory for item in relevant])
