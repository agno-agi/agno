"""Save a preferred name and ask for it again in a new session."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import (
    LearningMachine,
    LearningMode,
    UserProfileConfig,
    UserProfileStore,
)

if __name__ == "__main__":
    learning = LearningMachine(
        user_profile=UserProfileConfig(mode=LearningMode.AGENTIC),
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        learning=learning,
    )
    user_id = "workshop-guest"
    first = agent.run(
        "My name is Alexandra. Please save Alex as my preferred name.",
        user_id=user_id,
        session_id="registration",
    )
    first.raise_for_status()

    store = learning.user_profile_store
    if not isinstance(store, UserProfileStore):
        raise RuntimeError("Enable the user profile store to save a name.")
    profile = store.get(user_id=user_id)
    if not profile or not profile.preferred_name:
        raise RuntimeError("The agent did not save a preferred name.")
    print("Saved preferred name:", profile.preferred_name)

    agent.print_response(
        "What should my name badge say?",
        user_id=user_id,
        session_id="arrival",
        stream=True,
    )
