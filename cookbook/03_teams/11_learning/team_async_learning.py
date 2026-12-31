"""Extract and recall a reader profile using asynchronous PostgreSQL operations."""

import asyncio
import os
from uuid import uuid4

from agno.agent import Agent
from agno.team import Team


async def main() -> None:
    from agno.db.postgres import AsyncPostgresDb

    db_url = os.getenv("COOKBOOK_DB_URL")
    if not db_url:
        raise SystemExit("Set COOKBOOK_DB_URL to a disposable PostgreSQL database.")
    db = AsyncPostgresDb(db_url=db_url)
    try:
        researcher = Agent(
            name="Researcher",
            model="openai:gpt-6.1-terra",
            role="Explain distributed systems.",
        )
        summarizer = Agent(
            name="Summarizer",
            model="openai:gpt-6.1-terra",
            role="Adapt technical summaries for the reader.",
        )
        team = Team(
            name="Research Team",
            model="openai:gpt-6.1-terra",
            members=[researcher, summarizer],
            db=db,
            learning=True,
            instructions="""\
Ask the researcher for an example and the summarizer for a short explanation.
Use the reader's preferences when available.
""",
        )

        user_id = f"reader-{uuid4().hex}"

        for session_id, message in (
            (
                f"{user_id}-0",
                "I'm Lee, a backend engineer. I prefer technical explanations with simple diagrams.",
            ),
            (
                f"{user_id}-1",
                "Explain consensus algorithms for someone with my background.",
            ),
        ):
            print(message)
            result = await team.arun(message, user_id=user_id, session_id=session_id)
            result.raise_for_status()
            print(result.content)
            learning = team.learning_machine
            if learning is None:
                raise RuntimeError("Team learning requires a database.")
            saved = await learning.arecall(user_id=user_id, session_id=session_id)
            profile = saved.get("user_profile")
            print("Saved profile", profile.to_dict() if profile else "No profile yet.")
            memories = saved.get("user_memory")
            print(
                memories.get_memories_text()
                if memories
                else "No saved preferences yet."
            )
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
