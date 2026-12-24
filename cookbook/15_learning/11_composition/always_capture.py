"""Capture a profile and preferences with a post-run hook."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import LearningMachine
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/learning/11_always_capture.db")

    learning = LearningMachine(
        db=db,
        model=OpenAIResponses(id="gpt-6.1-terra"),
        user_profile=True,
        user_memory=True,
    )

    USER_ID = "composer@example.com"

    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        post_hooks=[learning.capture_hook()],
        user_id=USER_ID,
    )

    agent.print_response(
        "I'm Dana, a data engineer in Lisbon. I mostly work on our ClickHouse pipelines.",
        stream=True,
    )

    # Wait for the final background capture before inspecting the stores.
    agent.background_executor.shutdown(wait=True)
    print("Captured profile and preferences")
    learning.user_profile_store.print(user_id=USER_ID)
    learning.user_memory_store.print(user_id=USER_ID)
