"""Compare two memory policies on the same note using separate user IDs."""

from argparse import ArgumentParser

from _store import memory_store
from agno.memory import MemoryManager

NOTE = """\
I want to study astronomy and the history of the universe.
I also play chess on weekends and collect postcards.
"""

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--claude", action="store_true", help="Use Claude for the default policy."
    )
    args = parser.parse_args()

    with memory_store() as db:
        academic = MemoryManager(
            db=db,
            model="openai:gpt-6.1-terra",
            memory_capture_instructions="""\
Save only academic subjects the user wants to study.
Leave out hobbies and other personal interests.
""",
        )
        general = MemoryManager(
            db=db,
            model="anthropic:claude-sonnet-4-6"
            if args.claude
            else "openai:gpt-6.1-terra",
        )
        for user, manager in [("academic", academic), ("general", general)]:
            manager.create_user_memories(message=NOTE, user_id=user)
            notes = manager.get_user_memories(user_id=user)
            if not notes:
                raise SystemExit(
                    f"No memories were saved for {user}. Check the model output."
                )
            print(user, [note.memory for note in notes])
