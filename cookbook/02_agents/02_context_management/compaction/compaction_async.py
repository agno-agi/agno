"""Summarize the earlier conversation asynchronously and use it in a follow-up."""

import asyncio

from agno.agent import Agent
from agno.compaction import Compaction
from agno.db.sqlite import SqliteDb


async def main() -> None:
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        add_history_to_context=True,
        session_id="workshop",
        compaction=Compaction(uncompacted_runs=1),
    )
    for question in (
        "We're teaching SQL to 24 beginners. Suggest a workshop activity.",
        "What materials should we bring?",
    ):
        reply = await agent.arun(question)
        reply.raise_for_status()
        print(reply.content)

    result = await agent.acompact()
    print("Compaction:", result.status.value, result.message)
    if result.record:
        print("Messages summarized:", result.record.messages_compacted)
    await agent.aprint_response("How many pairs can we form?", stream=True)


if __name__ == "__main__":
    asyncio.run(main())
