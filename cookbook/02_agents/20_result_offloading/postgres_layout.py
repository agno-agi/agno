"""Follow a roster from the PostgreSQL session to its stored file."""

from os import environ
from uuid import uuid4

from agno.agent import Agent
from agno.db.base import SessionType
from agno.db.postgres import PostgresDb
from agno.session.agent import AgentSession
from sqlalchemy import text

ROSTER = "\n".join(
    f"employee-{i:04d},{'engineering' if i % 4 else 'sales'},{'remote' if i % 5 == 0 else 'onsite'}"
    for i in range(1, 1501)
)


def export_roster() -> str:
    """Export the employee roster as CSV.

    Returns:
        str: id,department,location per line.
    """
    return ROSTER


if __name__ == "__main__":
    # Use a disposable database. This example creates tables in ai and fs.
    db_url = environ.get("OFFLOAD_DB_URL")
    if not db_url:
        raise SystemExit("Set OFFLOAD_DB_URL to a disposable PostgreSQL database.")
    db = PostgresDb(db_url=db_url, db_schema="ai")
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[export_roster],
        offload_tool_results=True,
    )
    session_id = f"roster-{uuid4()}"
    output = agent.run(
        "Export the roster. Use search_result to find the department and location of employee-1200.",
        session_id=session_id,
    )
    output.raise_for_status()
    print(output.content)

    # Restrict both sides of the lookup to this run's stored result.
    with db.db_engine.begin() as conn:
        row = conn.execute(
            text(
                "SELECT r.result_id, r.namespace, r.path, f.size_bytes "
                "FROM ai.agno_tool_results r JOIN fs.agno_fs f "
                "ON r.namespace = f.namespace AND r.path = f.path "
                "WHERE r.session_id = :session_id"
            ),
            {"session_id": session_id},
        ).first()
    if row is None:
        raise RuntimeError("No roster payload was stored. Check the tool call.")
    print("Stored roster", row.result_id, row.namespace, row.path, row.size_bytes)

    session = db.get_session(session_id=session_id, session_type=SessionType.AGENT)
    if isinstance(session, AgentSession) and session.runs:
        for message in session.runs[-1].messages or []:
            if message.role == "tool" and message.tool_name == "export_roster":
                print("Saved message", str(message.content).splitlines()[0])

    db.delete_session(session_id=session_id)
    with db.db_engine.begin() as conn:
        count = conn.execute(
            text(
                "SELECT count(*) FROM fs.agno_fs WHERE namespace = :namespace AND path = :path"
            ),
            {"namespace": row.namespace, "path": row.path},
        ).scalar()
    print("Payload rows after deleting the session", count)
