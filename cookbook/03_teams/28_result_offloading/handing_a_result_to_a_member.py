"""Pass a report ID from an engineer to a manager to find a critical incident."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.offload import ResultStore
from agno.team import Team


def read_incident_report(incident_id: str) -> str:
    """Read the full incident report.

    Args:
        incident_id: The incident to read.

    Returns:
        str: The report, one finding per line.
    """
    lines = [f"incident {incident_id}"]
    for i in range(1, 1201):
        severity = "critical" if i == 640 else "minor"
        lines.append(
            f"finding {i:05d} severity={severity} service=api-{i % 11} detail=timeout after {i % 90}s"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    engineer = Agent(
        name="Platform Engineer",
        id="platform-engineer",
        role="Fetch incident reports.",
        model="openai:gpt-6.1-terra",
        tools=[read_incident_report],
        instructions="""\
Call read_incident_report with the requested incident ID.
Return the result ID from the preview and a short description of the report.
""",
    )
    manager = Agent(
        name="Platform Manager",
        id="platform-manager",
        role="Find the critical issue in a stored incident report.",
        model="openai:gpt-6.1-terra",
        instructions="""\
Use search_result with the supplied result ID and the pattern severity=critical.
Quote the finding number, service and timeout.
""",
    )
    team = Team(
        name="Platform Team",
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        members=[engineer, manager],
        offload_tool_results=ResultStore(threshold_chars=8000),
        instructions="""\
Ask the engineer for the incident report first.
Pass the returned result ID to the manager and ask for the critical finding.
Include the result ID and the manager's finding in your answer.
""",
    )
    session_id = "incident"
    output = team.run(
        "Find the critical issue in incident INC-4417.", session_id=session_id
    )
    output.raise_for_status()
    print(output.content)
    if team.result_store:
        for ref in team.result_store.live_ids(session_id):
            print("Stored report", ref.result_id, ref.line_count, "lines")
