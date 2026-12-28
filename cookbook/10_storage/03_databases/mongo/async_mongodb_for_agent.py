"""Recall a travel plan across two calls and read its session from MongoDB."""

import asyncio
from os import environ
from uuid import uuid4

from agno.agent import Agent
from agno.db.base import SessionType
from agno.db.mongo import AsyncMongoDb


async def main() -> None:
    session_id = uuid4().hex
    db = AsyncMongoDb(db_url=environ["STORAGE_MONGO_URL"], db_name="cookbook_storage")
    try:
        agent = Agent(model="openai:gpt-6.1-terra", db=db, add_history_to_context=True)

        first = await agent.arun(
            "I want to explore Lisbon by tram. Suggest a neighborhood.",
            session_id=session_id,
        )
        first.raise_for_status()
        print(first.content)

        reply = await agent.arun(
            "What city and transport did I choose?", session_id=session_id
        )
        reply.raise_for_status()
        print(reply.content)

        session = await db.get_session(
            session_id=session_id, session_type=SessionType.AGENT
        )
        if not session or not session.runs:
            raise RuntimeError("The agent session has no saved runs.")
        print("Session:", session.session_id)
        print("Saved runs:", len(session.runs))
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
