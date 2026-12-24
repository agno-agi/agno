"""Preview a custom strategy that keeps the two most recently updated facts."""

from time import time

from agno.db.sqlite import SqliteDb
from agno.memory import MemoryManager, MemoryOptimizationStrategy, UserMemory
from agno.models.base import Model


class RecentOnlyStrategy(MemoryOptimizationStrategy):
    def __init__(self, keep_count: int = 2):
        self.keep_count = keep_count

    def optimize(self, memories: list[UserMemory], model: Model) -> list[UserMemory]:
        newest_first = sorted(
            memories,
            key=lambda item: item.updated_at or item.created_at or 0,
            reverse=True,
        )
        return newest_first[: self.keep_count]

    async def aoptimize(
        self, memories: list[UserMemory], model: Model
    ) -> list[UserMemory]:
        return self.optimize(memories, model)


if __name__ == "__main__":
    db = SqliteDb(db_url="sqlite:///:memory:")
    manager = MemoryManager(model="openai:gpt-6.1-terra", db=db)
    now = int(time())
    db.upsert_memories(
        [
            UserMemory(
                user_id="student",
                memory="Started learning Python.",
                updated_at=now - 120,
            ),
            UserMemory(
                user_id="student",
                memory="Finished a neural networks course.",
                updated_at=now - 60,
            ),
            UserMemory(
                user_id="student", memory="Building a text classifier.", updated_at=now
            ),
        ],
        preserve_updated_at=True,
    )

    strategy = RecentOnlyStrategy(keep_count=2)
    original = manager.get_user_memories(user_id="student") or []
    preview = manager.optimize_memories(
        user_id="student", strategy=strategy, apply=False
    )
    print("Original tokens", strategy.count_tokens(original))
    print("Preview tokens", strategy.count_tokens(preview))
    for item in preview:
        print(item.memory)
