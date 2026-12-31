"""Limit the number of previous conversations a search can return."""

import asyncio

from agno.agent import Agent
from agno.db.sqlite import AsyncSqliteDb


async def main() -> None:
    db = AsyncSqliteDb(db_url="sqlite+aiosqlite:///:memory:")
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        search_past_sessions=True,
        num_past_sessions_to_search=2,
        instructions="""Acknowledge each new travel note briefly.
When asked to recall trips, use search_past_sessions and report only the trips it returns.""",
    )

    try:
        for city in ("Lisbon", "Paris", "Tokyo"):
            note = await agent.arun(
                f"I visited {city} last year.", session_id=city, user_id="maya"
            )
            note.raise_for_status()

        response = await agent.arun(
            "Which trips are in my earlier notes?", session_id="recall", user_id="maya"
        )
        response.raise_for_status()
        for call in response.tools or []:
            if call.tool_name == "search_past_sessions":
                print("Session previews", call.result)
        print(response.content)
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
