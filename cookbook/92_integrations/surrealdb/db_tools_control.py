"""Let an agent save, recall and update a hiking partner's hobbies."""

from _store import memory_store
from agno.agent import Agent
from agno.memory import MemoryManager

if __name__ == "__main__":
    with memory_store() as db:
        manager = MemoryManager(
            db=db,
            model="openai:gpt-6.1-terra",
            add_memories=True,
            update_memories=True,
            delete_memories=False,
        )
        agent = Agent(
            model="openai:gpt-6.1-terra",
            db=db,
            memory_manager=manager,
            enable_agentic_memory=True,
            instructions="""\
Use the memory tool to save or correct a hobby when asked.
When recalling hobbies, report only the current ones.
""",
        )
        agent.print_response(
            "Remember that I enjoy hiking and photography.", user_id="john", stream=True
        )
        agent.print_response("What are my hobbies?", user_id="john", stream=True)
        agent.print_response(
            "Replace photography with rock climbing. I still enjoy hiking.",
            user_id="john",
            stream=True,
        )
        notes = manager.get_user_memories(user_id="john")
        if not notes:
            raise SystemExit(
                "No hobbies were stored. Check whether the agent used the memory tool."
            )
        print("After the update:", [note.memory for note in notes])
