"""Share a preference in one session and see what the agent recalls in another."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb

agent = Agent(
    model="openai:gpt-6.1-terra",
    db=SqliteDb(db_file="tmp/learning.db"),
    learning=True,
)

if __name__ == "__main__":
    user_id = "alice@example.com"

    agent.print_response(
        "My name is Alice Chen. Please call me Ali. "
        "I work as a research scientist and prefer concise answers.",
        user_id=user_id,
        session_id="introduction",
        stream=True,
    )

    # Inspect what the agent saved about Alice.
    agent.learning_machine.user_profile_store.print(user_id=user_id)
    agent.learning_machine.user_memory_store.print(user_id=user_id)

    # Start a new conversation with the same user.
    agent.print_response(
        "What do you know about me?",
        user_id=user_id,
        session_id="follow-up",
        stream=True,
    )
