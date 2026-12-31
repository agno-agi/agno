"""Watch compaction start and finish between release notes."""

import asyncio

from agno.agent import Agent
from agno.compaction import Compaction
from agno.db.sqlite import SqliteDb
from agno.run.agent import (
    CompactionCompletedEvent,
    CompactionStartedEvent,
    RunCompletedEvent,
    RunErrorEvent,
)


async def main() -> None:
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        add_history_to_context=True,
        session_id="release-notes",
        compaction=Compaction(compact_at_tokens=1_400, uncompacted_runs=1),
    )
    for version in range(1, 5):
        notes = "\n".join(
            f"Change {number} in version {version} affects service {number % 5}."
            for number in range(1, 61)
        )
        print("Version:", version)
        async for event in agent.arun(
            f"Reply with 'noted' for these changes.\n{notes}",
            stream=True,
            stream_events=True,
        ):
            if isinstance(event, CompactionStartedEvent):
                print("Compaction started")
            elif isinstance(event, CompactionCompletedEvent):
                print("Messages summarized:", event.messages_compacted)
                print(
                    "Tokens before and after:", event.tokens_before, event.tokens_after
                )
                print("Originals archived:", event.archived)
            elif isinstance(event, RunErrorEvent):
                raise RuntimeError(event.content)
            elif isinstance(event, RunCompletedEvent):
                print("Reply:", event.content)


if __name__ == "__main__":
    asyncio.run(main())
