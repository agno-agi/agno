"""Save a weekend preference and retrieve it through a fresh database connection."""

from argparse import ArgumentParser
from contextlib import closing
from os import getenv
from uuid import uuid4

from agno.agent import Agent
from agno.db.base import BaseDb
from agno.memory import MemoryManager, UserMemory


def open_database(backend: str) -> BaseDb:
    if backend == "sqlite":
        from agno.db.sqlite import SqliteDb

        return SqliteDb(db_file="tmp/weekend_profile.db")

    variable = f"MEMORY_{backend.upper()}_URL"
    url = getenv(variable)
    if not url:
        raise SystemExit(f"Set {variable} to a dedicated demo database URL.")

    if backend == "postgres":
        from agno.db.postgres import PostgresDb

        return PostgresDb(db_url=url, db_schema="cookbook_memory")
    if backend == "mongodb":
        from agno.db.mongo import MongoDb

        return MongoDb(db_url=url, db_name="cookbook_memory")
    if backend == "redis":
        from agno.db.redis import RedisDb

        return RedisDb(db_url=url, db_prefix="cookbook_memory")
    raise ValueError(f"Unknown backend {backend}")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--backend",
        choices=["sqlite", "postgres", "mongodb", "redis"],
        default="sqlite",
    )
    parser.add_argument(
        "--ask",
        action="store_true",
        help="Send the saved preference to OpenAI for a suggestion.",
    )
    args = parser.parse_args()
    user_id = f"player-{uuid4()}"

    # Write a known fact so you can check storage independently of model behavior.
    with closing(open_database(args.backend)) as writer:
        manager = MemoryManager(db=writer)
        memory_id = manager.add_user_memory(
            user_id=user_id,
            memory=UserMemory(memory="The user plays basketball on weekends."),
        )
        if not memory_id:
            raise RuntimeError("Could not save the preference.")
        print("Saved for", user_id)

    with closing(open_database(args.backend)) as reader:
        manager = MemoryManager(db=reader)
        saved = manager.get_user_memory(memory_id=memory_id, user_id=user_id)
        if saved is None:
            raise RuntimeError("Could not retrieve the saved preference.")
        print("Read back", saved.memory)

        if args.ask:
            agent = Agent(
                model="openai:gpt-6.1-terra",
                db=reader,
                add_memories_to_context=True,
            )
            agent.print_response(
                "Suggest a weekend activity based on my interests.",
                user_id=user_id,
                stream=True,
            )
