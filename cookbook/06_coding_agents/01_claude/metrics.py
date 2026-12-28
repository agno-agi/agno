"""Compare Claude metrics for a plain turn, a streamed turn and their session.

Inspect cache reads, cache writes and the model breakdown when available.
"""

from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agents.claude import ClaudeAgent
from agno.db.sqlite import SqliteDb
from agno.metrics import RunMetrics
from agno.run.agent import RunCompletedEvent
from agno.run.base import RunStatus

SESSION_ID = "claude-metrics-demo"


def show(label: str, metrics: RunMetrics | None) -> None:
    if metrics is None:
        print(f"{label}: no metrics returned")
        return
    print(f"{label}: {metrics.total_tokens} tokens")
    print(f"  input={metrics.input_tokens} output={metrics.output_tokens}")
    print(
        f"  cache_read={metrics.cache_read_tokens} "
        f"cache_write={metrics.cache_write_tokens}"
    )
    if metrics.duration is not None:
        print(f"  duration={metrics.duration:.2f}s")
    if metrics.time_to_first_token is not None:
        print(f"  first_token={metrics.time_to_first_token:.2f}s")
    if metrics.cost is not None:
        print(f"  cost=${metrics.cost:.4f}")
    for model in (metrics.details or {}).get("model", []):
        print(f"  {model.id}: {model.total_tokens} tokens")


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/runs.db")) as db,
    ):
        agent = ClaudeAgent(
            id="metrics-demo",
            model="claude-sonnet-5-5",
            db=db,
            cwd=folder,
            tools=[],
            permission_mode="dontAsk",
            setting_sources=[],
            strict_mcp_config=True,
        )

        first = agent.run(
            "Reply with just OK. Do not use tools.", session_id=SESSION_ID
        )
        if first.status != RunStatus.completed:
            raise SystemExit(f"First turn ended with {first.status.value}.")
        show("First turn", first.metrics)

        report = Path(folder) / "checks.txt"
        report.write_text("Tests passed: 14\nTests failed: 1\n", encoding="utf-8")
        agent.tools = ["Read"]
        agent.allowed_tools = ["Read"]
        completed = None
        for event in agent.run(
            f"Read {report}. How many tests ran? Answer in one number.",
            session_id=SESSION_ID,
            stream=True,
        ):
            if isinstance(event, RunCompletedEvent):
                completed = event

        if completed is None:
            raise SystemExit("The streamed turn did not complete.")
        print("Streamed answer:", completed.content)
        show("Second turn", completed.metrics)

        session = agent.get_session(SESSION_ID)
        if not session:
            raise SystemExit("No saved session was found.")
        totals = (session.session_data or {}).get("session_metrics") or {}
        print(f"Session: {len(session.runs or [])} runs")
        print("Total tokens:", totals.get("total_tokens", "unavailable"))
        if totals.get("cost") is not None:
            print(f"Reported session cost: ${totals['cost']:.4f}")
