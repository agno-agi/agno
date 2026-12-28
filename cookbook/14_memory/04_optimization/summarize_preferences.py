"""Preview a summary of saved preferences and compare token counts."""

from agno.db.sqlite import SqliteDb
from agno.memory import MemoryManager, SummarizeStrategy, UserMemory

if __name__ == "__main__":
    manager = MemoryManager(
        model="openai:gpt-6.1-terra", db=SqliteDb(db_url="sqlite:///:memory:")
    )
    for fact in (
        "The user practices piano for half an hour each morning before work.",
        "The user recently started playing classical piano pieces.",
        "The user wants to learn jazz piano after mastering classical basics.",
        "The user prefers piano lessons with short exercises they can finish before work.",
    ):
        manager.add_user_memory(memory=UserMemory(memory=fact), user_id="pianist")

    strategy = SummarizeStrategy()
    original = manager.get_user_memories(user_id="pianist") or []
    print("Original tokens", strategy.count_tokens(original))
    for item in original:
        print(item.memory)

    preview = manager.optimize_memories(
        user_id="pianist", strategy=strategy, apply=False
    )
    print("Summary tokens", strategy.count_tokens(preview))
    for item in preview:
        print(item.memory)
