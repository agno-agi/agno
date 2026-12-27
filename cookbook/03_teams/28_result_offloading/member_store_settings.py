"""Compare how three team members store the same kind of metrics."""

from agno.agent import Agent
from agno.db.base import SessionType
from agno.db.sqlite import SqliteDb
from agno.offload import ResultStore
from agno.run.agent import RunOutput
from agno.session.team import TeamSession
from agno.team import Team


def read_metrics(service: str) -> str:
    """Read a service's metrics for the last hour.

    Args:
        service: The service name.

    Returns:
        str: One sample per line.
    """
    return "\n".join(
        f"{service} t+{i:04d}s cpu={i % 100}% mem={200 + i % 300}MB errors={1 if i % 211 == 0 else 0}"
        for i in range(1, 1201)
    )


def analyst(
    name: str, member_id: str, store: ResultStore | bool | None = None
) -> Agent:
    return Agent(
        name=name,
        id=member_id,
        role="Read service metrics and count samples with errors.",
        model="openai:gpt-6.1-terra",
        tools=[read_metrics],
        offload_tool_results=store,
        instructions="""\
Call read_metrics for the requested service.
Count lines containing errors=1. Use search_result if given a result ID.
""",
    )


if __name__ == "__main__":
    api = analyst("API Analyst", "api")
    worker = analyst("Worker Analyst", "worker", False)
    scheduler = analyst(
        "Scheduler Analyst",
        "scheduler",
        ResultStore(threshold_chars=4000, preview_lines=2, preview_chars=120),
    )
    db = SqliteDb(db_url="sqlite:///:memory:")
    team = Team(
        name="Metrics Team",
        model="openai:gpt-6.1-terra",
        db=db,
        members=[api, worker, scheduler],
        offload_tool_results=ResultStore(threshold_chars=8000),
        instructions="Ask each analyst to inspect only the service named in their title.",
    )
    session_id = "metrics"
    output = team.run(
        "Get the error count from each analyst for api, worker and scheduler.",
        session_id=session_id,
    )
    output.raise_for_status()
    print(output.content)

    for member in (api, worker, scheduler):
        store = member.result_store
        if store is None:
            print(member.name, "offloading disabled")
        else:
            origin = "team" if store is team.result_store else "custom"
            print(
                member.name,
                origin,
                store.threshold_chars,
                "characters,",
                store.preview_lines,
                "preview lines",
            )

    session = db.get_session(session_id=session_id, session_type=SessionType.TEAM)
    if not isinstance(session, TeamSession):
        raise RuntimeError("The team session was not saved.")
    for run in session.runs or []:
        if isinstance(run, RunOutput):
            for message in run.messages or []:
                if message.role == "tool" and message.tool_name == "read_metrics":
                    text = str(message.content or "")
                    kind = "preview" if text.startswith("<result id=") else "full text"
                    print(run.agent_id, kind, len(text), "characters")
