"""Recover a lot number from the original messages after compaction."""

from agno.agent import Agent
from agno.compaction import Compaction
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        add_history_to_context=True,
        session_id="parts",
        compaction=Compaction(
            compact_at_tokens=None,
            uncompacted_runs=1,
            compacted_token_budget=150,
            search_compacted_messages=True,
        ),
    )
    parts = "\n".join(
        f"Part {number}: lot {number * 7919 % 100000:05d}" for number in range(1, 61)
    )
    for question in (
        f"Keep this parts list for later. Reply with 'noted'.\n{parts}",
        "In one sentence, what is a lot number?",
    ):
        reply = agent.run(question)
        reply.raise_for_status()

    result = agent.compact()
    if not result.record or not result.record.archived:
        raise RuntimeError(f"No searchable archive. {result.message}")

    answer = agent.run(
        "Search the archived messages for 'Part 23:' and report its lot number."
    )
    answer.raise_for_status()
    for tool in answer.tools or []:
        if tool.tool_name == "search_compacted_history":
            print("Archive search:", tool.tool_args)
    print("Answer:", answer.content)
    print(f"Expected lot: {23 * 7919 % 100000:05d}")
