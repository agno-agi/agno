"""Inspect the most recent Reporter trace without making another model call."""

from contextlib import closing
from pathlib import Path

from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    path = Path("tmp/news_agent.db")
    if not path.is_file():
        raise SystemExit("Run trace_agent.py --run from the same directory first.")

    with closing(SqliteDb(db_file=str(path))) as db:
        recent, total = db.get_traces(agent_id="reporter", limit=1)
        if not recent:
            raise SystemExit("No Reporter traces yet. Run trace_agent.py --run first.")

        trace = db.get_trace(trace_id=recent[0].trace_id)
        if trace is None:
            raise RuntimeError("The selected trace is no longer available.")
        print("Stored traces", total)
        print("Latest trace", trace.trace_id, trace.status, trace.duration_ms, "ms")

        spans = db.get_spans(trace_id=trace.trace_id)
        root = next((span for span in spans if span.parent_span_id is None), None)
        if root is None:
            raise RuntimeError("No root span found. Check that export has finished.")

        print("Run", root.name)
        children = db.get_spans(parent_span_id=root.span_id)
        for child in sorted(children, key=lambda span: span.start_time):
            print("  ", child.name, child.status_code, child.duration_ms, "ms")

        if children:
            slowest = max(children, key=lambda span: span.duration_ms)
            detail = db.get_span(span_id=slowest.span_id)
            if detail:
                print("Slowest child", detail.name, detail.span_id)
