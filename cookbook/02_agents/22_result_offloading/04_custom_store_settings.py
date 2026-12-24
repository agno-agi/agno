"""Set a smaller preview and expire inventory results."""

import time

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.offload import ResultStore

INVENTORY = "\n".join(
    f"bin {i:04d}: {(i * 13) % 97} units of item-{i % 53}" for i in range(1, 401)
)


def count_inventory() -> str:
    """Count every bin in the warehouse.

    Returns:
        str: One bin per line.
    """
    return INVENTORY


if __name__ == "__main__":
    db = SqliteDb(db_url="sqlite:///:memory:")
    settings = ResultStore(
        threshold_chars=4000, preview_lines=3, preview_chars=200, ttl_seconds=3600
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[count_inventory],
        offload_tool_results=settings,
    )
    session_id = "custom-store-settings"
    output = agent.run(
        "Count the inventory and use search_result to find bin 0386. How many units are there?",
        session_id=session_id,
    )
    output.raise_for_status()
    print(output.content)

    print("\nThe envelope with a 3-line / 200-character preview:")
    for message in output.messages or []:
        if message.role == "tool" and message.tool_name == "count_inventory":
            print(message.content)

    store = agent.result_store
    if store is None or not store.live_ids(session_id):
        raise RuntimeError("The inventory was not stored. Check the tool call.")
    print("\nThe live store is a bound copy of the settings:")
    print(f"   agent.result_store is settings: {store is settings}")
    print(
        f"   threshold: {store.threshold_chars}, ttl: {store.ttl_seconds}s, db bound: {store.db is db}"
    )

    refs = store.live_ids(session_id)
    print(f"\nStored results for the session: {[r.result_id for r in refs]}")
    row = store.get_row(refs[0].result_id)
    if row is None:
        raise RuntimeError("No inventory index record found.")
    print(
        f"   created_at={row['created_at']} expires_at={row['expires_at']} ({row['expires_at'] - row['created_at']}s later)"
    )

    # Payloads are swept when they expire. The sweep runs on its own at most
    # every five minutes on a write; here it is run by hand, as if an hour
    # and a minute had passed.
    swept = store.sweep_expired(now=int(time.time()) + 3660)
    print(
        f"\nSwept {swept} expired result(s); live ids now: {[r.result_id for r in store.live_ids(session_id)]}"
    )
