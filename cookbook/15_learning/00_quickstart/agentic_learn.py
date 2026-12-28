"""Let the agent choose which profile fields and preferences to save."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import (
    LearningMachine,
    LearningMode,
    UserMemoryConfig,
    UserProfileConfig,
)

db = SqliteDb(db_file="tmp/learning/00_02_agentic_learn.db")

agent = Agent(
    model="openai:gpt-6.1-terra",
    db=db,
    learning=LearningMachine(
        user_profile=UserProfileConfig(mode=LearningMode.AGENTIC),
        user_memory=UserMemoryConfig(mode=LearningMode.AGENTIC),
    ),
)

if __name__ == "__main__":
    user_id = "alice2@example.com"

    print("First session: share a preference")
    agent.print_response(
        "My name is Alice Chen. Please call me Ali. I work as a research scientist. "
        "I prefer concise answers.",
        user_id=user_id,
        session_id="session_1",
        stream=True,
    )
    lm = agent.learning_machine
    lm.user_profile_store.print(user_id=user_id)
    lm.user_memory_store.print(user_id=user_id)

    print("Second session: check what was saved")
    agent.print_response(
        "What do you know about me?",
        user_id=user_id,
        session_id="session_2",
        stream=True,
    )
