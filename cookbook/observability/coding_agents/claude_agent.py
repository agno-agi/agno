"""
Trace a Claude Code run
=======================

See which tools Claude Code used while inspecting this example.
"""

from pathlib import Path

from agno.agents.claude import ClaudeAgent
from agno.db.sqlite import SqliteDb
from agno.tracing import setup_tracing

db = SqliteDb(db_file="tmp/claude-traces.db")
setup_tracing(db=db)

reviewer = ClaudeAgent(
    name="Claude Code",
    cwd=str(Path(__file__).parent),
    tools=["Read"],
    allowed_tools=["Read"],
)

if __name__ == "__main__":
    run = reviewer.run(
        "Use Read on claude_agent.py and explain what it prints in one sentence."
    )
    print(run.content)
    trace = db.get_trace(run_id=run.run_id)
    for span in db.get_spans(trace_id=trace.trace_id):
        print(span.name, span.status_code, span.duration_ms, "ms")
