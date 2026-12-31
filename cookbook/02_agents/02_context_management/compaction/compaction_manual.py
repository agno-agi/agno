"""Ask for two summaries in a row and compare the returned statuses."""

from agno.agent import Agent
from agno.compaction import Compaction
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        add_history_to_context=True,
        session_id="workshop",
        compaction=Compaction(compact_at_tokens=None, uncompacted_runs=1),
    )
    for question in (
        "Explain when a database index helps.",
        "Now give an example where an index slows down a write.",
    ):
        reply = agent.run(question)
        reply.raise_for_status()
        print(reply.content)

    # The second attempt has no new conversation to summarize.
    for attempt in (1, 2):
        result = agent.compact()
        print("Attempt", attempt, result.status.value, result.message)
        if result.record:
            print(
                "Tokens before and after:",
                result.record.tokens_before,
                result.record.tokens_after,
            )
