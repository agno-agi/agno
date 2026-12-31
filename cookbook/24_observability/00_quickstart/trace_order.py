"""Find the steps that produced an order update in a local trace."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.workflow import Step, StepInput, StepOutput, Workflow


def lookup_order(step_input: StepInput) -> StepOutput:
    shipped = {"A42": "Tuesday", "B15": "Friday"}
    return StepOutput(content=shipped.get(step_input.input, "pending"))


def write_update(step_input: StepInput) -> StepOutput:
    day = step_input.previous_step_content
    message = "Awaiting shipment" if day == "pending" else f"Shipped on {day}"
    return StepOutput(content=f"Order {step_input.input} — {message}")


if __name__ == "__main__":
    from agno.db.sqlite import SqliteDb
    from agno.tracing import setup_tracing

    with TemporaryDirectory() as folder:
        db = SqliteDb(db_file=str(Path(folder) / "orders.db"))
        setup_tracing(db=db)
        workflow = Workflow(
            name="Order update",
            steps=[
                Step(name="lookup_order", executor=lookup_order),
                Step(name="write_update", executor=write_update),
            ],
            telemetry=False,
        )
        result = workflow.run("A42")
        result.raise_for_status()
        print(result.content)
        trace = db.get_trace(run_id=result.run_id)
        if trace is None:
            raise RuntimeError(
                "No trace recorded. Run this example in a fresh Python process."
            )

        print(f"Trace {trace.trace_id} has {trace.total_spans} spans")
        spans = db.get_spans(trace_id=trace.trace_id)
        for span in sorted(spans, key=lambda span: span.start_time):
            indent = "  " if span.parent_span_id else ""
            print(f"{indent}{span.name} ({span.duration_ms:.1f} ms)")
