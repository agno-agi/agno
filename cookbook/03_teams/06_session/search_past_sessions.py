"""Have a team leader look up an earlier trip without mixing travelers’ sessions."""

import asyncio

from agno.db.sqlite import AsyncSqliteDb
from agno.team import Team


async def main() -> None:
    db = AsyncSqliteDb(db_url="sqlite+aiosqlite:///:memory:")
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[],  # Only the leader needs access to past sessions.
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
            ("trains", "My train to Lyon leaves at 10:15 from platform 4."),
            ("trains", "I booked a window seat on that train."),
            ("hotel", "The hotel in Lyon has a rooftop terrace."),
        ]:
            response = await team.arun(note, user_id="maya", session_id=thread)
            response.raise_for_status()

        for user in ("maya", "leo"):
            response = await team.arun(
                "Check my earlier notes. What time is my train and which seat did I book?",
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
