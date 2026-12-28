"""Use a memory manager to extract preferences automatically after team runs."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.memory import MemoryManager
from agno.team import Team

planner = Agent(
    name="Planner",
    id="planner",
    model="openai:gpt-6.1-terra",
    role="Suggest a short outing based on a visitor's interests.",
)

team = Team(
    model="openai:gpt-6.1-terra",
    members=[planner],
    db=InMemoryDb(),
    memory_manager=MemoryManager(model="openai:gpt-6.1-terra"),
    update_memory_on_run=True,
    add_memories_to_context=True,
    instructions="""\
Acknowledge a new visitor's interests.
When asked for ideas, give the planner the visitor's interests.
""",
)

if __name__ == "__main__":
    team.print_response("I like mountain hikes.", user_id="sam", session_id="intro")
    memories = team.get_user_memories(user_id="sam")
    if not memories:
        print("No preference was saved.")
    for memory in memories or []:
        print("Saved", memory.memory)

    team.print_response(
        "Suggest a Saturday outing.", user_id="sam", session_id="saturday"
    )
