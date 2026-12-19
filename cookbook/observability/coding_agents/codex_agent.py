"""
Trace a Codex run
=================

Inspect the agent span and the commands Codex ran.
"""

from pathlib import Path

from agno.agents.codex import CodexAgent
from agno.db.sqlite import SqliteDb
from agno.tracing import setup_tracing

db = SqliteDb(db_file="tmp/codex-traces.db")
setup_tracing(db=db)

reviewer = CodexAgent(
    name="Code Reviewer",
    cwd=str(Path(__file__).parent),
    sandbox_mode="read-only",
    approval_mode="deny_all",
)

if __name__ == "__main__":
    run = reviewer.run(
        "Read codex_agent.py and explain how it turns on tracing in one sentence."
    )
    print(run.content)
    trace = db.get_trace(run_id=run.run_id)
    for span in db.get_spans(trace_id=trace.trace_id):
        print(span.name, span.status_code, span.duration_ms, "ms")
