"""Give the agent learning tools directly and inspect the resulting context."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import LearningMachine, LearningMode, UserMemoryConfig
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/learning/11_basic.db")

    learning = LearningMachine(
        db=db,
        model=OpenAIResponses(id="gpt-6.1-terra"),
        user_memory=UserMemoryConfig(mode=LearningMode.AGENTIC),
        entity_memory=True,
    )

    USER_ID = "composer@example.com"

    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[*learning.get_tools(user_id=USER_ID)],
        instructions=f"""\
You are a research assistant.
{learning.instructions()}
""",
        user_id=USER_ID,
    )

    agent.print_response(
        "Remember that I prefer sources with primary data, and track the "
        "Meridian project - Priya runs it.",
        stream=True,
    )

    print("Guidance and saved data")
    print(learning.instructions())
    print(learning.build_context(user_id=USER_ID, message="what about meridian?"))
