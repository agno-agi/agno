"""Await a profile update before starting a second asynchronous conversation."""

import asyncio

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import LearningMachine

agent = Agent(
    model="openai:gpt-6.1-terra",
    db=SqliteDb(db_file="tmp/learning/async_profile.db"),
    learning=LearningMachine(user_profile=True),
)


async def main() -> None:
    user_id = "diana@example.com"
    await agent.aprint_response(
        "My name is Diana Reed. Please call me Di.",
        user_id=user_id,
        session_id="introduction",
        stream=True,
    )
    agent.learning_machine.user_profile_store.print(user_id=user_id)
    await agent.aprint_response(
        "What do you call me?",
        user_id=user_id,
        session_id="follow-up",
        stream=True,
    )


if __name__ == "__main__":
    asyncio.run(main())
