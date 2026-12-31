"""Trace one access log from a tool call to the stored payload."""

from typing import Any, Callable

from agno.agent import Agent
from agno.db.base import SessionType
from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem
from agno.session.agent import AgentSession
from sqlalchemy import text

ACCESS_LOG = "\n".join(
    f"2026-08-21T10:{i // 60:02d}:{i % 60:02d}Z GET /api/orders/{i} status={'500' if i == 777 else '200'} ms={i % 90}"
    for i in range(1, 1501)
)


def read_access_log() -> str:
    """Read today's access log.

    Returns:
        str: One request per line.
    """
    return ACCESS_LOG


def record_result_size(
    function_name: str, function_call: Callable, arguments: dict[str, Any]
) -> Any:
    result = function_call(**arguments)
    print("Tool and original size", function_name, len(str(result)))
    return result


if __name__ == "__main__":
    db = SqliteDb(db_url="sqlite:///:memory:")
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[read_access_log],
        tool_hooks=[record_result_size],
        offload_tool_results=True,
    )
    session_id = "access-log"
    output = agent.run(
        "Read the access log and find the failed request with search_result. Look for status=500.",
        session_id=session_id,
    )
    output.raise_for_status()
    print(output.content)

    # The saved conversation has a preview and a reference to the full log.
    session = db.get_session(session_id=session_id, session_type=SessionType.AGENT)
    if not isinstance(session, AgentSession) or not session.runs:
        raise RuntimeError("No saved run was found.")
    for message in session.runs[-1].messages or []:
        if message.role == "tool" and message.tool_name == "read_access_log":
            print("Saved message", str(message.content).splitlines()[0])

    rows = db.get_tool_results_for_session(session_id)
    if not rows:
        raise RuntimeError(
            "No log was stored. Check whether the agent called read_access_log."
        )
    row = rows[0]
    print("Index", row["result_id"], row["namespace"], row["path"])
    payload = FileSystem(backend=db, namespace=row["namespace"]).read(row["path"])
    print("Full log recovered", payload == ACCESS_LOG)

    with db.db_engine.begin() as conn:
        for table in ("agno_sessions", "agno_tool_results", "agno_fs"):
            count = conn.execute(text(f"SELECT count(*) FROM {table}")).scalar()
            print(table, count)
