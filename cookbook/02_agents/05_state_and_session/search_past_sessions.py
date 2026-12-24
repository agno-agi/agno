"""Find a recipe in a session preview, then read the original conversation."""

import asyncio

from agno.agent import Agent
from agno.db.sqlite import AsyncSqliteDb


async def main() -> None:
    db = AsyncSqliteDb(db_url="sqlite+aiosqlite:///:memory:")
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        search_past_sessions=True,
        num_past_session_runs_in_search=1,
        instructions="""Acknowledge new notes in one sentence.
For a question about earlier notes, use search_past_sessions.
Read the matching conversation with read_past_session before answering.
If the search is empty, say you couldn't find a note.""",
    )

    try:
        for thread, note in [
            ("pasta", "My pasta sauce uses two lemons and a spoonful of capers."),
            ("pasta", "I served it with spaghetti."),
            ("dessert", "I served berries for dessert."),
        ]:
            response = await agent.arun(note, user_id="maya", session_id=thread)
            response.raise_for_status()

        for user in ("maya", "leo"):
            response = await agent.arun(
                "Check my earlier notes. How many lemons did I use and which pasta did I serve?",
                user_id=user,
                session_id=f"{user}-recall",
            )
            response.raise_for_status()
            print(user, [call.tool_name for call in response.tools or []])
            print(response.content)
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
