"""Compare Codex metrics for a plain turn, a streamed turn and their session.

Codex reports cached input and reasoning tokens. It does not report cost.
"""

import os
from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agents.codex import CodexAgent
from agno.db.sqlite import SqliteDb
from agno.metrics import RunMetrics
from agno.run.agent import RunCompletedEvent
from agno.run.base import RunStatus

SESSION_ID = "codex-metrics-demo"


def show(label: str, metrics: RunMetrics | None) -> None:
    if metrics is None:
        print(f"{label}: no metrics returned")
        return
    print(f"{label}: {metrics.total_tokens} tokens")
    print(f"  input={metrics.input_tokens} output={metrics.output_tokens}")
    print(
        f"  cached_input={metrics.cache_read_tokens} "
        f"reasoning={metrics.reasoning_tokens}"
    )
    if metrics.duration is not None:
        print(f"  duration={metrics.duration:.2f}s")
    if metrics.time_to_first_token is not None:
        print(f"  first_token={metrics.time_to_first_token:.2f}s")


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/runs.db")) as db,
    ):
        agent = CodexAgent(
            id="codex-metrics",
            model=os.getenv("CODEX_MODEL", "gpt-6.1-terra"),
            db=db,
            cwd=folder,
            sandbox_mode="read-only",
            approval_mode="deny_all",
        )

        first = agent.run(
            "Reply with just OK. Do not use tools.", session_id=SESSION_ID
        )
        if first.status != RunStatus.completed:
            raise SystemExit(f"First turn ended with {first.status.value}.")
        show("First turn", first.metrics)

        completed = None
        for event in agent.run(
            "What is 17 times 3? Answer in one number without tools.",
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
