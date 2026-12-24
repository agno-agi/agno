"""Share SQLite history between Gemini Flash and Pro.

Install sqlalchemy. The temporary database keeps both turns in one session.
"""

import asyncio
from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.google import Gemini
from agno.tools.calculator import CalculatorTools


async def main() -> None:
    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/chat.db")) as db,
    ):
        planner = Agent(
            model=Gemini(id="gemini-3.7-flash"),
            db=db,
            session_id="workshop",
            tools=[CalculatorTools()],
            add_history_to_context=True,
        )

        await planner.aprint_response(
            "Use the calculator. We have 14 tables with 6 seats each. How many seats is that?",
            stream=True,
        )

        editor = Agent(
            model=Gemini(id="gemini-3.1-pro-preview"),
            db=db,
            session_id="workshop",
            add_history_to_context=True,
        )

        await editor.aprint_response(
            "Write an invitation mentioning our total seating capacity.",
            stream=True,
        )


if __name__ == "__main__":
    asyncio.run(main())
