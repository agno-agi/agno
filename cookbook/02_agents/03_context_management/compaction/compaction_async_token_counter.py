"""Add a ten percent margin to an asynchronous model token count."""

import asyncio
from math import ceil

from agno.agent import Agent
from agno.compaction import Compaction
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses


def release_notes(version: int) -> str:
    """Build a batch of sample tickets without asking the model to write them."""
    return "\n".join(
        f"Version {version}, ticket OPS-{version * 100 + number}, rollout {number}%"
        for number in range(1, 41)
    )


async def main() -> None:
    model = OpenAIResponses(id="gpt-6.1-terra")

    async def count_with_margin(messages, tools) -> int:
        count = await model.acount_tokens(messages, tools)
        estimate = ceil(count * 11 / 10)
        print("Count:", count, "With margin:", estimate)
        return estimate

    agent = Agent(
        model=model,
        db=SqliteDb(db_url="sqlite:///:memory:"),
        add_history_to_context=True,
        session_id="release-notes",
        compaction=Compaction(
            compact_at_tokens=2_000,
            uncompacted_runs=1,
            token_counter=count_with_margin,
        ),
    )
    for version in range(1, 6):
        reply = await agent.arun(
            f"Reply with just 'noted' for this release.\n{release_notes(version)}"
        )
        reply.raise_for_status()
        print("Release:", version, reply.content)
        if reply.compaction:
            record = reply.compaction
            print("Messages summarized:", record.messages_compacted)
            print("Tokens before and after:", record.tokens_before, record.tokens_after)


if __name__ == "__main__":
    asyncio.run(main())
