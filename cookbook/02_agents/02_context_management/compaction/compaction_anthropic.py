"""Send Claude a summary of older orders alongside the latest full turn."""

from agno.agent import Agent
from agno.compaction import Compaction
from agno.db.sqlite import SqliteDb
from agno.models.anthropic import Claude

if __name__ == "__main__":
    policy = Compaction(compact_at_tokens=1_500, uncompacted_runs=1)
    agent = Agent(
        model=Claude(id="claude-sonnet-4-5"),
        db=SqliteDb(db_url="sqlite:///:memory:"),
        add_history_to_context=True,
        session_id="orders",
        compaction=policy,
        instructions="""\
Read each order batch and answer in a single sentence.
Mention the month and the order number range.
""",
    )
    for month in ("April", "May", "June", "July"):
        orders = "\n".join(
            f"Order {number} for {month}: {number % 5 + 1} boxes ready for dispatch."
            for number in range(1, 51)
        )
        reply = agent.run(f"Which month does this batch cover?\n{orders}")
        reply.raise_for_status()
        print(reply.content)
        if reply.compaction:
            record = reply.compaction
            print("Messages summarized:", record.messages_compacted)
            print("Tokens before and after:", record.tokens_before, record.tokens_after)

    print("Summaries:", policy.stats.compactions)
