"""Let a team decide when to save a preference and recall it in a new session."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.memory import MemoryManager
from agno.team import Team

guide = Agent(
    name="Guide",
    id="guide",
    model="openai:gpt-6.1-terra",
    role="Suggest a weekend activity that suits the visitor's hobby.",
)

team = Team(
    model="openai:gpt-6.1-terra",
    members=[guide],
    db=InMemoryDb(),
    memory_manager=MemoryManager(model="openai:gpt-6.1-terra"),
    enable_agentic_memory=True,
    add_memories_to_context=True,
    instructions="""\
When asked to remember a hobby, use update_user_memory.
For recommendations, tell the guide which hobby the visitor enjoys.
""",
)

if __name__ == "__main__":
    team.print_response(
        "Remember that I enjoy birdwatching.", user_id="sam", session_id="intro"
    )
    memories = team.get_user_memories(user_id="sam")
    if not memories:
        print("No preference was saved.")
    for memory in memories or []:
        print("Saved", memory.memory)

    team.print_response(
        "What should I do this weekend?", user_id="sam", session_id="weekend"
    )
