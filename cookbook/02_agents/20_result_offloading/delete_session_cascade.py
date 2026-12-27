"""Delete one user's results while keeping another user's session."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem

TICKETS = "\n".join(
    f"ticket-{i:05d} priority={'P1' if i % 97 == 0 else 'P3'} queue=q{i % 6}"
    for i in range(1, 1201)
)


def list_tickets() -> str:
    """List every open support ticket.

    Returns:
        str: One ticket per line.
    """
    return TICKETS


def describe(db: SqliteDb, session_id: str, files: list[tuple[str, str]]) -> None:
    rows = db.get_tool_results_for_session(session_id)
    payloads = sum(
        FileSystem(backend=db, namespace=namespace).read(path) is not None
        for namespace, path in files
    )
    print(session_id, "index rows", len(rows), "payloads", payloads)


if __name__ == "__main__":
    db = SqliteDb(db_url="sqlite:///:memory:")
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[list_tickets],
        offload_tool_results=True,
    )
    files = {}
    for user_id, session_id in (("alice", "tickets-alice"), ("bob", "tickets-bob")):
        output = agent.run(
            "List the tickets and use search_result to find the priority of ticket-00970.",
            session_id=session_id,
            user_id=user_id,
        )
        output.raise_for_status()
        rows = db.get_tool_results_for_session(session_id)
        if not rows:
            raise RuntimeError("No tickets were stored. Check the tool call.")
        # Save the paths so we can check for leftover files even after the index is gone.
        files[user_id] = [(row["namespace"], row["path"]) for row in rows]
        print(user_id, output.content)

    print("\nBefore any delete:")
    describe(db, "tickets-alice", files["alice"])
    describe(db, "tickets-bob", files["bob"])

    # The wrong user cannot delete alice's session, so nothing cascades.
    deleted = db.delete_session(session_id="tickets-alice", user_id="bob")
    print(f"\ndelete_session(tickets-alice, user_id=bob) -> {deleted}")
    describe(db, "tickets-alice", files["alice"])

    # The right user removes the session, its index row and its payload together.
    deleted = db.delete_session(session_id="tickets-alice", user_id="alice")
    print(f"\ndelete_session(tickets-alice, user_id=alice) -> {deleted}")
    describe(db, "tickets-alice", files["alice"])
    describe(db, "tickets-bob", files["bob"])
