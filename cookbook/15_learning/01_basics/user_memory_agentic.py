"""Ask the agent to remember a language preference and apply it later."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import LearningMachine, LearningMode, UserMemoryConfig

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/learning/01_2b_user_memory_agentic.db")
    user_id = "bob@example.com"
    learning = LearningMachine(user_memory=UserMemoryConfig(mode=LearningMode.AGENTIC))
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        learning=learning,
    )

    for session_id, message in (
        ("session_1", "Remember that I prefer Rust over Go for backend work."),
        ("session_2", "Which language should I use for a small backend project?"),
    ):
        print(message)
        result = agent.run(message, user_id=user_id, session_id=session_id)
        result.raise_for_status()
        print(result.content)
        print("Tools used", [tool.tool_name for tool in result.tools or []])
        memories = learning.recall(user_id=user_id).get("user_memory")
        print(memories.get_memories_text() if memories else "No saved preferences yet.")
