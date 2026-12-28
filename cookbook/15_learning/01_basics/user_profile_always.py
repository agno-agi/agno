"""Introduce yourself and inspect the preferred name extracted automatically."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import LearningMachine, LearningMode, UserProfileConfig

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/learning/01_1a_user_profile_always.db")
    user_id = "alice@example.com"
    learning = LearningMachine(user_profile=UserProfileConfig(mode=LearningMode.ALWAYS))
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        learning=learning,
    )

    for session_id, message in (
        ("session_1", "Hi! I'm Alice Chen, but please call me Ali."),
        ("session_2", "What should you call me?"),
    ):
        print(message)
        result = agent.run(message, user_id=user_id, session_id=session_id)
        result.raise_for_status()
        print(result.content)
        profile = learning.recall(user_id=user_id).get("user_profile")
        print("Saved profile", profile.to_dict() if profile else "No profile yet.")
