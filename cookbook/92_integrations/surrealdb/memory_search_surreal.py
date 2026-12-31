"""Compare the oldest and newest memories with a model-selected result."""

from argparse import ArgumentParser
from time import sleep

from _store import memory_store
from agno.memory import MemoryManager, UserMemory

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--agentic", action="store_true", help="Ask OpenAI to choose a memory."
    )
    args = parser.parse_args()

    with memory_store() as db:
        manager = MemoryManager(model="openai:gpt-6.1-terra", db=db)
        manager.add_user_memory(
            memory=UserMemory(memory="The user hikes on weekends."), user_id="john"
        )
        # SurrealDB records the update time. Agno compares whole seconds.
        sleep(1)
        manager.add_user_memory(
            memory=UserMemory(memory="The user reads science fiction at night."),
            user_id="john",
        )
        for method in ("first_n", "last_n"):
            matches = manager.search_user_memories(
                user_id="john", limit=1, retrieval_method=method
            )
            print(method, [item.memory for item in matches])

        if args.agentic:
            matches = manager.search_user_memories(
                user_id="john",
                query="What does John like to do on weekends?",
                retrieval_method="agentic",
                limit=1,
            )
            print("Weekend activity:", [item.memory for item in matches])
