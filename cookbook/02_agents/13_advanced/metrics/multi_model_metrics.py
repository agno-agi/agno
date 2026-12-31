"""Compare the tokens used to reply with the tokens used to save a memory."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.memory.manager import MemoryManager

if __name__ == "__main__":
    db = InMemoryDb()
    agent = Agent(
        model="openai:gpt-6.1-terra",
        memory_manager=MemoryManager(model="openai:gpt-5.4-mini", db=db),
        update_memory_on_run=True,
        db=db,
    )
    result = agent.run(
        "I prefer short project updates with deadlines first.",
        user_id="sample-reader",
    )
    result.raise_for_status()
    print(result.content)
    memories = agent.get_user_memories(user_id="sample-reader")
    print("Saved memories:", len(memories or []))
    if not result.metrics or not (result.metrics.details or {}).get("memory_model"):
        print("No memory model usage was recorded.")
    if result.metrics:
        print("Run tokens:", result.metrics.total_tokens)
        for role, models in (result.metrics.details or {}).items():
            for model in models:
                print(role, model.id, model.total_tokens)
