"""Run three conversations concurrently while keeping each user's two turns in order."""

import asyncio
from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb


async def conversation(agent: Agent, name: str, preference: str) -> None:
    user_id = f"{name}-{uuid4()}"
    intro = await agent.arun(preference, user_id=user_id, session_id=f"{user_id}-intro")
    intro.raise_for_status()
    answer = await agent.arun(
        "Suggest a weekend activity that fits my interests.",
        user_id=user_id,
        session_id=f"{user_id}-weekend",
    )
    answer.raise_for_status()
    memories = agent.get_user_memories(user_id=user_id) or []
    print(name, [item.memory for item in memories], answer.content, sep="\n")


async def main() -> None:
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_file="tmp/weekend_chat_concurrent.db"),
        update_memory_on_run=True,
    )
    await asyncio.gather(
        conversation(agent, "Mark", "I collect manga and love puzzle games."),
        conversation(agent, "John", "I love hiking in the mountains."),
        conversation(agent, "Jane", "I enjoy strength training at the gym."),
    )


if __name__ == "__main__":
    asyncio.run(main())
