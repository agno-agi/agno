"""Use the memory store created by learning=True without making a model request."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb

agent = Agent(
    model="openai:gpt-6.1-terra",
    db=SqliteDb(db_url="sqlite:///:memory:"),
    learning=True,
)

if __name__ == "__main__":
    learning = agent.learning_machine
    print("Default stores", list(learning.stores))
    learning.user_memory_store.add_memory(
        user_id="charlie", memory="Prefers diagrams when learning a new concept."
    )

    # The same agent can build different contexts for two users.
    print("Charlie", learning.build_context(user_id="charlie"))
    print("Sam", learning.build_context(user_id="sam") or "No memories yet.")
