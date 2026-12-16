"""
Trace a code review workflow
============================

Follow a workflow through its review step, Codex and the commands it runs.
"""

from pathlib import Path

from agno.agents.codex import CodexAgent
from agno.db.sqlite import SqliteDb
from agno.tracing import setup_tracing
from agno.workflow import Step, Workflow

db = SqliteDb(db_file="tmp/workflow-traces.db")
setup_tracing(db=db)

reviewer = CodexAgent(
    name="Code Reviewer",
    cwd=str(Path(__file__).parent),
    sandbox_mode="read-only",
    approval_mode="deny_all",
)
workflow = Workflow(
    name="Review Changes",
    steps=[Step(name="Review", agent=reviewer)],
    db=db,
)


if __name__ == "__main__":
    run = workflow.run(
        "Read workflow.py and check whether the reviewer can change files. Answer briefly."
    )
    print(run.content)
    trace = db.get_trace(run_id=run.run_id)
    spans = db.get_spans(trace_id=trace.trace_id)
    names = {span.span_id: span.name for span in spans}
    for span in spans:
        print(names.get(span.parent_span_id, "Root"), "->", span.name)
