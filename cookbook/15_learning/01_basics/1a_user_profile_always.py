"""Introduce yourself and inspect the name saved by automatic profile extraction."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import LearningMachine, LearningMode, UserProfileConfig

db = SqliteDb(db_file="tmp/learning/01_1a_user_profile_always.db")

# Automatic extraction runs alongside the response.
agent = Agent(
    model="openai:gpt-6.1-terra",
    db=db,
    learning=LearningMachine(user_profile=UserProfileConfig(mode=LearningMode.ALWAYS)),
)


if __name__ == "__main__":
    user_id = "alice@example.com"

    agent.print_response(
        "Hi! I'm Alice Chen, but please call me Ali.",
        user_id=user_id,
        session_id="session_1",
        stream=True,
    )
    agent.learning_machine.user_profile_store.print(user_id=user_id)

    agent.print_response(
        "What's my name again?",
        user_id=user_id,
        session_id="session_2",
        stream=True,
    )
    agent.learning_machine.user_profile_store.print(user_id=user_id)
