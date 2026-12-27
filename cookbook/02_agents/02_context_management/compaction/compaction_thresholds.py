"""Choose a separate model to summarize older release notes."""

from agno.agent import Agent
from agno.compaction import Compaction
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    policy = Compaction(
        model="openai:gpt-5-mini",
        compact_at_tokens=1_400,
        uncompacted_runs=1,
        instructions="Keep the release numbers and the highest ticket ID from each release.",
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        add_history_to_context=True,
        session_id="release-notes",
        compaction=policy,
    )
    for version in range(1, 5):
        tickets = "\n".join(
            f"Release {version}, issue OPS-{100 * version + n}: fix report {n}"
            for n in range(1, 51)
        )
        reply = agent.run(f"Record these changes and reply with 'noted'.\n{tickets}")
        reply.raise_for_status()
        if reply.compaction:
            print("Summary:", reply.compaction.summary)

    print("Summaries:", policy.stats.compactions)
    print("Messages summarized:", policy.stats.messages_compacted)
