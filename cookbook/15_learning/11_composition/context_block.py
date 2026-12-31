"""Add a read-only snapshot of a saved preference to the agent's context."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import LearningMachine, LearningMode, UserMemoryConfig
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    db = SqliteDb(db_url="sqlite:///:memory:")

    learning = LearningMachine(
        db=db,
        model=OpenAIResponses(id="gpt-6.1-terra"),
        user_memory=UserMemoryConfig(mode=LearningMode.AGENTIC),
    )

    USER_ID = "composer@example.com"

    # Seed a memory through the data API so the read-only agent has something to see
    store = learning.user_memory_store
    store.add_memory(
        user_id=USER_ID, memory="Prefers conclusions first, then supporting detail"
    )

    context = learning.build_context(user_id=USER_ID)
    print(context)
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        additional_context=context,
        user_id=USER_ID,
    )

    agent.print_response("Summarize why teams adopt vector databases.", stream=True)
