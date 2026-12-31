"""Check whether a preference carries over to another thread for the same customer."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.memory import MemoryManager

if __name__ == "__main__":
    db = InMemoryDb()
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        memory_manager=MemoryManager(
            db=db,
            model="openai:gpt-6.1-terra",
            memory_capture_instructions="Save only the preferred time of day for workshops.",
        ),
        update_memory_on_run=True,
        add_memories_to_context=True,
        add_history_to_context=True,
        num_history_runs=5,
        instructions="""\
Use a saved workshop preference when available.
If no preference is saved, ask the customer for one.
""",
    )
    for customer, thread, message in [
        ("maya", "maya-first", "I prefer morning workshops."),
        ("maya", "maya-next", "When would I like my workshop?"),
        ("leo", "leo-first", "When would I like my workshop?"),
    ]:
        result = agent.run(message, user_id=customer, session_id=thread)
        result.raise_for_status()
        print(thread, result.content)
        memories = agent.get_user_memories(user_id=customer) or []
        print("Saved for", customer, [item.memory for item in memories])
