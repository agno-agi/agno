"""Keep recent turns by token budget when batches vary in size."""

from agno.agent import Agent
from agno.compaction import Compaction
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        add_history_to_context=True,
        session_id="invoices",
        compaction=Compaction(
            compact_at_tokens=1_500,
            # Use a token target instead of a fixed number of recent turns.
            uncompacted_tokens=350,
        ),
    )
    for batch, size in enumerate((55, 10, 60, 20, 45), start=1):
        invoices = "\n".join(
            f"Invoice {batch}-{n} costs {n + 20} dollars and is due on Friday."
            for n in range(1, size + 1)
        )
        reply = agent.run(f"Reply with 'noted' for this batch.\n{invoices}")
        reply.raise_for_status()
        print("Invoices in batch:", size)
        if reply.compaction:
            record = reply.compaction
            print("Messages summarized:", record.messages_compacted)
            print("Tokens before and after:", record.tokens_before, record.tokens_after)

    print("Messages in the full history:", len(agent.get_chat_history()))
