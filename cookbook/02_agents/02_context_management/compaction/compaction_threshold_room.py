"""Compare how often two thresholds trigger a new summary of the same releases."""

from agno.agent import Agent
from agno.compaction import Compaction
from agno.db.sqlite import SqliteDb


def release_notes(version: int) -> str:
    """Build a batch of sample tickets without asking the model to write them."""
    return "\n".join(
        f"Version {version}, ticket OPS-{version * 100 + number}, rollout {number}%"
        for number in range(1, 41)
    )


def compare(threshold: int) -> None:
    policy = Compaction(
        compact_at_tokens=threshold,
        uncompacted_runs=1,
        compacted_token_budget=300,
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        add_history_to_context=True,
        session_id="release-notes",
        compaction=policy,
    )
    print("Threshold:", threshold)
    for version in range(1, 6):
        reply = agent.run(
            f"Reply with just 'noted' for this release.\n{release_notes(version)}"
        )
        reply.raise_for_status()
        print("Release:", version, reply.content)
        if reply.compaction:
            record = reply.compaction
            print("Messages summarized:", record.messages_compacted)
            print("Tokens before and after:", record.tokens_before, record.tokens_after)

    print("Summaries:", policy.stats.compactions)


if __name__ == "__main__":
    compare(1_200)
    compare(3_000)
